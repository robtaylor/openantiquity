"""What the tests of `infra/agent_sandbox.py`, `infra/agent_runner.py` and `infra/agent_check.py` share:
the scripts, loaded once and in order, the stand-in machine's fixtures as plain functions, and the helpers
more than one of the files uses.

`test_agent_runner.py` says what the stand-ins are and why.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    LocalMachine,
    assert_no_runner_commands,
    free_port,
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
agent_fetch = load_script(REPO_ROOT / "infra" / "agent_fetch.py")
agent_time = load_script(REPO_ROOT / "infra" / "agent_time.py")
# The units beneath the runner, the check and `agent_fix.py`, which import it by name.
agent_sandbox = load_script(REPO_ROOT / "infra" / "agent_sandbox.py")
agent_runner = load_script(REPO_ROOT / "infra" / "agent_runner.py")
# The check after the runner, which it imports by name.
agent_check = load_script(REPO_ROOT / "infra" / "agent_check.py")
agent_words = load_script(REPO_ROOT / "infra" / "agent_words.py")
agent_fix = load_script(REPO_ROOT / "infra" / "agent_fix.py")
agent_probe = load_script(REPO_ROOT / "infra" / "agent_probe.py")
# The stand-in replaces `start` in this copy, so every script must call this one and no other.
for _script in (agent_runner, agent_check, agent_fix):
    assert _script.agent_sandbox is agent_sandbox, f"{_script.__name__} imported another agent_sandbox"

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
    with local_machine(monkeypatch, agent_sandbox, home) as found:
        yield found


def run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    *,
    script: Any = agent_runner,
    **env: str,
) -> tuple[int, str]:
    """`script`'s `main(argv)`, `agent_runner`'s unless another is given, with `env` set as a step's."""
    set_step_env(monkeypatch, env)
    status = script.main(argv)
    printed = capsys.readouterr()
    assert_no_runner_commands(printed.out + printed.err)
    return status, printed.out + printed.err


def unit(
    network: str = "closed", env: tuple[tuple[str, str], ...] = (), cwd: str = "/home/agent"
) -> list[str]:
    return agent_sandbox.unit_argv(
        "agent-fix-1-1", ["/usr/bin/true", "x"], network=network, cwd=cwd, limit=60, env=env
    )


# A stand-in for Smokescreen: `agent_fetch_support`'s stand-in proxy, listening where its arguments say,
# forwarding to the sites its configuration names, answering 502 for one it calls unreachable and 407 for
# any other address, as Smokescreen does for a name that doesn't resolve and for an address it denies.
# It writes its arguments down and a line to standard error, and with `"listen": false` listens nowhere.
# It runs until it is stopped.
SMOKESCREEN = """
import json, sys, threading
sys.path.insert(0, {support!r})
from agent_fetch_support import StandInProxy
config = json.loads(open({config!r}).read())
args = sys.argv[1:]
with open({seen!r}, "a") as out:
    out.write(json.dumps(args) + "\\n")
print("##[error]smokescreen's own words", file=sys.stderr, flush=True)
if config.get("listen", True):
    at = (args[args.index("--listen-ip") + 1], int(args[args.index("--listen-port") + 1]))
    proxy = StandInProxy(at)
    proxy.sites.update(config.get("sites", {{}}))
    proxy.unreachable.update(config.get("unreachable", []))
    proxy.__enter__()
threading.Event().wait()
"""


