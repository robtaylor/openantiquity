"""What the tests of `infra/agent_fix.py` share: the scripts as `agent_runner_support` loaded them,
so both families of tests hold the same modules, the stand-in for GitHub's copy of the repository,
and the helpers more than one of the files uses.

`test_agent_fix.py` says what they stand in for.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_runner_support import (
    agent_fix,
    agent_rules,
    agent_runner,
    agent_sandbox,
    agent_words,
    fix_init,
    git,
)
from tests.infra.gh_stand_in import Gh
from tests.infra.support import assert_no_runner_commands, local_machine, set_step_env
from tests.infra.test_agent_issue import result

NUMBER = 7
BRANCH = "claude/issue-7"
HANDOFF = "docs/handoffs/issue-7-handoff.md"


def outputs_at(path: Path) -> dict[str, str]:
    """What a step wrote to `$GITHUB_OUTPUT` at `path`, one `name=value` a line, or nothing when it wrote
    nothing. A name written twice keeps its last value, as GitHub's runner does."""
    if not path.exists():
        return {}
    return dict(line.split("=", 1) for line in path.read_text().splitlines())


def issue_event() -> dict[str, Any]:
    return {
        "action": "labeled",
        "label": {"name": "agent:fix"},
        "sender": {"login": "the-owner", "type": "User"},
        "issue": {
            "number": NUMBER,
            "title": "The map is blank",
            "body": "It shows nothing.",
            "user": {"login": "a-reporter"},
            "author_association": "NONE",
        },
    }


def report(outcome: str = "fixed", **changes: Any) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "summary": "The style loaded after the map. The map now waits for it.",
        "review": "",
        "first_test": "frontend/src/map.test.ts::waits for the style",
        "title": "Make the map wait for its style",
        **changes,
    }


def one_plan(work: Path) -> None:
    """A plan run's work: one plan under docs/plans/, committed."""
    commit(work, {"docs/plans/offline-map.md": "# Plan: offline map\n"}, "Plan the offline map")


def session(**changes: Any) -> list[dict[str, Any]]:
    """A fix run's init message, locked down as the workflow asks, with `changes`."""
    return [fix_init(**changes)]


def commit(where: Path, files: dict[str, str | None], message: str = "A change") -> str:
    """Write each file, or remove it where its text is None, and commit. Gives the commit."""
    for name, text in files.items():
        path = where / name
        if text is None:
            git(where, "rm", "-q", name)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        git(where, "add", name)
    git(where, "commit", "-q", "-m", message)
    return git(where, "rev-parse", "HEAD")


@dataclass
class Desk:
    """A stand-in for GitHub's copy of the repository, and the runners' folders."""

    root: Path
    origin: Path
    temp: Path
    output: Path
    # GitHub's heads as the push job starts, which a refused push must leave as they were.
    before_push: dict[str, str] = field(default_factory=dict)

    def clone(self, name: str, branch: str = "main", alone: bool = False) -> Path:
        """A clone at `branch`. With `alone` it holds that branch and nothing else, as the agent's does:
        the copy is named by its address, since git copies every object of one named by a path."""
        where = self.root / name
        source = ["--single-branch", self.origin.as_uri()] if alone else [str(self.origin)]
        git(self.root, "clone", "-q", "--branch", branch, *source, str(where))
        return where

    def heads(self) -> dict[str, str]:
        listed = git(self.origin, "for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ") for line in listed.splitlines())

    def outputs(self) -> dict[str, str]:
        return outputs_at(self.output)


