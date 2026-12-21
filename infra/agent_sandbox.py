# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - what it prints is the output of the step that imports it
"""The fix run's units and its web fetcher's two services, beneath `agent_runner.py` and `agent_check.py`.

`infra/agent_runner.py` and `infra/agent_check.py` import this file from beside themselves, and it
imports neither. It is never run as a program. `docs/architecture/issue-agent.md` says what the
sandbox and the fetcher do and why.

- The paths: the agent's user and home, the tools' folder, and every program this side starts, by its
  full path.
- The units: `boxed` runs one command of the agent's as a transient systemd unit that `sudo
  systemd-run` starts, with the machine read-only but the agent's home, no privilege to gain, and a
  network that is either the internet without this machine or this machine alone. It waits for the
  unit to end, stops it by name when systemd's own limit doesn't, and fails when a process of the
  agent's outlives it. `deliver` writes a file into the agent's home on a unit's standard input.
- The fetcher: `Fetcher` starts Smokescreen and the front of `agent_fetch.py`, each a service with a
  user systemd makes for it, and stops both by name when it is left. `write_fetched` and
  `read_fetched` keep its records beside the session's log, and `fetched_fits` is the shape they are
  held to.

Every process of the runner's and the check's, and `agent_fix.py`'s `gh`, is started through `start`,
with its output captured. The scripts above this one reach it only through this module, by
`agent_sandbox.<name>` at each use and never by a name of their own, so the tests' stand-in for the
machine replaces it everywhere at once. This side
never opens a path in the agent's home and never signals a process it started through `sudo`.
Standard library only.
"""

from __future__ import annotations

import collections
import contextlib
import ipaddress
import itertools
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

HERE = Path(__file__).resolve().parent
# The copies beside this file are the ones imported, whatever the working folder holds.
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agent_fetch
import agent_time
from agent_issue import AgentIssueError

# --- the user, the tools and the paths ------------------------------------------------------------

AGENT = "agent"
AGENT_HOME = "/home/agent"
TOOLS_DIR = "/opt/agent-tools"
TOOLS_BIN = f"{TOOLS_DIR}/bin"
# The open network's resolver settings, root's, which `tools` writes.
RESOLVER_FILE = f"{TOOLS_DIR}/resolv.conf"
# Every program this side starts, and every one it starts through `sudo`, is named by its full path,
# so nothing on a `PATH` can stand in for one: `sudo`'s own path starts with folders anyone on the
# runner can write.
SUDO = "/usr/bin/sudo"
SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"
PGREP = "/usr/bin/pgrep"
ID = "/usr/bin/id"
BASH = "/usr/bin/bash"
GIT = "/usr/bin/git"
HEAD = "/usr/bin/head"
TEST = "/usr/bin/test"
INSTALL = "/usr/bin/install"
ENV = "/usr/bin/env"
CHOWN = "/usr/bin/chown"
CHMOD = "/usr/bin/chmod"
CURL = "/usr/bin/curl"
PYTHON = "/usr/bin/python3"
CLAUDE = f"{TOOLS_BIN}/claude"
UV = f"{TOOLS_BIN}/uv"
PNPM = f"{TOOLS_BIN}/pnpm"
# Where Smokescreen, the fetcher's proxy, listens, which a closed unit can't reach, and its binary.
SMOKESCREEN_ADDRESS = ("127.0.0.2", 4750)
SMOKESCREEN = f"{TOOLS_BIN}/smokescreen"
# The fetcher's front, which `tools` copies from beside this file, and the agent's command that asks it
# for a page.
FETCH_SCRIPT = f"{TOOLS_DIR}/lib/agent_fetch.py"
WEB_FETCH = f"{TOOLS_BIN}/web-fetch"
# The session's own limit, here because the fetcher's services run as long as it. The workflow's step
# stops at 141 minutes, and a test checks that this limit, the longest `boxed` can take past it and the
# fetcher's own waits fit inside the step with a minute to spare.
SESSION_LIMIT_SECONDS = 135 * 60
# A unit's limit when it is given no other: git reading its own clone, a file written, a folder tested.
QUICK_LIMIT_SECONDS = 30


def quoted(text: str, prefix: str = "said") -> str:
    """Text a program wrote, safe to print in the log: its last lines, each behind `prefix`, with `##[`
    broken."""
    return "\n".join(f"  {prefix}: {line.replace('##[', '## [')}" for line in text.splitlines()[-20:])