def fetcher_fixture(machine: LocalMachine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The fetcher's two services here: the stand-in for Smokescreen at a port of 127.0.0.1 nothing
    holds, in place of 127.0.0.2, and the real front, run with the test's own interpreter. The test
    writes the stand-in's configuration with `config`, sites among it, and reads its arguments from
    `seen`."""
    monkeypatch.setattr(agent_sandbox, "SMOKESCREEN_ADDRESS", ("127.0.0.1", free_port()))
    config = tmp_path / "smokescreen.json"
    config.write_text("{}")
    seen = tmp_path / "smokescreen-seen.jsonl"
    stand_in = tmp_path / "smokescreen.py"
    stand_in.write_text(
        SMOKESCREEN.format(support=str(Path(__file__).resolve().parent), config=str(config), seen=str(seen))
    )
    machine.services[(agent_sandbox.SMOKESCREEN,)] = [PY, str(stand_in)]
    machine.services[(agent_sandbox.PYTHON, "-I", agent_sandbox.FETCH_SCRIPT)] = [
        PY,
        "-I",
        str(REPO_ROOT / "infra" / "agent_fetch.py"),
    ]
    return {"config": config, "seen": seen}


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
    """The limits of every unit of the agent's started, added up: the longest they can take when systemd
    keeps each to its own. A unit that systemd lets outlive its limit is budgeted for only in the
    session's step, the one that leaves a note. In another step GitHub ends the step then, and the
    comment says the fix job failed.

    The fetcher's services run beside the agent's units, so their limits aren't added. A step that starts
    the fetcher adds `agent_sandbox.FETCHER_WAITS_SECONDS`, the longest its starting and stopping take."""
    agents = [unit for unit in machine.units if "DynamicUser=yes" not in unit.properties]
    limits = [
        int(each.removeprefix("RuntimeMaxSec="))
        for unit in agents
        for each in unit.properties
        if each.startswith("RuntimeMaxSec=")
    ]
    assert len(limits) == len(agents), "every unit has a limit"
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


# --- what a script's source may hold ---------------------------------------------------------------

# The modules whose functions start or signal a process, by their dotted names.
PROCESS_MODULES = frozenset(
    {"subprocess", "os", "pty", "asyncio", "multiprocessing", "signal", "concurrent.futures"}
)
# Their functions and classes that start a process.
STARTERS = frozenset(
    {
        "Popen",
        "run",
        "call",
        "check_call",
        "check_output",
        "getoutput",
        "getstatusoutput",
        "system",
        "popen",
        "fork",
        "forkpty",
        "posix_spawn",
        "posix_spawnp",
        "create_subprocess_exec",
        "create_subprocess_shell",
        "Process",
        "Pool",
        "ProcessPoolExecutor",
        "spawn",
        *(f"exec{form}" for form in ("l", "le", "lp", "lpe", "v", "ve", "vp", "vpe")),
        *(f"spawn{form}" for form in ("l", "le", "lp", "lpe", "v", "ve", "vp", "vpe")),
    }
)
# Calls that signal a process, by whatever they are reached through.
SIGNALLERS = frozenset({"kill", "killpg", "terminate", "send_signal", "pidfd_send_signal", "pthread_kill"})
# Modules a script of the agent's may not import unless its entry allows it, since each is a way to start
# a process, or to reach a module, that the names above don't see. None of the scripts imports one.
REFUSED_IMPORTS = frozenset({"multiprocessing", "pty", "concurrent.futures", "importlib"})


def imported_modules(tree: ast.AST) -> set[str]:
    """The modules a source imports, by `import` and by `from ... import`. A relative import of the
    package itself names no module, and adds none."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            found.add(node.module)
    return found


def dotted(node: ast.expr) -> list[str] | None:
    """`a.b.c` as `["a", "b", "c"]`, or None when the expression isn't a chain of names."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    return [node.id, *reversed(parts)]


def within(module: str, names: frozenset[str]) -> bool:
    """Whether `module`, dotted, is one of `names` or inside one."""
    return any(module == name or module.startswith(name + ".") for name in names)


def module_aliases(tree: ast.AST) -> dict[str, str]:
    """Each name bound to a module of `PROCESS_MODULES` or a part of one: by `import M`, `import M as A`
    and `from P import M`, and by a plain assignment of such a name, such as `sp = subprocess`."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    aliases[top] = top
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                full = f"{node.module}.{alias.name}"
                if any(within(name, frozenset({full})) for name in PROCESS_MODULES):
                    aliases[alias.asname or alias.name] = full
    aliases = {name: module for name, module in aliases.items() if leads_to_process(module)}
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign | ast.AnnAssign | ast.NamedExpr) and node.value is not None:
                chain = dotted(node.value)
                if chain is None or chain[0] not in aliases:
                    continue
                module = ".".join([aliases[chain[0]], *chain[1:]])
                if not leads_to_process(module):
                    continue
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name) and aliases.get(target.id) != module:
                        aliases[target.id] = module
                        changed = True
    return aliases


def leads_to_process(module: str) -> bool:
    """Whether `module` is a process module, a part of one, or a package that holds one."""
    return within(module, PROCESS_MODULES) or any(name.startswith(module + ".") for name in PROCESS_MODULES)


def in_annotations(tree: ast.AST) -> set[ast.AST]:
    """The nodes of annotations that call nothing, which name a type and start nothing."""
    found: set[ast.AST] = set()
    roots: list[ast.expr | None] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            roots.append(node.annotation)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            roots.append(node.returns)
        elif isinstance(node, ast.AnnAssign):
            roots.append(node.annotation)
    for root in roots:
        if root is not None and not any(isinstance(each, ast.Call) for each in ast.walk(root)):
            found |= set(ast.walk(root))
    return found


