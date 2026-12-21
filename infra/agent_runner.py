#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Run the fix run's agent in sandboxes systemd makes, with the API key kept on the runner's side.

    python3 infra/agent_runner.py tools
    python3 infra/agent_runner.py clone
    python3 infra/agent_runner.py install
    python3 infra/agent_runner.py session
    python3 infra/agent_runner.py pack

`.github/workflows/agent-fix.yml` runs these in turn, around `infra/agent_fix.py`'s
`branch` and `brief`, with `infra/agent_check.py check` between `tools` and `clone`.
`docs/architecture/issue-agent.md` says what each does and why. What the agent is told and
what its work is held to, the prompt among it, is in `infra/agent_rules.py`. The check of
the sandbox is in `infra/agent_check.py`.

- `tools` puts `uv`, `node`, pnpm, Claude Code, the open network's resolver settings, Smokescreen,
  the fetcher's front and the agent's `web-fetch` in `/opt/agent-tools`, owned by root, and checks the
  versions of pnpm and Claude Code.
- `clone` has the agent clone the repository at `SHA` into its home, with no token.
- `install` runs the suites' installs as the agent.
- `session` holds the key in a proxy on this side, starts the fetcher beside it, and runs
  Claude Code in the sandbox, told the API is at the proxy and the fetcher's front is at
  its own address, with its log written on this side, the time each of its lines arrived
  noted beside it, and what it fetched written there once the fetcher has stopped.
- `pack` stops whatever of the agent's is still running, records the report, how the
  session ended, its set-up, where its time went, as `infra/agent_time.py` reads it, and
  what it fetched, and bundles the commits since `SHA`, for `push`.

This file holds the job's commands. The units and the fetcher's services are in
`infra/agent_sandbox.py` beside it, which this imports and which never imports this.
Every command of the agent's is a transient systemd unit that `agent_sandbox.boxed` starts
with `sudo systemd-run`: the machine read-only but the agent's home, no privilege to gain,
and a network that is either the internet without this machine or this machine alone.
What goes into the agent's home goes on a unit's standard input, and what comes out comes
on its standard output. This side never opens a path in the agent's home, never signals a
process it started through `sudo`, and starts every process through `agent_sandbox.start`,
with its output captured. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# The copies beside this file are the ones imported, whatever the working folder holds.
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agent_api
import agent_fetch
import agent_issue
import agent_sandbox
import agent_time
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
    SKILLS,
    listed,
    session_cost,
    skills_fault,
    skills_ran,
)

# The paths and the names no test replaces. What a test changes or replaces, `start` and `AGENT_HOME`
# among it, is read through `agent_sandbox` at each use.
from agent_sandbox import (
    AGENT,
    CHMOD,
    CHOWN,
    CLAUDE,
    CURL,
    ENV,
    FETCH_SCRIPT,
    GIT,
    HEAD,
    ID,
    INSTALL,
    PNPM,
    PYTHON,
    RESOLVER_FILE,
    SMOKESCREEN,
    SUDO,
    SYSTEMCTL,
    TEST,
    TOOLS_BIN,
    TOOLS_DIR,
    UNIT_NAME,
    UV,
    WEB_FETCH,
    SandboxError,
    quoted,
    said,
)

# --- the tools, the clone and the record ----------------------------------------------------------

