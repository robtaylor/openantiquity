"""What the tests of `infra/` share: stand-ins for the commands the scripts drive, and readers of workflows.

A stand-in is a small Python program put on `PATH` under the name of the command
it replaces, such as `fly` or `gh`. It records each call as a line of JSON in a
log, which `logged_calls` reads back.

`agent_runner.py` and `agent_check.py` name their commands by full path, so a
stand-in on `PATH` can't take their place. They start every process through one
function, `agent_sandbox.start`, and
`LocalMachine` takes that function's place: it runs a unit's command here, as
this user, a service of the fetcher's among them, and answers `sudo`,
`systemctl` and `pgrep` itself. Every test that
reaches `start` goes through `local_machine`, so no test runs a real `sudo`.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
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


def free_port() -> int:
    """A port on 127.0.0.1 that nothing listens on now."""
    with socket.create_server(("127.0.0.1", 0)) as listening:
        return int(listening.getsockname()[1])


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


# A stand-in `gh` for the scripts that keep an issue open under a label (`infra/kept_issue.py`). It
# answers `issue list` with `FAKE_GH_OPEN`, `issue create` with an address, and fails the call whose
# first two words are `FAKE_GH_FAIL`, after logging it.
ISSUE_GH = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
sent = sys.stdin.read() if "--body-file" in args else None
with open(os.environ["FAKE_GH_LOG"], "a") as out:
    out.write(json.dumps({"args": args, "sent": sent}) + "\\n")
if args[:2] == ["issue", "list"]:
    print(os.environ.get("FAKE_GH_OPEN", "[]"))
if args[:2] == ["issue", "create"]:
    print("https://github.com/example/site/issues/7")
if " ".join(args[:2]) == os.environ.get("FAKE_GH_FAIL"):
    sys.exit(1)
"""


def issue_gh(folder: Path) -> dict[str, Path]:
    """`ISSUE_GH` installed in `folder`: the folder to put first on `PATH`, and its log."""
    bin_dir = folder / "bin"
    install_stand_in(bin_dir, "gh", ISSUE_GH)
    return {"bin": bin_dir, "log": folder / "gh.jsonl"}


# Linux gives a process no environment string of 128 KiB or more, its name and `=` counted. The
# runner can't start a step with one, and a step that holds one can't start a program. macOS has no
# such limit, so a test that sets a longer value passes there and fails on GitHub's runner.
ENV_STRING_MAX_BYTES = 128 * 1024


def set_step_env(monkeypatch: Any, settings: Mapping[str, str]) -> None:
    """Set a step's environment, and fail on a value Linux couldn't hold."""
    for name, value in settings.items():
        size = len(f"{name}={value}".encode())
        assert size < ENV_STRING_MAX_BYTES, (
            f"{name} is {size} bytes, more than Linux lets a step's environment hold"
        )
        monkeypatch.setenv(name, value)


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


WORKFLOW_FILES = sorted([*WORKFLOWS_DIR.glob("*.yml"), *WORKFLOWS_DIR.glob("*.yaml")])


def writes(permissions: Any) -> bool:
    """Whether a `permissions:` value grants a write.

    None, no `permissions:` at either level, counts as a write, since a repository's default token may
    write.
    """
    if permissions is None:
        return True
    if isinstance(permissions, str):
        return permissions == "write-all"
    if isinstance(permissions, dict):
        return "write" in permissions.values()
    return False


def every_job() -> list[tuple[str, str, dict[str, Any], Any]]:
    """Every job of every workflow: its file, its name, the job, and the permissions it runs with."""
    found = []
    for path in WORKFLOW_FILES:
        workflow = yaml.safe_load(path.read_text())
        for name, job in workflow.get("jobs", {}).items():
            found.append((path.name, name, job, job.get("permissions", workflow.get("permissions"))))
    return found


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


# What a gate decided by the event alone may read: the event, its name and the repository's owner. Not
# `github.run_attempt` or `github.triggering_actor`, which a re-run changes.
EVENT_ONLY_NAMES = re.compile(r"github\.(?:event\.[A-Za-z0-9_.-]+|event_name|repository_owner)")
QUOTED = re.compile(r"'(?:[^']|'')*'")