def assert_starts_and_signals_no_other(
    source: str, starts: Sequence[tuple[str, str]], allowed_imports: frozenset[str] = frozenset()
) -> list[ast.expr]:
    """Fail unless the only references in `source` to a function that starts a process are `starts`,
    each as the function it is in and the reference as written, such as `("start", "subprocess.Popen")`,
    and unless nothing in it signals a process. Gives each reference, in `starts`' order: the call it is
    the callee of, or the reference itself.

    A reference is to a function in `STARTERS` reached through one of `PROCESS_MODULES`, by its own name
    or an alias of it, directly or through another module's attribute, as `agent_runner.subprocess.run`
    is, or to such a function imported by name. It counts whether or not it is called, so a starter can't
    be copied to another name or handed to another function. An annotation that calls nothing is no
    reference. The scripts' own `run` and `start` are neither. A module of `REFUSED_IMPORTS` imported, or
    `__import__` named, fails it unless `allowed_imports` names it.
    """
    tree = ast.parse(source)
    for module in imported_modules(tree):
        refused = within(module, REFUSED_IMPORTS) and not within(module, allowed_imports)
        assert not refused, f"a module that can start a process is imported: {module}"
    aliases = module_aliases(tree)
    # The process modules' functions imported by name, under the names they are used by.
    by_name = {
        alias.asname or alias.name: alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module and within(node.module, PROCESS_MODULES)
        for alias in node.names
    }
    skipped = in_annotations(tree)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    inside: dict[ast.AST, str] = {}
    # Outer functions are walked before the ones inside them, so each node ends with its innermost.
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for inner in ast.walk(node):
                inside[inner] = node.name
    started: list[tuple[str, str, ast.expr]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "__import__":
            assert "__import__" in allowed_imports, "__import__ is named"
        if isinstance(node, ast.Attribute):
            # A method of anything signals, whatever it is reached through: an item, a call's result, a name.
            assert node.attr not in SIGNALLERS, f"a process is signalled: {ast.unparse(node)}"
        if not isinstance(node, ast.Attribute | ast.Name) or node in skipped:
            continue
        if isinstance(node, ast.Name) and isinstance(parents.get(node), ast.Attribute):
            continue
        chain = dotted(node)
        if chain is None:
            continue
        *through, name = chain
        if not through:
            real = by_name.get(name)
            assert real not in SIGNALLERS, f"a process is signalled: {name}"
            if real not in STARTERS:
                continue
        else:
            path = [aliases.get(through[0], through[0]), *through[1:]]
            modules = {".".join(path[:end]) for end in range(1, len(path) + 1)} | set(path)
            if name not in STARTERS or not any(within(each, PROCESS_MODULES) for each in modules):
                continue
        parent = parents.get(node)
        used = parent if isinstance(parent, ast.Call) and parent.func is node else node
        started.append((inside.get(node, "<module>"), ast.unparse(node), used))
    assert "signal" not in imported_modules(tree), "the signal module is imported"
    assert sorted((where, callee) for where, callee, _ in started) == sorted(starts), [
        (where, callee) for where, callee, _ in started
    ]
    return [next(used for where, callee, used in started if (where, callee) == each) for each in starts]


# --- what a script may read of the sandbox's ---------------------------------------------------------

# The names a module's test stand-in holds for the sandbox's module.
SANDBOX_NAMES = frozenset({"agent_sandbox", "sandbox"})


def replaced_names(sources: Iterable[str]) -> set[str]:
    """The names tests replace on the sandbox's module, by `setattr(agent_sandbox, "NAME", ...)` however
    it is laid out, on `monkeypatch` or not."""
    found: set[str] = set()
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call) or len(node.args) < 2:
                continue
            callee = dotted(node.func)
            target, name = node.args[0], node.args[1]
            if (
                callee is not None
                and callee[-1] == "setattr"
                and isinstance(target, ast.Name)
                and target.id in SANDBOX_NAMES
                and isinstance(name, ast.Constant)
                and isinstance(name.value, str)
            ):
                found.add(name.value)
    return found


def early_reads(source: str, replaced: set[str]) -> list[str]:
    """Each place `source` holds on to a name of the sandbox's that a test replaces, so the test's
    replacement wouldn't reach it: a copy by `from agent_sandbox import`, or `agent_sandbox.NAME`, through
    any alias of the module, read when the module or a class is loaded, or in a default argument or a
    decorator. A read inside a function's body happens at the call, and is fine."""
    tree = ast.parse(source)
    found: list[str] = []
    aliases = {"agent_sandbox"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            aliases |= {alias.asname or alias.name for alias in node.names if alias.name == "agent_sandbox"}
        elif isinstance(node, ast.ImportFrom) and node.module == "agent_sandbox":
            copied = {alias.name for alias in node.names}
            found += [f"copied: {name}" for name in sorted(copied & replaced | copied & {"*"})]
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Name) and node.value.id in aliases:
            aliases |= {target.id for target in node.targets if isinstance(target, ast.Name)}

    def visit(node: ast.AST, deferred: bool) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            for each in getattr(node, "decorator_list", []):
                visit(each, deferred)
            visit(node.args, deferred)
            for each in node.body if isinstance(node.body, list) else [node.body]:
                visit(each, True)
            return
        if (
            not deferred
            and isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in aliases
            and node.attr in replaced
        ):
            found.append(f"read early: {ast.unparse(node)}")
        for child in ast.iter_child_nodes(node):
            visit(child, deferred)

    visit(tree, False)
    return found
