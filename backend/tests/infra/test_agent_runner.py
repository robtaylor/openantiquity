"""`infra/agent_runner.py` runs the fix run's agent in transient systemd units, the key on the runner's side,
and `infra/agent_sandbox.py` beneath it holds the units and the fetcher's services.

This machine has no systemd, no user `agent` and no `sudo` a test may use, so the
scripts start every process through one function, `agent_sandbox.start`, and `local_machine` in
`support.py` puts a `LocalMachine` in its place. It runs each unit's command here,
as this user, in a temporary folder that stands in for the agent's home, and
answers `sudo`, `systemctl` and `pgrep` itself. Claude Code and the probe are
stand-ins too: `answers()` of the real probe never runs here.

What only GitHub's runner shows, that systemd makes the sandbox the properties
ask for, is checked there by `check` on every run.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import subprocess
import tarfile
import textwrap
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.infra.agent_fetch_support import Origin, ask, origins
from tests.infra.agent_runner_support import (
    PY,
    SHA,
    SLEEPER,
    agent_fetch,
    agent_issue,
    agent_runner,
    agent_sandbox,
    assert_starts_and_signals_no_other,
    early_reads,
    fetcher_fixture,
    home_fixture,
    imported_modules,
    machine_fixture,
    replaced_names,
    run,
    step_seconds,
    unit,
    units_seconds,
)
from tests.infra.support import (
    REPO_ROOT,
    WORKFLOWS_DIR,
    LocalMachine,
    assert_no_runner_commands,
)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return home_fixture(tmp_path)


@pytest.fixture
def machine(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalMachine]:
    yield from machine_fixture(home, tmp_path, monkeypatch)


# The one file that starts a process for the runner and the check.
SOURCE = (REPO_ROOT / "infra" / "agent_sandbox.py").read_text()
INFRA = REPO_ROOT / "infra"
# What each of the agent's scripts starts itself, by the function it is in and the callee as written:
# `agent_sandbox.start`, and what each other script started before the units moved there. A script
# missing here starts nothing itself.
OWN_STARTS = {
    "agent_sandbox.py": [("start", "subprocess.Popen")],
    "agent_fix.py": [("git", "subprocess.run")],
    "agent_issue.py": [("gh", "subprocess.run")],
    "agent_landed.py": [("python_script", "subprocess.run"), ("run", "subprocess.run")],
    "agent_probe.py": [("refused", "subprocess.run")],
}


def python(source: str) -> list[str]:
    """A unit's command that runs this Python here."""
    return [PY, "-c", textwrap.dedent(source)]


def properties(unit: Any) -> list[str]:
    return unit.properties


# --- a unit's command -----------------------------------------------------------------------------


def props(argv: list[str]) -> list[str]:
    return [argv[at + 1] for at, part in enumerate(argv) if part == "-p"]


def test_a_unit_is_started_by_root_as_the_agent_and_waited_for() -> None:
    argv = unit()
    assert argv[:7] == [
        "/usr/bin/sudo",
        "/usr/bin/systemd-run",
        "--pipe",
        "--wait",
        "--collect",
        "--quiet",
        "--unit=agent-fix-1-1",
    ]
    assert "--uid=agent" in argv
    assert "--gid=agent" in argv
    assert "--working-directory=/home/agent" in argv
    assert argv[argv.index("--") :] == ["--", "/usr/bin/true", "x"]
    assert "RuntimeMaxSec=60" in props(argv)


def test_the_two_networks_differ_only_in_their_network_properties() -> None:
    open_, closed = props(unit("open")), props(unit("closed"))
    for one in agent_sandbox.SANDBOX:
        assert one in open_
        assert one in closed
    assert set(open_) - set(closed) == set(agent_sandbox.NETWORK["open"])
    assert set(closed) - set(open_) == set(agent_sandbox.NETWORK["closed"])
    assert unit("open")[: unit("open").index("-p")] == unit("closed")[: unit("closed").index("-p")]
    assert agent_sandbox.NETWORK["closed"] == ("IPAddressDeny=any", "IPAddressAllow=127.0.0.1 ::1")
    deny = (
        "169.254.0.0/16 168.63.129.16 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 "
        "100.64.0.0/10 0.0.0.0/8 198.18.0.0/15 fe80::/10 fc00::/7"
    )
    assert agent_sandbox.NETWORK["open"] == (
        "BindReadOnlyPaths=/opt/agent-tools/resolv.conf:/run/systemd/resolve/stub-resolv.conf",
        f"IPAddressDeny={deny} 127.0.0.0/8 ::1",
    )


def test_the_open_networks_names_are_looked_up_through_a_resolver_file_of_its_own() -> None:
    # The machine's stub at 127.0.0.53 is out of the open network's reach.
    assert agent_runner.RESOLVER == "nameserver 1.1.1.1\nnameserver 8.8.8.8\noptions timeout:2 attempts:2\n"


def test_the_sandbox_is_these_properties() -> None:
    for one in (
        "ProtectSystem=strict",
        "ProtectHome=tmpfs",
        "BindPaths=/home/agent",
        "PrivateTmp=yes",
        "TemporaryFileSystem=/run:ro",
        "NoNewPrivileges=yes",
        "CapabilityBoundingSet=",
        "ProtectProc=invisible",
        "RestrictNamespaces=yes",
        "KillMode=control-group",
        "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK",
        "SystemCallFilter=@system-service",
        "SystemCallErrorNumber=EPERM",
    ):
        assert one in agent_sandbox.SANDBOX, one


def test_a_units_environment_is_exactly_the_fixed_names_and_those_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("A_NAME_OF_THE_RUNNERS", "a-value-of-the-runners")
    argv = unit(env=(("ANTHROPIC_BASE_URL", "http://127.0.0.1:1"),))
    given = [part[len("--setenv=") :] for part in argv if part.startswith("--setenv=")]
    assert given == [
        "PATH=/opt/agent-tools/bin:/usr/bin:/bin",
        "LANG=C.UTF-8",
        "CI=true",
        "ANTHROPIC_BASE_URL=http://127.0.0.1:1",
    ]
    joined = " ".join(argv)
    assert "A_NAME_OF_THE_RUNNERS" not in joined
    assert "a-value-of-the-runners" not in joined
    for name in os.environ:
        assert f"{name}=" not in joined or name in {"PATH", "LANG", "CI", "ANTHROPIC_BASE_URL"}, name