# The open network's resolver settings, which `tools` writes to `agent_sandbox.RESOLVER_FILE`.
RESOLVER = "nameserver 1.1.1.1\nnameserver 8.8.8.8\noptions timeout:2 attempts:2\n"
# Claude Code's version is the one the look run's action installs. pnpm's is CI's.
CLAUDE_CODE_VERSION = "2.1.337"
PNPM_VERSION = "12.16.1"
CLAUDE_CODE_PACKAGE = "@anthropic-ai/claude-code"
# Stripe's Smokescreen, the fetcher's proxy: the release the spike ran on GitHub's runner, pinned by the
# SHA-256 of its archive. Where it listens is `agent_sandbox.SMOKESCREEN_ADDRESS`.
SMOKESCREEN_VERSION = "1.0.1"
SMOKESCREEN_SHA256 = "6021eda5f2c95e37c7fc1966debccf3714f8740e2784ed9e9d0087b21a0ccf06"
SMOKESCREEN_RELEASE = f"smokescreen_v{SMOKESCREEN_VERSION}_linux_amd64"
SMOKESCREEN_URL = (
    f"https://github.com/stripe/smokescreen/releases/download/v{SMOKESCREEN_VERSION}/"
    f"{SMOKESCREEN_RELEASE}.tar.gz"
)
# The binary's name in the archive, which holds a folder with a licence and a readme beside it.
SMOKESCREEN_MEMBER = f"{SMOKESCREEN_RELEASE}/smokescreen"
# The agent's command that asks the fetcher's front for a page.
WEB_FETCH_SCRIPT = f'#!/bin/sh\nexec {PYTHON} -I {FETCH_SCRIPT} get "$@"\n'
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
# `skills_run` is which of the two skills the log shows ran, `time` where the session's time went, from
# `agent_time.py`, and `fetched` the fetcher's records of what the session fetched.
RECORD_FIELDS = ("report", "session", "ended", "skills_run", "time", "fetched")
REPORTED, LIMIT, ERROR = "reported", "limit", "error"
ENDINGS = (REPORTED, LIMIT, ERROR)
WORK_OUT = "agent-fix-out"
BUNDLE_NAME = "work.bundle"
REPORT_NAME = "report.json"
BUNDLE_MAX_BYTES = 20 * 1024 * 1024
SESSION_LOG_MAX_BYTES = 256 * 1024 * 1024
# One unit's limit in the clone step and in the install step. A test adds up each step's units and
# checks they fit the step's limit in the workflow with a minute to spare, so a unit that hangs is ended
# here and said to have run out of time. On GitHub's runner the clone takes two seconds and the three
# installs under ten between them.
CLONE_LIMIT_SECONDS = 180
INSTALL_LIMIT_SECONDS = 240
# Bundling the agent's commits and reading the bundle back, which can be 20 MiB.
BUNDLE_LIMIT_SECONDS = 120
# How long `pack` waits, once it has stopped the units left running, for the agent's last process to go.
PACK_WAIT_SECONDS = 30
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


# The session's turns, in step with its time: the first build of a plan wrote 104 messages in 21 minutes.
# A session out of turns ends in an error with no handoff, since the agent isn't told of the cap.
SESSION_TURNS = 400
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


def session_env(address: str, front: str | None = None) -> tuple[tuple[str, str], ...]:
    """A session's names: the proxy's address, the fetcher's front's when there is one, which the agent's
    `web-fetch` reads, and `SESSION_ENVIRONMENT`, and nothing else. The check's probe has no fetcher."""
    fetcher = () if front is None else ((agent_fetch.FRONT_VARIABLE, front),)
    return (("ANTHROPIC_BASE_URL", address), *fetcher, *SESSION_ENVIRONMENT)


def github_remote(repo: str) -> str:
    """The address of the repository on GitHub, which the agent clones and `push` pushes to."""
    return f"https://github.com/{repo}.git"


def work_dir() -> str:
    return f"{agent_sandbox.AGENT_HOME}/work"


# --- tools -----------------------------------------------------------------------------------------


def tools_commands(
    uv: str, node: str, npm: str, resolver: str, smokescreen: str, web_fetch: str
) -> list[tuple[list[str], str | None]]:
    """Put the tools, the open network's resolver settings from the file `resolver`, Smokescreen's binary
    from `smokescreen`, the front beside this file and the agent's command from `web_fetch`, where the
    agent can read them and only root can change them: each command, and the folder it runs in.

    npm runs with `--ignore-scripts`. Claude Code's and pnpm's packages each need their own install
    script, which puts the native binary over a placeholder, so those two are run by name and no other.
    pnpm's runs in its package's folder.
    """
    modules = f"{TOOLS_DIR}/lib/node_modules"
    path = f"PATH={TOOLS_BIN}:/usr/bin:/bin"
    owned = ["-o", "root", "-g", "root", "-m", "0755"]
    readable = ["-o", "root", "-g", "root", "-m", "0644"]
    return [
        ([SUDO, INSTALL, "-d", *owned, TOOLS_DIR, TOOLS_BIN, f"{TOOLS_DIR}/lib"], None),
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
        ([SUDO, INSTALL, *readable, resolver, RESOLVER_FILE], None),
        ([SUDO, INSTALL, *owned, smokescreen, SMOKESCREEN], None),
        ([SUDO, INSTALL, *readable, str(HERE / "agent_fetch.py"), FETCH_SCRIPT], None),
        ([SUDO, INSTALL, *owned, web_fetch, WEB_FETCH], None),
        ([SUDO, CHOWN, "-R", "root:root", TOOLS_DIR], None),
        ([SUDO, CHMOD, "-R", "go-w", TOOLS_DIR], None),
    ]


