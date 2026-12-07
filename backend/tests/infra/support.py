"""What the tests of `infra/` share: stand-ins for the commands the scripts drive, and readers of workflows.

A stand-in is a small Python program put on `PATH` under the name of the command
it replaces, such as `fly` or `gh`. It records each call as a line of JSON in a
log, which `logged_calls` reads back.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import stat
import subprocess
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
# A real session of the issue agent, cut down. `test_agent_lockdown.py` says where it came from.
PROBE_SESSION = Path(__file__).resolve().parent / "fixtures" / "agent" / "probe-session.json"


def init(**changes: Any) -> dict[str, Any]:
    """The first message of an agent's session locked down as the issue agent's workflows ask, with
    `changes` made to it."""
    return {
        "type": "system",
        "subtype": "init",
        "tools": ["Glob", "Grep", "Read", "StructuredOutput"],
        "mcp_servers": [],
        "permissionMode": "default",
        **changes,
    }


def install_stand_in(bin_dir: Path, name: str, source: str) -> Path:
    """Write `source` as an executable called `name` in `bin_dir`, which is made if it isn't there."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stand_in = bin_dir / name
    stand_in.write_text(source)
    stand_in.chmod(stand_in.stat().st_mode | stat.S_IXUSR)
    return stand_in


def logged_calls(log: Path) -> list[dict[str, Any]]:
    """Each call a stand-in recorded, in order. An empty list when it was never called."""
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines()]


def script_env(bin_dir: Path, *, drop: Iterable[str] = (), **extra: str) -> dict[str, str]:
    """This process's environment with `bin_dir` first on `PATH`, every name starting with one in `drop`
    left out, and `extra` added.

    `GITHUB_ACTIONS` is always left out, so a test run on GitHub's runners sees what one run here does.
    """
    dropped = (*drop, "GITHUB_ACTIONS")
    environ = {name: value for name, value in os.environ.items() if not name.startswith(dropped)}
    environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    return environ | extra


def load_script(path: Path) -> Any:
    """A fresh copy of a script in `infra/`, loaded as a module."""
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    return module


def run_main(path: Path, argv: Sequence[str], environ: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run a script's `main(argv)` in this process, with exactly `environ` as its environment.

    Gives what running it as a program would: its exit status, and what it wrote to standard output
    and standard error. A `SystemExit` gives its status, as Python's own exit would. Any other exception
    is let through, so the test that meets it fails. The commands it runs, such as a stand-in on `PATH`,
    are still programs.
    """
    script = load_script(path)
    out, err = io.StringIO(), io.StringIO()
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(environ)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code: object = script.main(list(argv))
            except SystemExit as stop:
                code = stop.code
                if code is not None and not isinstance(code, int):
                    sys.stderr.write(f"{code}\n")
                    code = 1
    finally:
        os.environ.clear()
        os.environ.update(saved)
    status = 0 if code is None else code
    assert isinstance(status, int)
    return subprocess.CompletedProcess([str(path), *argv], status, out.getvalue(), err.getvalue())


def use_env(monkeypatch: Any, environ: dict[str, str]) -> None:
    """Make `environ` this process's whole environment for one test, through pytest's `monkeypatch`."""
    for name in list(os.environ):
        if name not in environ:
            monkeypatch.delenv(name)
    for name, value in environ.items():
        monkeypatch.setenv(name, value)


# How GitHub's runner splits a step's output into lines.
RUNNER_LINE_END = re.compile(r"\r\n|\r|\n")


def assert_no_runner_commands(output: str) -> None:
    """Fail when any line of `output` is one GitHub's runner would read as a command to it.

    The runner reads `::name::` at the start of a line, once leading whitespace is trimmed, and
    `##[name]` anywhere in a line (actions/runner, ActionCommand.cs and ActionCommandManager.cs).
    """
    for line in RUNNER_LINE_END.split(output):
        assert not line.strip().startswith("::"), line
        assert "##[" not in line, line


def flag(command: list[str], *names: str) -> list[str]:
    """Every value given to a flag, in order."""
    return [command[i + 1] for i, arg in enumerate(command) if arg in names]


def is_code(line: str) -> bool:
    """Whether a line of YAML is something other than blank or a comment."""
    return bool(line.strip()) and not line.strip().startswith("#")


def load_workflow(name: str) -> dict[Any, Any]:
    loaded = yaml.safe_load((WORKFLOWS_DIR / name).read_text())
    assert isinstance(loaded, dict), name
    return loaded


def triggers(workflow: dict[Any, Any]) -> Any:
    # YAML 1.1 reads the key `on` as true.
    return workflow.get("on", workflow.get(True))


def jobs(workflow: dict[Any, Any]) -> dict[str, dict[str, Any]]:
    return workflow["jobs"]


def steps(workflow: dict[Any, Any], job: str) -> list[dict[str, Any]]:
    return jobs(workflow)[job].get("steps", [])


def strings(value: Any) -> list[str]:
    """Every string in a value parsed from YAML, keys and values alike."""
    if isinstance(value, dict):
        return [text for key, inner in value.items() for text in (*strings(key), *strings(inner))]
    if isinstance(value, list):
        return [text for inner in value for text in strings(inner)]
    return [value] if isinstance(value, str) else []


def expressions(value: Any) -> list[str]:
    """The inside of every `${{ }}` in a value parsed from YAML, stripped."""
    return [inner.strip() for text in strings(value) for inner in re.findall(r"\$\{\{(.*?)\}\}", text, re.S)]


def secrets_named(value: Any) -> list[str]:
    """Every `${{ }}` expression in a value that mentions secrets, whole, in the order they come."""
    return [inner for inner in expressions(value) if re.search(r"\bsecrets\b", inner)]