@pytest.mark.parametrize("command", ["true", "usr/bin/true", ""])
def test_a_command_not_named_by_its_full_path_is_refused(command: str) -> None:
    with pytest.raises(AssertionError):
        agent_sandbox.unit_argv("u", [command], network="closed", cwd="/home/agent", limit=1, env=())


@pytest.mark.parametrize("cwd", ["/home/agentx", "/tmp", "/home", "home/agent", "/home/runner/work"])
def test_a_working_folder_outside_the_agents_home_is_refused(cwd: str) -> None:
    with pytest.raises(AssertionError):
        agent_sandbox.unit_argv("u", ["/usr/bin/true"], network="closed", cwd=cwd, limit=1, env=())


# --- boxed, through the stand-in ------------------------------------------------------------------


def test_a_units_output_is_capped_and_says_so(machine: LocalMachine) -> None:
    ended = agent_sandbox.boxed(python("import sys; sys.stdout.write('x' * 5000)"), out_max=1000)
    assert ended.out == b"x" * 1000
    assert ended.cut
    ended = agent_sandbox.boxed(python("import sys; sys.stdout.write('x' * 1000)"), out_max=1000)
    assert ended.out == b"x" * 1000
    assert not ended.cut
    ended = agent_sandbox.boxed(python("import sys; sys.stdout.write('x' * 1001)"), out_max=1000)
    assert ended.out == b"x" * 1000
    assert ended.cut


def test_a_units_output_can_go_to_a_file_on_the_runners_side(machine: LocalMachine, tmp_path: Path) -> None:
    sink = tmp_path / "out.bin"
    ended = agent_sandbox.boxed(
        python("import sys; sys.stdout.buffer.write(bytes(range(256)) * 400)"), out_file=sink, out_max=50_000
    )
    assert ended.out == b""
    assert sink.read_bytes() == (bytes(range(256)) * 400)[:50_000]
    assert ended.cut


def test_a_unit_is_given_its_standard_input_and_its_status_and_errors_come_back(
    machine: LocalMachine,
) -> None:
    ended = agent_sandbox.boxed(
        python(
            "import sys; data = sys.stdin.buffer.read(); sys.stdout.buffer.write(data[::-1]); "
            "sys.stderr.write('a fault'); sys.exit(7)"
        ),
        stdin=b"abc",
    )
    assert (ended.status, ended.out, ended.err) == (7, b"cba", b"a fault")
    assert not ended.stopped
    assert not ended.ran_out


def test_each_unit_has_a_name_of_its_own(machine: LocalMachine) -> None:
    agent_sandbox.boxed(python("pass"))
    agent_sandbox.boxed(python("pass"))
    first, second = (each.name for each in machine.units)
    assert first != second
    assert first.startswith("agent-fix-")


def test_a_unit_past_this_sides_limit_is_stopped_by_name_and_ran_out_even_with_status_0(
    machine: LocalMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_sandbox, "BACKSTOP_SECONDS", -1)
    ended = agent_sandbox.boxed(python(SLEEPER), limit=2)
    [only] = machine.units
    assert machine.stopped == [only.name]
    assert [agent_sandbox.SUDO, agent_sandbox.SYSTEMCTL, "stop", only.name] in machine.calls
    assert ended.status == 0
    assert ended.stopped
    assert ended.ran_out
    assert ended.out == b"before\n"


def test_a_stop_by_name_that_itself_hangs_raises(
    machine: LocalMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_sandbox, "BACKSTOP_SECONDS", -1)
    monkeypatch.setattr(agent_sandbox, "STOP_WAIT_SECONDS", 0.5)
    machine.stop_hangs = True
    with pytest.raises(agent_sandbox.SandboxError, match="couldn't be stopped"):
        agent_sandbox.boxed(python(SLEEPER), limit=2)


def test_a_process_of_the_agents_left_alive_after_a_unit_raises(machine: LocalMachine) -> None:
    machine.left = ["4242"]
    with pytest.raises(agent_sandbox.SandboxError, match="still alive"):
        agent_sandbox.boxed(python("pass"))
    assert machine.calls[-1] == [agent_sandbox.PGREP, "-u", "agent"]


# A unit whose command leaves a process behind that holds its output open after the command ends.
HOLDER = """
import subprocess, sys
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
"""


def test_a_unit_whose_output_is_still_held_open_after_it_ends_raises(
    machine: LocalMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_sandbox, "STOP_WAIT_SECONDS", 0.5)
    with pytest.raises(agent_sandbox.SandboxError, match="still holds its output open"):
        agent_sandbox.boxed(python(HOLDER))


def test_a_unit_stopped_by_name_with_status_0_didnt_succeed() -> None:
    ended = agent_sandbox.Ended(0, b"", b"", 1.0, 10, False, True)
    with pytest.raises(agent_issue.AgentIssueError, match="ran out of time"):
        agent_sandbox.succeeded(ended, "A unit")
    finished = agent_sandbox.Ended(0, b"", b"", 1.0, 10, False, False)
    assert agent_sandbox.succeeded(finished, "A unit") is finished


@pytest.mark.parametrize(
    ("status", "seconds", "stopped", "ran_out"),
    [
        (0, 10.0, False, False),
        (1, 10.0, False, True),
        (1, 9.9, False, False),
        (0, 10.0, True, True),
        (0, 1, True, True),
    ],
)
def test_a_unit_ran_out_when_it_was_stopped_or_failed_at_its_limit(
    status: int, seconds: float, stopped: bool, ran_out: bool
) -> None:
    assert agent_sandbox.Ended(status, b"", b"", seconds, 10, False, stopped).ran_out is ran_out


def test_the_session_this_sides_overrun_and_the_fetcher_fit_its_step_with_a_minute_to_spare() -> None:
    """The session's step starts the fetcher before the session and stops it after, so the longest its
    waits take is in the sum too."""
    assert agent_sandbox.SESSION_LIMIT_SECONDS == 135 * 60
    assert agent_sandbox.OVERRUN_MAX_SECONDS == 225
    assert agent_sandbox.FETCHER_WAITS_SECONDS == 60
    longest = (
        agent_sandbox.SESSION_LIMIT_SECONDS
        + agent_sandbox.OVERRUN_MAX_SECONDS
        + agent_sandbox.FETCHER_WAITS_SECONDS
    )
    assert step_seconds("session") >= longest + 60
    # And by the fewest whole minutes.
    assert step_seconds("session") - 60 < longest + 60


def test_a_unit_gets_the_short_limit_unless_it_is_given_another(machine: LocalMachine) -> None:
    agent_sandbox.boxed(["/usr/bin/true"])
    agent_sandbox.boxed(["/usr/bin/true"], limit=77)
    assert agent_sandbox.QUICK_LIMIT_SECONDS == 30
    assert units_seconds(machine) == 30 + 77


