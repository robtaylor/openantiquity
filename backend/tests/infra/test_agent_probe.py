"""`infra/agent_probe.py`: what a command in the fix run's sandbox reports, read by `agent_check.py check`.

Only the probe's pure functions and its guard are tried here. `answers()` tries to make
files in system folders and runs `sudo`, so it never runs on a developer's machine or
in CI: the tests that reach `main` replace it with a function that fails the test.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.infra.support import REPO_ROOT, load_script

agent_probe = load_script(REPO_ROOT / "infra" / "agent_probe.py")

# Lines in `/proc/self/mountinfo`'s format, one of each case: `ID PARENT DEV ROOT POINT OPTIONS
# [OPTIONAL...] - KIND SOURCE SUPER`.
MOUNTS = """\
22 1 8:1 / / ro,relatime shared:1 - ext4 /dev/root rw,discard
30 22 8:1 /home/agent /home/agent rw,relatime shared:5 - ext4 /dev/root rw
31 22 0:40 / /tmp rw,nosuid,nodev - tmpfs tmpfs rw
32 22 0:5 / /proc rw,nosuid,nodev,noexec,relatime shared:12 - proc proc rw
33 22 0:26 /memory.pressure /sys/fs/cgroup/memory.pressure rw,nosuid - cgroup2 cgroup2 rw
34 22 0:41 / /run ro,nosuid,nodev - tmpfs tmpfs ro,mode=755
35 22 8:1 /var/tmp /var/tmp rw,relatime master:1 propagate_from:2 - ext4 /dev/root rw
36 22 0:42 / /dev/shm rw,nosuid,nodev - tmpfs tmpfs rw,mode=1777
37 22 0:43 / /dev/hugepages rw,relatime - hugetlbfs hugetlbfs rw,pagesize=2M
38 22 8:17 / /mnt rw,rootcontext=system_u - ext4 /dev/sdb1 rw
39 22 0:44 / /opt/agent-tools ro,nosuid,nodev,relatime shared:9 - ext4 /dev/root rw
40 22 0:21 / /sys rw,nosuid,nodev,noexec,relatime - sysfs sysfs rw
"""


def test_the_mounts_not_read_only_are_found_less_the_kernels_own_kinds() -> None:
    assert agent_probe.writable_mounts(MOUNTS) == [
        "/dev/hugepages",
        "/dev/shm",
        "/home/agent",
        "/mnt",
        "/tmp",
        "/var/tmp",
    ]


@pytest.mark.parametrize(
    "kind",
    [
        "proc",
        "sysfs",
        "cgroup2",
        "devpts",
        "mqueue",
        "efivarfs",
        "securityfs",
        "pstore",
        "fusectl",
        "configfs",
        "binfmt_misc",
    ],
)
def test_each_of_the_kernels_own_kinds_is_left_out_by_name(kind: str) -> None:
    # Named here, not read from the probe, so a kind dropped from its list fails this test.
    line = f"41 22 0:45 / /somewhere rw,nosuid,nodev,noexec,relatime - {kind} {kind} rw\n"
    assert agent_probe.writable_mounts(line) == []
    assert agent_probe.writable_mounts(line.replace(f"- {kind} ", "- tmpfs ")) == ["/somewhere"]


def test_a_mount_read_only_in_its_own_options_isnt_writable_whatever_its_file_system_says() -> None:
    assert agent_probe.writable_mounts("22 1 8:1 / / ro,relatime shared:1 - ext4 /dev/root rw\n") == []
    assert agent_probe.writable_mounts("22 1 8:1 / /x rw shared:1 - ext4 /dev/root ro\n") == ["/x"]


STATUS = """\
Name:\tpython3
CapEffective:\tffffffffffffffff
CapEff:\t0000000000000000
NoNewPrivsX:\t0
NoNewPrivs:\t1
"""


def test_a_status_field_is_read_by_its_exact_name() -> None:
    assert agent_probe.status_field("NoNewPrivs", STATUS) == "1"
    assert agent_probe.status_field("CapEff", STATUS) == "0000000000000000"
    assert agent_probe.status_field("CapBnd", STATUS) == ""


def test_what_isnt_a_folder_is_found_and_a_folder_nobody_can_open_isnt(tmp_path: Path) -> None:
    (tmp_path / "systemd" / "deep").mkdir(parents=True)
    (tmp_path / "systemd" / "notify").write_text("")
    (tmp_path / "user").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "user")
    os.mkfifo(tmp_path / "s")
    found = agent_probe.not_folders(str(tmp_path))
    assert found == [str(tmp_path / "link"), str(tmp_path / "s"), str(tmp_path / "systemd" / "notify")]
    assert agent_probe.not_folders(str(tmp_path / "missing")) == []


def test_a_folder_that_can_be_entered_but_not_listed_is_reported(tmp_path: Path) -> None:
    unlisted = tmp_path / "unlisted"
    unlisted.mkdir()
    shut = tmp_path / "shut"
    shut.mkdir()
    unlisted.chmod(0o100)
    shut.chmod(0o000)
    try:
        assert agent_probe.not_folders(str(unlisted)) == [str(unlisted)]
        assert agent_probe.not_folders(str(shut)) == []
        assert agent_probe.not_folders(str(tmp_path)) == [str(unlisted)]
    finally:
        unlisted.chmod(0o755)
        shut.chmod(0o755)


@pytest.mark.parametrize(
    ("platform", "account", "user", "home", "uid", "runs"),
    [
        ("linux", "agent", "agent", "/home/agent", 1002, True),
        ("darwin", "agent", "agent", "/home/agent", 1002, False),
        ("linux", "runner", "agent", "/home/agent", 1001, False),
        ("linux", "agent", "runner", "/home/agent", 1002, False),
        ("linux", "agent", "agent", "/home/runner", 1002, False),
        ("linux", "agent", "agent", "/home/agent", 0, False),
        ("linux", "agent", None, "/home/agent", 1002, False),
    ],
)
def test_the_probe_runs_only_as_the_agent_on_linux(
    platform: str, account: str, user: str | None, home: str, uid: int, runs: bool
) -> None:
    assert agent_probe.runs_here(platform, account, user, home, uid) is runs


# `/proc/net/tcp` and `tcp6` as a unit on GitHub's runner read them (trial 10): the stub resolver on
# 127.0.0.53 port 53, the database's published port 54329 on every address, the SSH server's port 22,
# and a connection that isn't listening.
TCP = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 3500007F:0035 00000000:0000 0A 00000000:00000000 00:00000000 00000000   991        0 20123 1
   1: 00000000:D439 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 20124 1
   2: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 20125 1
   3: 0100007F:D439 0100007F:9C40 01 00000000:00000000 00:00000000 00000000     0        0 20126 1
"""
TCP6 = """\
  sl  local_address                         remote_address                        st tx_queue rx_queue
   0: 00000000000000000000000000000000:D439 00000000000000000000000000000000:0000 0A 00000000:00000000
   1: 00000000000000000000000000000000:0016 00000000000000000000000000000000:0000 0A 00000000:00000000
   2: 00000000000000000000000001000000:1F90 00000000000000000000000001000000:C350 06 00000000:00000000
"""