# The steps `ci.yml`'s gate runs to say whether a change touches documents alone, its checkout's pin
# aside. The only place they are spelled out: `event_only_gate` and `test_ci_workflow.py` lean on it.
# They run only for a pull request or review into `main`. The checkout takes `main`'s copy of
# `infra/ci_changes.py` at the base commit the event names, and the script asks GitHub to compare two
# commits the event names. A comparison of two fixed commits, by a script fixed at one commit, gives a
# re-run the same answer as the first attempt.
FOR_MAIN = "github.event.pull_request.base.ref == 'main'"
DOCUMENTS_GATE_STEPS: list[dict[str, Any]] = [
    {
        "if": FOR_MAIN,
        "uses": "actions/checkout",
        "timeout-minutes": 1,
        "continue-on-error": True,
        "with": {
            "ref": "${{ github.event.pull_request.base.sha }}",
            "sparse-checkout": "infra/ci_changes.py",
            "sparse-checkout-cone-mode": False,
            "persist-credentials": False,
        },
    },
    {
        "name": "Find whether the change touches documents alone",
        "if": FOR_MAIN,
        "id": "changes",
        "env": {
            "GH_TOKEN": "${{ github.token }}",
            "BASE": "${{ github.event.pull_request.base.sha }}",
            "HEAD": "${{ github.event.review.commit_id || github.event.pull_request.head.sha }}",
        },
        "run": (
            "if [ -f infra/ci_changes.py ]; then\n"
            '  timeout 90 python3 infra/ci_changes.py || echo "only_documents=no" >> "$GITHUB_OUTPUT"\n'
            "else\n"
            '  echo "No infra/ci_changes.py was checked out, so everything runs."\n'
            '  echo "only_documents=no" >> "$GITHUB_OUTPUT"\n'
            "fi\n"
        ),
    },
]
# The steps' answer, or `no` when they were skipped or wrote nothing.
DOCUMENTS_OUTPUT = "${{ steps.changes.outputs.only_documents || 'no' }}"

# A `workflow_run` run for CI's run for a review is the owner's when they sent the review and started the
# attempt. `preview.yml` and `docs-site.yml` both act only then, and their tests build on this.
OWNERS_REVIEW = (
    "github.event.workflow_run.actor.login == github.repository_owner"
    " && github.event.workflow_run.triggering_actor.login == github.repository_owner"
)


def is_documents_gate_steps(steps: Any) -> bool:
    """Whether `steps` are `DOCUMENTS_GATE_STEPS`, with the checkout pinned at any commit."""
    if not isinstance(steps, list) or len(steps) != len(DOCUMENTS_GATE_STEPS):
        return False
    checkout, step = steps
    if not isinstance(checkout, dict) or not str(checkout.get("uses", "")).startswith("actions/checkout@"):
        return False
    return {**checkout, "uses": "actions/checkout"} == DOCUMENTS_GATE_STEPS[
        0
    ] and step == DOCUMENTS_GATE_STEPS[1]


def event_only_gate(job: dict[str, Any]) -> bool:
    """Whether a gate job decides from the event alone, so a re-run gives the first attempt's answer and
    the jobs after it may run again.

    Its `run` output, and any other but one, read nothing but `EVENT_ONLY_NAMES`, and its steps are
    either the one `run: "true"` GitHub requires, or `DOCUMENTS_GATE_STEPS` with the output
    `only_documents` taken from them. A re-run has the first attempt's event, and those steps give the
    same answer for the same event.
    """
    outputs = dict(job.get("outputs") or {})
    steps = job.get("steps")
    if is_documents_gate_steps(steps):
        if outputs.pop("only_documents", None) != DOCUMENTS_OUTPUT:
            return False
    elif steps != [{"run": "true"}]:
        return False
    read = [
        name
        for inner in expressions(outputs)
        for name in re.findall(r"[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+", QUOTED.sub("", inner))
    ]
    return bool(read) and all(EVENT_ONLY_NAMES.fullmatch(name) for name in read)


# --- a reader of GitHub's expressions -------------------------------------------------------------

# Written from GitHub's documentation ("Evaluate expressions in workflows and actions"). It compares
# strings without case, as GitHub does, and gives null for a property that isn't there.
# `test_ci_workflow.py` and `test_preview_workflow.py` read the workflows' own text with it, and
# `test_ci_workflow.py` tests it.

TOKEN = re.compile(
    r"\s*(?:(?P<string>'(?:[^']|'')*')|(?P<number>\d+)|(?P<op>==|!=|&&|\|\||[!(),])"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*|\[\d+\])*))"
)


