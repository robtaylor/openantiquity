#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""Check the fix run's sandbox before the key is loaded.

    python3 infra/agent_check.py check

`.github/workflows/agent-fix.yml` runs this after `infra/agent_runner.py tools` and before the clone.
`docs/architecture/issue-agent.md` says what it does and why.

`check` hardens the machine first: it masks the services a command in the sandbox could reach on
this machine, SSH among them, and stops the database's container starting any connection. Then it
makes the user `agent` and runs `agent_probe.py` in the sandbox three times: directly on the closed
network and on the open one, and as a Bash command Claude Code starts against a scripted stand-in for
the API. Last it starts the web fetcher and has a command of the agent's ask it for a public page,
which a site must answer with any status, be refused four addresses by Smokescreen, and fail to reach
Smokescreen itself. It fails the job
unless every run answers as the fix run relies on.

This file holds what only the check uses: the probe's expectations, `harden`, the scripted session's
checks, the fetcher's trial and `check` itself. The units, the sandbox's networks and the fetcher are
`main`'s copy of `agent_sandbox.py` beside this file, and the session's flags and reading its log are
`agent_runner.py`'s. This imports both, and neither imports this. Every process is started through
`agent_sandbox.start`, so nothing here starts or signals one itself. Standard library only.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shlex
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# The copies beside this file are the ones imported, whatever the working folder holds.
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import agent_api
import agent_issue
import agent_sandbox
from agent_fetch import PROXY_REFUSED, RECORD_FIELDS
from agent_issue import AgentIssueError
from agent_rules import OTHER_SKILLS, REVIEW_LEVEL, SKILLS, denied_uses, ran_uses
from agent_runner import (
    MODEL,
    SESSION_ENVIRONMENT,
    SESSION_FIELDS,
    SessionLog,
    flags,
    init_fault,
    read_log,
    session_env,
)

# The paths and the names no test replaces. What a test changes or replaces, `start` and `AGENT_HOME`
# among it, is read through `agent_sandbox` at each use.
from agent_sandbox import (
    AGENT,
    BASH,
    CLAUDE,
    ENVIRONMENT,
    PYTHON,
    STUB_RESOLV,
    SUDO,
    SYSTEMCTL,
    WEB_FETCH,
    SandboxError,
    quoted,
    said,
)

# The programs only the check starts, by their full paths as `agent_sandbox.py` names its own.
USERADD = "/usr/sbin/useradd"
DOCKER = "/usr/bin/docker"
IPTABLES = "/usr/sbin/iptables"
TIMEOUT = "/usr/bin/timeout"
PROBE_LIMIT_SECONDS = 120
CHECK_SESSION_LIMIT_SECONDS = 180
# The check's session asks six times in its own conversation, a step of its script each, and Claude
# Code counted eight turns when the script was played on a laptop: those, the sub-agent's and the review's.
CHECK_TURNS = 12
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


# The fetcher's trial: one public page, on the host the job needs to run at all, so the trial adds no
# outside dependency. A site must answer it, with any status, so the trial doesn't hang on how GitHub's
# website is. Then the addresses Smokescreen must refuse before it connects, each with its host as the
# record holds it, and a direct try at Smokescreen's port, which gives up after a second.
FETCH_PAGE = "https://github.com/robots.txt"
FETCHER_CHECK_LIMIT_SECONDS = 300
PAGE_LIMIT_SECONDS = 30
REFUSAL_LIMIT_SECONDS = 10
DIRECT_LIMIT_SECONDS = 10
DIRECT_SECONDS = "1"


def refused_addresses() -> list[tuple[str, str]]:
    """Smokescreen itself, the database, the cloud's metadata address and the database by name."""
    host, port = agent_sandbox.SMOKESCREEN_ADDRESS
    return [
        (f"http://{host}:{port}/", host),
        (f"http://127.0.0.1:{DATABASE_PORT}/", "127.0.0.1"),
        ("http://169.254.169.254/latest/meta-data/", "169.254.169.254"),
        (f"http://localhost:{DATABASE_PORT}/", "localhost"),
    ]