# --- what the module's source may hold ------------------------------------------------------------


def test_every_process_is_started_in_one_place_with_its_output_captured() -> None:
    [popen] = assert_starts_and_signals_no_other(SOURCE, [("start", "subprocess.Popen")])
    assert isinstance(popen, ast.Call), "`start` calls Popen"
    given = {keyword.arg: ast.unparse(keyword.value) for keyword in popen.keywords}
    for stream in ("stdin", "stdout", "stderr"):
        assert given[stream] == "subprocess.PIPE", stream


@pytest.mark.parametrize("script", sorted(path.name for path in INFRA.glob("agent_*.py")))
def test_no_script_of_the_agents_starts_a_process_by_a_way_of_its_own(script: str) -> None:
    """The runner and the check start nothing themselves: every process of theirs goes through
    `agent_sandbox.start`, which the stand-in replaces."""
    assert_starts_and_signals_no_other((INFRA / script).read_text(), OWN_STARTS.get(script, []))


def test_no_script_copies_a_name_of_the_sandboxs_that_a_test_replaces() -> None:
    """A name copied by `from agent_sandbox import`, or read from the module when a script or a class is
    loaded or a default is made, keeps the real one when a test replaces it, so what the tests replace,
    `start` above all, is read as `agent_sandbox.<name>` at each use, everywhere."""
    replaced = replaced_names(test.read_text() for test in Path(__file__).parent.glob("*.py"))
    assert {
        "start",
        "AGENT_HOME",
        "boxed",
        "deliver",
        "SMOKESCREEN_ADDRESS",
        "SESSION_LIMIT_SECONDS",
    } <= replaced
    for path in INFRA.glob("*.py"):
        assert early_reads(path.read_text(), replaced) == [], path.name


def test_the_replaced_names_are_read_however_a_setattr_is_laid_out() -> None:
    source = (
        "def t(monkeypatch):\n"
        "    monkeypatch.setattr(\n"
        "        agent_sandbox,\n"
        '        "boxed",\n'
        "        None,\n"
        "    )\n"
    )
    assert replaced_names([source, 'setattr(sandbox, "start", 1)\nsetattr(other, "run", 1)\n']) == {
        "boxed",
        "start",
    }


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("from agent_sandbox import start\n", id="copied by name"),
        pytest.param("from agent_sandbox import *\n", id="copied by star"),
        pytest.param("import agent_sandbox\nstart = agent_sandbox.start\n", id="at module scope"),
        pytest.param('import agent_sandbox\nWORK = f"{agent_sandbox.AGENT_HOME}/work"\n', id="in a string"),
        pytest.param(
            "import agent_sandbox\ndef f(home=agent_sandbox.AGENT_HOME):\n    return home\n", id="a default"
        ),
        pytest.param(
            "import agent_sandbox\nf = lambda go=agent_sandbox.start: go\n", id="a lambda's default"
        ),
        pytest.param("import agent_sandbox\nclass C:\n    go = agent_sandbox.start\n", id="a class body"),
        pytest.param("import agent_sandbox\n@agent_sandbox.start\ndef f():\n    pass\n", id="a decorator"),
        pytest.param("import agent_sandbox as sb\ngo = sb.start\n", id="the module's alias"),
        pytest.param("import agent_sandbox\nsb = agent_sandbox\ngo = sb.start\n", id="the module copied"),
    ],
)
def test_the_early_read_check_catches_each_way_a_replaced_name_is_held(source: str) -> None:
    assert early_reads(source, {"start", "AGENT_HOME"}) != []


def test_the_early_read_check_passes_a_read_at_each_use() -> None:
    source = (
        "import agent_sandbox\nfrom agent_sandbox import SUDO\n"
        "def f():\n    return agent_sandbox.start([agent_sandbox.AGENT_HOME])\n"
        "class C:\n    def m(self):\n        return agent_sandbox.start\n"
        "g = lambda: agent_sandbox.start\n"
    )
    assert early_reads(source, {"start", "AGENT_HOME"}) == []


@pytest.mark.parametrize("program", ["/usr/bin/python3", "/usr/local/bin/python3.12", "/opt/python"])
def test_the_stand_in_refuses_any_python_but_the_tests_own(machine: LocalMachine, program: str) -> None:
    """The probe must never run here, whichever script would start the machine's Python."""
    with pytest.raises(AssertionError, match="machine's Python"):
        agent_sandbox.boxed([program, "-c", "pass"])
    assert agent_sandbox.boxed(python("pass")).status == 0


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(
            "import agent_runner\nagent_runner.subprocess.run(['x'])\n", id="through another module"
        ),
        pytest.param("import os\nos.execv('/x', ['x'])\n", id="exec"),
        pytest.param("import os\nos.fork()\n", id="fork"),
        pytest.param("import os\nos.posix_spawn('/x', ['x'], {})\n", id="posix_spawn"),
        pytest.param("import os\nos.spawnvpe(0, 'x', ['x'], {})\n", id="spawn"),
        pytest.param("from subprocess import run as go\ngo(['x'])\n", id="imported by name"),
        pytest.param("import subprocess as sp\ndef f():\n    sp.run(['x'])\n", id="a module's alias"),
        pytest.param(
            "import subprocess\nsp = subprocess\ndef f():\n    sp.run(['x'])\n", id="a module copied"
        ),
        pytest.param(
            "import subprocess\ngo = subprocess.Popen\ndef f():\n    go(['x'])\n", id="a starter copied"
        ),
        pytest.param(
            "import functools, subprocess\nf = functools.partial(subprocess.run, ['x'])\n",
            id="a starter handed on",
        ),
        pytest.param("from os import system\nstarters = [system]\n", id="a starter by name, uncalled"),
        pytest.param("import os as o\no.system('x')\n", id="os's alias"),
        pytest.param("__import__('subprocess').run(['x'])\n", id="__import__"),
        pytest.param("import multiprocessing\n", id="multiprocessing"),
        pytest.param("from multiprocessing import Process\n", id="from multiprocessing"),
        pytest.param("import pty\n", id="pty"),
        pytest.param("import concurrent.futures\n", id="concurrent.futures"),
        pytest.param("from concurrent.futures import ProcessPoolExecutor\n", id="from concurrent.futures"),
        pytest.param("import importlib\n", id="importlib"),
        pytest.param("import importlib.util\n", id="importlib's part"),
    ],
)
def test_the_source_check_catches_a_process_started_any_way(source: str) -> None:
    with pytest.raises(AssertionError):
        assert_starts_and_signals_no_other(source, [])


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("def f(p):\n    p.kill()\n", id="a method"),
        pytest.param("def f(ps):\n    ps[0].kill()\n", id="a method of an item"),
        pytest.param("def f(make):\n    make().terminate()\n", id="a method of a call's result"),
        pytest.param("def f(ps, n):\n    ps.get(n).send_signal(15)\n", id="a method of a lookup"),
        pytest.param("from os import kill\nkill(1, 9)\n", id="imported by name"),
        pytest.param("import signal\n", id="the signal module"),
    ],
)
def test_the_source_check_catches_a_signal(source: str) -> None:
    with pytest.raises(AssertionError, match="signal"):
        assert_starts_and_signals_no_other(source, [])


