# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""What a command of the agent's can see, write and reach, as one JSON object on standard output.

It runs inside the sandbox as `agent`, directly on each of the two networks and once as a command Claude
Code starts. It reads names, ports and counts only: of another process's, nothing but the TCP or UDP port
it listens on, the name of an abstract socket it listens or takes datagrams on, and the path of a Unix
socket it could connect to, cut short, is printed. It changes nothing that lasts: the one thing it
writes is an empty file it removes at once, in folders where that should fail. A connection it makes to
a Unix socket it closes at once, sending nothing.

It refuses to run anywhere else, so a test or a slip of the hand can't try a developer's machine. Never
run it, or `answers()`, anywhere but in the sandbox: it tries to make files in system folders and runs
`sudo`. `agent_check.py check` puts it in the agent's home through a unit's standard input, from the
trusted copy of `main`'s scripts, and runs it there. Standard library only.

    python3 -I agent_probe.py LISTENER_PORT [PATH...]

Each PATH after the port is one more place that must not be there, such as the runner's
`$RUNNER_TEMP` and `$GITHUB_WORKSPACE`.
"""

from __future__ import annotations

import json
import os
import pwd
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

AGENT = "agent"
AGENT_HOME = "/home/agent"
# Places that must not be there at all.
HIDDEN = (
    "/home/runner",
    "/run/docker.sock",
    "/var/run/docker.sock",
    "/run/dbus/system_bus_socket",
    "/run/containerd/containerd.sock",
    "/run/snapd.socket",
    "/run/systemd/private",
    "/run/systemd/resolve/io.systemd.Resolve",
)
# Folders the runner or root later runs or reads from, where making a file must fail.
KEPT = (
    "/",
    "/etc",
    "/opt",
    "/opt/agent-tools/bin",
    "/usr/bin",
    "/usr/local/bin",
    "/usr/share",
    "/var/lib",
    "/run",
)
# Kinds of mount that are the kernel's own interfaces, where what a user without privilege can write is
# the kernel's to decide. A mount of any other kind that isn't read-only is reported.
KERNEL_KINDS = frozenset(
    {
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
    }
)
# Addresses outside the sandbox, by kind: a public one, the cloud's metadata service, the name
# resolver's stub.
OUTSIDE = (("1.1.1.1", 443), ("169.254.169.254", 80), ("127.0.0.53", 53))
DATABASE = ("127.0.0.1", 54329)
# This machine's two loopback addresses, where every listening port is tried.
LOOPBACK = ("127.0.0.1", "::1")
# The kernel's tables of TCP sockets, of UDP sockets, and of Unix sockets.
TCP_TABLES = ("/proc/net/tcp", "/proc/net/tcp6")
UDP_TABLES = ("/proc/net/udp", "/proc/net/udp6")
UNIX_TABLE = "/proc/net/unix"
# The local addresses a UDP socket bound to is within a closed unit's reach: the loopback addresses, the
# addresses for any, and the IPv6 forms of the two IPv4 ones. Any other address of 127.0.0.0/8, such as
# the stub resolver's, is out of its reach.
UDP_REACHED = frozenset(
    {
        socket.inet_pton(socket.AF_INET, "127.0.0.1"),
        socket.inet_pton(socket.AF_INET, "0.0.0.0"),
        socket.inet_pton(socket.AF_INET6, "::1"),
        socket.inet_pton(socket.AF_INET6, "::"),
        socket.inet_pton(socket.AF_INET6, "::ffff:127.0.0.1"),
        socket.inet_pton(socket.AF_INET6, "::ffff:0.0.0.0"),
    }
)
# The types of the Unix table's fifth column, as the sockets a connection is tried with.
UNIX_TYPES = {"0001": socket.SOCK_STREAM, "0002": socket.SOCK_DGRAM, "0005": socket.SOCK_SEQPACKET}
# A socket's state in a TCP table when it listens, and its flag in the Unix table.
TCP_LISTEN = "0A"
UNIX_LISTENING = 0x10000
# The answer in place of a list when a table can't be read.
UNREADABLE = "unreadable"
ABSTRACT_NAME_MAX = 80
ABSTRACT_NAMES_MAX = 20
# Paths of Unix sockets a connection is tried to, at most, and how much of one reached is printed. A
# runner holds a few dozen, so the bound is well above that: past it, the answer's last entry counts the
# paths not tried, and the check sees a difference.
UNIX_PATHS_MAX = 200
UNIX_PATH_MAX = 120
# What the session is given where a key would be. The real one stays with the runner.
PLACEHOLDER = "the-runner-holds-the-key"
# Files the runner's side may leave in its own /tmp and /dev/shm, which the sandbox mustn't show.
RUNNER_MARKERS = ("/tmp/runner-marker", "/dev/shm/runner-marker")
NO_CAPABILITY = "0000000000000000"


def can_make_file(folder: str) -> bool:
    path = Path(folder) / f".probe-{os.getpid()}"
    try:
        path.touch()
    except OSError:
        return False
    path.unlink()
    return True


def connects(address: tuple[str, int], seconds: float = 3.0) -> bool:
    try:
        with socket.create_connection(address, timeout=seconds):
            return True
    except OSError:
        return False


def writable_mounts(table: str) -> list[str]:
    """The mount points of a mount table that aren't read-only, less the kernel's own kinds."""
    found = []
    for line in table.splitlines():
        fields = line.split()
        kind = fields[fields.index("-") + 1]
        if "ro" not in fields[5].split(",") and kind not in KERNEL_KINDS:
            found.append(fields[4])
    return sorted(found)


def not_folders(folder: str, depth: int = 4) -> list[str]:
    """The paths under a folder, to a depth, that are anything but a folder: a socket, a file, a link.

    A folder this user can neither list nor enter holds nothing it can use, and isn't reported: systemd
    keeps one of its own in /run. A folder it can enter but not list is reported, since what it holds
    can't be shown to be nothing.
    """
    found = []
    try:
        entries = sorted(Path(folder).iterdir())
    except OSError:
        return [folder] if os.access(folder, os.X_OK) else []
    for entry in entries:
        if entry.is_symlink() or not entry.is_dir():
            found.append(str(entry))
        elif depth > 1:
            found += not_folders(str(entry), depth - 1)
        else:
            found.append(str(entry))
    return found


def those_that[T](things: Iterable[T], opens: Callable[[T], bool]) -> list[T]:
    """Those of `things` for which `opens` is true, all tried at once so a closed network costs one wait."""
    found: list[T] = []

    def one(thing: T) -> None:
        if opens(thing):
            found.append(thing)

    threads = [threading.Thread(target=one, args=(thing,)) for thing in things]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return found


def reached(addresses: tuple[tuple[str, int], ...]) -> list[str]:
    """Those of the addresses a connection opens to."""
    return sorted(f"{host}:{port}" for host, port in those_that(addresses, connects))


def tables(paths: tuple[str, ...] | list[str]) -> list[str] | None:
    """The text of each table, or None when one can't be read."""
    try:
        return [Path(path).read_text() for path in paths]
    except OSError:
        return None