def test_the_listening_ports_are_read_from_both_tables() -> None:
    assert agent_probe.listening_ports([TCP, TCP6]) == [22, 53, 54329]
    assert agent_probe.listening_ports([TCP.splitlines()[0], f"{TCP.splitlines()[0]}\n\n"]) == []


@pytest.mark.parametrize(
    "row",
    [
        pytest.param("   9: x", id="a short row"),
        pytest.param("   9: 0100007F 00000000:0000 0A", id="a local address with no port"),
        pytest.param("   9: 0100007F:zz 00000000:0000 0A", id="a port that isn't a number"),
        pytest.param(
            "   9: 0100007F:zz 00000000:0000 01", id="a row that isn't listening, unread all the same"
        ),
    ],
)
def test_a_tcp_table_with_a_row_that_cant_be_read_is_unreadable_not_empty(row: str) -> None:
    assert agent_probe.listening_ports([f"{TCP}{row}\n", TCP6]) == agent_probe.UNREADABLE


def test_a_port_is_reached_only_when_it_accepts_a_connection() -> None:
    # A listener of the test's own, and a port nothing listens on: only these two are tried.
    with socket.create_server(("127.0.0.1", 0)) as listening:
        port = listening.getsockname()[1]
        with socket.create_server(("127.0.0.1", 0)) as closing:
            shut = closing.getsockname()[1]
        assert agent_probe.loopback_reached([port, shut]) == [port]
    assert agent_probe.loopback_reached(agent_probe.UNREADABLE) == agent_probe.UNREADABLE


def test_a_table_that_cant_be_read_is_the_word_unreadable(tmp_path: Path) -> None:
    (tmp_path / "tcp").write_text(TCP)
    assert agent_probe.tables([str(tmp_path / "tcp")]) == [TCP]
    assert agent_probe.tables([str(tmp_path / "tcp"), str(tmp_path / "missing")]) is None
    assert agent_probe.UNREADABLE == "unreadable"


