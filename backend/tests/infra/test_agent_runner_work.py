"""`infra/agent_runner.py clone`, `install` and `session`, through the stand-ins `test_agent_runner.py`
describes.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fetch_support import origins
from tests.infra.agent_runner_support import (
    FIX_SKILLS,
    FIX_TOOLS,
    PY,
    SHA,
    SLEEPER,
    agent_api,
    agent_check,
    agent_fetch,
    agent_issue,
    agent_rules,
    agent_runner,
    agent_sandbox,
    agent_time,
    fetcher_fixture,
    git,
    home_fixture,
    machine_fixture,
    run,
    step_seconds,
    units_seconds,
)
from tests.infra.support import (
    REPO_ROOT,
    LocalMachine,
)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return home_fixture(tmp_path)


@pytest.fixture
def machine(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[LocalMachine]:
    yield from machine_fixture(home, tmp_path, monkeypatch)


KEY = "sk-ant-api03-" + "k" * 40


# --- clone, install and deliver -------------------------------------------------------------------


FAKE_GIT = """
import json, pathlib, sys
with open({log!r}, "a") as log:
    log.write(json.dumps(["git", *sys.argv[1:]]) + "\\n")
if "rev-parse" in sys.argv:
    print({head!r})
if "merge-base" in sys.argv:
    if "--is-ancestor" in sys.argv:
        sys.exit({ancestor!r})
    print({base!r})
"""
# The commit of `main` the run's work grew from, in the tests of a second run.
BASE = "b" * 40


def fake_git(
    machine: LocalMachine, tmp_path: Path, head: str = SHA, base: str = SHA, ancestor: int = 0
) -> Path:
    log = tmp_path / "tools.log"
    script = tmp_path / "fake_git.py"
    script.write_text(FAKE_GIT.format(log=str(log), head=head, base=base, ancestor=ancestor))
    machine.programs[agent_sandbox.GIT] = [PY, str(script)]
    return log


def test_the_agent_clones_the_public_repository_on_the_open_network_with_no_token(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # A second run: the branch's head is `SHA`, and it grew from `BASE` on `main`.
    fake_git(machine, tmp_path, head=BASE, base=BASE)
    status, printed = run(monkeypatch, capsys, ["clone"], SHA=SHA, GH_REPO="example/site")
    assert status == 0, printed
    assert BASE in printed
    work = f"{home}/work"
    hooks = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]
    assert [each.argv for each in machine.units] == [
        [
            "/usr/bin/git",
            "clone",
            "--quiet",
            "--no-checkout",
            "--no-tags",
            "--single-branch",
            "--branch",
            "main",
            "https://github.com/example/site.git",
            work,
        ],
        ["/usr/bin/git", "-C", work, *hooks, "fetch", "--quiet", "--no-tags", "origin", SHA],
        ["/usr/bin/git", "-C", work, *hooks, "merge-base", "origin/main", SHA],
        ["/usr/bin/git", "-C", work, *hooks, "checkout", "--quiet", "--detach", BASE],
        ["/usr/bin/git", "-C", work, *hooks, "config", "user.name", "github-actions[bot]"],
        [
            "/usr/bin/git",
            "-C",
            work,
            *hooks,
            "config",
            "user.email",
            "41898282+github-actions[bot]@users.noreply.github.com",
        ],
        ["/usr/bin/git", "-C", work, *hooks, "rev-parse", "HEAD"],
    ]
    clone, fetch, *rest = machine.units
    assert units_seconds(machine) + 60 <= step_seconds("clone")
    for each in (clone, fetch):
        assert "RuntimeMaxSec=180" in each.properties
        assert set(agent_sandbox.NETWORK["open"]) <= set(each.properties)
    for each in rest:
        assert set(agent_sandbox.NETWORK["closed"]) <= set(each.properties)
    for each in machine.units:
        assert not any("TOKEN" in name for name in each.env)


def test_a_clone_at_another_commit_fails(
    machine: LocalMachine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_git(machine, tmp_path, head="##[error]a line of the agent's " + "f" * 40, base=BASE)
    status, printed = run(monkeypatch, capsys, ["clone"], SHA=SHA, GH_REPO="example/site")
    assert status == 1
    assert f"isn't at {BASE}" in printed
    assert "a line of the agent's" not in printed


def test_a_clone_fails_when_where_the_work_left_main_isnt_a_commit(
    machine: LocalMachine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = fake_git(machine, tmp_path, base="##[error]a line of git's")
    status, printed = run(monkeypatch, capsys, ["clone"], SHA=SHA, GH_REPO="example/site")
    assert status == 1
    assert "main" in printed
    assert "a line of git's" not in printed
    assert not any("checkout" in json.loads(line) for line in log.read_text().splitlines())


FAKE_TOOL = """
import json, os, sys
with open({log!r}, "a") as log:
    log.write(json.dumps([{name!r}, *sys.argv[1:], os.getcwd()]) + "\\n")