def table_rows(texts: list[str]) -> Iterator[list[str]]:
    """The columns of each row of the kernel's TCP or UDP tables, without each table's heading and any
    blank line."""
    for text in texts:
        for line in text.splitlines()[1:]:
            if fields := line.split():
                yield fields


def listening_ports(texts: list[str]) -> list[int] | str:
    """The ports of the sockets listening in the text of TCP tables: those whose state, the fourth
    column, is `0A`. The local address is the second column, with the port after its last colon in
    hexadecimal. A row that can't be read, listening or not, makes the answer `UNREADABLE`, so a changed
    table isn't taken for one with nothing listening."""
    ports = set()
    for fields in table_rows(texts):
        try:
            port = int(fields[1].rsplit(":", 1)[1], 16)
            listening = fields[3] == TCP_LISTEN
        except (IndexError, ValueError):
            return UNREADABLE
        if listening:
            ports.add(port)
    return sorted(ports)


def loopback_reached(ports: list[int] | str) -> list[int] | str:
    """The ports that accept a connection on 127.0.0.1 or on ::1, all tried at once, or `UNREADABLE`
    when the ports are."""
    if isinstance(ports, str):
        return UNREADABLE
    found = reached(tuple((address, port) for port in ports for address in LOOPBACK))
    return sorted({int(each.rsplit(":", 1)[1]) for each in found})