def smokescreen_from(folder: Path) -> Path:
    """Download Smokescreen's release into `folder` and write its binary there, once the archive's SHA-256
    is the one this file holds. The binary's bytes alone leave the archive, read from the one regular file
    named `SMOKESCREEN_MEMBER`: nothing is unpacked, so no path or link the archive names is followed."""
    archive = folder / "smokescreen.tar.gz"
    agent_sandbox.run(
        [
            CURL,
            # First, so curl reads no settings file of the runner's.
            "--disable",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--max-time",
            "120",
            "--output",
            str(archive),
            SMOKESCREEN_URL,
        ]
    )
    packed = archive.read_bytes()
    digest = hashlib.sha256(packed).hexdigest()
    if digest != SMOKESCREEN_SHA256:
        raise SandboxError(
            f"Smokescreen's archive has the SHA-256 {digest}, not {SMOKESCREEN_SHA256}, so it isn't installed."
        )
    # Opened from the bytes the digest was taken of, not from the file again.
    with tarfile.open(fileobj=io.BytesIO(packed), mode="r:gz") as release:
        try:
            member = release.getmember(SMOKESCREEN_MEMBER)
        except KeyError:
            member = None
        held = release.extractfile(member) if member is not None and member.isreg() else None
        if held is None:
            raise SandboxError(
                f"Smokescreen's archive doesn't hold one regular file named {SMOKESCREEN_MEMBER}, so it "
                "isn't installed."
            )
        binary = folder / "smokescreen"
        binary.write_bytes(held.read())
    return binary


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
    temp = agent_issue.runner_temp()
    resolver = temp / "agent-resolv.conf"
    resolver.write_text(RESOLVER)
    web_fetch = temp / "agent-web-fetch"
    web_fetch.write_text(WEB_FETCH_SCRIPT)
    download = temp / "agent-smokescreen"
    download.mkdir(exist_ok=True)
    smokescreen = smokescreen_from(download)
    for argv, cwd in tools_commands(
        found("uv"), found("node"), found("npm"), str(resolver), str(smokescreen), str(web_fetch)
    ):
        agent_sandbox.run(argv, cwd=cwd)
    for program, want in ((PNPM, PNPM_VERSION), (CLAUDE, f"{CLAUDE_CODE_VERSION} (Claude Code)")):
        if not version_holds(agent_sandbox.run([program, "--version"], ok=None), want):
            raise AgentIssueError(f"{program} --version didn't exit 0 with {want!r} as its first line.")
    print(
        f"Installed uv, node, pnpm {PNPM_VERSION}, Claude Code {CLAUDE_CODE_VERSION}, the open network's "
        f"resolver settings, Smokescreen {SMOKESCREEN_VERSION}, the fetcher's front and web-fetch in {TOOLS_DIR}."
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
    head = said(
        agent_sandbox.succeeded(agent_sandbox.boxed([*agent_git(), "rev-parse", "HEAD"]), "git rev-parse").out
    ).strip()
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
        agent_sandbox.succeeded(agent_sandbox.boxed(argv, network="open", limit=CLONE_LIMIT_SECONDS), what)
    found = agent_sandbox.succeeded(
        agent_sandbox.boxed([*agent_git(), "merge-base", MAIN_REF, sha]), "git merge-base"
    )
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
        agent_sandbox.succeeded(agent_sandbox.boxed([*agent_git(), *args]), f"git {args[0]}")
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
    differing = agent_sandbox.succeeded(
        agent_sandbox.boxed(
            [*agent_git(), "diff", "--name-only", "-z", "--no-renames", "HEAD", sha, "--", *specs]
        ),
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
    if agent_sandbox.boxed([*agent_git(), "merge-base", "--is-ancestor", "HEAD", MAIN_REF]).status != 0:
        raise AgentIssueError("The agent's clone isn't at a commit of main's, so nothing is installed.")
    if changed := changed_inputs(sha):
        raise AgentIssueError(
            f"The branch changed {listed(changed)} since it left main. The installs run in "
            "main's tree, so the session's packages wouldn't be the ones the branch asks for, and "
            "nothing is installed. Land the change on main and merge main into the branch, or delete "
            "the branch, then add the label again."
        )
    for argv, cwd in install_commands():
        agent_sandbox.succeeded(
            agent_sandbox.boxed(argv, network="open", cwd=cwd, limit=INSTALL_LIMIT_SECONDS),
            f"{Path(argv[0]).name} {argv[1]}",
        )
    pyright = agent_sandbox.boxed(
        [UV, "run", "pyright", "--version"],
        network="open",
        cwd=f"{work_dir()}/backend",
        limit=INSTALL_LIMIT_SECONDS,
    )
    agent_sandbox.shown("uv run pyright --version", pyright)
    print(quoted(said(pyright.out), "pyright"))
    agent_sandbox.succeeded(
        agent_sandbox.boxed([*agent_git(), "checkout", "--quiet", "-b", WORK_BRANCH, sha]), "git checkout"
    )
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
    """Run Claude Code in the sandbox, told the API is at the proxy on this side, which holds the key, and
    the fetcher's front is beside it. Says whether the session's log holds an init message.

    A proxy or a fetcher that can't start starts no session. A fetcher that ends during the session leaves
    it running, and the agent's `web-fetch` then fails with its own line."""
    key = os.environ.pop("ANTHROPIC_API_KEY", "")
    if not key or key != key.strip() or "\n" in key:
        raise AgentIssueError("ANTHROPIC_API_KEY isn't set to one line, so the agent can't be started.")
    log = session_dir() / SESSION_LOG
    # On this side, where the agent can't write: how the unit ended, when each line of the log came, and
    # what the session fetched, for `pack`.
    note = session_dir() / ENDED_NOTE
    arrived: list[float] = []
    fetcher = agent_sandbox.Fetcher()
    try:
        with agent_api.KeyProxy(key, (MODEL,), UPSTREAM) as proxy, fetcher:
            began = time.monotonic()
            try:
                ended = agent_sandbox.boxed(
                    [CLAUDE, *flags()],
                    cwd=work_dir(),
                    env=session_env(proxy.address, fetcher.address),
                    limit=agent_sandbox.SESSION_LIMIT_SECONDS,
                    stdin=PROMPT.encode(),
                    out_file=log,
                    out_max=SESSION_LOG_MAX_BYTES,
                    arrived=arrived,
                )
                note.write_text(NOTED_LIMIT if ended.ran_out else NOTED_RETURNED)
            except Exception:
                # Failing on this side isn't the time limit: with this note `pack` says an error, whatever
                # the log holds. An interrupt, which is how GitHub ends a step at its limit, isn't caught
                # and leaves no note.
                note.write_text(NOTED_FAULT)
                raise
            finally:
                # The note is written and the proxy's lines are out before the times, which are written
                # whatever ended the session, an interrupt among them, and never in its place. A copy, since
                # a thread still reading the log could add to it.
                for line in proxy.lines:
                    print(quoted(line, "proxy"))
                try:
                    agent_time.write_times(
                        session_dir() / agent_time.TIMES_NAME, began, list(arrived), time.monotonic()
                    )
                except Exception:
                    print("The times of the session's lines couldn't be written.")
            # How the session went, before the fetcher is stopped, so a fault in stopping it, which fails
            # the step, comes after these lines.
            agent_sandbox.shown("Claude Code", ended)
            found = session_log()
            # The number is formatted here, so nothing of the log's is printed.
            cost = session_cost(found.results)
            print(
                "Claude Code's log gives no cost for the session that can be read."
                if cost is None
                else f"Claude Code reports the session cost {cost:.2f} US dollars."
            )
    finally:
        # Once the fetcher has stopped, so a fetch still running when the session ended is in it, and
        # never in the place of what ended the session. Stopping the fetcher can take half a minute, and
        # GitHub's runner follows the interrupt that cancels a step with a kill a few seconds later, so a
        # cancelled step can end before this, and `pack` doesn't run then either. Only a fetcher that
        # started.
        if fetcher.port is not None:
            try:
                agent_sandbox.write_fetched(session_dir() / agent_sandbox.FETCHED_NAME, fetcher.records)
            except Exception:
                print("The record of what the session fetched couldn't be written.")
    del key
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
        agent_sandbox.succeeded(
            agent_sandbox.boxed([*agent_git(), "rev-list", "--count", f"{sha}..HEAD"]), "git rev-list"
        ).out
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
    if agent_sandbox.run([ID, "-u", AGENT], ok=None).returncode != 0:
        return f"There is no user {AGENT}, because the check failed or didn't run."
    if agent_sandbox.boxed([TEST, "-d", f"{work_dir()}/.git"]).status != 0:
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
    listed = agent_sandbox.run(
        [SYSTEMCTL, "list-units", "--all", "--plain", "--no-legend", "--full", "agent-fix-*"]
    )
    names = [fields[0] for fields in (line.split() for line in listed.stdout.splitlines()) if fields]
    units = [name for name in names if UNIT_NAME.fullmatch(name)]
    for name in units:
        agent_sandbox.stop(name)
    if units:
        print(f"Stopped {agent_issue.counted(len(units), 'unit')} of the agent's left running.")
    if agent_sandbox.run([ID, "-u", AGENT], ok=None).returncode != 0:
        return
    until = time.monotonic() + PACK_WAIT_SECONDS
    while left := agent_sandbox.agents_processes():
        if time.monotonic() >= until:
            raise SandboxError(
                f"{len(left)} of the agent's processes are still alive after its units were stopped, so "
                "nothing is packed."
            )
        time.sleep(0.5)


def time_spent(log: SessionLog) -> dict[str, Any] | None:
    """Where the session's time went, from its log, the times its step noted and the turns `log`'s last
    result gives, printed for the step's log. None, said so, when there are no times or anything about
    them fails: no fault here costs the work its record."""
    try:
        folder = agent_issue.runner_temp() / SESSION_DIR
        times = agent_time.read_times(folder / agent_time.TIMES_NAME)
        if times is None:
            print("There is no record of when the session's lines arrived, so none of its time.")
            return None
        try:
            data = (folder / SESSION_LOG).read_bytes()
        except OSError:
            data = b""
        spent = agent_time.summary(data, *times, agent_time.turns_of(log.results))
        if not agent_time.fits(spent):
            raise ValueError("the summary doesn't fit")
        lines = agent_time.shown(spent)
    except Exception:
        # The fault's own words could hold the session's text, so none of them are printed.
        print("The session's time couldn't be made into a record, so none of it is recorded.")
        return None
    for line in lines:
        print(line)
    return spent


def fetched() -> list[dict[str, Any]] | None:
    """What the session fetched, as its step wrote it once the fetcher had stopped, with its size printed
    for the step's log in numbers alone. None, said in one line, when there is no record that
    `agent_sandbox.fetched_fits` or anything about it fails: no fault here costs the work its record."""
    try:
        found = agent_sandbox.read_fetched(
            agent_issue.runner_temp() / SESSION_DIR / agent_sandbox.FETCHED_NAME
        )
        if found is None:
            raise ValueError("no record that fits")
        sizes = (len(found), agent_fetch.fetches_of(found), len(agent_fetch.hosts_of(found)))
    except Exception:
        # The fault's own words could hold a stranger's text, so none of them are printed.
        print("The record of what the session fetched couldn't be read, so none of it is recorded.")
        return None
    requests, fetches, hosts = sizes
    if not requests:
        print("The fetcher's record holds no request.")
    else:
        print(
            f"The fetcher's record holds {agent_issue.counted(requests, 'request')}, for {fetches} "
            f"fetch{'' if fetches == 1 else 'es'}, with {agent_issue.counted(hosts, 'host')} a site answered "
            "from."
        )
    return found


def pack() -> None:
    """End whatever of the agent's is still running, then record the report, how the session ended and
    its set-up, and bundle what the agent committed, for `push`.

    The record is `{"report", "session", "ended", "skills_run", "time", "fetched"}`. All six are null when
    the agent never started, which includes a log with no session to read, and none of `session`, `ended`
    and `skills_run` is null otherwise. `time` is null too when the session's step left no times that can
    be read, and `fetched` when it left no record of what it fetched that can be read. A report is kept
    only when the session ended `reported`. The record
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
        bundle = f"{agent_sandbox.AGENT_HOME}/{BUNDLE_NAME}"
        agent_sandbox.succeeded(
            agent_sandbox.boxed(
                [*agent_git(), "bundle", "create", "--quiet", bundle, f"{sha}..HEAD"],
                limit=BUNDLE_LIMIT_SECONDS,
            ),
            "git bundle",
        )
        # One byte past the cap, so `push` sees a bundle too big and refuses it.
        cap = BUNDLE_MAX_BYTES + 1
        read = agent_sandbox.succeeded(
            agent_sandbox.boxed(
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
    spent = time_spent(log)
    read = fetched()
    parts = (report, session, ended, ran, spent, read)
    record.write_text(json.dumps(dict(zip(RECORD_FIELDS, parts, strict=True))))
    print(f"Packed {agent_issue.counted(count, 'commit')} and the agent's report.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the fix run's agent in sandboxes systemd makes.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tools", help="put uv, node, pnpm and Claude Code in /opt/agent-tools, owned by root")
    commands.add_parser("clone", help="clone the repository at SHA into the agent's home, as the agent")
    commands.add_parser("install", help="install the suites' packages as the agent")
    commands.add_parser("session", help="run Claude Code in the sandbox, with the key in a proxy")
    commands.add_parser("pack", help="record the agent's report and bundle its commits since SHA")
    args = parser.parse_args(argv)
    try:
        if args.command == "session":
            return 0 if session() else 1
        {"tools": tools, "clone": clone, "install": install, "pack": pack}[args.command]()
    except AgentIssueError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