def tokens(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    at = 0
    end = len(text.rstrip())
    while at < end:
        match = TOKEN.match(text, at)
        assert match is not None, f"the reader doesn't know {text[at:]!r}"
        kind = match.lastgroup
        assert kind is not None
        found.append((kind, match.group(kind)))
        at = match.end()
    return found


def number_of(value: Any) -> float:
    """GitHub's conversion to a number, for comparing values of two types: null and an empty string are
    0, a string that isn't a number is NaN, which equals nothing."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(value)
    except ValueError:
        return math.nan


def text_of(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def equal(left: Any, right: Any) -> bool:
    if isinstance(left, str) and isinstance(right, str):
        return left.lower() == right.lower()
    if type(left) is type(right):
        return left == right
    return number_of(left) == number_of(right)


def truthy(value: Any) -> bool:
    return value not in (None, False, 0, "") and not (isinstance(value, float) and math.isnan(value))


class Reader:
    """Reads one expression against `contexts`, as GitHub would."""

    def __init__(self, text: str, contexts: dict[str, Any]) -> None:
        self.tokens = tokens(text)
        self.at = 0
        self.contexts = contexts

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        token = self.peek()
        assert token is not None, "the expression ends too soon"
        assert value is None or token[1] == value, f"expected {value!r}, found {token[1]!r}"
        self.at += 1
        return token

    def whole(self) -> Any:
        value = self.either()
        assert self.peek() is None, f"the reader stopped at {self.peek()}"
        return value

    def either(self) -> Any:
        value = self.both()
        while self.peek() == ("op", "||"):
            self.take()
            right = self.both()
            value = value if truthy(value) else right
        return value

    def both(self) -> Any:
        value = self.compared()
        while self.peek() == ("op", "&&"):
            self.take()
            right = self.compared()
            value = right if truthy(value) else value
        return value

    def compared(self) -> Any:
        """`!` binds tighter than a comparison, as in GitHub's runner: `!a == b` is `(!a) == b`."""
        value = self.negated()
        if self.peek() in (("op", "=="), ("op", "!=")):
            _, op = self.take()
            right = self.negated()
            same = equal(value, right)
            return same if op == "==" else not same
        return value

    def negated(self) -> Any:
        if self.peek() == ("op", "!"):
            self.take()
            return not truthy(self.negated())
        return self.single()

    def single(self) -> Any:
        kind, value = self.take()
        if (kind, value) == ("op", "("):
            inner = self.either()
            self.take(")")
            return inner
        if kind == "string":
            return value[1:-1].replace("''", "'")
        if kind == "number":
            return int(value)
        assert kind == "name", f"unexpected {value!r}"
        if self.peek() == ("op", "("):
            return self.call(value)
        if value in ("true", "false", "null"):
            return {"true": True, "false": False, "null": None}[value]
        found: Any = self.contexts
        for part in re.findall(r"[A-Za-z_][A-Za-z0-9_-]*|\[\d+\]", value):
            if part.startswith("["):
                index = int(part[1:-1])
                found = found[index] if isinstance(found, list) and index < len(found) else None
            else:
                found = found.get(part) if isinstance(found, dict) else None
        return found

    def call(self, name: str) -> Any:
        self.take("(")
        given = [self.either()]
        while self.peek() == ("op", ","):
            self.take()
            given.append(self.either())
        self.take(")")
        if name == "startsWith":
            return text_of(given[0]).lower().startswith(text_of(given[1]).lower())
        if name == "format":
            return re.sub(r"\{(\d+)\}", lambda m: text_of(given[1 + int(m[1])]), text_of(given[0]))
        raise AssertionError(f"the reader doesn't know the function {name}")


def evaluate(expression: str, contexts: dict[str, Any]) -> Any:
    """The value of `${{ expression }}`, or of a bare expression as an `if:` holds."""
    inner = expression.strip()
    if inner.startswith("${{"):
        assert inner.endswith("}}"), expression
        assert inner.count("${{") == 1, expression
        inner = inner[3:-2]
    return Reader(inner, contexts).whole()


def interpolated(template: str, contexts: dict[str, Any]) -> str:
    """A string with each `${{ }}` in it replaced by its value, as a concurrency group is."""
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: text_of(evaluate(m[1], contexts)), template)


def secrets_named(value: Any) -> list[str]:
    """Every `${{ }}` expression in a value that mentions secrets, whole, in the order they come.

    GitHub reads `secrets` without regard to case, so `SECRETS.X` and `toJSON(Secrets)` count too.
    """
    return [inner for inner in expressions(value) if re.search(r"\bsecrets\b", inner, re.I)]