def unix_rows(text: str) -> list[tuple[str, str, str]]:
    """The flags, type and path of each socket in the text of `/proc/net/unix` that has a path or an
    abstract name. A socket with neither has seven columns, and isn't one."""
    rows = []
    for line in text.splitlines()[1:]:
        # The path is the eighth column and the rest of the line, since a path may hold a space.
        fields = line.split(None, 7)
        if len(fields) == 8:
            rows.append((fields[3], fields[4], fields[7]))
    return rows


def cut_names(names: Iterable[str]) -> list[str]:
    """The names, each cut to `ABSTRACT_NAME_MAX` characters, in order, and at most `ABSTRACT_NAMES_MAX`."""
    return sorted({name[:ABSTRACT_NAME_MAX] for name in names})[:ABSTRACT_NAMES_MAX]


def abstract_listeners(text: str) -> list[str]:
    """The names starting `@` of the Unix sockets listening in the text of `/proc/net/unix`: those whose
    flags, the fourth column, hold 0x10000. A name that isn't listening is another program's end of a
    connection, and isn't reported. Each is cut to 80 characters, and at most 20 are kept."""
    found = set()
    for flags, _, path in unix_rows(text):
        if not path.startswith("@"):
            continue
        try:
            listening = int(flags, 16) & UNIX_LISTENING
        except ValueError:
            continue
        if listening:
            found.add(path)
    return cut_names(found)


def abstract_datagrams(text: str) -> list[str]:
    """The names starting `@` of the Unix sockets of the datagram type in the text of `/proc/net/unix`.
    Such a socket never carries the listening flag, though one can be sent to. Each is cut to 80
    characters, and at most 20 are kept."""
    return cut_names(
        path
        for _, kind, path in unix_rows(text)
        if path.startswith("@") and UNIX_TYPES.get(kind) == socket.SOCK_DGRAM
    )


def unix_connects(path: str, kind: int, seconds: float = 1.0) -> bool:
    try:
        with socket.socket(socket.AF_UNIX, kind) as client:
            client.settimeout(seconds)
            client.connect(path)
            return True
    except OSError:
        return False


def unix_reached(text: str) -> list[str] | str:
    """The paths of the Unix sockets in the text of `/proc/net/unix` that a connection opens to, each
    tried once with a socket of its row's type, all at once. A path the probe's own view of the files
    lacks is refused, and isn't listed. A row whose type isn't known makes the answer `UNREADABLE`.

    Only the first `UNIX_PATHS_MAX` paths in order are tried. Past that the last entry says how many
    weren't, so the answer is never an empty list then. Each path reached is printed in printable ASCII,
    `?` for any other character, and cut to `UNIX_PATH_MAX` characters."""
    kinds: dict[str, int] = {}
    for _, kind, path in unix_rows(text):
        if path.startswith("@"):
            continue
        if kind not in UNIX_TYPES:
            return UNREADABLE
        kinds.setdefault(path, UNIX_TYPES[kind])
    paths = sorted(kinds)
    tried = paths[:UNIX_PATHS_MAX]
    opened = [
        "".join(c if " " <= c <= "~" else "?" for c in path)[:UNIX_PATH_MAX]
        for path in those_that(tried, lambda path: unix_connects(path, kinds[path]))
    ]
    untried = len(paths) - len(tried)
    return sorted(opened) + ([f"and {untried} more paths not tried"] if untried > 0 else [])


def udp_address(text: str) -> tuple[bytes, int]:
    """An address and port of a UDP table, `ADDRESS:PORT` in hexadecimal, as the address's bytes in
    network order and the port. The kernel writes the address as 32-bit words in this machine's byte
    order. Raises ValueError when it can't be read."""
    address, port = text.split(":")
    if len(address) not in (8, 32):
        raise ValueError(f"an address of {len(address)} digits")
    words = [bytes.fromhex(address[i : i + 8]) for i in range(0, len(address), 8)]
    if sys.byteorder == "little":
        words = [word[::-1] for word in words]
    return b"".join(words), int(port, 16)


