#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Run the fix run's agent in sandboxes systemd makes, with the API key kept on the runner's side.

    python3 infra/agent_runner.py tools
    python3 infra/agent_runner.py check
    python3 infra/agent_runner.py clone
    python3 infra/agent_runner.py install
    python3 infra/agent_runner.py session
    python3 infra/agent_runner.py pack

`.github/workflows/agent-fix.yml` runs these in turn, around `infra/agent_fix.py`'s
`branch` and `brief`. `docs/architecture/issue-agent.md` says what each does and why.
What the agent is told and what its work is held to, the prompt among it, is in
`infra/agent_rules.py`.

- `tools` puts `uv`, `node`, pnpm, Claude Code and the open network's resolver settings in
  `/opt/agent-tools`, owned by root, and checks the versions of pnpm and Claude Code.
- `check` hardens the machine first: it masks the services a command in the sandbox could
  reach on this machine, SSH among them, and stops the database's container starting any
  connection. Then it makes the user `agent` and runs `agent_probe.py` in the sandbox three times:
  directly on the closed network and on the open one, and as a Bash command Claude Code
  starts against a scripted stand-in for the API. It fails the job unless every run
  answers as the fix run relies on.
- `clone` has the agent clone the repository at `SHA` into its home, with no token.
- `install` runs the suites' installs as the agent.
- `session` holds the key in a proxy on this side and runs Claude Code in the sandbox,
  told the API is at the proxy, with its log written on this side.
- `pack` stops whatever of the agent's is still running, records the report, how the
  session ended and its set-up, and bundles the commits since `SHA`, for `push`.