def as_the_bot(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    """git with no config but its own under `root`, committing as the bot the clone sets."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(root / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", agent_rules.BOT_NAME)
        monkeypatch.setenv(f"GIT_{who}_EMAIL", agent_rules.BOT_EMAIL)


def desk_template_fixture(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """GitHub's copy, with `main` holding a little code and the handoff template, and the clone that
    made it, built once for the session."""
    root = tmp_path_factory.mktemp("desk")
    with pytest.MonkeyPatch.context() as monkeypatch:
        as_the_bot(monkeypatch, root)
        origin = root / "origin.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(origin))
        seed = root / "seed"
        git(root, "init", "-q", "-b", "main", str(seed))
        commit(
            seed,
            {
                "README.md": "OpenAntiquity\n",
                "frontend/src/map.ts": "export const map = 1;\n",
                "docs/handoffs/_template.md": "# Handoff\n",
            },
            "The start",
        )
        git(seed, "push", "-q", str(origin), "main")
    return root


def desk_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, desk_template: Path) -> Desk:
    """A copy of the session's GitHub and its seed for this test, and the folders and environment the
    jobs have."""
    as_the_bot(monkeypatch, tmp_path)
    for name in ("origin.git", "seed"):
        shutil.copytree(desk_template / name, tmp_path / name, symlinks=True)
    temp = tmp_path / "runner-temp"
    temp.mkdir()
    output = tmp_path / "github_output"
    event = tmp_path / "event.json"
    event.write_text(json.dumps(issue_event()))
    monkeypatch.setenv("RUNNER_TEMP", str(temp))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GH_REPO", "example/site")
    monkeypatch.setenv("GH_TOKEN", "a-token-of-the-push-job")
    # A run on an `issues` event unless a test says otherwise: a test run on GitHub has its own event.
    for name in ("SHA", "REF", "LANDED", "GITHUB_EVENT_NAME", *agent_words.COMMENT_INPUTS):
        monkeypatch.delenv(name, raising=False)
    # What the gate decided, which every later job is given: a fix run unless a test says otherwise.
    monkeypatch.setenv("KIND", "fix")
    return Desk(tmp_path, tmp_path / "origin.git", temp, output)


def run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str], **env: str
) -> tuple[int, str, str]:
    set_step_env(monkeypatch, env)
    status = agent_fix.main(argv)
    printed = capsys.readouterr()
    assert_no_runner_commands(printed.out + printed.err)
    return status, printed.out, printed.err


def pack(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    work: Path,
    base: str,
    messages: Any = None,
    note: str | None = "returned",
) -> Path:
    """Run `pack` on the agent's clone at `work` and a session log of these messages, as the fix job does
    after the session, and give where it wrote. `messages` None means there is no log. `note` is what
    `session` left on the runner's side when its unit returned, and None means it left nothing.

    `work` is `agent`'s `~/work`, and every unit `agent` would run runs here as this user.
    """
    assert work.name == "work"
    folder = desk.temp / agent_runner.SESSION_DIR
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    if messages is not None:
        (folder / agent_runner.SESSION_LOG).write_text("".join(json.dumps(m) + "\n" for m in messages))
    if note is not None:
        (folder / agent_runner.ENDED_NOTE).write_text(note)
    out = desk.temp / agent_runner.WORK_OUT
    if out.exists():
        shutil.rmtree(out)
    monkeypatch.setenv("SHA", base)
    with monkeypatch.context() as inside, local_machine(inside, agent_sandbox, work.parent):
        status = agent_runner.main(["pack"])
    printed = capsys.readouterr()
    assert status == 0, printed.err
    return out


def agent_clone(desk: Desk, branch: str = "main", alone: bool = False) -> Path:
    """A fresh `~agent/work`, cloned from GitHub's copy at `branch`, with that branch `alone` or with
    every branch."""
    return desk.clone(f"agent-{len(list(desk.root.glob('agent-*')))}/work", branch, alone)


def hand_on(desk: Desk) -> None:
    """What the artifact does: the fix job's folder arrives in the push job's."""
    arrived = desk.temp / agent_fix.WORK_IN
    if arrived.exists():
        shutil.rmtree(arrived)
    shutil.copytree(desk.temp / agent_runner.WORK_OUT, arrived)


def push(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, dict[str, str], str]:
    """Run `push` in a fresh clone of `main`, as the push job does, and give its status, its outputs and
    what it printed."""
    hand_on(desk)
    desk.before_push = desk.heads()
    if desk.output.exists():
        desk.output.unlink()
    checkout = desk.root / "push-checkout"
    if checkout.exists():
        shutil.rmtree(checkout)
    desk.clone("push-checkout")
    monkeypatch.chdir(checkout)
    status, out, err = run(monkeypatch, capsys, ["push", "--remote", str(desk.origin)])
    return status, desk.outputs(), out + err


def work_and_push(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[Path], object],
    the_report: Any = None,
    messages: Any = "default",
    branch: str = "main",
    note: str | None = "returned",
) -> tuple[int, dict[str, str], str]:
    """The agent's checkout of `branch`, `change` made in it, the work packed with a session that gave
    `the_report` and left `note` when its unit returned, and `push` run on it."""
    work = agent_clone(desk, branch)
    base = git(work, "rev-parse", "HEAD")
    change(work)
    if messages == "default":
        messages = [*session(), result(report() if the_report is None else the_report)]
    pack(desk, monkeypatch, capsys, work, base, messages, note)
    return push(desk, monkeypatch, capsys)


def assert_nothing_pushed(desk: Desk) -> None:
    assert desk.before_push, "push ran"
    assert desk.heads() == desk.before_push


def gh_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Gh:
    stand_in = Gh(tmp_path / "gh")
    monkeypatch.setenv("PATH", f"{stand_in.bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_LOG", str(stand_in.log))
    for name in (
        "FAKE_GH_FAIL",
        "FAKE_GH_MARKDOWN",
        "FAKE_GH_CONTENTS",
        "FAKE_GH_REF",
        "FAKE_GH_COMPARE",
        "FAKE_GH_ISSUE",
        "GITHUB_EVENT_NAME",
    ):
        monkeypatch.delenv(name, raising=False)
    return stand_in