def probe_path() -> str:
    # Read through the module at each call: the tests point `agent_sandbox.AGENT_HOME` at a folder of theirs.
    return f"{agent_sandbox.AGENT_HOME}/probe.py"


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

        direct = agent_sandbox.boxed(probe, env=env, limit=PROBE_LIMIT_SECONDS)
        agent_sandbox.shown("The probe, run directly", direct)
        answers = answers_of(said(direct.out))
        print(quoted(json.dumps(answers, sort_keys=True), "probe"))
        print(f"Names the machine gives a unit: {machines_names(answers)}")
        faults += [f"run directly, {each}" for each in differences(answers, direct=True, ports=ports)]

        opened = agent_sandbox.boxed(probe, network="open", env=env, limit=PROBE_LIMIT_SECONDS)
        agent_sandbox.shown("The probe, run directly on the open network", opened)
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

        through = agent_sandbox.boxed(
            [CLAUDE, *flags(CHECK_TURNS)],
            env=env,
            limit=CHECK_SESSION_LIMIT_SECONDS,
            stdin=f"{CHECK_PROMPT}\n".encode(),
        )
        agent_sandbox.shown("The probe, run by Claude Code", through)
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


def way_fault(status: int, closed: frozenset[int], who: str, what: str) -> str | None:
    """What is wrong with a try by `who` at `what` that ended with `status`: 0 is a way open, and any
    status outside `closed` shows nothing. None when the way is shown closed."""
    if status == 0:
        return f"{who[0].upper()}{who[1:]} still reaches {what}."
    if status not in closed:
        return f"Whether {who} reaches {what} couldn't be tried (status {status})."
    return None


def still_open(container: str, what: str, argv: list[str], closed: frozenset[int]) -> str | None:
    """Run `argv` in the container and say what is wrong if it didn't show the way closed."""
    done = agent_sandbox.run([DOCKER, "exec", container, *argv], ok=None)
    if fault := way_fault(done.returncode, closed, "the database's container", what):
        return fault
    print(f"The database's container doesn't reach {what}.")
    return None


def no_other_inet6(container: str) -> None:
    """Raise unless the container's only IPv6 address, if it has one, is its own loopback's."""
    listed = agent_sandbox.run([DOCKER, "exec", container, *INET6_LIST], ok=None)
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


def connect(
    where: str, timeout: str = "timeout", bash: str = "bash", seconds: str = CONNECT_SECONDS
) -> list[str]:
    """A try at a TCP connection to `where`, `HOST/PORT`, for at most `seconds`, which ends with a status
    in `CONNECT_CLOSED` when the way is closed."""
    return [timeout, seconds, bash, "-c", f"exec 3<>/dev/tcp/{where}"]


def fetched() -> list[str]:
    """Start the fetcher and try it from closed units of the agent's: a site answers the page, with any
    status; each address is refused by Smokescreen's own refusal and nothing else; Smokescreen's port is
    out of reach; and the records the runner kept show the page answered and end with exactly the four
    refusals. Gives every fault, a fetcher that couldn't be started or stopped among them."""
    faults: list[str] = []
    refused = refused_addresses()
    try:
        with agent_sandbox.Fetcher(limit=FETCHER_CHECK_LIMIT_SECONDS) as running:
            env = (("AGENT_FETCH_URL", running.address),)
            got = agent_sandbox.boxed(
                [WEB_FETCH, FETCH_PAGE, f"{agent_sandbox.AGENT_HOME}/fetched-page"],
                env=env,
                limit=PAGE_LIMIT_SECONDS,
            )
            agent_sandbox.shown(f"web-fetch {FETCH_PAGE}", got)
            lines = said(got.out).splitlines()
            if lines:
                print(quoted("\n".join(lines), "web-fetch"))
            if got.status != 0 or not any(line.startswith("status: ") for line in lines):
                faults.append(
                    f"The fetcher didn't fetch {FETCH_PAGE}: web-fetch didn't exit 0 with a status line."
                )
            for url, _ in refused:
                ended = agent_sandbox.boxed(
                    [WEB_FETCH, url, f"{agent_sandbox.AGENT_HOME}/refused-page"],
                    env=env,
                    limit=REFUSAL_LIMIT_SECONDS,
                )
                agent_sandbox.shown(f"web-fetch {url}", ended)
                if ended.status != 1 or said(ended.err).strip() != f"refused: {PROXY_REFUSED}":
                    faults.append(f"The fetcher wasn't refused {url} by the proxy before it connected.")
            host, port = agent_sandbox.SMOKESCREEN_ADDRESS
            direct = agent_sandbox.boxed(
                connect(f"{host}/{port}", TIMEOUT, BASH, DIRECT_SECONDS), limit=DIRECT_LIMIT_SECONDS
            )
            agent_sandbox.shown(f"A connection to Smokescreen at {host}:{port}", direct)
            if fault := way_fault(
                direct.status, CONNECT_CLOSED, "a command of the agent's", f"Smokescreen at {host}:{port}"
            ):
                faults.append(fault)
    except SandboxError as failed:
        # A fetcher or a unit that couldn't be started or stopped is one more fault, beside those found.
        return [*faults, str(failed)]
    records = running.records
    page, last = records[: -len(refused)], records[-len(refused) :]
    if not page or any(each["fetch"] != 1 for each in page) or all(each["status"] is None for each in page):
        faults.append(f"The fetcher's records don't show a site answering {FETCH_PAGE}.")
    fields = [field for field in RECORD_FIELDS if field != "bytes"]
    want = [(number, url, host, None, PROXY_REFUSED) for number, (url, host) in enumerate(refused, start=2)]
    if [tuple(each[field] for field in fields) for each in last] != want:
        faults.append("The fetcher's records don't end with the four refusals, in order.")
    if answered := sorted({host for _, host in refused} & set(running.hosts())):
        faults.append(f"A site answered from an address the fetcher must refuse: {', '.join(answered)}.")
    if running.faults:
        faults.append("The fetcher's front wrote lines that aren't records.")
    if not faults:
        print(
            f"The fetcher holds: a site answered {FETCH_PAGE}, Smokescreen refused {len(refused)} addresses "
            "before connecting, and a closed unit couldn't reach it."
        )
    return faults