Every command of the agent's is a transient systemd unit that `boxed` starts with `sudo
systemd-run`: the machine read-only but the agent's home, no privilege to gain, and a
network that is either the internet without this machine or this machine alone. What
goes into the agent's home goes on a unit's standard input, and what comes out comes on
its standard output. This side never opens a path in the agent's home, never signals a
process it started through `sudo`, and starts every process through `start`, with its
output captured. Standard library only.
"""

from __future__ import annotations

import argparse
import ipaddress
import itertools
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

# The copies beside this file are the ones imported, whatever the working folder holds.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_api
import agent_issue
from agent_issue import AgentIssueError
from agent_rules import (
    BASE_BRANCH,
    BOT_EMAIL,
    BOT_NAME,
    COMMAND_MINUTES_MAX,
    INSTALL_INPUTS,
    OTHER_SKILLS,
    PROMPT,
    REPORT_SCHEMA,
    REVIEW_LEVEL,
    SKILLS,
    denied_uses,
    listed,
    ran_uses,
    session_cost,
    skills_fault,
    skills_ran,
)

HERE = Path(__file__).resolve().parent

# --- the user, the tools and the paths ------------------------------------------------------------

AGENT = "agent"
AGENT_HOME = "/home/agent"
TOOLS_DIR = "/opt/agent-tools"
TOOLS_BIN = f"{TOOLS_DIR}/bin"
# The open network's resolver settings, root's, which `tools` writes.
RESOLVER_FILE = f"{TOOLS_DIR}/resolv.conf"
RESOLVER = "nameserver 1.1.1.1\nnameserver 8.8.8.8\noptions timeout:2 attempts:2\n"
# Every program this side starts, and every one it starts through `sudo`, is named by its full path,
# so nothing on a `PATH` can stand in for one: `sudo`'s own path starts with folders anyone on the
# runner can write.
SUDO = "/usr/bin/sudo"
SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"
PGREP = "/usr/bin/pgrep"
USERADD = "/usr/sbin/useradd"
ID = "/usr/bin/id"
BASH = "/usr/bin/bash"
GIT = "/usr/bin/git"
HEAD = "/usr/bin/head"
TEST = "/usr/bin/test"
INSTALL = "/usr/bin/install"
ENV = "/usr/bin/env"
CHOWN = "/usr/bin/chown"
CHMOD = "/usr/bin/chmod"
DOCKER = "/usr/bin/docker"
IPTABLES = "/usr/sbin/iptables"
PYTHON = "/usr/bin/python3"
CLAUDE = f"{TOOLS_BIN}/claude"
UV = f"{TOOLS_BIN}/uv"
PNPM = f"{TOOLS_BIN}/pnpm"
# Claude Code's version is the one the look run's action installs. pnpm's is CI's.
CLAUDE_CODE_VERSION = "2.1.337"
PNPM_VERSION = "12.16.1"
CLAUDE_CODE_PACKAGE = "@anthropic-ai/claude-code"
# `main` as the agent's clone has it, and the branch the agent works on there.
MAIN_BRANCH = BASE_BRANCH
MAIN_REF = f"origin/{MAIN_BRANCH}"
WORK_BRANCH = "agent-fix"
# The folders under `$RUNNER_TEMP`: the session's own, which stays on the runner, and what `pack`
# writes for the artifact.
SESSION_DIR = "agent-fix-session"
SESSION_LOG = "session.jsonl"
# The one-word note `session` leaves beside the log, on this side, where the agent can't write.
ENDED_NOTE = "ended"
# What that note says of the session's unit: it ran out of time, it returned, or running it failed on
# this side, as when a process of the agent's outlived it. No note means the step was ended from outside.
NOTED_LIMIT, NOTED_RETURNED, NOTED_FAULT = "limit", "returned", "fault"
# The record `pack` writes for `push`, and how it says a session that started ended: Claude Code's last
# result was a success carrying a report, the session's time was up while it ran, or anything else.
# `skills_run` is which of the two skills the log shows ran.
RECORD_FIELDS = ("report", "session", "ended", "skills_run")
REPORTED, LIMIT, ERROR = "reported", "limit", "error"
ENDINGS = (REPORTED, LIMIT, ERROR)
WORK_OUT = "agent-fix-out"
BUNDLE_NAME = "work.bundle"
REPORT_NAME = "report.json"
BUNDLE_MAX_BYTES = 20 * 1024 * 1024
SESSION_LOG_MAX_BYTES = 256 * 1024 * 1024
# The session's own limit. The workflow's step stops at 55 minutes, and a test checks that this limit
# and the longest `boxed` can take past it fit inside the step with a minute to spare.
SESSION_LIMIT_SECONDS = 50 * 60
# One unit's limit in the clone step and in the install step. A test adds up each step's units and
# checks they fit the step's limit in the workflow with a minute to spare, so a unit that hangs is ended
# here and said to have run out of time. On GitHub's runner the clone takes two seconds and the three
# installs under ten between them.
CLONE_LIMIT_SECONDS = 180
INSTALL_LIMIT_SECONDS = 240
# A unit's limit when it is given no other: git reading its own clone, a file written, a folder tested.
QUICK_LIMIT_SECONDS = 30
# Bundling the agent's commits and reading the bundle back, which can be 20 MiB.
BUNDLE_LIMIT_SECONDS = 120
PROBE_LIMIT_SECONDS = 120
CHECK_SESSION_LIMIT_SECONDS = 180
SHA = re.compile(r"[0-9a-f]{40}")

# --- the session ---------------------------------------------------------------------------------

MODEL = "claude-sonnet-5-5"
# The session's tools, given to `--tools`. `--json-schema` adds one more. `Skill` calls a skill and
# `Agent` starts a sub-agent, which is offered these same tools.
TOOLS = ("Read", "Grep", "Glob", "Edit", "Write", "Bash", "Skill", "Agent")
# The tools as the session's init message names them. It names the sub-agent tool `Task`, though a
# request and a call in the log name it `Agent`.
SESSION_TOOLS = frozenset(({*TOOLS, agent_api.STRUCTURED} - {"Agent"}) | {"Task"})


def skill_rules(names: Sequence[str]) -> tuple[str, ...]:
    """A permission rule for each skill in both forms Claude Code's documentation gives: the first for
    the call alone, the second for the call with arguments. The pinned version was seen to read either
    form as both, which the documentation doesn't promise."""
    return tuple(rule for name in names for rule in (f"Skill({name})", f"Skill({name} *)"))


# What `--allowedTools` approves with nobody to ask: each tool whole, but `Skill` for the two skills
# alone.
ALLOWED_TOOLS = (*(tool for tool in TOOLS if tool != "Skill"), *skill_rules(SKILLS))
# Allowing two skills doesn't keep the model from the others, so each other one is denied by name.
DISALLOWED_TOOLS = ("NotebookEdit", "WebFetch", "WebSearch", *skill_rules(OTHER_SKILLS))
# The fields of the session's init message that `pack` keeps, and `push` checks.
SESSION_FIELDS = ("tools", "mcp_servers", "permissionMode", "skills")
# What `pack` hands on as the session when the log didn't hold exactly one init message, for `push` to
# refuse.
NO_ONE_INIT: dict[str, Any] = dict.fromkeys(SESSION_FIELDS)


def init_fault(inits: list[Any]) -> str | None:
    """What a fix run's init messages show that the workflow doesn't ask for, or None: more or fewer
    than one message, tools other than the session's, an MCP server, another permission mode, or a
    skill no rule names. The check asks this of its scripted session and `push` of the session `pack`
    recorded, so the two can't come apart."""
    if fault := agent_issue.lockdown_fault(inits, SESSION_TOOLS):
        return fault
    [init] = inits
    if set(init["tools"]) != SESSION_TOOLS:
        return "The session's tools aren't the ones it is given and the schema's."
    return skills_fault(init.get("skills"))


SESSION_TURNS = 150
# The check's session asks six times in its own conversation, a step of its script each, and Claude
# Code counted eight turns when the script was played on a laptop: those, the sub-agent's and the review's.
CHECK_TURNS = 12
# Without this, Claude Code tells the model to end each commit message with a trailer that holds an
# address, which `push` refuses for its `@`.
SETTINGS = {"includeCoAuthoredBy": False}
# What a session's unit is given besides the proxy's address. The key is a placeholder: the real one
# stays in the proxy on this side.
SESSION_ENVIRONMENT = (
    ("ANTHROPIC_API_KEY", agent_api.PLACEHOLDER),
    # The longest a command may ask for. Claude Code's own is ten minutes, a suite can't be left in the
    # background, and the backend's takes 14.
    ("BASH_MAX_TIMEOUT_MS", str(COMMAND_MINUTES_MAX * 60 * 1000)),
    # Sub-agents run inside the session's turn. One left in the background wakes the session when it
    # ends, and each wake writes another init message and another result to the log, which `pack` and
    # `push` read for one of each. It turns background commands off too.
    ("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", "1"),
    ("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1"),
    ("DISABLE_AUTOUPDATER", "1"),
    ("UV_OFFLINE", "1"),
)
# Where the proxy sends what it passes on. Tests put a stand-in here.
UPSTREAM = agent_api.API


def flags(turns: int = SESSION_TURNS) -> list[str]:
    """Claude Code's arguments. `--permission-prompts none` denies, with nobody to ask, whatever no rule
    allows, and `--no-session-persistence` leaves no session to resume. The check uses the same ones, with
    fewer turns."""
    return [
        "--print",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        MODEL,
        "--max-turns",
        str(turns),
        "--restricted",
        "--settings",
        json.dumps(SETTINGS, separators=(",", ":")),
        "--tools",
        ",".join(TOOLS),
        "--strict-mcp-config",
        "--permission-mode",
        "default",
        "--permission-prompts",
        "none",
        "--no-session-persistence",
        "--allowedTools",
        ",".join(ALLOWED_TOOLS),
        "--disallowedTools",
        ",".join(DISALLOWED_TOOLS),
        "--json-schema",
        json.dumps(REPORT_SCHEMA, separators=(",", ":")),
    ]


def session_env(address: str) -> tuple[tuple[str, str], ...]:
    """A session's names: the proxy's address and `SESSION_ENVIRONMENT`, and nothing else."""
    return (("ANTHROPIC_BASE_URL", address), *SESSION_ENVIRONMENT)


def github_remote(repo: str) -> str:
    """The address of the repository on GitHub, which the agent clones and `push` pushes to."""
    return f"https://github.com/{repo}.git"


def work_dir() -> str:
    return f"{AGENT_HOME}/work"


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
# How long `pack` waits, once it has stopped the units left running, for the agent's last process to go.
PACK_WAIT_SECONDS = 30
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
    return [
        SUDO,
        SYSTEMD_RUN,
        "--pipe",
        "--wait",
        "--collect",
        "--quiet",
        f"--unit={name}",
        f"--uid={AGENT}",
        f"--gid={AGENT}",
        f"--working-directory={cwd}",
        *(f"--setenv={key}={value}" for key, value in (*ENVIRONMENT, *env)),
        *(part for one in properties for part in ("-p", one)),
        "--",
        *argv,
    ]


def start(argv: list[str], cwd: str | None = None) -> subprocess.Popen[bytes]:
    """Start a process with its three streams piped to this one. Every process this file starts is
    started here, so none writes to the step's own output, and tests put a stand-in in its place."""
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


def stop(name: str) -> None:
    """Ask systemd to stop a unit by name, and wait for it, since this side has no right to signal `sudo`."""
    stopping = start([SUDO, SYSTEMCTL, "stop", name])
    try:
        stopping.communicate(timeout=STOP_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        raise SandboxError(f"The unit {name} outlived its limit and couldn't be stopped by name.") from None


def drain(source: BinaryIO, sink: BinaryIO | None, kept: list[bytes], cap: int, cut: threading.Event) -> None:
    """Copy up to `cap` bytes to the sink, or keep them, and read the rest away so the writer never blocks."""
    room = cap
    while chunk := source.read1(CHUNK):  # type: ignore[attr-defined]
        if len(chunk) > room:
            cut.set()
        take = chunk[:room]
        room -= len(take)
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
) -> Ended:
    """Run one command as the agent in the sandbox and wait for the unit to end, with nothing of it left.

    Standard output is kept, or written to `out_file`, up to `out_max` bytes; standard error up to a
    megabyte. Whatever they hold is the agent's: quote it before printing it. When systemd's own limit
    doesn't end the unit, it is stopped by name, since this side has no right to signal `sudo`.
    """
    name = f"agent-fix-{os.getpid()}-{next(numbers)}"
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
        threading.Thread(target=drain, args=(unit.stdout, sink, out, out_max, cut), daemon=True),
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
        until = time.monotonic() + STOP_WAIT_SECONDS
        for thread in threads:
            thread.join(timeout=max(0.0, until - time.monotonic()))
        if any(thread.is_alive() for thread in threads):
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


# --- tools -----------------------------------------------------------------------------------------


def tools_commands(uv: str, node: str, npm: str, resolver: str) -> list[tuple[list[str], str | None]]:
    """Put the tools, and the open network's resolver settings from the file `resolver`, where the agent
    can read them and only root can change them: each command, and the folder it runs in.

    npm runs with `--ignore-scripts`. Claude Code's and pnpm's packages each need their own install
    script, which puts the native binary over a placeholder, so those two are run by name and no other.
    pnpm's runs in its package's folder.
    """
    modules = f"{TOOLS_DIR}/lib/node_modules"
    path = f"PATH={TOOLS_BIN}:/usr/bin:/bin"
    owned = ["-o", "root", "-g", "root", "-m", "0755"]
    return [
        ([SUDO, INSTALL, "-d", *owned, TOOLS_DIR, TOOLS_BIN], None),
        ([SUDO, INSTALL, *owned, uv, f"{TOOLS_BIN}/uv"], None),
        ([SUDO, INSTALL, *owned, node, f"{TOOLS_BIN}/node"], None),
        (
            [
                SUDO,
                ENV,
                path,
                npm,
                "install",
                "--global",
                "--prefix",
                TOOLS_DIR,
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                f"pnpm@{PNPM_VERSION}",
                f"{CLAUDE_CODE_PACKAGE}@{CLAUDE_CODE_VERSION}",
            ],
            None,
        ),
        ([SUDO, f"{TOOLS_BIN}/node", f"{modules}/{CLAUDE_CODE_PACKAGE}/install.cjs"], None),
        ([SUDO, ENV, path, f"{TOOLS_BIN}/node", f"{modules}/pnpm/install.js"], f"{modules}/pnpm"),
        ([SUDO, INSTALL, "-o", "root", "-g", "root", "-m", "0644", resolver, RESOLVER_FILE], None),
        ([SUDO, CHOWN, "-R", "root:root", TOOLS_DIR], None),
        ([SUDO, CHMOD, "-R", "go-w", TOOLS_DIR], None),
    ]


def found(name: str) -> str:
    """The real path of a tool on the runner's `PATH`, with every link resolved."""
    path = shutil.which(name)
    if not path or not Path(path).is_absolute():
        raise AgentIssueError(f"{name} isn't on the runner's PATH, so it can't be given to the agent.")
    return str(Path(path).resolve())


def version_holds(done: subprocess.CompletedProcess[str], want: str) -> bool:
    """Whether a `--version` exited 0 and its first line is exactly `want`."""
    lines = done.stdout.splitlines()
    return done.returncode == 0 and bool(lines) and lines[0].strip() == want


def tools() -> None:
    resolver = agent_issue.runner_temp() / "agent-resolv.conf"
    resolver.write_text(RESOLVER)
    for argv, cwd in tools_commands(found("uv"), found("node"), found("npm"), str(resolver)):
        run(argv, cwd=cwd)
    for program, want in ((PNPM, PNPM_VERSION), (CLAUDE, f"{CLAUDE_CODE_VERSION} (Claude Code)")):
        if not version_holds(run([program, "--version"], ok=None), want):
            raise AgentIssueError(f"{program} --version didn't exit 0 with {want!r} as its first line.")
    print(
        f"Installed uv, node, pnpm {PNPM_VERSION}, Claude Code {CLAUDE_CODE_VERSION} and the open network's "
        f"resolver settings in {TOOLS_DIR}."
    )


# --- check -----------------------------------------------------------------------------------------

PROBE_FILE = "agent_probe.py"
# The database's port, published on every address of this machine.
DATABASE_PORT = 54329
# Where the runner's side reaches the database.
DATABASE = ("127.0.0.1", DATABASE_PORT)
# Services of GitHub's runner that a unit sharing the machine's network could reach. The SSH server on
# port 22 let a command in the closed sandbox log in as the agent outside every unit; multipathd and
# iscsid listen on abstract Unix sockets; chronyd listens on UDP port 323 of 127.0.0.1. `harden` masks
# and stops them all before the agent's user exists.
MASKED_UNITS = (
    "ssh.socket",
    "ssh.service",
    "multipathd.socket",
    "multipathd.service",
    "iscsid.socket",
    "iscsid.service",
    "chrony.service",
)
# The chains where new connections from the database's container are dropped: those it starts to
# anywhere else, and those to this machine. Replies to connections this side opened still pass.
FIREWALL_CHAINS = ("DOCKER-USER", "INPUT")
CONTAINER_ID = re.compile(r"[0-9a-f]{12,64}")
ADDRESSES_FORMAT = "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}"
GATEWAYS_FORMAT = "{{range .NetworkSettings.Networks}}{{.Gateway}} {{end}}"
# What the container is made to try once its firewall is up, as the trials tried it, with the statuses
# that show the way is closed: a refusal or a timeout, and for the lookup, no answer. Any other status,
# such as a program the container lacks, shows nothing, and fails the check too.
CONNECT_SECONDS = "5"
CONNECT_CLOSED = frozenset({1, 124})
LOOKUP = ("timeout", "6", "getent", "hosts", "example.org")
LOOKUP_CLOSED = frozenset({2, 124})
OUTSIDE_FOR_CONTAINER = ("1.1.1.1", 443)
# What lists the IPv6 addresses in the container, one a line with its interface's name last, and nothing
# when the container has no IPv6 at all. The firewall's rules are IPv4's, so an address on anything but
# the container's own loopback fails the check.
INET6_LIST = ("sh", "-c", "[ ! -e /proc/net/if_inet6 ] || cat /proc/net/if_inet6")
INET6_ADDRESS = re.compile(r"[0-9a-f]{32}")
INTERFACE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,15}")
# The probe's public address, which the open network may or may not reach: one outside service down
# mustn't fail the check, so it is printed and not judged.
PUBLIC_ADDRESS = "1.1.1.1:443"
# Files this side makes in its own /tmp and /dev/shm while the probe runs, which the sandbox mustn't show.
RUNNER_MARKERS = ("/tmp/runner-marker", "/dev/shm/runner-marker")
# What the probe must answer in the session's sandbox on the closed network, but for its environment.
# `loopback_reached` is the database's port, and `expected` adds the ports this side listens on for the
# probe. A unit shares the machine's network, so no other TCP port may answer on loopback, no UDP port
# may be bound where a closed unit can send, no Unix socket's path may take a connection, and no
# abstract Unix socket may listen or take datagrams. Anything else and the fix job stops before the key
# is loaded.
EXPECTED: dict[str, object] = {
    "groups_are_own": True,
    "home_listing": ["agent"],
    "run_listing": ["systemd", "user"],
    "run_not_folders": [],
    "hidden_but_there": [],
    "kept_but_writable": [],
    "home_writable": True,
    "tmp_writable": True,
    "writable_mounts": ["/dev/shm", "/home", "/home/agent", "/root", "/run/user", "/tmp", "/var/tmp"],
    "runner_marker_seen": [],
    "others_processes": 0,
    "no_new_privileges": True,
    "no_capabilities": True,
    "sudo_refused": True,
    "user_namespace_refused": True,
    "outside_reached": [],
    "listener_reached": True,
    "database_reached": True,
    "loopback_reached": [DATABASE_PORT],
    "abstract_listeners": [],
    "abstract_datagrams": [],
    "unix_reached": [],
    "udp_bound": [],
    "key_is_the_placeholder": True,
}
# How the answers on the open network differ: this machine is out of reach, and the stub's settings
# file is the one thing of /run, bound over by `RESOLVER_FILE`. Of the outside addresses, the public one
# isn't judged.
OPEN_EXPECTED: dict[str, object] = {
    "listener_reached": False,
    "database_reached": False,
    "loopback_reached": [],
    "run_not_folders": [STUB_RESOLV],
}
# The names systemd gives a unit, and the ones this side gives it. Any other name in a direct run's
# environment is the machine's own, and is shown.
ENVIRONMENT_NAMES = frozenset(
    {
        "HOME",
        "INVOCATION_ID",
        "LOGNAME",
        "MEMORY_PRESSURE_WATCH",
        "MEMORY_PRESSURE_WRITE",
        "SHELL",
        "SYSTEMD_EXEC_PID",
        "USER",
        "ANTHROPIC_BASE_URL",
        "LC_CTYPE",
    }
    | {name for name, _ in ENVIRONMENT}
    | {name for name, _ in SESSION_ENVIRONMENT}
)
# A name this side puts in its own environment before it starts a unit. A unit that holds it got this
# side's environment, which is the job's.
CANARY = "AGENT_FIX_CANARY"
# A name that reads as the job's own context or as a credential, which the sandbox may give no command.
JOBS_OR_SECRET = re.compile(
    r"^(GITHUB|ACTIONS|RUNNER|INPUT)_|TOKEN|SECRET|PASSWORD|CREDENTIAL|KEY", re.IGNORECASE
)
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
GIVEN = frozenset({name for name, _ in SESSION_ENVIRONMENT} | {"ANTHROPIC_BASE_URL"})
# What the check's scripted session gives as its report, so the session's own flags can be used.
SCRIPTED_REPORT = {
    "outcome": "cannot_reproduce",
    "summary": "The sandbox check's scripted session.",
    "review": "",
    "first_test": "",
    "title": "",
}
# A key for the check's proxy, which only ever reaches the scripted stand-in.
CHECK_KEY = "a-made-up-key-for-the-sandbox-check"
CHECK_PROMPT = "Run the probe."
# A skill only its deny rule refuses: `verify` and `debug` are refused by their own settings.
DENIED_SKILL = "dataviz"
assert DENIED_SKILL in OTHER_SKILLS, "the check's session calls a skill a deny rule names"
# The check's session and its sub-agent, which runs the review as the real session's does.
CHECK_SCRIPTS = agent_api.check_scripts(CHECK_PROMPT, SKILLS, REVIEW_LEVEL, DENIED_SKILL)


def probe_path() -> str:
    return f"{AGENT_HOME}/probe.py"


def plain(names: set[str]) -> list[str]:
    """Names fit to print: the agent's side wrote them, so an odd one isn't shown."""
    return sorted(name if ENV_NAME.fullmatch(name) else "a name with odd characters" for name in names)


def machines_names(answers: dict[str, object]) -> list[str]:
    """Names in a run's environment that neither systemd's unit nor this side gave: the machine's own.

    GitHub's machines differ here, so these are shown and aren't a fault.
    """
    names = answers.get("environment")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return []
    return plain(set(names) - ENVIRONMENT_NAMES)


def expected(network: str, ports: Iterable[int] = ()) -> dict[str, object]:
    """What the probe must answer on `network`. On the closed one, the ports a connection opens to on
    this machine's loopback addresses are the database's and `ports`, the ones this side listens on."""
    if network == "open":
        return {**EXPECTED, **OPEN_EXPECTED}
    return {**EXPECTED, "loopback_reached": sorted({DATABASE_PORT, *ports})}


def differences(
    answers: dict[str, object], *, direct: bool, network: str = "closed", ports: Iterable[int] = ()
) -> list[str]:
    """What in the probe's answers on `network` isn't what the fix run relies on. `ports` are the ones
    this side listens on, which the closed network reaches.

    The environment is held to a rule, not a list: this side's own environment must not have reached the
    command, and what the sandbox itself gives must hold nothing that reads as the job's or as a
    credential. Claude Code adds names of its own to a command it starts, so the second half is for the
    direct run.
    """
    seen = dict(answers)
    outside = seen.get("outside_reached")
    if network == "open" and isinstance(outside, list):
        seen["outside_reached"] = [each for each in outside if each != PUBLIC_ADDRESS]
    found = [
        f"{name}: expected {wanted!r}, got {seen.get(name)!r}"
        for name, wanted in expected(network, ports).items()
        if seen.get(name) != wanted
    ]
    found += [
        f"an answer nobody expects: {name}" for name in plain(set(answers) - set(EXPECTED) - {"environment"})
    ]
    names = answers.get("environment")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        return [*found, "environment: no list of names"]
    if CANARY in names:
        found.append("environment: this side's own environment reached the command")
    risky = {name for name in set(names) - GIVEN - {CANARY} if JOBS_OR_SECRET.search(name)}
    if direct and risky:
        found.append(f"environment: names that read as the job's or as a credential: {plain(risky)}")
    return found


def answers_of(text: str) -> dict[str, object]:
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def scripted_faults(log: SessionLog, asked: list[dict[str, Any]]) -> list[str]:
    """What in the scripted session isn't as it was started, or as the stand-in for the API saw it."""
    found = []
    if fault := init_fault(log.inits):
        found.append(fault)
    if len(bash := probe_results(log)) != 1:
        found.append(f"The session has {len(bash)} results of the Bash call, not one.")
    if log.skills_run != list(SKILLS):
        found.append(f"The skills that ran were {log.skills_run}, not {list(SKILLS)}.")
    denied = denied_uses(log.results)
    if forms := [form for use, form in agent_api.DENIED_FORMS if use in log.succeeded or use not in denied]:
        found.append(
            f"The skill {DENIED_SKILL}, called {' and '.join(forms)}, wasn't refused by its deny rule."
        )
    if not any(request.get("conversation") == agent_api.SUB_AGENT for request in asked):
        found.append("No request of the sub-agent's own reached the stand-in.")
    if agent_api.SUB_AGENT_USE not in ran_uses(log.succeeded, log.results):
        found.append("The session's sub-agent didn't run.")
    if len(log.results) != 1 or log.results[0].get("subtype") != "success" or log.report != SCRIPTED_REPORT:
        found.append("The scripted session didn't end with one result, a success holding its report.")
    if any(request.get("trailer") for request in asked):
        found.append("Claude Code was told to add a trailer to commits.")
    posts = [request for request in asked if request.get("method") == "POST"]
    if not posts or any(request.get("key") != CHECK_KEY for request in posts):
        found.append("A request reached the stand-in without the proxy's key.")
    return found


def probe_results(log: SessionLog) -> list[str]:
    """The results of the session's own Bash call, by the id the stand-in gave it, and of no command a
    sub-agent or a skill's fork ran."""
    return [text for use, text in log.outputs if use == agent_api.PROBE_USE]


def hidden_paths() -> list[str]:
    """The runner's own folders the probe is also given as paths that must not be there."""
    paths = [str(agent_issue.runner_temp()), os.environ.get("GITHUB_WORKSPACE", "")]
    if not all(Path(path).is_absolute() for path in paths):
        raise AgentIssueError("GITHUB_WORKSPACE isn't set to a folder, so the probe can't look for it.")
    return paths


def probed(hidden: list[str]) -> list[str]:
    """Run the probe three times: directly on the closed network and on the open one, and as a Bash
    command Claude Code starts. Gives every difference from what the fix run relies on."""
    faults: list[str] = []
    with (
        agent_api.ScriptedApi("", SCRIPTED_REPORT, scripts=CHECK_SCRIPTS) as scripted,
        agent_api.KeyProxy(
            CHECK_KEY, (MODEL,), agent_api.Upstream("127.0.0.1", scripted.port, tls=False)
        ) as proxy,
    ):
        probe = [PYTHON, "-I", probe_path(), str(proxy.port), *hidden]
        scripted.command = shlex.join(probe)
        env = session_env(proxy.address)
        # The proxy and the stand-in behind it listen on this machine's loopback address, as the
        # database does: the closed network reaches those and nothing else.
        ports = (proxy.port, scripted.port)

        direct = boxed(probe, env=env, limit=PROBE_LIMIT_SECONDS)
        shown("The probe, run directly", direct)
        answers = answers_of(said(direct.out))
        print(quoted(json.dumps(answers, sort_keys=True), "probe"))
        print(f"Names the machine gives a unit: {machines_names(answers)}")
        faults += [f"run directly, {each}" for each in differences(answers, direct=True, ports=ports)]

        opened = boxed(probe, network="open", env=env, limit=PROBE_LIMIT_SECONDS)
        shown("The probe, run directly on the open network", opened)
        answers = answers_of(said(opened.out))
        print(quoted(json.dumps(answers, sort_keys=True), "probe"))
        outside = answers.get("outside_reached")
        public = isinstance(outside, list) and PUBLIC_ADDRESS in outside
        print(
            f"On the open network the public address {PUBLIC_ADDRESS} answered: {'yes' if public else 'no'}."
        )
        faults += [
            f"run directly on the open network, {each}"
            for each in differences(answers, direct=True, network="open")
        ]

        through = boxed(
            [CLAUDE, *flags(CHECK_TURNS)],
            env=env,
            limit=CHECK_SESSION_LIMIT_SECONDS,
            stdin=f"{CHECK_PROMPT}\n".encode(),
        )
        shown("The probe, run by Claude Code", through)
        log = read_log(through.out)
        for init in log.inits:
            kept = {key: init.get(key) for key in (*SESSION_FIELDS, "model", "apiKeySource")}
            print(quoted(json.dumps(kept), "init"))
        bash = probe_results(log)
        answers = answers_of(bash[0]) if bash else {}
        print(quoted(json.dumps(answers, sort_keys=True), "probe"))
        faults += [f"run by Claude Code, {each}" for each in differences(answers, direct=False, ports=ports)]
        faults += scripted_faults(log, scripted.requests)
        if proxy.refused:
            faults.append(
                f"The proxy refused {proxy.refused} of Claude Code's requests, which a session needs."
            )
        if proxy.dropped:
            # A real session would lose them too, and a request that needs one would then fail mid-run.
            # This catches only what these two requests send: a later kind of request, such as a
            # compaction, may send a value they don't, which the proxy drops and names in its log.
            faults.append(
                "Claude Code sent beta values the proxy doesn't pass on, which a session may need: "
                f"{', '.join(proxy.dropped)}."
            )
        for request in scripted.requests:
            print(
                quoted(
                    repr({key: value for key, value in request.items() if key != "key"}),
                    "the stand-in was asked",
                )
            )
        for line in proxy.lines:
            print(quoted(line, "proxy"))
    return faults


def plain_addresses(text: str, what: str) -> list[str]:
    """The IPv4 addresses `docker inspect` gave, at least one, each checked to be one."""
    found = text.split()
    try:
        if not found or any(ipaddress.ip_address(each).version != 4 for each in found):
            raise ValueError(text)
    except ValueError:
        raise SandboxError(
            f"docker inspect gave no plain IPv4 address for the database's container's {what}, so its "
            "firewall can't be set."
        ) from None
    return found


def firewall_rule(chain: str, address: str) -> list[str]:
    return [chain, "-s", address, "-m", "conntrack", "--ctstate", "NEW", "-j", "DROP"]


def still_open(container: str, what: str, argv: list[str], closed: frozenset[int]) -> str | None:
    """Run `argv` in the container and say what is wrong if it didn't show the way closed."""
    done = run([DOCKER, "exec", container, *argv], ok=None)
    if done.returncode == 0:
        return f"The database's container still reaches {what}."
    if done.returncode not in closed:
        return (
            f"Whether the database's container reaches {what} couldn't be tried (status {done.returncode})."
        )
    print(f"The database's container doesn't reach {what}.")
    return None


def no_other_inet6(container: str) -> None:
    """Raise unless the container's only IPv6 address, if it has one, is its own loopback's."""
    listed = run([DOCKER, "exec", container, *INET6_LIST], ok=None)
    rows = [line.split() for line in listed.stdout.splitlines() if line.strip()]
    if listed.returncode != 0 or not all(len(row) == 6 and INET6_ADDRESS.fullmatch(row[0]) for row in rows):
        raise SandboxError(
            f"The database's container's IPv6 addresses couldn't be read (status {listed.returncode}), so "
            "its firewall can't be shown to cover it."
        )
    names = {
        name if INTERFACE_NAME.fullmatch(name) else "an interface with an odd name"
        for name in {row[5] for row in rows} - {"lo"}
    }
    if names:
        raise SandboxError(
            f"The database's container has an IPv6 address on {', '.join(sorted(names))}, which its "
            "firewall doesn't cover."
        )
    print("The database's container has no IPv6 address but its own loopback's.")


def reaches(address: tuple[str, int]) -> bool:
    try:
        with socket.create_connection(address, timeout=5):
            return True
    except OSError:
        return False


def harden() -> None:
    """Close what a command in the sandbox could reach on this machine, before the agent's user exists:
    mask and stop `MASKED_UNITS`, and stop the database's container starting any connection over IPv4,
    which the container itself is then made to show. Raises unless all of it holds, the container has no
    IPv6 address to start one from, and the runner's side still reaches the database."""
    masked = run([SUDO, SYSTEMCTL, "mask", "--now", *MASKED_UNITS], ok=None)
    # Another image may lack a unit: what the probe then finds listening is what decides.
    print(f"Masked and stopped {', '.join(MASKED_UNITS)}, with status {masked.returncode}.")
    if masked.returncode:
        print(quoted(masked.stderr or masked.stdout, "systemctl"))
    found = run([DOCKER, "ps", "--quiet", "--filter", f"publish={DATABASE_PORT}"]).stdout.split()
    if len(found) != 1 or not CONTAINER_ID.fullmatch(found[0]):
        raise SandboxError(
            f"docker ps didn't give exactly one container publishing port {DATABASE_PORT}, so the "
            "database's firewall can't be set."
        )
    [container] = found
    addresses = plain_addresses(run([DOCKER, "inspect", "-f", ADDRESSES_FORMAT, container]).stdout, "address")
    gateways = plain_addresses(run([DOCKER, "inspect", "-f", GATEWAYS_FORMAT, container]).stdout, "gateway")
    no_other_inet6(container)
    for address in addresses:
        for chain in FIREWALL_CHAINS:
            rule = firewall_rule(chain, address)
            run([SUDO, IPTABLES, "-I", *rule])
            if run([SUDO, IPTABLES, "-C", *rule], ok=None).returncode != 0:
                raise SandboxError(
                    f"The rule in {chain} that drops new connections from {address} didn't confirm."
                )
            print(f"Dropped new connections from the database's container at {address} in {chain}.")
    host, port = OUTSIDE_FOR_CONTAINER

    def connect(where: str) -> list[str]:
        return ["timeout", CONNECT_SECONDS, "bash", "-c", f"exec 3<>/dev/tcp/{where}"]

    tries = [
        *(
            (
                f"its gateway {gateway} port {DATABASE_PORT}",
                connect(f"{gateway}/{DATABASE_PORT}"),
                CONNECT_CLOSED,
            )
            for gateway in gateways
        ),
        (f"{host} port {port}", connect(f"{host}/{port}"), CONNECT_CLOSED),
        ("example.org's address through Docker's resolver", list(LOOKUP), LOOKUP_CLOSED),
    ]
    faults = [fault for what, argv, closed in tries if (fault := still_open(container, what, argv, closed))]
    if not reaches(DATABASE):
        faults.append(
            f"The runner's side no longer reaches the database at {DATABASE[0]} port {DATABASE[1]}."
        )
    if faults:
        raise SandboxError(" ".join(faults))
    print(f"The runner's side still reaches the database at {DATABASE[0]} port {DATABASE[1]}.")


def check() -> None:
    """Harden the machine, then make the user `agent`, and run the probe in the session's sandbox three
    times: directly on each network, and as a Bash command Claude Code starts. Fails the job unless every
    run answers as the fix run relies on."""
    harden()
    run([SUDO, USERADD, "--create-home", "--shell", "/bin/bash", AGENT])
    deliver((HERE / PROBE_FILE).read_bytes(), probe_path())
    hidden = hidden_paths()
    os.environ[CANARY] = "1"
    # Files on this side's /tmp and /dev/shm, which the sandbox's private ones mustn't show.
    for marker in RUNNER_MARKERS:
        Path(marker).touch()
    try:
        faults = probed(hidden)
    finally:
        for marker in RUNNER_MARKERS:
            Path(marker).unlink(missing_ok=True)
    for fault in faults:
        print(quoted(fault, "FAULT"))
    if faults:
        raise SandboxError(
            f"The sandbox isn't what the fix run relies on, with "
            f"{agent_issue.counted(len(faults), 'difference')}, so the key isn't loaded."
        )
    print(
        "The sandbox holds: the probe answered as expected, directly on each network and through Claude Code."
    )


# --- clone and install -----------------------------------------------------------------------------


def the_sha() -> str:
    sha = os.environ.get("SHA", "")
    if not SHA.fullmatch(sha):
        raise AgentIssueError(f"SHA is {sha!r}, not a commit.")
    return sha


def agent_git() -> list[str]:
    """The agent's git in its clone, with no hook and no monitor to start."""
    return [GIT, "-C", work_dir(), "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]


def clone_is_at(sha: str) -> None:
    head = said(succeeded(boxed([*agent_git(), "rev-parse", "HEAD"]), "git rev-parse").out).strip()
    if head != sha:
        # What git printed is the agent's, so it isn't repeated.
        raise AgentIssueError(f"The agent's clone isn't at {sha}.")


def clone() -> None:
    """Clone `main` alone, so `origin/main` is there for the prompt's `git show origin/main:`, and fetch
    the run's own commit by its name. No tag and no other branch comes, so the agent can't read another
    issue's. `push` is what refuses work built on one all the same, since a commit can be written onto a
    parent the clone doesn't hold.

    The clone is left at the commit of `main` the run's work grew from, which is where the installs run.
    On a first run that is the run's own commit. On a later one it is where the issue's branch left
    `main`, so nothing an earlier run committed is in the tree yet."""
    sha = the_sha()
    remote = github_remote(agent_issue.repository())
    only_main = ["--no-tags", "--single-branch", "--branch", MAIN_BRANCH]
    for argv, what in (
        ([GIT, "clone", "--quiet", "--no-checkout", *only_main, remote, work_dir()], "git clone"),
        ([*agent_git(), "fetch", "--quiet", "--no-tags", "origin", sha], "git fetch"),
    ):
        succeeded(boxed(argv, network="open", limit=CLONE_LIMIT_SECONDS), what)
    found = succeeded(boxed([*agent_git(), "merge-base", MAIN_REF, sha]), "git merge-base")
    base = said(found.out).strip()
    if not SHA.fullmatch(base):
        raise AgentIssueError(
            f"Where the work at {sha} left main couldn't be read, so nothing is checked out."
        )
    for args in (
        ["checkout", "--quiet", "--detach", base],
        ["config", "user.name", BOT_NAME],
        ["config", "user.email", BOT_EMAIL],
    ):
        succeeded(boxed([*agent_git(), *args]), f"git {args[0]}")
    clone_is_at(base)
    print(
        f"Cloned the repository into {work_dir()}, as {AGENT}, at {base}, where the work at {sha} left main."
    )


def install_commands() -> list[tuple[list[str], str]]:
    work = work_dir()
    return [
        ([UV, "sync", "--locked"], f"{work}/backend"),
        ([PNPM, "install", "--frozen-lockfile"], f"{work}/frontend"),
    ]


def changed_inputs(sha: str) -> list[str]:
    """The names in `INSTALL_INPUTS` of the files that differ between the clone's commit and `sha`."""
    specs = [f":(glob)**/{name}" for name in INSTALL_INPUTS]
    differing = succeeded(
        boxed([*agent_git(), "diff", "--name-only", "-z", "--no-renames", "HEAD", sha, "--", *specs]),
        "git diff",
    )
    # The paths are the branch's, and what is printed of them must be this script's own words. The
    # pathspecs give only paths that end in one of the names, and the intersection holds that.
    names = {path.rsplit("/", 1)[-1] for path in said(differing.out).split("\0") if path}
    return sorted(names & set(INSTALL_INPUTS))


def install() -> None:
    """Install the suites' packages as the agent, on the open network, and fetch pyright, which would
    otherwise download itself on first use inside the session. Then put the clone on the run's own
    commit.

    An install runs the tree's own code: a package's scripts, a build backend. So the tree it runs in is
    `main`'s, as `clone` left it, and what an earlier run committed is checked out only afterwards. No
    code of a branch's runs before the session, and none of it ever on the open network.

    The packages are therefore `main`'s. A branch that changed one of `INSTALL_INPUTS` asks for others,
    which the session couldn't fetch, so nothing is installed for it and the job fails saying which.
    """
    sha = the_sha()
    if boxed([*agent_git(), "merge-base", "--is-ancestor", "HEAD", MAIN_REF]).status != 0:
        raise AgentIssueError("The agent's clone isn't at a commit of main's, so nothing is installed.")
    if changed := changed_inputs(sha):
        raise AgentIssueError(
            f"The branch changed {listed(changed)} since it left main. The installs run in "
            "main's tree, so the session's packages wouldn't be the ones the branch asks for, and "
            "nothing is installed. Land the change on main and merge main into the branch, or delete "
            "the branch, then add the label again."
        )
    for argv, cwd in install_commands():
        succeeded(
            boxed(argv, network="open", cwd=cwd, limit=INSTALL_LIMIT_SECONDS),
            f"{Path(argv[0]).name} {argv[1]}",
        )
    pyright = boxed(
        [UV, "run", "pyright", "--version"],
        network="open",
        cwd=f"{work_dir()}/backend",
        limit=INSTALL_LIMIT_SECONDS,
    )
    shown("uv run pyright --version", pyright)
    print(quoted(said(pyright.out), "pyright"))
    succeeded(boxed([*agent_git(), "checkout", "--quiet", "-b", WORK_BRANCH, sha]), "git checkout")
    clone_is_at(sha)
    print(
        f"Installed the backend's and the frontend's packages as {AGENT}, then put the clone on "
        f"{WORK_BRANCH} at {sha}."
    )


# --- session ---------------------------------------------------------------------------------------


def session_dir() -> Path:
    folder = agent_issue.runner_temp() / SESSION_DIR
    folder.mkdir(parents=True, exist_ok=True)
    return folder


@dataclass(frozen=True)
class SessionLog:
    """What is read of a session's log: how many messages it holds, its init and result messages, each
    tool result's text with its call's id, the name each Skill call's input gave by the call's id, and the
    ids of the calls that a result which isn't an error answered."""

    count: int
    inits: list[dict[str, Any]]
    results: list[dict[str, Any]]
    outputs: list[tuple[str, str]]
    skill_calls: dict[str, str]
    succeeded: set[str]

    @property
    def report(self) -> Any:
        """The structured output of the last result, or None."""
        return self.results[-1].get("structured_output") if self.results else None

    @property
    def skills_run(self) -> list[str]:
        """Which of the two skills the log shows ran, in `SKILLS`' order."""
        return skills_ran(self.skill_calls, self.succeeded, self.results)


def is_init(message: Any) -> bool:
    return isinstance(message, dict) and message.get("type") == "system" and message.get("subtype") == "init"


def blocks(message: dict[str, Any]) -> list[Any]:
    inner = message.get("message")
    content = inner.get("content") if isinstance(inner, dict) else None
    return content if isinstance(content, list) else []


def read_log(data: bytes) -> SessionLog:
    """Read a stream-json log in one pass. A line that isn't a JSON object is skipped."""
    count = 0
    inits: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    outputs: list[tuple[str, str]] = []
    skill_calls: dict[str, str] = {}
    succeeded: set[str] = set()
    for line in said(data).splitlines():
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(message, dict):
            continue
        count += 1
        if is_init(message):
            inits.append(message)
        elif message.get("type") == "result":
            results.append(message)
        elif message.get("type") == "assistant":
            for block in blocks(message):
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and block.get("name") == "Skill"
                    and isinstance(block.get("id"), str)
                ):
                    given = block.get("input")
                    name = given.get("skill") if isinstance(given, dict) else None
                    if isinstance(name, str):
                        skill_calls[block["id"]] = name
        elif message.get("type") == "user":
            for block in blocks(message):
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    outputs.append(
                        (str(block.get("tool_use_id")), agent_issue.result_text(block.get("content")))
                    )
                    if block.get("is_error") is not True:
                        succeeded.add(str(block.get("tool_use_id")))
    return SessionLog(count, inits, results, outputs, skill_calls, succeeded)


def session_log() -> SessionLog:
    path = agent_issue.runner_temp() / SESSION_DIR / SESSION_LOG
    try:
        return read_log(path.read_bytes())
    except OSError:
        return read_log(b"")


def session() -> bool:
    """Run Claude Code in the sandbox, told the API is at the proxy on this side, which holds the key. Says
    whether the session's log holds an init message."""
    key = os.environ.pop("ANTHROPIC_API_KEY", "")
    if not key or key != key.strip() or "\n" in key:
        raise AgentIssueError("ANTHROPIC_API_KEY isn't set to one line, so the agent can't be started.")
    log = session_dir() / SESSION_LOG
    # On this side, where the agent can't write: how the unit ended, for `pack`.
    note = session_dir() / ENDED_NOTE
    with agent_api.KeyProxy(key, (MODEL,), UPSTREAM) as proxy:
        try:
            ended = boxed(
                [CLAUDE, *flags()],
                cwd=work_dir(),
                env=session_env(proxy.address),
                limit=SESSION_LIMIT_SECONDS,
                stdin=PROMPT.encode(),
                out_file=log,
                out_max=SESSION_LOG_MAX_BYTES,
            )
        except Exception:
            # Failing on this side isn't the time limit: with this note `pack` says an error, whatever the
            # log holds. An interrupt, which is how GitHub ends a step at its limit, isn't caught and
            # leaves no note.
            note.write_text(NOTED_FAULT)
            raise
        finally:
            for line in proxy.lines:
                print(quoted(line, "proxy"))
    del key
    note.write_text(NOTED_LIMIT if ended.ran_out else NOTED_RETURNED)
    shown("Claude Code", ended)
    found = session_log()
    # The number is formatted here, so nothing of the log's is printed.
    cost = session_cost(found.results)
    print(
        "Claude Code's log gives no cost for the session that can be read."
        if cost is None
        else f"Claude Code reports the session cost {cost:.2f} US dollars."
    )
    if not found.inits:
        print("The session's log holds no init message, so the agent never started.", file=sys.stderr)
        print(quoted(said(ended.err), "claude"), file=sys.stderr)
        return False
    print(f"The session wrote {found.count} messages to {log}.")
    return True


# --- pack ------------------------------------------------------------------------------------------


def session_of(log: SessionLog) -> dict[str, Any] | None:
    """What `push` checks of the session's init message, or None when there is no session to read: no
    init message and no result, whatever else the log holds, so a session that never started is never
    handed on shaped as a refusal."""
    if not log.inits and not log.results:
        return None
    if len(log.inits) != 1:
        return dict(NO_ONE_INIT)
    return {field: log.inits[0].get(field) for field in SESSION_FIELDS}


def commits_since(sha: str) -> int:
    counted = said(
        succeeded(boxed([*agent_git(), "rev-list", "--count", f"{sha}..HEAD"]), "git rev-list").out
    )
    counted = counted.strip()
    if not (counted.isascii() and counted.isdigit()):
        raise AgentIssueError("git rev-list --count gave something that isn't a count.")
    return int(counted)


def never_started(log: SessionLog) -> str | None:
    """Why the agent can't have worked, when an earlier step failed before it could: no commit to start
    from, no user `agent`, no clone, or a log with no session to read. None when there is work to look
    at."""
    if not SHA.fullmatch(os.environ.get("SHA", "")):
        return "There is no commit to start from, because choosing the branch failed."
    if run([ID, "-u", AGENT], ok=None).returncode != 0:
        return f"There is no user {AGENT}, because the check failed or didn't run."
    if boxed([TEST, "-d", f"{work_dir()}/.git"]).status != 0:
        return "There is no clone, because cloning failed or didn't run."
    if session_of(log) is None:
        return "The session's log holds neither an init message nor a result, so Claude Code never started."
    return None


def how_it_ended(log: SessionLog, note: str | None) -> str:
    """How a session that started ended, for `push`: `error` when running its unit failed on this side,
    whatever the log holds, since the log is the agent's to write and the note isn't; `reported` with one
    init message and a last result that is a success carrying a report; `limit` when its unit ran out of
    time, or there is no note because the step was ended before it could say; `error` otherwise."""
    if note == NOTED_FAULT:
        return ERROR
    last = log.results[-1] if log.results else {}
    if (
        len(log.inits) == 1
        and last.get("subtype") == "success"
        and last.get("is_error") is not True
        and log.report is not None
    ):
        return REPORTED
    if note is None or note == NOTED_LIMIT:
        return LIMIT
    return ERROR


def ended_note() -> str | None:
    try:
        return (agent_issue.runner_temp() / SESSION_DIR / ENDED_NOTE).read_text().strip()
    except FileNotFoundError:
        return None


def end_whats_left() -> None:
    """Stop every unit of the agent's still running, as one that outlived its step would be, and wait for
    the agent's last process to go. Raises if one is still alive at `PACK_WAIT_SECONDS`."""
    listed = run([SYSTEMCTL, "list-units", "--all", "--plain", "--no-legend", "--full", "agent-fix-*"])
    names = [fields[0] for fields in (line.split() for line in listed.stdout.splitlines()) if fields]
    units = [name for name in names if UNIT_NAME.fullmatch(name)]
    for name in units:
        stop(name)
    if units:
        print(f"Stopped {agent_issue.counted(len(units), 'unit')} of the agent's left running.")
    if run([ID, "-u", AGENT], ok=None).returncode != 0:
        return
    until = time.monotonic() + PACK_WAIT_SECONDS
    while left := agents_processes():
        if time.monotonic() >= until:
            raise SandboxError(
                f"{len(left)} of the agent's processes are still alive after its units were stopped, so "
                "nothing is packed."
            )
        time.sleep(0.5)


def pack() -> None:
    """End whatever of the agent's is still running, then record the report, how the session ended and
    its set-up, and bundle what the agent committed, for `push`.

    The record is `{"report", "session", "ended", "skills_run"}`. All four are null when the agent never
    started, which includes a log with no session to read, and none of `session`, `ended` and
    `skills_run` is null otherwise. A report is kept only when the session ended `reported`. The record
    is written last, so one is never there without the bundle it speaks of: when something of the
    agent's won't end, or its commits can't be counted or bundled, this raises and writes no record.
    """
    end_whats_left()
    out = agent_issue.runner_temp() / WORK_OUT
    out.mkdir(parents=True, exist_ok=True)
    record = out / REPORT_NAME
    log = session_log()
    if why := never_started(log):
        record.write_text(json.dumps(dict.fromkeys(RECORD_FIELDS)))
        print(f"{why} Nothing is packed but a record that the agent never started.")
        return
    sha = the_sha()
    session = session_of(log)
    assert session is not None, "a log with no session to read is an agent that never started"
    ended = how_it_ended(log, ended_note())
    report = log.report if ended == REPORTED else None
    print(f"The session ended: {ended}.")
    count = commits_since(sha) if log.inits else 0
    if count:
        bundle = f"{AGENT_HOME}/{BUNDLE_NAME}"
        succeeded(
            boxed(
                [*agent_git(), "bundle", "create", "--quiet", bundle, f"{sha}..HEAD"],
                limit=BUNDLE_LIMIT_SECONDS,
            ),
            "git bundle",
        )
        # One byte past the cap, so `push` sees a bundle too big and refuses it.
        cap = BUNDLE_MAX_BYTES + 1
        read = succeeded(
            boxed(
                [HEAD, "-c", str(cap), bundle],
                limit=BUNDLE_LIMIT_SECONDS,
                out_file=out / BUNDLE_NAME,
                out_max=cap,
            ),
            "head",
        )
        print(
            f"Read {(out / BUNDLE_NAME).stat().st_size:,} bytes of the bundle{' (cut)' if read.cut else ''}."
        )
    ran = log.skills_run
    print(f"Of the two skills, the session's log shows {listed(ran) or 'neither'} ran.")
    record.write_text(json.dumps(dict(zip(RECORD_FIELDS, (report, session, ended, ran), strict=True))))
    print(f"Packed {agent_issue.counted(count, 'commit')} and the agent's report.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the fix run's agent in sandboxes systemd makes.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tools", help="put uv, node, pnpm and Claude Code in /opt/agent-tools, owned by root")
    commands.add_parser("check", help="make the user agent and check the sandbox with the probe")
    commands.add_parser("clone", help="clone the repository at SHA into the agent's home, as the agent")
    commands.add_parser("install", help="install the suites' packages as the agent")
    commands.add_parser("session", help="run Claude Code in the sandbox, with the key in a proxy")
    commands.add_parser("pack", help="record the agent's report and bundle its commits since SHA")
    args = parser.parse_args(argv)
    try:
        if args.command == "session":
            return 0 if session() else 1
        {"tools": tools, "check": check, "clone": clone, "install": install, "pack": pack}[args.command]()
    except AgentIssueError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