@pytest.mark.parametrize(
    ("source", "allowed"),
    [
        pytest.param(
            "import multiprocessing\nmultiprocessing.Process(target=print)\n", "multiprocessing", id="Process"
        ),
        pytest.param("import multiprocessing as mp\nmp.Pool(2)\n", "multiprocessing", id="Pool"),
        pytest.param(
            "import multiprocessing as mp\nmp.spawn.get_command_line()\n", "multiprocessing", id="spawn"
        ),
        pytest.param(
            "import concurrent.futures\nconcurrent.futures.ProcessPoolExecutor()\n",
            "concurrent.futures",
            id="ProcessPoolExecutor",
        ),
        pytest.param(
            "from concurrent import futures\nfutures.ProcessPoolExecutor()\n",
            "concurrent.futures",
            id="ProcessPoolExecutor through its module",
        ),
    ],
)
def test_the_source_check_catches_a_starter_of_a_module_a_script_is_allowed(
    source: str, allowed: str
) -> None:
    """A module allowed to be imported still may not start a process."""
    with pytest.raises(AssertionError, match=r"Process|Pool|spawn"):
        assert_starts_and_signals_no_other(source, [], frozenset({allowed}))


def test_the_source_check_passes_an_allowed_import_and_an_annotation() -> None:
    source = (
        "import importlib\nimport subprocess\n"
        "def f(p: subprocess.Popen[bytes]) -> subprocess.Popen[bytes]:\n    return p\n"
    )
    assert assert_starts_and_signals_no_other(source, [], frozenset({"importlib"})) == []


def test_the_source_check_passes_a_scripts_own_run_and_start() -> None:
    source = (
        "import agent_runner\n"
        "def run(argv):\n    return agent_runner.start(argv)\n"
        "def start(argv):\n    return run(argv)\n"
        "agent_runner.run(['x'])\nrun(['x'])\nstart(['x'])\n"
    )
    assert assert_starts_and_signals_no_other(source, []) == []


def test_imported_modules_names_no_module_for_a_relative_import() -> None:
    tree = ast.parse("from . import a\nfrom .b import c\nimport d.e\nfrom f import g\n")
    assert imported_modules(tree) == {"b", "d.e", "f"}


# --- tools ----------------------------------------------------------------------------------------


def test_the_tools_are_roots_and_pinned() -> None:
    commands = agent_runner.tools_commands(
        "/t/uv", "/t/node", "/t/npm", "/t/resolv.conf", "/t/smokescreen", "/t/web-fetch"
    )
    sudo = "/usr/bin/sudo"
    modules = "/opt/agent-tools/lib/node_modules"
    owned = ["-o", "root", "-g", "root", "-m", "0755"]
    # The front the agent's command talks to is the trusted copy, the one beside the runner.
    fetch = str(REPO_ROOT / "infra" / "agent_fetch.py")
    assert commands == [
        (
            [
                sudo,
                "/usr/bin/install",
                "-d",
                "-o",
                "root",
                "-g",
                "root",
                "-m",
                "0755",
                "/opt/agent-tools",
                "/opt/agent-tools/bin",
                "/opt/agent-tools/lib",
            ],
            None,
        ),
        (
            [
                sudo,
                "/usr/bin/install",
                "-o",
                "root",
                "-g",
                "root",
                "-m",
                "0755",
                "/t/uv",
                "/opt/agent-tools/bin/uv",
            ],
            None,
        ),
        (
            [
                sudo,
                "/usr/bin/install",
                "-o",
                "root",
                "-g",
                "root",
                "-m",
                "0755",
                "/t/node",
                "/opt/agent-tools/bin/node",
            ],
            None,
        ),
        (
            [
                sudo,
                "/usr/bin/env",
                "PATH=/opt/agent-tools/bin:/usr/bin:/bin",
                "/t/npm",
                "install",
                "--global",
                "--prefix",
                "/opt/agent-tools",
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                "pnpm@12.16.1",
                "@anthropic-ai/claude-code@2.1.337",
            ],
            None,
        ),
        # Each package's own install script puts its native binary over a placeholder, and is run by name.
        ([sudo, "/opt/agent-tools/bin/node", f"{modules}/@anthropic-ai/claude-code/install.cjs"], None),
        (
            [
                sudo,
                "/usr/bin/env",
                "PATH=/opt/agent-tools/bin:/usr/bin:/bin",
                "/opt/agent-tools/bin/node",
                f"{modules}/pnpm/install.js",
            ],
            f"{modules}/pnpm",
        ),
        (
            [
                sudo,
                "/usr/bin/install",
                "-o",
                "root",
                "-g",
                "root",
                "-m",
                "0644",
                "/t/resolv.conf",
                "/opt/agent-tools/resolv.conf",
            ],
            None,
        ),
        ([sudo, "/usr/bin/install", *owned, "/t/smokescreen", "/opt/agent-tools/bin/smokescreen"], None),
        (
            [
                sudo,
                "/usr/bin/install",
                "-o",
                "root",
                "-g",
                "root",
                "-m",
                "0644",
                fetch,
                "/opt/agent-tools/lib/agent_fetch.py",
            ],
            None,
        ),
        ([sudo, "/usr/bin/install", *owned, "/t/web-fetch", "/opt/agent-tools/bin/web-fetch"], None),
        ([sudo, "/usr/bin/chown", "-R", "root:root", "/opt/agent-tools"], None),
        ([sudo, "/usr/bin/chmod", "-R", "go-w", "/opt/agent-tools"], None),
    ]


