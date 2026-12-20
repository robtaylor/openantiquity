"""`infra/agent_runner.py` runs the fix run's agent in transient systemd units, the key on the runner's side.

This machine has no systemd, no user `agent` and no `sudo` a test may use, so the
script starts every process through one function, `start`, and `local_machine` in
`support.py` puts a `LocalMachine` in its place. It runs each unit's command here,
as this user, in a temporary folder that stands in for the agent's home, and
answers `sudo`, `systemctl` and `pgrep` itself. Claude Code and the probe are
stand-ins too: `answers()` of the real probe never runs here.

What only GitHub's runner shows, that systemd makes the sandbox the properties
ask for, is checked there by `check` on every run.
"""

from __future__ import annotations

import ast
import os
import subprocess
import textwrap
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.infra.agent_runner_support import (
    PY,
    SHA,
    SLEEPER,
    agent_issue,
    agent_runner,
    assert_starts_and_signals_no_other,
    home_fixture,
    imported_modules,
    machine_fixture,
    run,
    step_seconds,
    unit,
    units_seconds,
)
from tests.infra.support import (
    REPO_ROOT,
    WORKFLOWS_DIR,
    LocalMachine,
)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return home_fixture(tmp_path)


@pytest.fixture
def machine(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalMachine]:
    yield from machine_fixture(home, tmp_path, monkeypatch)