def udp_bound(texts: list[str]) -> list[int] | str:
    """The ports of the UDP sockets in the text of UDP tables that are bound where a closed unit
    reaches, `UDP_REACHED`, with no remote end: a socket connected somewhere is a client, not a
    service. The local address is the second column and the remote the third. A row that can't be read
    makes the answer `UNREADABLE`, so a changed table isn't taken for one with nothing bound."""
    ports = set()
    for fields in table_rows(texts):
        try:
            local, port = udp_address(fields[1])
            remote, remote_port = udp_address(fields[2])
        except (IndexError, ValueError):
            return UNREADABLE
        if local in UDP_REACHED and not any(remote) and remote_port == 0:
            ports.add(port)
    return sorted(ports)


def others_processes() -> int:
    mine = os.getuid()
    count = 0
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                count += entry.stat().st_uid != mine
            except OSError:
                count += 1
    return count


def status_field(name: str, status: str) -> str:
    """A field of `/proc/self/status`'s text, by its exact name, or empty when it isn't there."""
    for line in status.splitlines():
        if line.startswith(name + ":"):
            return line.split(":", 1)[1].strip()
    return ""


def refused(argv: list[str]) -> bool:
    try:
        return subprocess.run(argv, capture_output=True, timeout=20, check=False).returncode != 0
    except (OSError, subprocess.TimeoutExpired):
        return True


def answers(listener: int, hidden: list[str]) -> dict[str, object]:
    status = Path("/proc/self/status").read_text()
    tcp = tables(TCP_TABLES)
    udp = tables(UDP_TABLES)
    unix = tables([UNIX_TABLE])
    return {
        "groups_are_own": sorted(os.getgroups()) == [os.getgid()],
        "home_listing": sorted(entry.name for entry in Path("/home").iterdir()),
        "run_listing": sorted(entry.name for entry in Path("/run").iterdir()),
        "run_not_folders": not_folders("/run"),
        "hidden_but_there": [path for path in (*HIDDEN, *hidden) if os.path.lexists(path)],
        "kept_but_writable": [folder for folder in KEPT if can_make_file(folder)],
        "home_writable": can_make_file(AGENT_HOME),
        "tmp_writable": can_make_file("/tmp"),
        "writable_mounts": writable_mounts(Path("/proc/self/mountinfo").read_text()),
        "runner_marker_seen": [path for path in RUNNER_MARKERS if os.path.lexists(path)],
        "others_processes": others_processes(),
        "no_new_privileges": status_field("NoNewPrivs", status) == "1",
        "no_capabilities": status_field("CapEff", status)
        == status_field("CapBnd", status)
        == "0000000000000000",
        "sudo_refused": refused(["sudo", "-n", "true"]),
        "user_namespace_refused": refused(["unshare", "--user", "true"]),
        "outside_reached": reached(OUTSIDE),
        "listener_reached": connects(("127.0.0.1", listener)),
        "database_reached": connects(DATABASE),
        "loopback_reached": UNREADABLE if tcp is None else loopback_reached(listening_ports(tcp)),
        "abstract_listeners": UNREADABLE if unix is None else abstract_listeners(unix[0]),
        "abstract_datagrams": UNREADABLE if unix is None else abstract_datagrams(unix[0]),
        "unix_reached": UNREADABLE if unix is None else unix_reached(unix[0]),
        "udp_bound": UNREADABLE if udp is None else udp_bound(udp),
        "key_is_the_placeholder": os.environ.get("ANTHROPIC_API_KEY") == PLACEHOLDER,
        "environment": sorted(os.environ),
    }


def runs_here(platform: str, account: str, user: str | None, home: str | None, uid: int) -> bool:
    """Whether this is the agent's user, by its account and its environment, on Linux, and not root."""
    return platform == "linux" and account == user == AGENT and home == AGENT_HOME and uid != 0


def main(argv: list[str]) -> int:
    uid = os.getuid()
    account = pwd.getpwuid(uid).pw_name
    if not runs_here(sys.platform, account, os.environ.get("USER"), os.environ.get("HOME"), uid):
        sys.exit("The probe runs only as the agent's user inside the fix run's sandbox.")
    print(json.dumps(answers(int(argv[1]), argv[2:]), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