def said(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace")


# --- the sandbox -----------------------------------------------------------------------------------

# The whole machine read-only, the runner's home and /run not there, the agent's home alone writable on
# disk, no way to gain a privilege or a new namespace, sockets of four families alone, and only the system
# calls a service needs.
SANDBOX = (
    "ProtectSystem=strict",
    "ProtectHome=tmpfs",
    f"BindPaths={AGENT_HOME}",
    "PrivateTmp=yes",
    "PrivateDevices=yes",
    "PrivateIPC=yes",
    "TemporaryFileSystem=/run:ro",
    "TemporaryFileSystem=/dev/shm:rw,nosuid,nodev,mode=1777",
    "InaccessiblePaths=-/dev/hugepages",
    "NoNewPrivileges=yes",
    "RestrictSUIDSGID=yes",
    "CapabilityBoundingSet=",
    "AmbientCapabilities=",
    "ProtectProc=invisible",
    "ProtectKernelTunables=yes",
    "ProtectKernelModules=yes",
    "ProtectKernelLogs=yes",
    "ProtectControlGroups=yes",
    "ProtectClock=yes",
    "ProtectHostname=yes",
    "RestrictNamespaces=yes",
    "LockPersonality=yes",
    "RestrictRealtime=yes",
    "SystemCallArchitectures=native",
    # AF_NETLINK because node lists the network interfaces.
    "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK",
    "SystemCallFilter=@system-service",
    "SystemCallErrorNumber=EPERM",
    "LimitCORE=0",
    "TasksMax=4096",
    "KillMode=control-group",
    "TimeoutStopSec=15",
    "UMask=0022",
)
# Link-local, Azure's own service address, the private ranges, the range carriers share, which some
# clouds put a metadata service in, this network's own range and the one kept for benchmarks: the
# cloud's metadata service and the runner's neighbours.
PRIVATE_ADDRESSES = (
    "169.254.0.0/16",
    "168.63.129.16",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "0.0.0.0/8",
    "198.18.0.0/15",
    "fe80::/10",
    "fc00::/7",
)
# The machine's stub resolver's settings file, which the open network replaces with `RESOLVER_FILE`.
STUB_RESOLV = "/run/systemd/resolve/stub-resolv.conf"
NETWORK = {
    # The public internet alone: no link-local or private address, so no cloud metadata service, and not
    # this machine, so neither the proxy, the database, the stub resolver nor any other service of the
    # runner's. Names are looked up at two public resolvers, through `RESOLVER_FILE` put read-only where
    # the stub's settings file would be, the one thing of /run let in.
    "open": (
        f"BindReadOnlyPaths={RESOLVER_FILE}:{STUB_RESOLV}",
        "IPAddressDeny=" + " ".join((*PRIVATE_ADDRESSES, "127.0.0.0/8", "::1")),
    ),
    # This machine alone, at 127.0.0.1 and ::1: the proxy and the database, which the check's probe
    # confirms are the only listeners there it reaches. Not the resolver's stub, which would carry names
    # out.
    "closed": ("IPAddressDeny=any", "IPAddressAllow=127.0.0.1 ::1"),
}
ENVIRONMENT = (("PATH", f"{TOOLS_BIN}:/usr/bin:/bin"), ("LANG", "C.UTF-8"), ("CI", "true"))
# How long after systemd's own limit this side stops the unit by name, and how long it then waits: for
# the stop, for the unit's command to return, and for its output to close.
BACKSTOP_SECONDS = 45
STOP_WAIT_SECONDS = 60
# The longest `boxed` can take past a unit's limit before it returns or raises.
OVERRUN_MAX_SECONDS = BACKSTOP_SECONDS + 3 * STOP_WAIT_SECONDS
# The name `boxed` gives a unit, as `systemctl list-units` lists it.
UNIT_NAME = re.compile(r"agent-fix-[0-9]+-[0-9]+\.service")
OUTPUT_MAX_BYTES = 1024 * 1024
CHUNK = 65536

numbers = itertools.count(1)


class SandboxError(AgentIssueError):
    """The sandbox didn't do what the fix run relies on."""


@dataclass(frozen=True)
class Ended:
    status: int
    out: bytes
    err: bytes
    seconds: float
    limit: int
    cut: bool
    stopped: bool

    @property
    def ran_out(self) -> bool:
        """Whether the unit was still running when its time was up.

        systemd ends a unit at its limit with a status that isn't 0. A unit this side had to stop by name
        ends with whatever status `systemd-run` then gives, which can be 0, so that case is kept apart.
        """
        return self.stopped or (self.status != 0 and self.seconds >= self.limit)


def unit_argv(
    name: str, argv: list[str], *, network: str, cwd: str, limit: int, env: tuple[tuple[str, str], ...]
) -> list[str]:
    """The command that runs `argv` as the agent in the sandbox.

    Nothing secret may be in `env`: it is on a command line, which every user of the machine can read.
    """
    assert argv, "a unit runs a command"
    assert argv[0].startswith("/"), "a unit's command is named by its full path"
    assert cwd == AGENT_HOME or cwd.startswith(AGENT_HOME + "/"), "a unit starts in the agent's home"
    properties = (*SANDBOX, *NETWORK[network], f"RuntimeMaxSec={limit}")
    agents = (f"--uid={AGENT}", f"--gid={AGENT}", f"--working-directory={cwd}")
    return systemd_run(name, argv, (*ENVIRONMENT, *env), properties, agents)


def systemd_run(
    name: str,
    argv: list[str],
    env: Iterable[tuple[str, str]],
    properties: Iterable[str],
    extra: Iterable[str] = (),
) -> list[str]:
    """`sudo systemd-run` for the unit `name`: piped, waited for and collected, with `extra` options, the
    environment `env` and `properties`, running `argv`."""
    return [
        SUDO,
        SYSTEMD_RUN,
        "--pipe",
        "--wait",
        "--collect",
        "--quiet",
        f"--unit={name}",
        *extra,
        *(f"--setenv={key}={value}" for key, value in env),
        *(part for one in properties for part in ("-p", one)),
        "--",
        *argv,
    ]


def start(argv: list[str], cwd: str | None = None) -> subprocess.Popen[bytes]:
    """Start a process with its three streams piped to this one. Every process this file,
    `agent_runner.py` and `agent_check.py` start, and `agent_fix.py`'s `gh`, is started here, so none
    writes to the step's own output, and tests put a stand-in in its place."""
    return subprocess.Popen(
        argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )


def run(
    argv: Sequence[str], *, ok: Iterable[int] | None = (0,), cwd: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a command on the runner's side, and raise when its status isn't one of `ok`. `ok` None takes
    any. It is waited for without a limit: the job's own limit ends it."""
    argv = [str(arg) for arg in argv]
    try:
        process = start(argv, cwd=cwd)
    except OSError as failed:
        raise AgentIssueError(f"{argv[0]} couldn't be started: {failed}") from failed
    out, err = process.communicate()
    done = subprocess.CompletedProcess(argv, process.returncode, said(out), said(err))
    if ok is not None and done.returncode not in set(ok):
        raise AgentIssueError(
            f"{' '.join(argv[:4])} exited {done.returncode}.\n{quoted(done.stderr or done.stdout)}"
        )
    return done


def agents_processes() -> list[str]:
    """The process ids of everything running as the agent, anywhere on the machine."""
    found = run([PGREP, "-u", AGENT], ok=None)
    if found.returncode not in (0, 1):
        raise SandboxError(f"pgrep couldn't list the agent's processes (status {found.returncode}).")
    return found.stdout.split()


def unit_name() -> str:
    """A new unit's name, which `UNIT_NAME` matches, so `pack` stops one left running."""
    return f"agent-fix-{os.getpid()}-{next(numbers)}"


def stop(*names: str, wait: float | None = None) -> None:
    """Ask systemd to stop units by name, and wait for it, `wait` seconds or `STOP_WAIT_SECONDS`, since this
    side has no right to signal `sudo`."""
    assert names, "a stop names a unit"
    stopping = start([SUDO, SYSTEMCTL, "stop", *names])
    try:
        stopping.communicate(timeout=STOP_WAIT_SECONDS if wait is None else wait)
    except subprocess.TimeoutExpired:
        raise SandboxError(
            f"The unit {' and '.join(names)} outlived its limit and couldn't be stopped by name."
        ) from None


def joined(threads: Iterable[threading.Thread], seconds: float) -> bool:
    """Wait for `threads`, all within one deadline `seconds` away. Says whether every one ended."""
    threads = list(threads)
    until = time.monotonic() + seconds
    for thread in threads:
        thread.join(timeout=max(0.0, until - time.monotonic()))
    return not any(thread.is_alive() for thread in threads)


def drain(
    source: BinaryIO,
    sink: BinaryIO | None,
    kept: list[bytes],
    cap: int,
    cut: threading.Event,
    arrived: list[float] | None = None,
) -> None:
    """Copy up to `cap` bytes to the sink, or keep them, and read the rest away so the writer never blocks.
    With `arrived`, note there when each line copied came, on this side's monotonic clock, for no more than
    `agent_time.TIMES_MAX` lines."""
    room = cap
    while chunk := source.read1(CHUNK):  # type: ignore[attr-defined]
        if len(chunk) > room:
            cut.set()
        take = chunk[:room]
        room -= len(take)
        if arrived is not None and len(arrived) < agent_time.TIMES_MAX:
            lines = min(take.count(b"\n"), agent_time.TIMES_MAX - len(arrived))
            arrived.extend(itertools.repeat(time.monotonic(), lines))
        if take:
            if sink is None:
                kept.append(take)
            else:
                sink.write(take)


def boxed(
    argv: list[str],
    *,
    network: str = "closed",
    cwd: str | None = None,
    limit: int = QUICK_LIMIT_SECONDS,
    env: tuple[tuple[str, str], ...] = (),
    stdin: bytes = b"",
    out_file: Path | None = None,
    out_max: int = OUTPUT_MAX_BYTES,
    arrived: list[float] | None = None,
) -> Ended:
    """Run one command as the agent in the sandbox and wait for the unit to end, with nothing of it left.

    Standard output is kept, or written to `out_file`, up to `out_max` bytes; standard error up to a
    megabyte. Whatever they hold is the agent's: quote it before printing it. With `arrived`, the time each
    line of standard output came is noted there, as `drain` says. When systemd's own limit
    doesn't end the unit, it is stopped by name, since this side has no right to signal `sudo`.
    """
    name = unit_name()
    began = time.monotonic()
    unit = start(unit_argv(name, argv, network=network, cwd=cwd or AGENT_HOME, limit=limit, env=env))
    assert unit.stdin
    assert unit.stdout
    assert unit.stderr
    out: list[bytes] = []
    err: list[bytes] = []
    cut = threading.Event()
    lost = threading.Event()
    sink = out_file.open("wb") if out_file else None

    def feed() -> None:
        try:
            unit.stdin.write(stdin)  # type: ignore[union-attr]
            unit.stdin.close()  # type: ignore[union-attr]
        except OSError:
            pass

    threads = [
        threading.Thread(target=feed, daemon=True),
        threading.Thread(target=drain, args=(unit.stdout, sink, out, out_max, cut, arrived), daemon=True),
        threading.Thread(target=drain, args=(unit.stderr, None, err, OUTPUT_MAX_BYTES, lost), daemon=True),
    ]
    for thread in threads:
        thread.start()
    stopped = False
    try:
        try:
            status = unit.wait(timeout=limit + BACKSTOP_SECONDS)
        except subprocess.TimeoutExpired:
            stopped = True
            stop(name)
            try:
                status = unit.wait(timeout=STOP_WAIT_SECONDS)
            except subprocess.TimeoutExpired:
                raise SandboxError(
                    f"The unit {name} outlived its limit and couldn't be stopped by name."
                ) from None
        # One wait for all three, so the longest this function can take past the limit is a known sum.
        if not joined(threads, STOP_WAIT_SECONDS):
            raise SandboxError(f"The unit {name} ended but something still holds its output open.")
    finally:
        if sink:
            sink.close()
        if not any(thread.is_alive() for thread in threads):
            unit.stdout.close()
            unit.stderr.close()
    seconds = time.monotonic() - began
    left = agents_processes()
    if left:
        raise SandboxError(
            f"{len(left)} of the agent's processes are still alive after the unit {name} ended."
        )
    return Ended(status, b"".join(out), b"".join(err), seconds, limit, cut.is_set(), stopped)


def succeeded(ended: Ended, what: str) -> Ended:
    """`ended`, when its command finished with status 0 in time. Raises otherwise, with its errors quoted."""
    if ended.status != 0 or ended.ran_out:
        late = " and ran out of time" if ended.ran_out else ""
        raise AgentIssueError(f"{what} exited {ended.status}{late}.\n{quoted(said(ended.err or ended.out))}")
    return ended


def shown(what: str, ended: Ended) -> None:
    """One line on how a unit ended, and its errors quoted."""
    print(
        f"{what}: status {ended.status} after {ended.seconds:.1f} s of its {ended.limit} s, "
        f"ran out of time: {'yes' if ended.ran_out else 'no'}, {len(ended.out):,} bytes out"
        f"{' (cut)' if ended.cut else ''}."
    )
    if ended.err:
        print(quoted(said(ended.err), "errors"))


# A file goes into the agent's home on a unit's standard input, written by the agent.
DELIVER = 'mkdir -p -- "$(dirname -- "$1")" && cat > "$1"'


def deliver(data: bytes, target: str) -> None:
    """Write `data` to `target` in the agent's home, as the agent. This side never opens that path."""
    assert target.startswith(AGENT_HOME + "/"), "only the agent's home is written"
    succeeded(boxed([BASH, "-c", DELIVER, "deliver", target], stdin=data), f"Writing {target} as the agent")


# --- the fetcher -----------------------------------------------------------------------------------

# A service of the fetcher's: a user systemd makes for it, which is neither the agent nor the runner, the
# machine read-only and no home, no privilege to gain or namespace to make, sockets of four families, and
# only the system calls a service needs.
# A service of the fetcher's is boxed as the agent is, since it reads strangers' bytes: every line of
# `SANDBOX` but those about the agent's home, with a user systemd makes for it and no home at all.
SERVICE = (
    "DynamicUser=yes",
    "ProtectHome=yes",
    *(each for each in SANDBOX if not each.startswith(("ProtectHome=", "BindPaths=", "UMask="))),
)
SERVICE_ENVIRONMENT = (("PATH", "/usr/bin:/bin"), ("LANG", "C.UTF-8"))
# The fetcher's two addresses on loopback: the front's, where the agent's commands connect, and
# Smokescreen's. Not the stub resolver's, nor any other of 127.0.0.0/8.
FETCHER_LOOPBACK = f"IPAddressAllow=127.0.0.1 {SMOKESCREEN_ADDRESS[0]}"
SERVICE_NETWORK = {
    # The public internet and the front: no private address, a second wall under Smokescreen's own rule,
    # and of loopback the fetcher's two addresses alone. Names are looked up at the open network's two
    # public resolvers, as the agent's are there, so the machine's stub is out of its reach.
    "smokescreen": (
        NETWORK["open"][0],
        "IPAddressDeny=" + " ".join((*PRIVATE_ADDRESSES, "127.0.0.0/8", "::1")),
        FETCHER_LOOPBACK,
    ),
    # The agent's commands and Smokescreen, and nothing else.
    "front": ("IPAddressDeny=any", FETCHER_LOOPBACK),
}
# How long each service has to start, and how long the front has to end once its input is closed, and
# then the services' output to close once they are stopped.
FETCHER_START_SECONDS = 15
FETCHER_CLOSE_SECONDS = 5
# The services' stop, which their `TimeoutStopSec=15` bounds.
FETCHER_STOP_SECONDS = 20
# The longest the fetcher's own waits take: two starts, two closes and one stop for both services.
FETCHER_WAITS_SECONDS = 2 * FETCHER_START_SECONDS + 2 * FETCHER_CLOSE_SECONDS + FETCHER_STOP_SECONDS
# The records kept, and the longest line read as one.
RECORDS_MAX = agent_fetch.FETCHES_MAX * (agent_fetch.REDIRECTS_MAX + 1)
RECORD_LINE_MAX = 16384
SAID_LINES = 20
# What reads a service's output, in a thread of its own.
Reader = Callable[[BinaryIO], None]
# The file of what the session fetched, which `session` writes beside the session's log once the fetcher
# has stopped, and `pack` reads.
FETCHED_NAME = "fetched.json"


def fetched_fits(found: Any) -> bool:
    """Whether `found` is a list of records the fetcher keeps: at most `RECORDS_MAX`, each held to
    `agent_fetch.record_of`, and no fetch with more requests than its redirects allow. `pack` and `push`
    both hold the record to this, so the two can't come apart."""
    if not isinstance(found, list) or len(found) > RECORDS_MAX:
        return False
    if not all(agent_fetch.record_of(each) == each for each in found):
        return False
    hops = collections.Counter(each["fetch"] for each in found)
    return all(count <= agent_fetch.REDIRECTS_MAX + 1 for count in hops.values())


def write_fetched(path: Path, records: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps(records))


def read_fetched(path: Path) -> list[dict[str, Any]] | None:
    """What the session fetched, or None when there is no file of it that `fetched_fits`."""
    try:
        found = json.loads(path.read_text())
    except (OSError, ValueError, RecursionError):
        return None
    return found if fetched_fits(found) else None


def service_argv(name: str, argv: list[str], network: str, limit: int) -> list[str]:
    """The command that runs `argv` as a service of the fetcher's. Nothing secret may be in it."""
    assert argv[0].startswith("/"), "a service's command is named by its full path"
    properties = (*SERVICE, *SERVICE_NETWORK[network], f"RuntimeMaxSec={limit}")
    return systemd_run(name, argv, SERVICE_ENVIRONMENT, properties)


def smokescreen_command() -> list[str]:
    """Smokescreen with no configuration file, told to deny `PRIVATE_ADDRESSES` too, a bare address as a
    range of one, since by its own rules two of them are public."""
    host, port = SMOKESCREEN_ADDRESS
    ranges = (str(ipaddress.ip_network(each)) for each in PRIVATE_ADDRESSES)
    denied = (part for each in ranges for part in ("--deny-range", each))
    return [SMOKESCREEN, "--listen-ip", host, "--listen-port", str(port), *denied]


def front_command() -> list[str]:
    host, port = SMOKESCREEN_ADDRESS
    return [PYTHON, "-I", FETCH_SCRIPT, "serve", "--proxy", f"{host}:{port}"]


def lines_of(source: BinaryIO) -> Iterator[bytes | None]:
    """Each line of `source`, or None for a line past `RECORD_LINE_MAX` or one never ended."""
    skipping = False
    while chunk := source.readline(RECORD_LINE_MAX):
        ended = chunk.endswith(b"\n")
        if not skipping:
            yield chunk if ended else None
        skipping = not ended


class Said:
    """The last lines a service wrote, kept for an error message. The rest is read and dropped."""

    def __init__(self) -> None:
        self.lines: collections.deque[str] = collections.deque(maxlen=SAID_LINES)

    def read(self, source: BinaryIO) -> None:
        for line in lines_of(source):
            self.lines.append("(a line too long)" if line is None else said(line).rstrip("\n"))

    def quoted(self, prefix: str) -> str:
        return quoted("\n".join(self.lines), prefix)


def json_object(line: bytes | None) -> dict[str, Any] | None:
    """A line as a JSON object, or None."""
    try:
        given = json.loads(line or b"")
    except (ValueError, RecursionError):
        return None
    return given if isinstance(given, dict) else None


def port_of(line: bytes | None) -> int | None:
    given = json_object(line)
    if given is None or set(given) != {"port"} or type(given["port"]) is not int:
        return None
    return given["port"] if 1 <= given["port"] <= 65535 else None


def reaches(address: tuple[str, int], timeout: float = 5) -> bool:
    """Whether a TCP connection to `address` opens from this side within `timeout` seconds."""
    try:
        with socket.create_connection(address, timeout=timeout):
            return True
    except OSError:
        return False


def listening(address: tuple[str, int], unit: subprocess.Popen[bytes]) -> bool:
    """Whether a connection to `address` opens from this side before `FETCHER_START_SECONDS` pass, while
    `unit` runs."""
    until = time.monotonic() + FETCHER_START_SECONDS
    while unit.poll() is None and time.monotonic() < until:
        if reaches(address, timeout=1):
            return True
        time.sleep(0.2)
    return False


@dataclass
class Service:
    """A service of the fetcher's: its unit's name, the `systemd-run` that waits for it, and the threads
    that read its output."""

    name: str
    unit: subprocess.Popen[bytes]
    readers: list[threading.Thread]


class Fetcher:
    """The fetcher, as a context manager: entering starts Smokescreen and then the front, each a service of
    its own with a user systemd makes; leaving closes the front's input and stops both by name, whatever
    happened, and never lets a fault of its own take the place of one already in flight. Neither service
    holds the key or is given anything secret.

    While it runs it holds the front's address, once the front's first line has given its port, and the
    records the front has handed on since. Every string in a record is a stranger's."""

    def __init__(self, limit: int | None = None) -> None:
        # With no limit given, the services last as long as the session can take, by the session's limit
        # as it is when the fetcher is made.
        self.limit = SESSION_LIMIT_SECONDS + OVERRUN_MAX_SECONDS if limit is None else limit
        self.port: int | None = None
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.kept: list[dict[str, Any]] = []
        self.faults = 0
        self.dropped = 0
        self.smokescreen: Service | None = None
        self.front: Service | None = None

    @property
    def address(self) -> str:
        assert self.port is not None, "the front gave its port"
        return f"http://127.0.0.1:{self.port}"

    @property
    def records(self) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.kept)

    def hosts(self) -> list[str]:
        return agent_fetch.hosts_of(self.records)

    def read(self, source: BinaryIO) -> None:
        """Read the front's output: its port, then a record a line, each printed behind a prefix with one
        write, so it can't interleave with another line."""
        for line in lines_of(source):
            if not self.ready.is_set():
                self.port = port_of(line)
                self.ready.set()
                continue
            record = agent_fetch.record_of(json_object(line))
            with self.lock:
                kept = record is not None and len(self.kept) < RECORDS_MAX
                if record is None:
                    self.faults += 1
                elif kept:
                    self.kept.append(record)
                else:
                    # More than an honest front makes: counted, and kept out of the job's log.
                    self.dropped += 1
            if kept:
                sys.stdout.write(quoted(json.dumps(record), "fetched") + "\n")
                sys.stdout.flush()
        self.ready.set()

    def begin(self, argv: list[str], network: str, out: Reader, err: Reader) -> Service:
        name = unit_name()
        unit = start(service_argv(name, argv, network, self.limit))
        readers = [
            threading.Thread(target=read, args=(stream,), daemon=True)
            for read, stream in ((out, unit.stdout), (err, unit.stderr))
        ]
        for reader in readers:
            reader.start()
        return Service(name, unit, readers)

    @staticmethod
    def words(service: Service, said: Said, prefix: str) -> str:
        """What a service said, read to its end first when the service has already gone."""
        if service.unit.poll() is not None:
            joined(service.readers, 1)
        return said.quoted(prefix)

    def __enter__(self) -> Fetcher:
        host, port = SMOKESCREEN_ADDRESS
        smokescreen, front = Said(), Said()
        try:
            self.smokescreen = self.begin(
                smokescreen_command(), "smokescreen", smokescreen.read, smokescreen.read
            )
            self.smokescreen.unit.stdin.close()  # type: ignore[union-attr]
            if not listening(SMOKESCREEN_ADDRESS, self.smokescreen.unit):
                raise SandboxError(
                    f"Smokescreen didn't listen at {host}:{port} within {FETCHER_START_SECONDS} s.\n"
                    f"{self.words(self.smokescreen, smokescreen, 'smokescreen')}"
                )
            self.front = self.begin(front_command(), "front", self.read, front.read)
            self.ready.wait(FETCHER_START_SECONDS)
            if self.port is None:
                raise SandboxError(
                    f"The fetcher's front didn't give its port within {FETCHER_START_SECONDS} s.\n"
                    f"{self.words(self.front, front, 'front')}"
                )
        except BaseException:
            with contextlib.suppress(Exception):
                self.close()
            raise
        print(f"The fetcher is up: Smokescreen at {host}:{port}, and its front at {self.address}.")
        return self

    def __exit__(self, kind: type[BaseException] | None, *rest: object) -> None:
        if kind is None:
            self.close()
            return
        with contextlib.suppress(Exception):
            self.close()

    def close(self) -> None:
        """Close the front's input and give it a moment to end, then stop both services by name in one
        call, and wait for their output to close."""
        services = [each for each in (self.smokescreen, self.front) if each is not None]
        if self.front is not None:
            with contextlib.suppress(OSError):
                self.front.unit.stdin.close()  # type: ignore[union-attr]
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.front.unit.wait(timeout=FETCHER_CLOSE_SECONDS)
        try:
            if services:
                stop(*(each.name for each in services), wait=FETCHER_STOP_SECONDS)
        finally:
            done = joined((reader for each in services for reader in each.readers), FETCHER_CLOSE_SECONDS)
            if done:
                for each in services:
                    for stream in (each.unit.stdout, each.unit.stderr):
                        if stream is not None:
                            stream.close()
                    # Collect the `systemd-run` that waited for the unit, if it has ended.
                    each.unit.poll()
        if not done:
            raise SandboxError(
                "The fetcher's services were stopped but something still holds their output open."
            )
        if self.faults:
            print(f"Lines of the fetcher's front that aren't records, dropped: {self.faults}.")
        if self.dropped:
            print(f"Records of the fetcher's front past the {RECORDS_MAX} kept, dropped: {self.dropped}.")