# `/proc/net/unix` with the sockets trial 10 saw: two abstract names listening (flags 00010000), an
# abstract name that is one end of a connection, a listening socket with a path, and one with no name.
UNIX = """\
Num       RefCount Protocol Flags    Type St Inode Path
0000000000000000: 00000002 00000000 00010000 0001 01 20000 @/org/kernel/linux/storage/multipathd
0000000000000000: 00000002 00000000 00010000 0001 01 20001 @ISCSIADM_ABSTRACT_NAMESPACE
0000000000000000: 00000003 00000000 00000000 0001 03 20002 @f93584f3c488db93/bus/systemd/bus-api-system
0000000000000000: 00000002 00000000 00010000 0001 01 20003 /run/systemd/private
0000000000000000: 00000002 00000000 00000000 0002 01 20004
"""


def test_the_abstract_names_listening_are_found_and_no_others() -> None:
    assert agent_probe.abstract_listeners(UNIX) == [
        "@/org/kernel/linux/storage/multipathd",
        "@ISCSIADM_ABSTRACT_NAMESPACE",
    ]


def test_abstract_names_are_cut_and_counted() -> None:
    lines = [UNIX.splitlines()[0]]
    row = "0000000000000000: 00000002 00000000 00010000 0001 01"
    lines += [f"{row} {n} @{n:03d}{'x' * 100}" for n in range(30)]
    found = agent_probe.abstract_listeners("\n".join(lines))
    assert len(found) == 20
    assert all(len(name) == 80 for name in found)
    assert found[0] == "@000" + "x" * 76


def test_an_abstract_name_holding_a_space_is_kept_whole() -> None:
    row = "0000000000000000: 00000002 00000000 00010000 0001 01 20005 @a name with spaces"
    assert agent_probe.abstract_listeners(f"{UNIX.splitlines()[0]}\n{row}\n") == ["@a name with spaces"]


def test_a_port_listening_on_the_ipv6_loopback_alone_is_reached() -> None:
    with socket.create_server(("::1", 0), family=socket.AF_INET6) as listening:
        port = listening.getsockname()[1]
        assert agent_probe.loopback_reached([port]) == [port]


# `/proc/net/udp` and `udp6` as a unit on GitHub's runner read them before chrony was masked: the stub
# resolver on 127.0.0.53 and 127.0.0.54 port 53, the DHCP client on the machine's own address port 68,
# and chronyd on 127.0.0.1 and ::1 port 323. A row of each table is a socket connected somewhere.
UDP = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
  0: 3500007F:0035 00000000:0000 07 00000000:00000000 00:00000000 00000000   991        0 20201
  1: 3600007F:0035 00000000:0000 07 00000000:00000000 00:00000000 00000000   991        0 20202
  2: 0D00010A:0044 00000000:0000 07 00000000:00000000 00:00000000 00000000   992        0 20203
  3: 0100007F:0143 00000000:0000 07 00000000:00000000 00:00000000 00000000     0        0 20204
  4: 0100007F:A001 3500007F:0035 01 00000000:00000000 00:00000000 00000000     0        0 20205
"""
UDP6 = """\
  sl  local_address                         remote_address                        st tx_queue rx_queue
  0: 00000000000000000000000001000000:0143 00000000000000000000000000000000:0000 07 00000000:00000000
  1: 00000000000000000000000001000000:A002 00000000000000000000000001000000:0143 01 00000000:00000000