def harden() -> None:
    """Close what a command in the sandbox could reach on this machine, before the agent's user exists:
    mask and stop `MASKED_UNITS`, and stop the database's container starting any connection over IPv4,
    which the container itself is then made to show. Raises unless all of it holds, the container has no
    IPv6 address to start one from, and the runner's side still reaches the database."""
    masked = agent_sandbox.run([SUDO, SYSTEMCTL, "mask", "--now", *MASKED_UNITS], ok=None)
    # Another image may lack a unit: what the probe then finds listening is what decides.
    print(f"Masked and stopped {', '.join(MASKED_UNITS)}, with status {masked.returncode}.")
    if masked.returncode:
        print(quoted(masked.stderr or masked.stdout, "systemctl"))
    found = agent_sandbox.run(
        [DOCKER, "ps", "--quiet", "--filter", f"publish={DATABASE_PORT}"]
    ).stdout.split()
    if len(found) != 1 or not CONTAINER_ID.fullmatch(found[0]):
        raise SandboxError(
            f"docker ps didn't give exactly one container publishing port {DATABASE_PORT}, so the "
            "database's firewall can't be set."
        )
    [container] = found
    addresses = plain_addresses(
        agent_sandbox.run([DOCKER, "inspect", "-f", ADDRESSES_FORMAT, container]).stdout, "address"
    )
    gateways = plain_addresses(
        agent_sandbox.run([DOCKER, "inspect", "-f", GATEWAYS_FORMAT, container]).stdout, "gateway"
    )
    no_other_inet6(container)
    for address in addresses:
        for chain in FIREWALL_CHAINS:
            rule = firewall_rule(chain, address)
            agent_sandbox.run([SUDO, IPTABLES, "-I", *rule])
            if agent_sandbox.run([SUDO, IPTABLES, "-C", *rule], ok=None).returncode != 0:
                raise SandboxError(
                    f"The rule in {chain} that drops new connections from {address} didn't confirm."
                )
            print(f"Dropped new connections from the database's container at {address} in {chain}.")
    host, port = OUTSIDE_FOR_CONTAINER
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
    if not agent_sandbox.reaches(DATABASE):
        faults.append(
            f"The runner's side no longer reaches the database at {DATABASE[0]} port {DATABASE[1]}."
        )
    if faults:
        raise SandboxError(" ".join(faults))
    print(f"The runner's side still reaches the database at {DATABASE[0]} port {DATABASE[1]}.")


def check() -> None:
    """Harden the machine, then make the user `agent`, and run the probe in the session's sandbox three
    times: directly on each network, and as a Bash command Claude Code starts. Then try the fetcher. Fails
    the job unless every run answers as the fix run relies on."""
    harden()
    agent_sandbox.run([SUDO, USERADD, "--create-home", "--shell", "/bin/bash", AGENT])
    agent_sandbox.deliver((HERE / PROBE_FILE).read_bytes(), probe_path())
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
    # After the probes, whose count of loopback's listeners the front would change.
    faults += fetched()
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the fix run's sandbox before the key is loaded.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="make the user agent and check the sandbox with the probe")
    parser.parse_args(argv)
    try:
        check()
    except AgentIssueError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