print("::warning::from the install")
sys.exit(int({status!r}.get(" ".join(sys.argv[1:]), 0)))
"""


def fake_tools(machine: LocalMachine, tmp_path: Path, status: dict[str, int]) -> Path:
    """Stand-ins for uv and pnpm, which write what they were asked to the log `fake_git` writes to too."""
    log = tmp_path / "tools.log"
    for name, path in (("uv", agent_sandbox.UV), ("pnpm", agent_sandbox.PNPM)):
        script = tmp_path / f"fake_{name}.py"
        script.write_text(FAKE_TOOL.format(log=str(log), name=name, status=status))
        machine.programs[path] = [PY, str(script)]
    return log


def test_the_installs_run_as_the_agent_on_the_open_network_and_pyrights_download_comes_first(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (home / "work" / "backend").mkdir(parents=True)
    (home / "work" / "frontend").mkdir()
    fake_git(machine, tmp_path)
    log = fake_tools(machine, tmp_path, {"run pyright --version": 2})
    status, printed = run(monkeypatch, capsys, ["install"], SHA=SHA)
    assert status == 0, printed
    work = f"{home}/work"
    hooks = ["-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]
    # The clone is shown to be at a commit of `main`'s before anything is installed, and put on the
    # run's own commit only once everything is.
    assert [json.loads(line) for line in log.read_text().splitlines()] == [
        ["git", "-C", work, *hooks, "merge-base", "--is-ancestor", "HEAD", "origin/main"],
        ["git", "-C", work, *hooks, "diff", "--name-only", "-z", "--no-renames", "HEAD", SHA, "--", *INPUTS],
        ["uv", "sync", "--locked", f"{work}/backend"],
        ["pnpm", "install", "--frozen-lockfile", f"{work}/frontend"],
        ["uv", "run", "pyright", "--version", f"{work}/backend"],
        ["git", "-C", work, *hooks, "checkout", "--quiet", "-b", "agent-fix", SHA],
        ["git", "-C", work, *hooks, "rev-parse", "HEAD"],
    ]
    for each in machine.units:
        if each.argv[0] == agent_sandbox.GIT:
            assert set(agent_sandbox.NETWORK["closed"]) <= set(each.properties)
        else:
            assert set(agent_sandbox.NETWORK["open"]) <= set(each.properties)
            assert "RuntimeMaxSec=240" in each.properties
    assert units_seconds(machine) + 60 <= step_seconds("install")
    assert "pyright" in printed
    assert "2" in printed


def test_nothing_is_installed_when_the_clone_isnt_at_a_commit_of_mains(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An install runs the tree's own code on the open network, so the tree must be `main`'s."""
    (home / "work" / "backend").mkdir(parents=True)
    fake_git(machine, tmp_path, ancestor=1)
    log = fake_tools(machine, tmp_path, {})
    status, printed = run(monkeypatch, capsys, ["install"], SHA=SHA)
    assert status == 1
    assert "isn't at a commit of main's" in printed
    assert [json.loads(line)[0] for line in log.read_text().splitlines()] == ["git"]


def test_an_install_fails_when_the_clone_doesnt_end_at_the_runs_commit(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (home / "work" / "backend").mkdir(parents=True)
    (home / "work" / "frontend").mkdir()
    fake_git(machine, tmp_path, head=BASE)
    fake_tools(machine, tmp_path, {})
    status, printed = run(monkeypatch, capsys, ["install"], SHA=SHA)
    assert status == 1
    assert f"isn't at {SHA}" in printed


# What the installs read, wherever in the tree, as git's pathspecs.
INPUTS = [
    ":(glob)**/package.json",
    ":(glob)**/pnpm-lock.yaml",
    ":(glob)**/pnpm-workspace.yaml",
    ":(glob)**/.npmrc",
    ":(glob)**/.pnpmfile.cjs",
    ":(glob)**/pyproject.toml",
    ":(glob)**/uv.lock",
    ":(glob)**/uv.toml",
    ":(glob)**/.python-version",
]


RECORDING_TOOL = """
import pathlib, sys
with open({log!r}, "a") as log:
    log.write(pathlib.Path("marker.txt").read_text())
"""


def later_run_origin(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str, str]:
    """A repository whose `main` has the installs' two folders, each with a `marker.txt`, and a branch
    `claude/issue-7` one commit on that writes `files`. Gives it, the commit the branch left `main` at
    and the branch's head, and leaves it on `main`."""
    origin = tmp_path / "origin"
    git(tmp_path, "init", "-q", "-b", "main", str(origin))
    for folder in ("backend", "frontend"):
        (origin / folder).mkdir()
        (origin / folder / "marker.txt").write_text("main's\n")
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "Start")
    base = git(origin, "rev-parse", "HEAD")
    git(origin, "checkout", "-q", "-b", "claude/issue-7")
    for path, text in files.items():
        (origin / path).parent.mkdir(parents=True, exist_ok=True)
        (origin / path).write_text(text)
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "An earlier run's work")
    sha = git(origin, "rev-parse", "HEAD")
    git(origin, "checkout", "-q", "main")
    return origin, base, sha