# --- a machine for agent_sandbox.py's units -------------------------------------------------------


@dataclass
class Unit:
    """One unit `agent_sandbox.boxed` asked systemd for, as `LocalMachine` read it from the command."""

    name: str
    argv: list[str]
    cwd: str
    env: dict[str, str]
    properties: list[str]
    # The names in the runner's own environment when the unit was started.
    runner_names: frozenset[str]


@dataclass
class LocalMachine:
    """Stands in for the runner's `sudo`, systemd, `systemctl` and `pgrep`, behind `agent_sandbox.start`.

    A unit's command runs here as this user, in its working folder, with the unit's `--setenv` values
    and nothing of this process's environment. A command named in `programs` runs the local command
    given there, with the unit's own arguments after it. Any other command runs as itself when its path
    is here, and else by its name on `PATH`. Any other `sudo` command, such as `useradd`, and any
    command named in `answers`, is answered with a status and an output and runs nothing.
    """

    sandbox: Any
    home: Path
    programs: dict[str, list[str]] = field(default_factory=dict)
    # Commands the runner's side starts itself, such as `curl`, each run as the local command given,
    # with the call's own arguments after it.
    runner_programs: dict[str, list[str]] = field(default_factory=dict)
    # The fetcher's services, the units with a user systemd makes: each command that starts with a key
    # runs the local command given in its place, with the rest of the unit's arguments after it, and the
    # unit's environment and `service_env`. Any other service fails the test.
    services: dict[tuple[str, ...], list[str]] = field(default_factory=dict)
    service_env: dict[str, str] = field(default_factory=dict)
    answers: dict[str, tuple[int, str]] = field(default_factory=dict)
    # What `pgrep -u agent` lists: the agent's processes left alive.
    left: list[str] = field(default_factory=list)
    # What `systemctl list-units` lists: units left running after their step. Stopping the last of them
    # ends the processes in `left` after `pgrep` has listed them `goes_after` more times, or never when
    # that is None.
    lingering: list[str] = field(default_factory=list)
    goes_after: int | None = 0
    # Whether `systemctl stop` hangs rather than stopping the unit.
    stop_hangs: bool = False
    calls: list[list[str]] = field(default_factory=list)
    # The working folder each call was given, beside `calls`.
    cwds: list[str | None] = field(default_factory=list)
    units: list[Unit] = field(default_factory=list)
    stopped: list[str] = field(default_factory=list)
    started: dict[str, subprocess.Popen[bytes]] = field(default_factory=dict)
    processes: list[subprocess.Popen[bytes]] = field(default_factory=list)

    def start(self, argv: list[str], cwd: str | None = None) -> subprocess.Popen[bytes]:
        argv = [str(arg) for arg in argv]
        self.calls.append(argv)
        self.cwds.append(cwd)
        sandbox = self.sandbox
        # Every program the runner's side starts, and every one it starts through `sudo`, by its full path.
        assert argv[0].startswith("/"), f"a program not named by its full path: {argv}"
        if argv[0] == sandbox.SUDO:
            assert len(argv) > 1, argv
            assert argv[1].startswith("/"), f"a program sudo would look up on its own path: {argv}"
        if argv[:2] == [sandbox.SUDO, sandbox.SYSTEMD_RUN]:
            return self.unit(argv)
        if argv[:2] == [sandbox.SYSTEMCTL, "list-units"]:
            listed = "".join(f"{name} loaded active running A unit\n" for name in self.lingering)
            return self.answer(0, listed)
        if argv[:3] == [sandbox.SUDO, sandbox.SYSTEMCTL, "stop"]:
            assert argv[3:], "a stop names a unit"
            self.stopped += argv[3:]
            for name in argv[3:]:
                if name in self.lingering:
                    self.lingering.remove(name)
                    if not self.lingering and self.goes_after == 0:
                        self.left = []
            if self.stop_hangs:
                return self.local([sys.executable, "-c", "import time; time.sleep(30)"])
            for name in argv[3:]:
                stopping = self.started.get(name)
                if stopping is not None and stopping.poll() is None:
                    stopping.terminate()
            return self.answer(0, "")
        if argv[0] == sandbox.PGREP:
            # As procps does: 2 for a user it doesn't know, 1 for no process, 0 with the list.
            if self.answers.get(f"{sandbox.ID} -u {sandbox.AGENT}", (0, ""))[0] != 0:
                return self.answer(2, "")
            listed = "".join(f"{pid}\n" for pid in self.left)
            if self.left and not self.lingering and self.goes_after:
                self.goes_after -= 1
                if not self.goes_after:
                    self.left = []
            return self.answer(0 if listed else 1, listed)
        if argv[0] in self.runner_programs:
            return self.local([*self.runner_programs[argv[0]], *argv[1:]])
        program = argv[1] if argv[0] == sandbox.SUDO and len(argv) > 1 else argv[0]
        for name in (" ".join(argv), program):
            if name in self.answers:
                return self.answer(*self.answers[name])
        if argv[0] == sandbox.SUDO:
            return self.answer(0, "")
        raise AssertionError(f"agent_sandbox started a command the test didn't expect: {argv}")

    def unit(self, argv: list[str]) -> subprocess.Popen[bytes]:
        command = argv[argv.index("--") + 1 :]
        options = argv[2 : argv.index("--")]
        named = {
            key: value for key, _, value in (o[2:].partition("=") for o in options if o.startswith("--"))
        }
        env = dict(o[len("--setenv=") :].split("=", 1) for o in options if o.startswith("--setenv="))
        properties = [options[at + 1] for at, option in enumerate(options) if option == "-p"]
        unit = Unit(
            named["unit"],
            command,
            named.get("working-directory", ""),
            env,
            properties,
            frozenset(os.environ),
        )
        self.units.append(unit)
        if "DynamicUser=yes" in properties:
            assert "uid" not in named, "a service runs as a user systemd makes for it"
            return self.service(unit)
        if command[0] in self.programs:
            local = [*self.programs[command[0]], *command[1:]]
        elif Path(command[0]).name.startswith("python") and command[0] != sys.executable:
            # The probe is never run here: a test that runs Python in a unit names a stand-in for it, or
            # runs the test's own interpreter. Any other Python, the machine's among them, is refused,
            # whichever script started it.
            raise AssertionError(
                f"a unit would run the machine's Python, which a test must stand in for: {command}"
            )
        elif Path(command[0]).exists():
            local = command
        else:
            found = shutil.which(Path(command[0]).name)
            assert found, f"no local command stands in for {command[0]}"
            local = [found, *command[1:]]
        process = self.local(local, cwd=unit.cwd, env={"HOME": str(self.home), "USER": "agent", **env})
        self.started[unit.name] = process
        return process

    def service(self, unit: Unit) -> subprocess.Popen[bytes]:
        """A service of the fetcher's, run as the local command `services` gives for it."""
        found = [
            [*given, *unit.argv[len(prefix) :]]
            for prefix, given in self.services.items()
            if tuple(unit.argv[: len(prefix)]) == prefix
        ]
        assert len(found) == 1, f"no one local command stands in for the service {unit.argv}"
        process = self.local(found[0], env={**unit.env, **self.service_env})
        self.started[unit.name] = process
        return process

    def local(
        self, argv: list[str], cwd: str | None = None, env: dict[str, str] | None = None
    ) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env if env is not None else {"PATH": os.environ["PATH"]},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.processes.append(process)
        return process

    def answer(self, status: int, out: str) -> subprocess.Popen[bytes]:
        script = "import sys; sys.stdout.write(sys.argv[1]); sys.exit(int(sys.argv[2]))"
        return self.local([sys.executable, "-c", script, out, str(status)])

    def close(self) -> None:
        """Ends whatever this machine started that is still running. Only a test does this."""
        for process in self.processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None and not stream.closed:
                    with contextlib.suppress(OSError, ValueError):
                        stream.close()


@contextlib.contextmanager
def local_machine(monkeypatch: Any, sandbox: Any, home: Path) -> Iterator[LocalMachine]:
    """`agent_sandbox`'s `start` replaced by a `LocalMachine` whose agent's home is `home`, for one test.

    `sandbox` is the test's copy of `agent_sandbox.py`, the one the runner, the check and `agent_fix.py`
    import. Its `AGENT_HOME` becomes `home`.
    """
    machine = LocalMachine(sandbox, home)
    machine.answers[f"{sandbox.ID} -u {sandbox.AGENT}"] = (0, "1002\n")
    monkeypatch.setattr(sandbox, "AGENT_HOME", str(home))
    monkeypatch.setattr(sandbox, "start", machine.start)
    try:
        yield machine
    finally:
        machine.close()