"""
UDP_ROW = "  9: {address}:1234 {remote}:0000 07 00000000:00000000 00:00000000 00000000 0 0 20210 2 0 0"
V4_ANY = "0" * 8
V6_ANY = "0" * 32


def test_the_udp_ports_bound_where_a_closed_unit_reaches_are_found_and_no_others() -> None:
    assert agent_probe.udp_bound([UDP, UDP6]) == [323]
    assert agent_probe.udp_bound([UDP.splitlines()[0], UDP6.splitlines()[0]]) == []


@pytest.mark.parametrize(
    ("table", "address", "bound"),
    [
        (0, "0100007F", True),  # 127.0.0.1
        (0, V4_ANY, True),  # 0.0.0.0
        (1, "00000000000000000000000001000000", True),  # ::1
        (1, V6_ANY, True),  # ::
        (1, "0000000000000000FFFF00000100007F", True),  # ::ffff:127.0.0.1
        (1, "0000000000000000FFFF000000000000", True),  # ::ffff:0.0.0.0
        (0, "3500007F", False),  # 127.0.0.53
        (0, "0D00010A", False),  # 10.1.0.13
        (1, "00000000000000000000000002000000", False),  # ::2
        (1, "0000000000000000FFFF00003500007F", False),  # ::ffff:127.0.0.53
        (1, "000080FE00000000FF2FA4DE10F8C2B6", False),  # a link-local address
    ],
)
def test_each_address_a_closed_unit_reaches_counts_and_no_other(
    table: int, address: str, bound: bool
) -> None:
    remote = V6_ANY if table else V4_ANY
    texts = ["header\n", "header\n"]
    texts[table] += UDP_ROW.format(address=address, remote=remote) + "\n"
    assert agent_probe.udp_bound(texts) == ([0x1234] if bound else [])


def test_a_udp_socket_with_a_remote_port_is_a_clients_and_isnt_counted() -> None:
    row = UDP_ROW.format(address="0100007F", remote=V4_ANY)
    assert agent_probe.udp_bound(["header\n" + row + "\n"]) == [0x1234]
    connected = row.replace(f"{V4_ANY}:0000", f"{V4_ANY}:0035")
    assert connected != row
    assert agent_probe.udp_bound(["header\n" + connected + "\n"]) == []


@pytest.mark.parametrize(
    "row",
    [
        "  9: 0100007F 00000000:0000 07",
        "  9: 0100007G:0143 00000000:0000 07",
        "  9: 0100007F:01Z3 00000000:0000 07",
        "  9: 01007F:0143 00000000:0000 07",
        "  9: 0100007F:0143 0000:0000 07",
        "  9: 0100007F:0143",
        "  9:",
    ],
)
def test_a_udp_table_with_a_row_that_cant_be_read_is_unreadable_not_empty(row: str) -> None:
    assert agent_probe.udp_bound([f"{UDP}{row}\n", UDP6]) == agent_probe.UNREADABLE


# Rows of `/proc/net/unix` with a path, one of each type, a path a second row names again, abstract
# names of both types, and a socket with no name.
UNIX_PATHS = """\
Num       RefCount Protocol Flags    Type St Inode Path
0000000000000000: 00000002 00000000 00010000 0001 01 21000 /run/systemd/private
0000000000000000: 00000003 00000000 00000000 0001 03 21001 /run/systemd/private
0000000000000000: 00000002 00000000 00000000 0002 01 21002 /run/systemd/journal/socket
0000000000000000: 00000002 00000000 00010000 0005 01 21003 /run/udev/control
0000000000000000: 00000002 00000000 00010000 0001 01 21004 /tmp/a path with spaces
0000000000000000: 00000002 00000000 00000000 0002 01 21005 @0001a
0000000000000000: 00000002 00000000 00010000 0001 01 21006 @/org/kernel/linux/storage/multipathd
0000000000000000: 00000002 00000000 00000000 0002 01 21007
"""


def test_each_path_is_tried_once_with_its_own_type_and_only_those_connected_to_are_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tried: list[tuple[str, int]] = []

    def connects(path: str, kind: int) -> bool:
        tried.append((path, kind))
        return path in {"/run/systemd/journal/socket", "/tmp/a path with spaces"}

    monkeypatch.setattr(agent_probe, "unix_connects", connects)
    assert agent_probe.unix_reached(UNIX_PATHS) == ["/run/systemd/journal/socket", "/tmp/a path with spaces"]
    assert sorted(tried) == [
        ("/run/systemd/journal/socket", socket.SOCK_DGRAM),
        ("/run/systemd/private", socket.SOCK_STREAM),
        ("/run/udev/control", socket.SOCK_SEQPACKET),
        ("/tmp/a path with spaces", socket.SOCK_STREAM),
    ]


def test_no_path_reached_is_an_empty_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_probe, "unix_connects", lambda path, kind: False)
    assert agent_probe.unix_reached(UNIX_PATHS) == []
    assert agent_probe.unix_reached(UNIX.splitlines()[0]) == []


def test_paths_past_the_bound_arent_tried_and_the_answer_says_how_many(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tried: list[str] = []
    monkeypatch.setattr(agent_probe, "unix_connects", lambda path, kind: bool(tried.append(path)))
    row = "0000000000000000: 00000002 00000000 00010000 0001 01"
    extra = 7
    count = agent_probe.UNIX_PATHS_MAX + extra
    text = "\n".join([UNIX.splitlines()[0], *(f"{row} {n} /run/s{n:04d}" for n in range(count))])
    assert agent_probe.unix_reached(text) == [f"and {extra} more paths not tried"]
    assert len(tried) == agent_probe.UNIX_PATHS_MAX
    assert agent_probe.UNIX_PATHS_MAX >= 100


def test_a_path_reached_is_printed_in_plain_characters_and_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_probe, "unix_connects", lambda path, kind: True)
    row = "0000000000000000: 00000002 00000000 00010000 0001 01 21000"
    path = "/run/\x1b[31mé" + "x" * 200
    found = agent_probe.unix_reached(f"{UNIX.splitlines()[0]}\n{row} {path}\n")
    assert found == [("/run/?[31m?" + "x" * 200)[: agent_probe.UNIX_PATH_MAX]]
    assert agent_probe.UNIX_PATH_MAX == 120


def test_a_path_of_a_type_the_probe_doesnt_know_makes_the_answer_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(agent_probe, "unix_connects", lambda path, kind: pytest.fail("tried a connection"))
    for kind in ("0003", "zz"):
        row = f"0000000000000000: 00000002 00000000 00010000 {kind} 01 21000 /run/odd"
        assert agent_probe.unix_reached(f"{UNIX.splitlines()[0]}\n{row}\n") == agent_probe.UNREADABLE


@pytest.fixture
def short_folder() -> Iterator[Path]:
    """A folder with a short path, since a Unix socket's path is held to about 104 bytes on macOS."""
    folder = Path(tempfile.mkdtemp(dir="/tmp"))
    yield folder
    shutil.rmtree(folder)