def test_smokescreen_is_the_release_the_spike_ran_pinned_by_its_digest() -> None:
    assert agent_runner.SMOKESCREEN_VERSION == "1.0.1"
    assert agent_runner.SMOKESCREEN_URL == (
        "https://github.com/stripe/smokescreen/releases/download/v1.0.1/smokescreen_v1.0.1_linux_amd64.tar.gz"
    )
    assert (
        agent_runner.SMOKESCREEN_SHA256 == "6021eda5f2c95e37c7fc1966debccf3714f8740e2784ed9e9d0087b21a0ccf06"
    )
    assert agent_runner.SMOKESCREEN_MEMBER == "smokescreen_v1.0.1_linux_amd64/smokescreen"


def test_the_agents_web_fetch_runs_the_trusted_front_s_get_in_isolated_python() -> None:
    assert agent_runner.WEB_FETCH_SCRIPT == (
        '#!/bin/sh\nexec /usr/bin/python3 -I /opt/agent-tools/lib/agent_fetch.py get "$@"\n'
    )


def test_pnpm_is_cis_version_and_claude_code_the_look_runs() -> None:
    ci = yaml.safe_load((WORKFLOWS_DIR / "ci.yml").read_text())
    [pnpm] = [
        step for step in ci["jobs"]["frontend"]["steps"] if str(step.get("uses", "")).startswith("pnpm/")
    ]
    assert pnpm["with"]["version"] == agent_runner.PNPM_VERSION
    assert agent_runner.CLAUDE_CODE_VERSION == "2.1.337"


@pytest.mark.parametrize(
    ("status", "out", "holds"),
    [
        (0, "12.16.1\n", True),
        (0, "12.16.1", True),
        (1, "12.16.1\n", False),
        (0, "12.16.10\n", False),
        (0, "v12.16.1\n", False),
        (0, "a warning\n12.16.1\n", False),
        (0, "", False),
    ],
)
def test_a_version_holds_only_with_status_0_and_an_exact_first_line(
    status: int, out: str, holds: bool
) -> None:
    done = subprocess.CompletedProcess(["x"], status, out, "")
    assert agent_runner.version_holds(done, "12.16.1") is holds


def test_a_tool_is_found_by_its_real_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = tmp_path / "real" / "uv"
    real.parent.mkdir()
    real.write_text("#!/bin/sh\n")
    real.chmod(0o755)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "uv").symlink_to(real)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert agent_runner.found("uv") == str(real.resolve())
    with pytest.raises(agent_issue.AgentIssueError, match="isn't on the runner's PATH"):
        agent_runner.found("npm")


# A stand-in for curl: it records its arguments and writes the archive it was given where `--output` says.
CURL = """
import json, shutil, sys
archive, log, *args = sys.argv[1:]
with open(log, "a") as out:
    out.write(json.dumps(args) + "\\n")
shutil.copyfile(archive, args[args.index("--output") + 1])
"""


