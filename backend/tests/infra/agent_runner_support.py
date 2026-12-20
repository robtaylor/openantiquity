"""What the tests of `infra/agent_runner.py` share: the scripts, loaded once and in order, the
stand-in machine's fixtures as plain functions, and the helpers more than one of the files uses.

`test_agent_runner.py` says what the stand-ins are and why.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    LocalMachine,
    assert_no_runner_commands,
    init,
    load_script,
    load_workflow,
    local_machine,
    set_step_env,
    steps,
)

# The rules first: the scripts after them import the module by name, and must find this one.
agent_rules = load_script(REPO_ROOT / "infra" / "agent_rules.py")
agent_issue = load_script(REPO_ROOT / "infra" / "agent_issue.py")
agent_api = load_script(REPO_ROOT / "infra" / "agent_api.py")
agent_runner = load_script(REPO_ROOT / "infra" / "agent_runner.py")
agent_words = load_script(REPO_ROOT / "infra" / "agent_words.py")
agent_fix = load_script(REPO_ROOT / "infra" / "agent_fix.py")
agent_probe = load_script(REPO_ROOT / "infra" / "agent_probe.py")

# The tools a fix run's init message names: it calls the sub-agent tool `Task`.
FIX_TOOLS = ["Bash", "Edit", "Glob", "Grep", "Read", "Skill", "StructuredOutput", "Task", "Write"]
# The skills the init message of a session with a key named at Claude Code 2.1.337, in its order.
FIX_SKILLS = [
    "deep-research",
    "dataviz",
    "update-config",
    "verify",
    "debug",
    "code-review",
    "simplify",
    "batch",
    "fewer-permission-prompts",
    "doctor",
    "loop",
    "claude-api",
    "workflow-authoring",
    "run",
    "run-skill-generator",
    "plugin-authoring",
]


def fix_init(**changes: Any) -> dict[str, Any]:
    """A fix run's init message, locked down as the workflow asks, with `changes` made to it."""
    return init(**({"tools": FIX_TOOLS, "skills": FIX_SKILLS} | changes))


SHA = "0123456789abcdef0123456789abcdef01234567"
PY = sys.executable


def git(where: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=where, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def home_fixture(tmp_path: Path) -> Path:
    """The agent's home, here."""
    found = tmp_path / "home-agent"
    found.mkdir()
    return found


def machine_fixture(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalMachine]:
    temp = tmp_path / "runner-temp"
    temp.mkdir()
    monkeypatch.setenv("RUNNER_TEMP", str(temp))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", agent_rules.BOT_NAME)
        monkeypatch.setenv(f"GIT_{who}_EMAIL", agent_rules.BOT_EMAIL)
    with local_machine(monkeypatch, agent_runner, home) as found:
        yield found


def run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str], **env: str
) -> tuple[int, str]:
    set_step_env(monkeypatch, env)
    status = agent_runner.main(argv)
    printed = capsys.readouterr()
    assert_no_runner_commands(printed.out + printed.err)
    return status, printed.out + printed.err


def unit(
    network: str = "closed", env: tuple[tuple[str, str], ...] = (), cwd: str = "/home/agent"
) -> list[str]:
    return agent_runner.unit_argv(
        "agent-fix-1-1", ["/usr/bin/true", "x"], network=network, cwd=cwd, limit=60, env=env
    )


SLEEPER = """
import signal, sys, time
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
print("before", flush=True)
time.sleep(30)
print("after", flush=True)
"""


def step_seconds(name: str) -> int:
    """The limit the workflow gives the fix job's step of this id."""
    [step] = [each for each in steps(load_workflow("agent-fix.yml"), "fix") if each.get("id") == name]
    return step["timeout-minutes"] * 60


def units_seconds(machine: LocalMachine) -> int:
    """The limits of every unit started, added up: the longest they can take when systemd keeps each to
    its own. A unit that systemd lets outlive its limit is budgeted for only in the session's step, the
    one that leaves a note. In another step GitHub ends the step then, and the comment says the fix job
    failed."""
    limits = [
        int(each.removeprefix("RuntimeMaxSec="))
        for unit in machine.units
        for each in unit.properties
        if each.startswith("RuntimeMaxSec=")
    ]
    assert len(limits) == len(machine.units), "every unit has a limit"
    return sum(limits)


def rule(chain: str, address: str = "172.18.0.2") -> list[str]:
    return [chain, "-s", address, "-m", "conntrack", "--ctstate", "NEW", "-j", "DROP"]


def lines(*messages: Any) -> bytes:
    return b"".join((m if isinstance(m, bytes) else json.dumps(m).encode()) + b"\n" for m in messages)


def call(use: str, name: str, given: dict[str, Any], parent: str | None = None) -> dict[str, Any]:
    """An assistant message calling the tool `name`, the session's own or, with `parent`, a sub-agent's."""
    block = {"type": "tool_use", "id": use, "name": name, "input": given}
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {"content": [block]}}


def answer(use: str, text: str, parent: str | None = None, **more: Any) -> dict[str, Any]:
    """The tool result for the call `use`, with `more` on its block, such as `is_error`."""
    block = {"type": "tool_result", "tool_use_id": use, "content": text, **more}
    return {"type": "user", "parent_tool_use_id": parent, "message": {"content": [block]}}


def denied(*uses: str) -> dict[str, Any]:
    """A successful result message whose permission denials name the calls `uses`."""
    denials = [{"tool_name": "Skill", "tool_use_id": use, "tool_input": {}} for use in uses]
    return {"type": "result", "subtype": "success", "permission_denials": denials}