SOURCE = (REPO_ROOT / "infra" / "agent_runner.py").read_text()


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
    for one in agent_runner.SANDBOX:
        assert one in open_
        assert one in closed
    assert set(open_) - set(closed) == set(agent_runner.NETWORK["open"])
    assert set(closed) - set(open_) == set(agent_runner.NETWORK["closed"])
    assert unit("open")[: unit("open").index("-p")] == unit("closed")[: unit("closed").index("-p")]
    assert agent_runner.NETWORK["closed"] == ("IPAddressDeny=any", "IPAddressAllow=127.0.0.1 ::1")
    deny = (
        "169.254.0.0/16 168.63.129.16 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 "
        "100.64.0.0/10 0.0.0.0/8 198.18.0.0/15 fe80::/10 fc00::/7"
    )
    assert agent_runner.NETWORK["open"] == (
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
        assert one in agent_runner.SANDBOX, one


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
        agent_runner.unit_argv("u", [command], network="closed", cwd="/home/agent", limit=1, env=())


@pytest.mark.parametrize("cwd", ["/home/agentx", "/tmp", "/home", "home/agent", "/home/runner/work"])
def test_a_working_folder_outside_the_agents_home_is_refused(cwd: str) -> None:
    with pytest.raises(AssertionError):
        agent_runner.unit_argv("u", ["/usr/bin/true"], network="closed", cwd=cwd, limit=1, env=())


# --- boxed, through the stand-in ------------------------------------------------------------------


def test_a_units_output_is_capped_and_says_so(machine: LocalMachine) -> None:
    ended = agent_runner.boxed(python("import sys; sys.stdout.write('x' * 5000)"), out_max=1000)
    assert ended.out == b"x" * 1000
    assert ended.cut
    ended = agent_runner.boxed(python("import sys; sys.stdout.write('x' * 1000)"), out_max=1000)
    assert ended.out == b"x" * 1000
    assert not ended.cut
    ended = agent_runner.boxed(python("import sys; sys.stdout.write('x' * 1001)"), out_max=1000)
    assert ended.out == b"x" * 1000
    assert ended.cut


def test_a_units_output_can_go_to_a_file_on_the_runners_side(machine: LocalMachine, tmp_path: Path) -> None:
    sink = tmp_path / "out.bin"
    ended = agent_runner.boxed(
        python("import sys; sys.stdout.buffer.write(bytes(range(256)) * 400)"), out_file=sink, out_max=50_000
    )
    assert ended.out == b""
    assert sink.read_bytes() == (bytes(range(256)) * 400)[:50_000]
    assert ended.cut


def test_a_unit_is_given_its_standard_input_and_its_status_and_errors_come_back(
    machine: LocalMachine,
) -> None:
    ended = agent_runner.boxed(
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
    agent_runner.boxed(python("pass"))
    agent_runner.boxed(python("pass"))
    first, second = (each.name for each in machine.units)
    assert first != second
    assert first.startswith("agent-fix-")


def test_a_unit_past_this_sides_limit_is_stopped_by_name_and_ran_out_even_with_status_0(
    machine: LocalMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_runner, "BACKSTOP_SECONDS", -1)
    ended = agent_runner.boxed(python(SLEEPER), limit=2)
    [only] = machine.units
    assert machine.stopped == [only.name]
    assert [agent_runner.SUDO, agent_runner.SYSTEMCTL, "stop", only.name] in machine.calls
    assert ended.status == 0
    assert ended.stopped
    assert ended.ran_out
    assert ended.out == b"before\n"


def test_a_stop_by_name_that_itself_hangs_raises(
    machine: LocalMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_runner, "BACKSTOP_SECONDS", -1)
    monkeypatch.setattr(agent_runner, "STOP_WAIT_SECONDS", 0.5)
    machine.stop_hangs = True
    with pytest.raises(agent_runner.SandboxError, match="couldn't be stopped"):
        agent_runner.boxed(python(SLEEPER), limit=2)


def test_a_process_of_the_agents_left_alive_after_a_unit_raises(machine: LocalMachine) -> None:
    machine.left = ["4242"]
    with pytest.raises(agent_runner.SandboxError, match="still alive"):
        agent_runner.boxed(python("pass"))
    assert machine.calls[-1] == [agent_runner.PGREP, "-u", "agent"]


# A unit whose command leaves a process behind that holds its output open after the command ends.
HOLDER = """
import subprocess, sys
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
"""


def test_a_unit_whose_output_is_still_held_open_after_it_ends_raises(
    machine: LocalMachine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_runner, "STOP_WAIT_SECONDS", 0.5)
    with pytest.raises(agent_runner.SandboxError, match="still holds its output open"):
        agent_runner.boxed(python(HOLDER))


def test_a_unit_stopped_by_name_with_status_0_didnt_succeed() -> None:
    ended = agent_runner.Ended(0, b"", b"", 1.0, 10, False, True)
    with pytest.raises(agent_issue.AgentIssueError, match="ran out of time"):
        agent_runner.succeeded(ended, "A unit")
    finished = agent_runner.Ended(0, b"", b"", 1.0, 10, False, False)
    assert agent_runner.succeeded(finished, "A unit") is finished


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
    assert agent_runner.Ended(status, b"", b"", seconds, 10, False, stopped).ran_out is ran_out


def test_the_session_and_this_sides_overrun_fit_its_step_with_a_minute_to_spare() -> None:
    assert agent_runner.SESSION_LIMIT_SECONDS == 50 * 60
    assert agent_runner.OVERRUN_MAX_SECONDS == 225
    assert (
        step_seconds("session") >= agent_runner.SESSION_LIMIT_SECONDS + agent_runner.OVERRUN_MAX_SECONDS + 60
    )


def test_a_unit_gets_the_short_limit_unless_it_is_given_another(machine: LocalMachine) -> None:
    agent_runner.boxed(["/usr/bin/true"])
    agent_runner.boxed(["/usr/bin/true"], limit=77)
    assert agent_runner.QUICK_LIMIT_SECONDS == 30
    assert units_seconds(machine) == 30 + 77


# --- what the module's source may hold ------------------------------------------------------------


def test_every_process_is_started_in_one_place_with_its_output_captured() -> None:
    [popen] = assert_starts_and_signals_no_other(SOURCE, [("start", "subprocess.Popen")])
    given = {keyword.arg: ast.unparse(keyword.value) for keyword in popen.keywords}
    for stream in ("stdin", "stdout", "stderr"):
        assert given[stream] == "subprocess.PIPE", stream


@pytest.mark.parametrize("program", ["/usr/bin/python3", "/usr/local/bin/python3.12", "/opt/python"])
def test_the_stand_in_refuses_any_python_but_the_tests_own(machine: LocalMachine, program: str) -> None:
    """The probe must never run here, whichever script would start the machine's Python."""
    with pytest.raises(AssertionError, match="machine's Python"):
        agent_runner.boxed([program, "-c", "pass"])
    assert agent_runner.boxed(python("pass")).status == 0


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
    commands = agent_runner.tools_commands("/t/uv", "/t/node", "/t/npm", "/t/resolv.conf")
    sudo = "/usr/bin/sudo"
    modules = "/opt/agent-tools/lib/node_modules"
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
        ([sudo, "/usr/bin/chown", "-R", "root:root", "/opt/agent-tools"], None),
        ([sudo, "/usr/bin/chmod", "-R", "go-w", "/opt/agent-tools"], None),
    ]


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
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    versions(machine, (0, "12.16.1\n"), (0, "2.1.337 (Claude Code)\n"))
    status, printed = run(monkeypatch, capsys, ["tools"])
    assert status == 0, printed
    ran = [(argv, cwd) for argv, cwd in zip(machine.calls, machine.cwds, strict=True)]
    resolver = tmp_path / "runner-temp" / "agent-resolv.conf"
    expected = agent_runner.tools_commands(
        agent_runner.found("uv"), agent_runner.found("node"), agent_runner.found("npm"), str(resolver)
    )
    assert resolver.read_text() == agent_runner.RESOLVER
    assert ran[: len(expected)] == expected
    assert [argv for argv, _ in ran[len(expected) :]] == [
        ["/opt/agent-tools/bin/pnpm", "--version"],
        ["/opt/agent-tools/bin/claude", "--version"],
    ]


def test_every_program_the_tools_start_is_named_by_its_full_path(
    machine: LocalMachine, on_path: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # `sudo` looks a bare name up on its own path, which starts with folders anyone on the runner can write.
    versions(machine, (0, "12.16.1\n"), (0, "2.1.337 (Claude Code)\n"))
    status, printed = run(monkeypatch, capsys, ["tools"])
    assert status == 0, printed
    assert machine.calls
    for argv in machine.calls:
        assert argv[0].startswith("/"), argv
        if argv[0] == agent_runner.SUDO:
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