def archive_of(path: Path, *members: tuple[tarfile.TarInfo, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as made:
        for info, data in members:
            made.addfile(info, io.BytesIO(data) if info.isreg() else None)
    return path


def member(
    name: str, data: bytes = b"", kind: bytes = tarfile.REGTYPE, link: str = ""
) -> tuple[tarfile.TarInfo, bytes]:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.size = len(data) if kind == tarfile.REGTYPE else 0
    info.mode = 0o755
    info.linkname = link
    return info, data


BINARY = b"\x7fELF a made-up smokescreen"
FOLDER = "smokescreen_v1.0.1_linux_amd64"
# The release as the spike's run on GitHub's runner listed it: a folder, a licence, the binary, a readme.
RELEASE = (
    member(FOLDER, kind=tarfile.DIRTYPE),
    member(f"{FOLDER}/LICENSE.txt", b"a licence"),
    member(f"{FOLDER}/smokescreen", BINARY),
    member(f"{FOLDER}/README.md", b"a readme"),
)


@pytest.fixture
def release(machine: LocalMachine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A made-up release of Smokescreen in the real one's shape, its digest in the runner's place, and
    the stand-in curl that downloads it. `remake(*members)` makes it again with other members, and puts
    the new digest in the runner's place."""
    archive = tmp_path / "release.tar.gz"

    def remake(*members: tuple[tarfile.TarInfo, bytes]) -> None:
        archive_of(archive, *members)
        monkeypatch.setattr(
            agent_runner, "SMOKESCREEN_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()
        )

    remake(*RELEASE)
    curl = tmp_path / "curl.py"
    curl.write_text(CURL)
    log = tmp_path / "curl.jsonl"
    machine.runner_programs["/usr/bin/curl"] = [PY, str(curl), str(archive), str(log)]
    return {"archive": archive, "log": log, "remake": remake}


def test_smokescreen_is_downloaded_with_curl_checked_and_unpacked(
    release: dict[str, Any], tmp_path: Path
) -> None:
    folder = tmp_path / "download"
    folder.mkdir()
    binary = agent_runner.smokescreen_from(folder)
    assert binary == folder / "smokescreen"
    assert binary.read_bytes() == BINARY
    # The binary's bytes alone leave the archive: no other member is written anywhere.
    assert sorted(each.name for each in folder.iterdir()) == ["smokescreen", "smokescreen.tar.gz"]
    [args] = [json.loads(line) for line in release["log"].read_text().splitlines()]
    assert args == [
        "--disable",
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--max-time",
        "120",
        "--output",
        str(folder / "smokescreen.tar.gz"),
        agent_runner.SMOKESCREEN_URL,
    ]


def test_a_download_with_another_digest_is_refused_before_it_is_unpacked(
    release: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wanted = "0" * 64
    monkeypatch.setattr(agent_runner, "SMOKESCREEN_SHA256", wanted)
    with pytest.raises(agent_sandbox.SandboxError) as refused:
        agent_runner.smokescreen_from(tmp_path)
    assert wanted in str(refused.value)
    assert hashlib.sha256(release["archive"].read_bytes()).hexdigest() in str(refused.value)
    assert not (tmp_path / "smokescreen").exists()


BINARY_NAME = f"{FOLDER}/smokescreen"


@pytest.mark.parametrize(
    "members",
    [
        pytest.param([member(f"{FOLDER}/README.md", b"a readme")], id="the member missing"),
        pytest.param([member(BINARY_NAME, kind=tarfile.SYMTYPE, link="/usr/bin/sudo")], id="a link"),
    ],
)
def test_an_archive_without_the_binary_as_a_regular_file_is_refused(
    release: dict[str, Any], tmp_path: Path, members: list[tuple[tarfile.TarInfo, bytes]]
) -> None:
    release["remake"](*members)
    folder = tmp_path / "download"
    folder.mkdir()
    with pytest.raises(agent_sandbox.SandboxError, match="one regular file"):
        agent_runner.smokescreen_from(folder)
    assert [each.name for each in folder.iterdir()] == ["smokescreen.tar.gz"]


def test_a_failed_download_fails_the_job(
    release: dict[str, Any], machine: LocalMachine, tmp_path: Path
) -> None:
    machine.runner_programs["/usr/bin/curl"] = [PY, "-c", "import sys; sys.exit(22)"]
    with pytest.raises(agent_issue.AgentIssueError, match="exited 22"):
        agent_runner.smokescreen_from(tmp_path)


@pytest.fixture
def on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "runner-bin"
    bin_dir.mkdir()
    for name in ("uv", "node", "npm"):
        (bin_dir / name).write_text("#!/bin/sh\n")
        (bin_dir / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


def versions(machine: LocalMachine, pnpm: tuple[int, str], claude: tuple[int, str]) -> None:
    machine.answers["/opt/agent-tools/bin/pnpm --version"] = pnpm
    machine.answers["/opt/agent-tools/bin/claude --version"] = claude


def test_the_tools_are_installed_and_their_versions_checked(
    machine: LocalMachine,
    on_path: None,
    release: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    versions(machine, (0, "12.16.1\n"), (0, "2.1.337 (Claude Code)\n"))
    status, printed = run(monkeypatch, capsys, ["tools"])
    assert status == 0, printed
    ran = [(argv, cwd) for argv, cwd in zip(machine.calls, machine.cwds, strict=True)]
    temp = tmp_path / "runner-temp"
    resolver = temp / "agent-resolv.conf"
    web_fetch = temp / "agent-web-fetch"
    binary = temp / "agent-smokescreen" / "smokescreen"
    expected = agent_runner.tools_commands(
        agent_runner.found("uv"),
        agent_runner.found("node"),
        agent_runner.found("npm"),
        str(resolver),
        str(binary),
        str(web_fetch),
    )
    assert resolver.read_text() == agent_runner.RESOLVER
    assert web_fetch.read_text() == agent_runner.WEB_FETCH_SCRIPT
    assert binary.read_bytes() == BINARY
    # Smokescreen is downloaded and checked before anything is installed.
    assert ran[0][0][0] == "/usr/bin/curl"
    assert ran[1 : 1 + len(expected)] == expected
    assert "Smokescreen 1.0.1" in printed
    assert [argv for argv, _ in ran[1 + len(expected) :]] == [
        ["/opt/agent-tools/bin/pnpm", "--version"],
        ["/opt/agent-tools/bin/claude", "--version"],
    ]


def test_every_program_the_tools_start_is_named_by_its_full_path(
    machine: LocalMachine,
    on_path: None,
    release: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # `sudo` looks a bare name up on its own path, which starts with folders anyone on the runner can write.
    versions(machine, (0, "12.16.1\n"), (0, "2.1.337 (Claude Code)\n"))
    status, printed = run(monkeypatch, capsys, ["tools"])
    assert status == 0, printed
    assert machine.calls
    for argv in machine.calls:
        assert argv[0].startswith("/"), argv
        if argv[0] == agent_sandbox.SUDO:
            assert argv[1].startswith("/"), argv


@pytest.mark.parametrize(
    ("pnpm", "claude"),
    [
        ((0, "12.16.0\n"), (0, "2.1.337 (Claude Code)\n")),
        ((0, "12.16.1\n"), (1, "2.1.337 (Claude Code)\n")),
        ((0, "12.16.1\n"), (0, "2.1.336 (Claude Code)\n")),
    ],
)
def test_a_tool_at_another_version_fails_the_job(
    machine: LocalMachine,
    on_path: None,
    release: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pnpm: tuple[int, str],
    claude: tuple[int, str],
) -> None:
    versions(machine, pnpm, claude)
    status, printed = run(monkeypatch, capsys, ["tools"])
    assert status == 1
    assert "version" in printed


# --- the commit to start from ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    ["", "x", SHA[:-1], SHA + "0", SHA.upper(), SHA[:-1] + "g", f" {SHA}", f"{SHA}\n", "0" * 64],
)
def test_the_commit_must_be_forty_hex_digits_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SHA", value)
    with pytest.raises(agent_issue.AgentIssueError, match="not a commit"):
        agent_runner.the_sha()
    monkeypatch.setenv("SHA", SHA)
    assert agent_runner.the_sha() == SHA


# --- the fetcher ----------------------------------------------------------------------------------

DENY_RANGES = [
    "169.254.0.0/16",
    "168.63.129.16/32",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "0.0.0.0/8",
    "198.18.0.0/15",
    "fe80::/10",
    "fc00::/7",
]
SERVICE = [
    "DynamicUser=yes",
    "ProtectHome=yes",
    "ProtectSystem=strict",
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
    "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK",
    "SystemCallFilter=@system-service",
    "SystemCallErrorNumber=EPERM",
    "LimitCORE=0",
    "TasksMax=4096",
    "KillMode=control-group",
    "TimeoutStopSec=15",
]
# The fetcher's two addresses on loopback, and nothing else of it: not the stub resolver's.
FETCHER_LOOPBACK = "IPAddressAllow=127.0.0.1 127.0.0.2"


def test_a_service_is_boxed_as_the_agent_is_but_for_the_agents_home() -> None:
    assert set(agent_sandbox.SANDBOX) - set(agent_sandbox.SERVICE) == {
        "ProtectHome=tmpfs",
        "BindPaths=/home/agent",
        "UMask=0022",
    }
    assert set(agent_sandbox.SERVICE) - set(agent_sandbox.SANDBOX) == {"DynamicUser=yes", "ProtectHome=yes"}


def service_head(name: str) -> list[str]:
    return [
        "/usr/bin/sudo",
        "/usr/bin/systemd-run",
        "--pipe",
        "--wait",
        "--collect",
        "--quiet",
        f"--unit={name}",
        "--setenv=PATH=/usr/bin:/bin",
        "--setenv=LANG=C.UTF-8",
    ]


def with_p(properties: list[str]) -> list[str]:
    return [part for one in properties for part in ("-p", one)]


def test_smokescreens_unit_is_pinned() -> None:
    # Names are looked up at the open network's public resolvers, so the machine's stub is out of reach.
    resolver = "BindReadOnlyPaths=/opt/agent-tools/resolv.conf:/run/systemd/resolve/stub-resolv.conf"
    private = "IPAddressDeny=" + " ".join((*agent_sandbox.PRIVATE_ADDRESSES, "127.0.0.0/8", "::1"))
    assert agent_sandbox.service_argv(
        "agent-fix-1-2", agent_sandbox.smokescreen_command(), "smokescreen", 600
    ) == [
        *service_head("agent-fix-1-2"),
        *with_p([*SERVICE, resolver, private, FETCHER_LOOPBACK, "RuntimeMaxSec=600"]),
        "--",
        "/opt/agent-tools/bin/smokescreen",
        "--listen-ip",
        "127.0.0.2",
        "--listen-port",
        "4750",
        *(part for each in DENY_RANGES for part in ("--deny-range", each)),
    ]


def test_the_fronts_unit_is_pinned() -> None:
    assert agent_sandbox.service_argv("agent-fix-1-3", agent_sandbox.front_command(), "front", 600) == [
        *service_head("agent-fix-1-3"),
        *with_p([*SERVICE, "IPAddressDeny=any", FETCHER_LOOPBACK, "RuntimeMaxSec=600"]),
        "--",
        "/usr/bin/python3",
        "-I",
        "/opt/agent-tools/lib/agent_fetch.py",
        "serve",
        "--proxy",
        "127.0.0.2:4750",
    ]


def test_the_fetchers_services_last_as_long_as_the_session_can() -> None:
    assert agent_sandbox.Fetcher().limit == (
        agent_sandbox.SESSION_LIMIT_SECONDS + agent_sandbox.OVERRUN_MAX_SECONDS
    )
    assert agent_sandbox.Fetcher(limit=60).limit == 60
    # A unit's name is `boxed`'s kind, so `pack` stops one left running.
    assert agent_sandbox.UNIT_NAME.fullmatch(agent_sandbox.unit_name() + ".service")


def test_the_fetchers_limit_follows_the_sessions_limit_when_it_is_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The limit is worked out when a `Fetcher` is made, not when the module is loaded."""
    monkeypatch.setattr(agent_sandbox, "SESSION_LIMIT_SECONDS", 100)
    assert agent_sandbox.Fetcher().limit == 100 + agent_sandbox.OVERRUN_MAX_SECONDS


@pytest.fixture
def services(machine: LocalMachine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return fetcher_fixture(machine, tmp_path, monkeypatch)


@pytest.fixture
def site(services: dict[str, Any]) -> Iterator[Origin]:
    """A site the stand-in for Smokescreen forwards `origin.test` to."""
    with origins(None, 1) as (one,):
        one.routes["/a"] = (200, [("Content-Type", "text/plain")], b"a page")
        services["config"].write_text(json.dumps({"sites": {"origin.test:80": one.port}}))
        yield one


def port_of(address: str) -> int:
    return int(address.rsplit(":", 1)[1])


def all_ended(machine: LocalMachine) -> bool:
    return all(machine.started[unit.name].poll() is not None for unit in machine.units)


def test_the_fetcher_starts_both_services_and_keeps_the_records_the_front_hands_on(
    machine: LocalMachine, services: dict[str, Any], site: Origin, capsys: pytest.CaptureFixture[str]
) -> None:
    with agent_sandbox.Fetcher(limit=120) as running:
        assert running.address.startswith("http://127.0.0.1:")
        assert ask(port_of(running.address), "http://origin.test/a").status == 200
        assert ask(port_of(running.address), "http://denied.test/").status == 502
    assert running.records == [
        {
            "fetch": 1,
            "url": "http://origin.test/a",
            "host": "origin.test",
            "status": 200,
            "bytes": 6,
            "refused": None,
        },
        {
            "fetch": 2,
            "url": "http://denied.test/",
            "host": "denied.test",
            "status": None,
            "bytes": 0,
            "refused": agent_fetch.PROXY_REFUSED,
        },
    ]
    assert running.hosts() == ["origin.test"]
    assert running.faults == 0
    smokescreen, front = machine.units
    assert smokescreen.argv[0] == agent_sandbox.SMOKESCREEN
    assert front.argv[:3] == [agent_sandbox.PYTHON, "-I", agent_sandbox.FETCH_SCRIPT]
    # Smokescreen is started with the ranges to deny, and each unit with no environment but these two.
    [given] = [json.loads(line) for line in services["seen"].read_text().splitlines()]
    assert given == agent_sandbox.smokescreen_command()[1:]
    for each in (smokescreen, front):
        assert each.env == {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
        [started] = [argv for argv in machine.calls if f"--unit={each.name}" in argv]
        assert "ANTHROPIC" not in " ".join(started)
    # Both are stopped by name, in one call, and nothing of theirs is left running.
    assert machine.stopped == [smokescreen.name, front.name]
    assert all_ended(machine)
    printed = capsys.readouterr().out
    assert_no_runner_commands(printed)
    assert '  fetched: {"fetch": 1, "url": "http://origin.test/a"' in printed


def test_a_smokescreen_that_never_listens_fails_with_its_own_words_and_starts_no_front(
    machine: LocalMachine, services: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_sandbox, "FETCHER_START_SECONDS", 1)
    services["config"].write_text(json.dumps({"listen": False}))
    with pytest.raises(agent_sandbox.SandboxError) as failed, agent_sandbox.Fetcher():
        raise AssertionError("the fetcher never started")
    assert "Smokescreen didn't listen" in str(failed.value)
    assert "  smokescreen: ## [error]smokescreen's own words" in str(failed.value)
    [smokescreen] = machine.units
    assert machine.stopped == [smokescreen.name]
    assert all_ended(machine)


def test_a_smokescreen_that_ends_at_once_fails_with_its_words_however_slowly_they_are_read(
    machine: LocalMachine, services: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    said = "import sys; print('listen tcp 127.0.0.2:4750: address already in use', file=sys.stderr)"
    machine.services[(agent_sandbox.SMOKESCREEN,)] = [PY, "-c", said]
    read = agent_sandbox.Said.read

    def slowly(self: Any, source: Any) -> None:
        time.sleep(0.5)
        read(self, source)

    monkeypatch.setattr(agent_sandbox.Said, "read", slowly)
    with pytest.raises(agent_sandbox.SandboxError) as failed, agent_sandbox.Fetcher():
        raise AssertionError("the fetcher never started")
    assert "  smokescreen: listen tcp 127.0.0.2:4750: address already in use" in str(failed.value)


# Stand-ins for the front, each run in place of `agent_fetch.py serve`.
SILENT_FRONT = 'import sys, time; print("the front said this", file=sys.stderr, flush=True); time.sleep(60)'
ODD_FRONT = "import sys, time; print('not a port', flush=True); time.sleep(60)"


@pytest.mark.parametrize("front", [SILENT_FRONT, ODD_FRONT], ids=["prints nothing", "prints no port"])
def test_a_front_that_never_gives_its_port_fails_and_both_are_stopped(
    machine: LocalMachine, services: dict[str, Any], monkeypatch: pytest.MonkeyPatch, front: str
) -> None:
    monkeypatch.setattr(agent_sandbox, "FETCHER_START_SECONDS", 1)
    monkeypatch.setattr(agent_sandbox, "FETCHER_CLOSE_SECONDS", 0.5)
    machine.services[(agent_sandbox.PYTHON, "-I", agent_sandbox.FETCH_SCRIPT)] = [PY, "-c", front]
    with pytest.raises(agent_sandbox.SandboxError, match="didn't give its port"), agent_sandbox.Fetcher():
        raise AssertionError("the fetcher never started")
    assert machine.stopped == [unit.name for unit in machine.units]
    assert len(machine.units) == 2
    assert all_ended(machine)


# A front that writes the lines of `LINES`, a file, after its port, then waits for its input to end.
WRITING_FRONT = """
import sys
sys.stdout.buffer.write(b'{"port": 4321}\\n' + open(sys.argv[1], "rb").read())
sys.stdout.flush()
sys.stdin.read()
"""
GOOD = {
    "fetch": 1,
    "url": "http://origin.test/",
    "host": "origin.test",
    "status": 200,
    "bytes": 3,
    "refused": None,
}


def writing_front(machine: LocalMachine, tmp_path: Path, lines: list[bytes]) -> None:
    written = tmp_path / "front-lines"
    written.write_bytes(b"".join(lines))
    script = tmp_path / "writing_front.py"
    script.write_text(WRITING_FRONT)
    machine.services[(agent_sandbox.PYTHON, "-I", agent_sandbox.FETCH_SCRIPT)] = [
        PY,
        str(script),
        str(written),
    ]


def line(record: Any) -> bytes:
    return json.dumps(record).encode() + b"\n"


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(b"not json\n", id="not JSON"),
        pytest.param(line([GOOD]), id="a list"),
        pytest.param(line({k: v for k, v in GOOD.items() if k != "bytes"}), id="a field missing"),
        pytest.param(line({**GOOD, "more": 1}), id="a field more"),
        pytest.param(line({**GOOD, "fetch": True}), id="a flag for a number"),
        pytest.param(line({**GOOD, "fetch": 0}), id="no fetch's number"),
        pytest.param(line({**GOOD, "fetch": agent_fetch.FETCHES_MAX + 1}), id="a fetch past the count"),
        pytest.param(line({**GOOD, "status": 99}), id="a status that isn't one"),
        pytest.param(line({**GOOD, "status": "200"}), id="a status as text"),
        pytest.param(line({**GOOD, "bytes": -1}), id="bytes below none"),
        pytest.param(line({**GOOD, "url": ""}), id="no address"),
        pytest.param(line({**GOOD, "url": "http://origin.test/" + "a" * 2000}), id="an address too long"),
        pytest.param(line({**GOOD, "host": "h" * 254}), id="a host too long"),
        pytest.param(line({**GOOD, "url": "http://origin.test/\u202e"}), id="a character outside ASCII"),
        pytest.param(line({**GOOD, "host": "origin\n.test"}), id="a line break"),
        pytest.param(line({**GOOD, "refused": "Something the front never says."}), id="another refusal"),
        pytest.param(b'{"fetch": 1' + b" " * 20_000 + b"}\n", id="a line too long"),
        pytest.param(json.dumps(GOOD).encode(), id="a line never ended"),
    ],
)
def test_a_line_of_the_fronts_that_isnt_a_record_is_counted_and_not_kept(
    machine: LocalMachine,
    services: dict[str, Any],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    bad: bytes,
) -> None:
    writing_front(
        machine,
        tmp_path,
        [line(GOOD), bad, line({**GOOD, "fetch": 2})] if bad.endswith(b"\n") else [line(GOOD), bad],
    )
    with agent_sandbox.Fetcher() as running:
        assert running.address == "http://127.0.0.1:4321"
    kept = [GOOD, {**GOOD, "fetch": 2}] if bad.endswith(b"\n") else [GOOD]
    assert running.records == kept
    assert running.faults >= 1
    printed = capsys.readouterr().out
    assert_no_runner_commands(printed)
    assert "that aren't records, dropped" in printed
    assert "\u202e" not in printed


def test_the_records_kept_and_printed_are_capped_and_the_rest_counted(
    machine: LocalMachine,
    services: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(agent_sandbox, "RECORDS_MAX", 2)
    writing_front(machine, tmp_path, [line({**GOOD, "fetch": n}) for n in (1, 2, 3, 4)])
    with agent_sandbox.Fetcher() as running:
        pass
    assert [record["fetch"] for record in running.records] == [1, 2]
    printed = capsys.readouterr().out
    # A front that has been taken over can't fill the job's log with records.
    assert printed.count("  fetched: ") == 2
    assert "Records of the fetcher's front past the 2 kept, dropped: 2." in printed


def test_a_fault_inside_the_fetchers_with_goes_on_up_and_both_are_stopped(
    machine: LocalMachine, services: dict[str, Any], site: Origin
) -> None:
    with pytest.raises(ValueError, match="the caller's own fault"), agent_sandbox.Fetcher():
        raise ValueError("the caller's own fault")
    assert len(machine.stopped) == 2
    assert all_ended(machine)


def hanging_stops(machine: LocalMachine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_sandbox, "FETCHER_STOP_SECONDS", 0.5)
    monkeypatch.setattr(agent_sandbox, "FETCHER_CLOSE_SECONDS", 0.5)
    machine.stop_hangs = True


def test_a_stop_that_hangs_raises(
    machine: LocalMachine, services: dict[str, Any], site: Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    hanging_stops(machine, monkeypatch)
    with pytest.raises(agent_sandbox.SandboxError, match="couldn't be stopped"), agent_sandbox.Fetcher():
        pass


def test_a_stop_that_hangs_doesnt_take_the_place_of_a_fault_in_flight(
    machine: LocalMachine, services: dict[str, Any], site: Origin, monkeypatch: pytest.MonkeyPatch
) -> None:
    hanging_stops(machine, monkeypatch)
    with pytest.raises(ValueError, match="the caller's own fault"), agent_sandbox.Fetcher():
        raise ValueError("the caller's own fault")