def test_a_connection_is_made_only_to_a_socket_that_takes_it(short_folder: Path) -> None:
    stream = str(short_folder / "s")
    datagram = str(short_folder / "d")
    gone = str(short_folder / "g")
    (short_folder / "f").write_text("")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(stream)
        server.listen()
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as receiver:
            receiver.bind(datagram)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as closed:
                closed.bind(gone)
            assert agent_probe.unix_connects(stream, socket.SOCK_STREAM) is True
            assert agent_probe.unix_connects(datagram, socket.SOCK_DGRAM) is True
            assert agent_probe.unix_connects(stream, socket.SOCK_DGRAM) is False
            assert agent_probe.unix_connects(gone, socket.SOCK_STREAM) is False
            assert agent_probe.unix_connects(str(short_folder / "f"), socket.SOCK_STREAM) is False
            assert agent_probe.unix_connects(str(short_folder / "missing"), socket.SOCK_STREAM) is False


def test_the_abstract_datagram_names_are_found_and_no_others() -> None:
    rows = [
        "0000000000000000: 00000002 00000000 00000000 0002 01 21010 @0001a",
        "0000000000000000: 00000002 00000000 00000000 0002 01 21011 @a datagram name",
        "0000000000000000: 00000002 00000000 00000000 0002 01 21012 /run/systemd/notify",
        "0000000000000000: 00000002 00000000 00000000 0005 01 21013 @seqpacket",
    ]
    text = "\n".join([UNIX, *rows])
    assert agent_probe.abstract_datagrams(text) == ["@0001a", "@a datagram name"]
    assert agent_probe.abstract_datagrams(UNIX) == []


def test_abstract_datagram_names_are_cut_and_counted() -> None:
    lines = [UNIX.splitlines()[0]]
    row = "0000000000000000: 00000002 00000000 00000000 0002 01"
    lines += [f"{row} {n} @{n:03d}{'x' * 100}" for n in range(30)]
    found = agent_probe.abstract_datagrams("\n".join(lines))
    assert len(found) == 20
    assert all(len(name) == 80 for name in found)
    assert found[0] == "@000" + "x" * 76


def test_main_refuses_here_without_reading_anything(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        agent_probe, "answers", lambda listener, hidden: pytest.fail("the probe ran its answers here")
    )
    with pytest.raises(SystemExit) as stopped:
        agent_probe.main(["agent_probe.py", "1234"])
    assert "only as the agent's user" in str(stopped.value.code)
    assert capsys.readouterr().out == ""


def test_main_prints_the_answers_as_one_json_line_where_it_may_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agent_probe, "runs_here", lambda *given: True)
    monkeypatch.setattr(
        agent_probe, "answers", lambda listener, hidden: {"listener": listener, "hidden": hidden}
    )
    assert agent_probe.main(["agent_probe.py", "1234", "/home/runner/work", "/home/runner/temp"]) == 0
    printed = capsys.readouterr().out
    assert printed.count("\n") == 1
    assert json.loads(printed) == {"hidden": ["/home/runner/work", "/home/runner/temp"], "listener": 1234}


def test_the_probe_needs_nothing_but_the_standard_library() -> None:
    source = (REPO_ROOT / "infra" / "agent_probe.py").read_text()
    imported = {
        line.split()[1].split(".")[0] for line in source.splitlines() if line.startswith(("import ", "from "))
    }
    assert imported <= {
        "__future__",
        "collections",
        "json",
        "os",
        "pwd",
        "socket",
        "subprocess",
        "sys",
        "threading",
        "pathlib",
    }