def record_installs(machine: LocalMachine, tmp_path: Path) -> Path:
    """Put a stand-in where uv and pnpm are that notes the `marker.txt` it finds itself beside. Gives
    the file it notes them in."""
    log = tmp_path / "seen.log"
    script = tmp_path / "recording_tool.py"
    script.write_text(RECORDING_TOOL.format(log=str(log)))
    for path in (agent_sandbox.UV, agent_sandbox.PNPM):
        machine.programs[path] = [PY, str(script)]
    return log


def test_a_second_runs_installs_see_mains_tree_and_the_session_gets_the_branchs(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With real git: the branch of an earlier run changed a file in each folder the installs run in,
    though none of `INSTALL_INPUTS`. The installs run where `main` was when the branch left it, and only
    then is the clone put on the branch."""
    earlier = "an earlier run's\n"
    origin, base, sha = later_run_origin(
        tmp_path, {"backend/marker.txt": earlier, "frontend/marker.txt": earlier}
    )
    # Another issue's branch, and a tag, which the agent's clone mustn't hold: work built on either
    # would carry commits nobody read for this issue.
    git(origin, "checkout", "-q", "-b", "claude/issue-8", base)
    (origin / "others.txt").write_text("another issue's\n")
    git(origin, "add", "others.txt")
    git(origin, "commit", "-q", "-m", "Another issue's work")
    others = git(origin, "rev-parse", "HEAD")
    git(origin, "tag", "a-tag")
    git(origin, "checkout", "-q", "main")
    (origin / "later.txt").write_text("main moved on\n")
    git(origin, "add", "later.txt")
    git(origin, "commit", "-q", "-m", "Later")
    # By its address, as GitHub's is: git copies every object of a remote named by a path.
    monkeypatch.setattr(agent_runner, "github_remote", lambda repo: origin.as_uri())
    log = record_installs(machine, tmp_path)

    status, printed = run(monkeypatch, capsys, ["clone"], SHA=sha, GH_REPO="example/site")
    assert status == 0, printed
    work = home / "work"
    assert git(work, "rev-parse", "HEAD") == base
    refs = git(work, "for-each-ref", "--format=%(refname)").split()
    assert set(refs) - {"refs/remotes/origin/HEAD"} == {"refs/heads/main", "refs/remotes/origin/main"}
    absent = subprocess.run(
        ["git", "-C", str(work), "cat-file", "-e", f"{others}^{{commit}}"], capture_output=True, check=False
    )
    assert absent.returncode != 0, "another issue's work reached the agent's clone"
    status, printed = run(monkeypatch, capsys, ["install"], SHA=sha)
    assert status == 0, printed
    assert log.read_text() == "main's\n" * 3
    assert git(work, "rev-parse", "HEAD") == sha
    assert git(work, "rev-parse", "--abbrev-ref", "HEAD") == "agent-fix"
    assert (work / "backend" / "marker.txt").read_text() == "an earlier run's\n"
    assert git(work, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    ("paths", "named"),
    [
        pytest.param(
            [
                "backend/pyproject.toml",
                "backend/uv.lock",
                "backend/uv.toml",
                "backend/.python-version",
                "frontend/package.json",
                "frontend/pnpm-lock.yaml",
                "frontend/.npmrc",
                "frontend/.pnpmfile.cjs",
                "pnpm-workspace.yaml",
            ],
            ".npmrc, .pnpmfile.cjs, .python-version, package.json, pnpm-lock.yaml, pnpm-workspace.yaml, "
            "pyproject.toml, uv.lock and uv.toml",
            id="each of them",
        ),
        pytest.param(["backend/tools/made/pyproject.toml"], "pyproject.toml", id="one, deep in the tree"),
    ],
)
def test_a_later_run_whose_branch_changed_what_the_installs_read_installs_nothing_and_says_why(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    paths: list[str],
    named: str,
) -> None:
    """With real git. The installs run in `main`'s tree, so the session's packages would be `main`'s
    and not the ones the branch asks for, and `uv run` can't put that right on the closed network."""
    origin, base, sha = later_run_origin(tmp_path, dict.fromkeys(paths, "an earlier run's\n"))
    monkeypatch.setattr(agent_runner, "github_remote", lambda repo: origin.as_uri())
    log = record_installs(machine, tmp_path)

    status, printed = run(monkeypatch, capsys, ["clone"], SHA=sha, GH_REPO="example/site")
    assert status == 0, printed
    status, printed = run(monkeypatch, capsys, ["install"], SHA=sha)
    assert status == 1
    assert f"The branch changed {named} since it left main" in printed
    assert "merge main into the branch" in printed
    assert not log.exists(), "nothing is installed"
    assert git(home / "work", "rev-parse", "HEAD") == base


def test_a_manifest_main_changed_after_the_branch_left_it_doesnt_stop_a_later_run(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With real git. The comparison is with `main` where the branch left it, and not with its head."""
    origin, _, sha = later_run_origin(tmp_path, {"backend/marker.txt": "an earlier run's\n"})
    (origin / "backend" / "uv.lock").write_text("main moved on\n")
    git(origin, "add", ".")
    git(origin, "commit", "-q", "-m", "Later")
    monkeypatch.setattr(agent_runner, "github_remote", lambda repo: origin.as_uri())
    log = record_installs(machine, tmp_path)

    status, printed = run(monkeypatch, capsys, ["clone"], SHA=sha, GH_REPO="example/site")
    assert status == 0, printed
    status, printed = run(monkeypatch, capsys, ["install"], SHA=sha)
    assert status == 0, printed
    assert log.read_text() == "main's\n" * 3
    assert git(home / "work", "rev-parse", "HEAD") == sha


def test_an_install_that_fails_fails_the_job(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (home / "work" / "backend").mkdir(parents=True)
    fake_git(machine, tmp_path)
    fake_tools(machine, tmp_path, {"sync --locked": 1})
    status, printed = run(monkeypatch, capsys, ["install"], SHA=SHA)
    assert status == 1
    assert "uv sync exited 1" in printed
    assert [each.argv[0] for each in machine.units] == [
        agent_sandbox.GIT,
        agent_sandbox.GIT,
        agent_sandbox.UV,
    ]


def test_a_file_reaches_the_agents_home_on_a_units_standard_input(machine: LocalMachine, home: Path) -> None:
    target = f"{home}/work/var/agent-fix/issue.md"
    agent_sandbox.deliver(b"# Issue 7\n", target)
    assert Path(target).read_bytes() == b"# Issue 7\n"
    [only] = machine.units
    assert only.argv[:2] == ["/usr/bin/bash", "-c"]
    assert only.argv[-1] == target
    assert set(agent_sandbox.NETWORK["closed"]) <= set(only.properties)
    assert not any(argv[:2] == ["/usr/bin/sudo", "install"] for argv in machine.calls)


def test_a_file_outside_the_agents_home_isnt_delivered(machine: LocalMachine, tmp_path: Path) -> None:
    with pytest.raises(AssertionError):
        agent_sandbox.deliver(b"x", str(tmp_path / "elsewhere"))
    assert machine.units == []


def test_a_delivery_that_fails_raises(machine: LocalMachine, home: Path) -> None:
    (home / "work").write_text("a file where a folder should be")
    with pytest.raises(agent_issue.AgentIssueError):
        agent_sandbox.deliver(b"x", f"{home}/work/var/issue.md")


# --- the session ----------------------------------------------------------------------------------


FAKE_SESSION = """
import json, os, pathlib, subprocess, sys, urllib.request
prompt = sys.stdin.read()
seen = {{"argv": sys.argv[1:], "env": dict(os.environ), "prompt": prompt, "fetched": []}}
body = json.dumps({{"model": "claude-sonnet-5-5", "max_tokens": 1, "messages": []}})
request = urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"] + "/v1/messages", data=body.encode(),
    headers={{"x-api-key": os.environ["ANTHROPIC_API_KEY"], "content-type": "application/json"}})
urllib.request.urlopen(request, timeout=10).read()
# What the agent's `web-fetch` runs, with the unit's own environment.
for url in {fetch!r}:
    done = subprocess.run([sys.executable, "-I", {front!r}, "get", url, os.environ["HOME"] + "/page"],
        capture_output=True, text=True, timeout=60, env=dict(os.environ))
    seen["fetched"].append([done.returncode, done.stdout, done.stderr])
pathlib.Path({record!r}).write_text(json.dumps(seen))
if {init!r}:
    print(json.dumps({{"type": "system", "subtype": "init", "tools": []}}))
if {result!r}:
    print(json.dumps({{"type": "result", "subtype": "error_during_execution", **json.loads({more!r})}}))
print("::error::the agent's own line")
print("##[group]and another", file=sys.stderr)
"""


@pytest.fixture
def services(machine: LocalMachine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The fetcher's two services: the stand-in for Smokescreen and the real front."""
    return fetcher_fixture(machine, tmp_path, monkeypatch)


@pytest.fixture
def session_desk(
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    services: dict[str, Any],
) -> Iterator[Any]:
    """A stand-in for Claude Code, the scripted API behind the proxy in place of Anthropic's, and the
    fetcher, whose stand-in for Smokescreen forwards `origin.test` to a site on loopback."""
    (home / "work").mkdir()
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    with (
        agent_api.ScriptedApi("true", scripts=agent_check.CHECK_SCRIPTS) as api,
        origins(None, 1) as (site,),
    ):
        site.routes["/a"] = (200, [("Content-Type", "text/plain")], b"a page")
        services["config"].write_text(json.dumps({"sites": {"origin.test:80": site.port}}))
        monkeypatch.setattr(agent_runner, "UPSTREAM", agent_api.Upstream("127.0.0.1", api.port, tls=False))
        yield api


def fake_session(
    machine: LocalMachine,
    tmp_path: Path,
    init_: bool = True,
    result: bool = False,
    more: str = "{}",
    fetch: tuple[str, ...] = (),
) -> Path:
    """A stand-in for Claude Code. With `result` its log ends in a result message, holding the JSON
    object `more` besides. It runs the agent's `web-fetch` for each address in `fetch`."""
    record = tmp_path / "session.json"
    script = tmp_path / "fake_session.py"
    front = str(REPO_ROOT / "infra" / "agent_fetch.py")
    script.write_text(
        FAKE_SESSION.format(
            record=str(record), init=init_, result=result, more=more, fetch=list(fetch), front=front
        )
    )
    machine.programs[agent_sandbox.CLAUDE] = [PY, str(script)]
    return record


def agents_units(machine: LocalMachine) -> list[Any]:
    """The units of the agent's, without the fetcher's services."""
    return [unit for unit in machine.units if "DynamicUser=yes" not in unit.properties]


def fetched_record(tmp_path: Path) -> Any:
    """What `session` wrote of what the session fetched, beside its log."""
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    return json.loads((folder / agent_sandbox.FETCHED_NAME).read_text())


def test_the_key_stays_with_the_runner_and_the_session_reaches_the_api_through_the_proxy(
    session_desk: Any,
    machine: LocalMachine,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    record = fake_session(machine, tmp_path)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 0, printed
    assert "ANTHROPIC_API_KEY" not in os.environ
    [only] = agents_units(machine)
    assert "ANTHROPIC_API_KEY" not in only.runner_names
    assert all(KEY not in " ".join(call) for call in machine.calls)
    assert only.argv == [agent_sandbox.CLAUDE, *agent_runner.flags()]
    assert only.cwd == f"{home}/work"
    assert f"RuntimeMaxSec={agent_sandbox.SESSION_LIMIT_SECONDS}" in only.properties
    assert set(agent_sandbox.NETWORK["closed"]) <= set(only.properties)
    seen = json.loads(record.read_text())
    assert seen["prompt"] == agent_rules.PROMPT
    assert KEY not in json.dumps(seen)
    assert seen["env"]["ANTHROPIC_API_KEY"] == agent_api.PLACEHOLDER
    assert set(only.env) == {
        "PATH",
        "LANG",
        "CI",
        "ANTHROPIC_BASE_URL",
        "AGENT_FETCH_URL",
        *dict(agent_runner.SESSION_ENVIRONMENT),
    }
    [asked] = session_desk.requests
    assert asked["key"] == KEY
    assert only.env["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    assert "POST /v1/messages 200" in printed
    assert KEY not in printed
    log = tmp_path / "runner-temp" / "agent-fix-session" / "session.jsonl"
    assert json.loads(log.read_text().splitlines()[0])["subtype"] == "init"
    assert (log.parent / "ended").read_text() == "returned"
    # The fetcher ran beside the session, and neither of its services was given the key.
    smokescreen, front = (unit for unit in machine.units if unit not in agents_units(machine))
    assert smokescreen.argv[0] == agent_sandbox.SMOKESCREEN
    assert front.argv[:3] == [agent_sandbox.PYTHON, "-I", agent_sandbox.FETCH_SCRIPT]
    assert sorted(machine.stopped) == sorted([smokescreen.name, front.name])
    assert fetched_record(tmp_path) == []


def test_a_session_is_given_the_fronts_address_and_the_checks_probe_isnt() -> None:
    front = "http://127.0.0.1:4321"
    given = dict(agent_runner.session_env("http://127.0.0.1:1", front))
    assert given["AGENT_FETCH_URL"] == front
    assert "AGENT_FETCH_URL" not in dict(agent_runner.session_env("http://127.0.0.1:1"))


def test_the_sessions_web_fetch_finds_the_front_and_the_runner_records_and_prints_each_fetch(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    record = fake_session(machine, tmp_path, fetch=("http://origin.test/a", "http://denied.test/"))
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 0, printed
    [only] = agents_units(machine)
    assert agent_fetch.FRONT_URL.fullmatch(only.env["AGENT_FETCH_URL"])
    seen = json.loads(record.read_text())
    [page, refused] = seen["fetched"]
    assert page[0] == 0, page
    assert "status: 200" in page[1]
    assert refused == [1, "", f"refused: {agent_fetch.PROXY_REFUSED}\n"]
    records = fetched_record(tmp_path)
    assert [(each["fetch"], each["host"], each["status"], each["refused"]) for each in records] == [
        (1, "origin.test", 200, None),
        (2, "denied.test", None, agent_fetch.PROXY_REFUSED),
    ]
    # One line in the job's log for each fetch, from the runner's record, behind the runner's prefix.
    assert printed.count("  fetched: ") == 2
    assert '"url": "http://origin.test/a"' in printed


def test_a_fetcher_that_cant_start_starts_no_session(
    session_desk: Any,
    services: dict[str, Any],
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """As the key proxy's: the prompt says the fetcher is there, and the check has tried it."""
    fake_session(machine, tmp_path)
    monkeypatch.setattr(agent_sandbox, "FETCHER_START_SECONDS", 1)
    services["config"].write_text(json.dumps({"listen": False}))
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 1
    assert "Smokescreen didn't listen" in printed
    assert agents_units(machine) == []
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    assert not (folder / "ended").exists()
    assert not (folder / "session.jsonl").exists()
    assert not (folder / agent_sandbox.FETCHED_NAME).exists()


# A front that gives a port nothing listens on and ends at once, as a front that died would leave it.
DEAD_FRONT = """
import json, socket
held = socket.socket()
held.bind(("127.0.0.1", 0))
print(json.dumps({"port": held.getsockname()[1]}), flush=True)
"""


def test_a_fetcher_that_dies_during_the_session_doesnt_end_it_and_web_fetch_says_so(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = tmp_path / "dead_front.py"
    script.write_text(DEAD_FRONT)
    machine.services[(agent_sandbox.PYTHON, "-I", agent_sandbox.FETCH_SCRIPT)] = [PY, str(script)]
    record = fake_session(machine, tmp_path, result=True, fetch=("http://origin.test/a",))
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 0, printed
    [fetched] = json.loads(record.read_text())["fetched"]
    assert fetched == [2, "", f"{agent_fetch.NO_FRONT}\n"]
    assert (tmp_path / "runner-temp" / "agent-fix-session" / "ended").read_text() == "returned"
    assert fetched_record(tmp_path) == []


def test_the_runner_notes_when_each_line_of_the_log_arrives_beside_it(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_session(machine, tmp_path, result=True)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 0, printed
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    log = (folder / "session.jsonl").read_bytes()
    found = agent_time.read_times(folder / agent_time.TIMES_NAME)
    assert found is not None
    seconds, lines = found
    # One time for each line the log holds, in the order they came, none after the session ended.
    assert len(lines) == log.count(b"\n") == 3
    assert lines == sorted(lines)
    assert 0 < lines[-1] <= seconds


@pytest.mark.parametrize(
    ("more", "said"),
    [
        pytest.param(
            '{"total_cost_usd": 0.4213}', "Claude Code reports the session cost 0.42 US dollars.", id="a cost"
        ),
        pytest.param(
            '{"total_cost_usd": 0}', "Claude Code reports the session cost 0.00 US dollars.", id="nought"
        ),
        pytest.param("{}", "Claude Code's log gives no cost for the session that can be read.", id="none"),
        pytest.param(
            '{"total_cost_usd": "0.42 ::error::forged"}',
            "Claude Code's log gives no cost for the session that can be read.",
            id="text",
        ),
        pytest.param(
            '{"total_cost_usd": NaN}',
            "Claude Code's log gives no cost for the session that can be read.",
            id="NaN",
        ),
        pytest.param(
            '{"total_cost_usd": -1}',
            "Claude Code's log gives no cost for the session that can be read.",
            id="below",
        ),
    ],
)
def test_the_session_step_gives_the_cost_claude_code_reports_as_a_number_of_its_own(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    more: str,
    said: str,
) -> None:
    fake_session(machine, tmp_path, result=True, more=more)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 0, printed
    assert said in printed
    assert "forged" not in printed, "nothing of the log's is printed as the cost"


def test_a_session_whose_unit_ran_out_of_time_leaves_a_note_saying_so(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script = tmp_path / "sleeper.py"
    script.write_text(SLEEPER)
    machine.programs[agent_sandbox.CLAUDE] = [PY, str(script)]
    monkeypatch.setattr(agent_sandbox, "SESSION_LIMIT_SECONDS", 2)
    monkeypatch.setattr(agent_sandbox, "BACKSTOP_SECONDS", -1)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 1
    assert "ran out of time: yes" in printed
    note = tmp_path / "runner-temp" / "agent-fix-session" / "ended"
    assert note.read_text() == "limit"


def test_a_session_whose_sandbox_failed_leaves_a_note_that_isnt_the_limits_and_shows_the_proxys_lines(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_session(machine, tmp_path, result=True)
    # A process of the agent's is still alive once the unit has ended.
    machine.left = ["4242"]
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 1
    assert "still alive after the unit" in printed
    assert "POST /v1/messages 200" in printed
    note = tmp_path / "runner-temp" / "agent-fix-session" / "ended"
    assert note.read_text() == "fault"
    log = agent_runner.session_log()
    assert agent_runner.how_it_ended(log, note.read_text()) == "error"


@pytest.mark.parametrize(
    ("error", "noted"),
    [
        # With no note `pack` would say the time limit, which isn't red.
        pytest.param(OSError("the unit couldn't be started"), "fault", id="a fault on the runner's side"),
        # GitHub ends a step at its limit with an interrupt. That is the time limit, and no fault of the
        # sandbox's, so nothing is noted and `pack` reads the missing note as the limit.
        pytest.param(KeyboardInterrupt(), None, id="the step ended from outside"),
    ],
)
def test_a_session_that_fails_on_the_runners_side_notes_a_fault_and_one_interrupted_notes_nothing(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: BaseException,
    noted: str | None,
) -> None:
    def fails(*args: Any, **kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(agent_sandbox, "boxed", fails)
    with pytest.raises(type(error)):
        run(monkeypatch, capsys, ["session"])
    note = tmp_path / "runner-temp" / "agent-fix-session" / "ended"
    assert (note.read_text() if note.exists() else None) == noted
    # The times are written whatever ended the session, with none for a log that was never written.
    assert agent_time.read_times(note.parent / agent_time.TIMES_NAME) == (pytest.approx(0, abs=1), [])


def test_a_session_whose_log_has_no_init_fails_and_shows_its_errors_quoted(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_session(machine, tmp_path, init_=False)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 1
    assert "no init message" in printed
    assert "and another" in printed


def test_a_session_whose_log_has_messages_but_no_init_fails(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_session(machine, tmp_path, init_=False, result=True)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 1
    assert "no init message" in printed


@pytest.mark.parametrize("error", [OSError("no room"), ValueError("not a number")], ids=["os", "other"])
def test_times_that_cant_be_written_leave_the_note_and_the_proxys_lines(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    def unwritable(*args: Any) -> None:
        raise error

    fake_session(machine, tmp_path, result=True)
    monkeypatch.setattr(agent_time, "write_times", unwritable)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 0, printed
    assert (tmp_path / "runner-temp" / "agent-fix-session" / "ended").read_text() == "returned"
    assert "POST /v1/messages 200" in printed
    assert "The times of the session's lines couldn't be written." in printed


@pytest.mark.parametrize("error", [OSError("no room"), ValueError("not a number")], ids=["os", "other"])
def test_times_that_cant_be_written_never_take_the_place_of_an_interrupt(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    def fails(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt

    def unwritable(*args: Any) -> None:
        raise error

    monkeypatch.setattr(agent_sandbox, "boxed", fails)
    monkeypatch.setattr(agent_time, "write_times", unwritable)
    with pytest.raises(KeyboardInterrupt):
        run(monkeypatch, capsys, ["session"])
    assert not (tmp_path / "runner-temp" / "agent-fix-session" / "ended").exists()


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(OSError("the unit couldn't be started"), id="a fault"),
        pytest.param(KeyboardInterrupt(), id="an interrupt"),
    ],
)
def test_what_was_fetched_is_written_whatever_ended_the_session(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: BaseException,
) -> None:
    def fails(*args: Any, **kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(agent_sandbox, "boxed", fails)
    with pytest.raises(type(error)):
        run(monkeypatch, capsys, ["session"])
    assert fetched_record(tmp_path) == []


@pytest.mark.parametrize("error", [OSError("no room"), ValueError("not a number")], ids=["os", "other"])
def test_a_record_of_fetches_that_cant_be_written_leaves_the_note_the_proxys_lines_and_the_times(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    def unwritable(*args: Any) -> None:
        raise error

    fake_session(machine, tmp_path, result=True, fetch=("http://origin.test/a",))
    monkeypatch.setattr(agent_sandbox, "write_fetched", unwritable)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 0, printed
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    assert (folder / "ended").read_text() == "returned"
    assert agent_time.read_times(folder / agent_time.TIMES_NAME) is not None
    assert "POST /v1/messages 200" in printed
    assert "The record of what the session fetched couldn't be written." in printed
    assert str(error) not in printed


@pytest.mark.parametrize("error", [OSError("no room"), ValueError("not a number")], ids=["os", "other"])
def test_a_record_of_fetches_that_cant_be_written_never_takes_the_place_of_an_interrupt(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    def fails(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt

    def unwritable(*args: Any) -> None:
        raise error

    monkeypatch.setattr(agent_sandbox, "boxed", fails)
    monkeypatch.setattr(agent_sandbox, "write_fetched", unwritable)
    with pytest.raises(KeyboardInterrupt):
        run(monkeypatch, capsys, ["session"])
    assert not (tmp_path / "runner-temp" / "agent-fix-session" / "ended").exists()


@pytest.mark.parametrize("key", ["", f"{KEY}\nmore", f" {KEY}"])
def test_a_session_without_a_key_of_one_line_never_starts(
    session_desk: Any,
    machine: LocalMachine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    key: str,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", key)
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 1
    assert "ANTHROPIC_API_KEY" in printed
    assert machine.units == []
    assert key.strip() == "" or key.strip().split("\n")[0] not in printed


def test_claude_codes_flags_are_these() -> None:
    assert agent_runner.flags(150) == [
        "--print",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        "claude-sonnet-5-5",
        "--max-turns",
        "150",
        "--restricted",
        "--settings",
        '{"includeCoAuthoredBy":false}',
        "--tools",
        "Read,Grep,Glob,Edit,Write,Bash,Skill,Agent",
        "--strict-mcp-config",
        "--permission-mode",
        "default",
        "--permission-prompts",
        "none",
        "--no-session-persistence",
        "--allowedTools",
        (
            "Read,Grep,Glob,Edit,Write,Bash,Agent,"
            "Skill(simplify),Skill(simplify *),Skill(code-review),Skill(code-review *)"
        ),
        "--disallowedTools",
        # Each other skill is denied by name, in both forms the documentation gives.
        "NotebookEdit,WebFetch,WebSearch,"
        + ",".join(f"Skill({name}),Skill({name} *)" for name in agent_rules.OTHER_SKILLS),
        "--json-schema",
        json.dumps(agent_rules.REPORT_SCHEMA, separators=(",", ":")),
    ]
    assert agent_runner.flags() == agent_runner.flags(400)
    # Turns in step with the session's time. A session out of turns ends in an error with no handoff, and
    # no record says a session made more turns than any can.
    assert agent_runner.SESSION_TURNS == 400
    assert agent_runner.SESSION_TURNS <= agent_runner.agent_time.TURNS_MAX
    assert agent_runner.flags(6)[7] == "6"


def test_the_tools_are_named_once() -> None:
    assert agent_runner.TOOLS == ("Read", "Grep", "Glob", "Edit", "Write", "Bash", "Skill", "Agent")
    # The init message names the sub-agent tool `Task`, and `--json-schema` adds the report's.
    assert sorted(agent_runner.SESSION_TOOLS) == FIX_TOOLS


def test_the_rules_name_every_skill_the_pinned_version_offers() -> None:
    """Allowing two skills doesn't keep the model from the rest, so every other one needs its deny
    rule. A session with a key is offered sixteen, and one that is signed in `schedule` too."""
    assert frozenset({*FIX_SKILLS, "schedule"}) == agent_rules.KNOWN_SKILLS
    assert set(agent_rules.OTHER_SKILLS) == agent_rules.KNOWN_SKILLS - {"simplify", "code-review"}


def test_sub_agents_run_in_the_sessions_turn_and_never_in_the_background() -> None:
    """A sub-agent that ends after the session's turn wakes the session, and each wake writes one more
    init message and one more result to the log, which `pack` reads for one of each."""
    assert dict(agent_runner.SESSION_ENVIRONMENT)["CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"] == "1"


def test_one_command_may_run_as_long_as_the_prompt_says_and_no_longer_than_the_session() -> None:
    """With background commands off, a suite runs in the foreground. Claude Code ends a command at ten
    minutes unless this is set, and the backend's whole suite takes 14 in the sandbox."""
    limit = int(dict(agent_runner.SESSION_ENVIRONMENT)["BASH_MAX_TIMEOUT_MS"])
    assert limit == agent_rules.COMMAND_MINUTES_MAX * 60 * 1000
    assert 14 * 60 * 1000 < limit < agent_sandbox.SESSION_LIMIT_SECONDS * 1000


def test_a_fetcher_that_cant_be_stopped_after_a_good_session_fails_the_step_after_saying_how_it_went(
    session_desk: Any,
    machine: LocalMachine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_session(
        machine, tmp_path, result=True, more='{"total_cost_usd": 0.5}', fetch=("http://origin.test/a",)
    )
    monkeypatch.setattr(agent_sandbox, "FETCHER_STOP_SECONDS", 0.5)
    monkeypatch.setattr(agent_sandbox, "FETCHER_CLOSE_SECONDS", 0.5)
    machine.stop_hangs = True
    status, printed = run(monkeypatch, capsys, ["session"])
    assert status == 1
    assert "couldn't be stopped" in printed
    folder = tmp_path / "runner-temp" / "agent-fix-session"
    assert (folder / "ended").read_text() == "returned"
    assert agent_time.read_times(folder / agent_time.TIMES_NAME) is not None
    assert [each["host"] for each in fetched_record(tmp_path)] == ["origin.test"]
    # A red step still says how the session went, before the fetcher's fault.
    for said in ("POST /v1/messages 200", "Claude Code: status 0", "the session cost 0.50 US dollars"):
        assert said in printed, said
        assert printed.index(said) < printed.index("couldn't be stopped")
