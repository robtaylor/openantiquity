"""`infra/agent_landed.py`, which `.github/workflows/agent-landed.yml` runs after each push to `main`.

`dispatch` lists the plans the push landed, from GitHub's comparison of the push's `before` and `after`
and one page of closed pull requests into `main`, and dispatches `agent-fix.yml` once for each. `rebase`
rebases each open agent pull request that conflicts with `main`, or adds a decision number `main`
holds, renumbers by `doctool.py renumber`, runs `main`'s two docs checks, pushes with
`--force-with-lease` and comments once for each head.

GitHub is a stand-in `gh` that answers from a table of routes the test writes, and logs every call. The
remote is a real bare repository in a temporary folder, with real branches. Everything GitHub says about
a pull request or a branch is a stranger's, so the tests give hostile names, titles and files, and check
that none of it reaches the log as a runner's command or runs as code.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    assert_no_runner_commands,
    install_stand_in,
    load_script,
    logged_calls,
    run_main,
    script_env,
)

SCRIPT = REPO_ROOT / "infra" / "agent_landed.py"
REPO = "the-owner/site"
OWNER = "the-owner"
BOT = "github-actions[bot]"
DECISIONS = "docs/architecture/decisions"
INDEX = f"{DECISIONS}/README.md"
BEFORE = "b" * 40
AFTER = "a" * 40
PUSHED_AT = 1_790_000_000
DISPATCHES = f"repos/{REPO}/actions/workflows/agent-fix.yml/dispatches"
CLOSED = f"repos/{REPO}/pulls?state=closed&base=main&sort=updated&direction=desc&per_page=100&page=1"
OPEN = f"repos/{REPO}/pulls?state=open&base=main&sort=created&direction=asc&per_page=100&page=1"
COMPARE = f"repos/{REPO}/compare/{BEFORE}...{AFTER}?per_page=100&page=1"

# git in the tests' own repositories reads none of this machine's settings.
GIT_ENV = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

# A stand-in for `gh` that answers `METHOD path` from the JSON table at `FAKE_GH_ROUTES`, and logs every
# call. A route not in the table fails, so a test names every call it expects. A route's `then` is a
# command it runs before answering, which lets a test change the remote while the script is working.
ROUTES_GH = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
sent = sys.stdin.read() if "--input" in args else None
with open(os.environ["FAKE_GH_LOG"], "a") as out:
    out.write(json.dumps({"args": args, "sent": sent}) + "\n")
method = args[args.index("--method") + 1] if "--method" in args else "GET"
path = next((arg for arg in args if arg.startswith("repos/")), "")
routes = json.load(open(os.environ["FAKE_GH_ROUTES"]))
answer = routes.get(method + " " + path)
if answer is None:
    print("the stand-in gh doesn't know " + method + " " + path, file=sys.stderr)
    sys.exit(2)
if answer.get("fail"):
    print("gh: HTTP 500", file=sys.stderr)
    sys.exit(1)
if answer.get("then"):
    import subprocess
    subprocess.run(answer["then"], check=True, capture_output=True)
print(json.dumps(answer.get("json", {})))
"""


@dataclass
class Gh:
    folder: Path

    @property
    def log(self) -> Path:
        return self.folder / "gh.jsonl"

    @property
    def routes_file(self) -> Path:
        return self.folder / "routes.json"

    def answer(self, routes: dict[str, Any]) -> None:
        self.routes_file.write_text(json.dumps(routes))

    def calls(self) -> list[dict[str, Any]]:
        return logged_calls(self.log)

    def posts(self, path: str) -> list[Any]:
        return [
            json.loads(call["sent"])
            for call in self.calls()
            if "POST" in call["args"] and path in call["args"]
        ]


@pytest.fixture
def gh(tmp_path: Path) -> Gh:
    folder = tmp_path / "gh"
    install_stand_in(folder / "bin", "gh", ROUTES_GH)
    found = Gh(folder)
    found.answer({})
    return found


def push_event(**changes: Any) -> dict[str, Any]:
    return {
        "ref": "refs/heads/main",
        "before": BEFORE,
        "after": AFTER,
        "repository": {"full_name": REPO, "pushed_at": PUSHED_AT},
        **changes,
    }


def run(
    gh: Gh, tmp_path: Path, argv: list[str], event: dict[str, Any], **extra: str
) -> subprocess.CompletedProcess[str]:
    path = tmp_path / "event.json"
    path.write_text(json.dumps(event))
    environ = script_env(
        gh.folder / "bin",
        drop=("GITHUB_", "GH_", "GIT_"),
        GITHUB_EVENT_PATH=str(path),
        GITHUB_EVENT_NAME="push",
        GH_REPO=REPO,
        GH_TOKEN="a-token",
        FAKE_GH_LOG=str(gh.log),
        FAKE_GH_ROUTES=str(gh.routes_file),
    )
    done = run_main(SCRIPT, argv, environ | extra)
    assert_no_runner_commands(done.stdout + done.stderr)
    return done


def stamp(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


PUSH_TIME = datetime.fromtimestamp(PUSHED_AT, UTC)


def closed_pull(
    number: int,
    head: str,
    merged: str | None,
    *,
    base: str = "main",
    head_repo: str | None = REPO,
    updated: datetime = PUSH_TIME,
    title: str = "A plan",
) -> dict[str, Any]:
    return {
        "number": number,
        "title": title,
        "user": {"login": "openantiquity-agent"},
        "merged_at": None if merged is None else stamp(updated),
        "updated_at": stamp(updated),
        "merge_commit_sha": merged,
        "head": {"ref": head, "repo": None if head_repo is None else {"full_name": head_repo}},
        "base": {"ref": base, "repo": {"full_name": REPO}},
    }


def compare(*shas: str, status: str = "ahead", total: int | None = None) -> dict[str, Any]:
    return {
        "status": status,
        "total_commits": len(shas) if total is None else total,
        "commits": [{"sha": sha} for sha in shas],
    }


LANDED = "c" * 40


def dispatch_routes(closed: list[dict[str, Any]], compared: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        f"GET {COMPARE}": {"json": compared or compare(LANDED, AFTER)},
        f"GET {CLOSED}": {"json": closed},
        f"POST {DISPATCHES}": {"json": {}},
    }


def dispatched(gh: Gh) -> list[Any]:
    return gh.posts(DISPATCHES)


# --- dispatch --------------------------------------------------------------------------------------


def test_a_plan_the_push_landed_is_dispatched_once_on_main_with_its_issue_alone(
    gh: Gh, tmp_path: Path
) -> None:
    gh.answer(dispatch_routes([closed_pull(128, "claude/issue-30-plan", LANDED)]))
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 0, done.stderr
    assert dispatched(gh) == [{"ref": "main", "inputs": {"issue": "30"}}]
    assert "issue 30" in done.stdout


def test_a_push_that_lands_no_plan_dispatches_nothing(gh: Gh, tmp_path: Path) -> None:
    gh.answer(dispatch_routes([closed_pull(140, "fix-the-map", LANDED)]))
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 0, done.stderr
    assert dispatched(gh) == []


def test_each_plan_is_dispatched_once_in_the_order_of_its_issue(gh: Gh, tmp_path: Path) -> None:
    other = "d" * 40
    gh.answer(
        dispatch_routes(
            [
                closed_pull(130, "claude/issue-41-plan", other),
                closed_pull(129, "claude/issue-30-plan", LANDED),
                closed_pull(128, "claude/issue-30-plan", other),
            ],
            compare(LANDED, other, AFTER),
        )
    )
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 0, done.stderr
    assert [each["inputs"]["issue"] for each in dispatched(gh)] == ["30", "41"]


@pytest.mark.parametrize(
    "pull",
    [
        pytest.param(closed_pull(128, "claude/issue-30-plan", None), id="closed unmerged"),
        pytest.param(closed_pull(128, "claude/issue-30-plan", "e" * 40), id="landed by another push"),
        pytest.param(
            closed_pull(128, "claude/issue-30-plan", LANDED, base="release"), id="into another base"
        ),
        pytest.param(
            closed_pull(128, "claude/issue-30-plan", LANDED, head_repo="stranger/site"), id="a fork"
        ),
        pytest.param(closed_pull(128, "claude/issue-30-plan", LANDED, head_repo=None), id="a deleted fork"),
        pytest.param(closed_pull(128, "claude/issue-30", LANDED), id="a code branch"),
        pytest.param(closed_pull(128, "claude/issue-030-plan", LANDED), id="a nought first"),
        pytest.param(closed_pull(128, "claude/issue-٣-plan", LANDED), id="digits of another script"),
        pytest.param(closed_pull(128, "claude/issue-30-plan\n", LANDED), id="a line end"),
        pytest.param(closed_pull(128, "claude/issue-1234567890-plan", LANDED), id="ten digits"),
        pytest.param(closed_pull(128, "x/claude/issue-30-plan", LANDED), id="under another prefix"),
    ],
)
def test_nothing_but_a_landed_plan_from_this_repository_is_dispatched(
    gh: Gh, tmp_path: Path, pull: dict[str, Any]
) -> None:
    gh.answer(dispatch_routes([pull]))
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 0, done.stderr
    assert dispatched(gh) == []


def test_a_hostile_title_and_branch_never_reach_the_log(gh: Gh, tmp_path: Path) -> None:
    hostile = "::error::MARKER\n##[warning]MARKER"
    gh.answer(
        dispatch_routes(
            [
                closed_pull(128, f"claude/{hostile}", LANDED, title=hostile),
                closed_pull(129, "claude/issue-30-plan", LANDED, title=hostile),
            ]
        )
    )
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 0, done.stderr
    assert "MARKER" not in done.stdout + done.stderr


@pytest.mark.parametrize(
    ("compared", "says"),
    [
        pytest.param(compare(LANDED, AFTER, total=3), "comparison", id="truncated"),
        pytest.param(compare(*[f"{n:040x}" for n in range(99)], AFTER), "comparison", id="a full page"),
        pytest.param(compare(LANDED, AFTER, status="diverged"), "forward", id="a forced push"),
        pytest.param(compare(LANDED, AFTER, status="behind"), "forward", id="moved back"),
        pytest.param(compare(LANDED), "comparison", id="without the push's head"),
        pytest.param(compare("not-a-commit", AFTER), "comparison", id="a sha that isn't one"),
    ],
)
def test_a_comparison_that_doesnt_list_the_whole_push_fails_and_dispatches_nothing(
    gh: Gh, tmp_path: Path, compared: dict[str, Any], says: str
) -> None:
    gh.answer(dispatch_routes([closed_pull(128, "claude/issue-30-plan", LANDED)], compared))
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 1
    assert says in done.stderr
    assert dispatched(gh) == []


def full_page(oldest: datetime) -> list[dict[str, Any]]:
    """A hundred closed pull requests, the plan the push landed first and the oldest updated at `oldest`."""
    landed = closed_pull(200, "claude/issue-30-plan", LANDED)
    rest = [
        closed_pull(199 - n, f"work-{n}", None, updated=PUSH_TIME - timedelta(seconds=n + 1))
        for n in range(98)
    ]
    return [landed, *rest, closed_pull(1, "old", None, updated=oldest)]


def test_a_full_page_that_reaches_back_past_the_hour_before_the_push_is_whole_enough(
    gh: Gh, tmp_path: Path
) -> None:
    """A pull request the push landed was updated when it was merged, at about the push's time."""
    gh.answer(dispatch_routes(full_page(PUSH_TIME - timedelta(hours=1, seconds=1))))
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 0, done.stderr
    assert dispatched(gh) == [{"ref": "main", "inputs": {"issue": "30"}}]


def test_a_full_page_updated_within_the_hour_before_the_push_fails_and_dispatches_nothing(
    gh: Gh, tmp_path: Path
) -> None:
    gh.answer(dispatch_routes(full_page(PUSH_TIME - timedelta(minutes=59))))
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 1
    assert "page" in done.stderr
    assert dispatched(gh) == []


def test_a_page_not_in_the_order_asked_for_fails_and_dispatches_nothing(gh: Gh, tmp_path: Path) -> None:
    gh.answer(
        dispatch_routes(
            [
                closed_pull(127, "work", None, updated=PUSH_TIME - timedelta(days=1)),
                closed_pull(128, "claude/issue-30-plan", LANDED),
            ]
        )
    )
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 1
    assert "order" in done.stderr
    assert dispatched(gh) == []


def test_a_landed_plan_without_its_merge_commit_fails_and_dispatches_nothing(gh: Gh, tmp_path: Path) -> None:
    pull = closed_pull(128, "claude/issue-30-plan", LANDED)
    pull["merge_commit_sha"] = None
    gh.answer(dispatch_routes([closed_pull(129, "claude/issue-41-plan", LANDED), pull]))
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 1
    assert dispatched(gh) == []


@pytest.mark.parametrize(
    "event",
    [
        pytest.param(push_event(ref="refs/heads/claude/issue-30"), id="another branch"),
        pytest.param(push_event(before="0" * 40), id="main made"),
        pytest.param(push_event(after="A" * 40), id="a sha in capitals"),
        pytest.param(push_event(repository={"pushed_at": "1790000000"}), id="a time as a string"),
        pytest.param(push_event(repository={"pushed_at": True}), id="a time that is true"),
        pytest.param(push_event(repository={"pushed_at": 1.79e9}), id="a time with a fraction"),
        pytest.param(push_event(repository={"pushed_at": 1_000_000_000}), id="a time before 2020"),
        pytest.param(push_event(repository={"pushed_at": 99_999_999_999}), id="a time far ahead"),
        pytest.param(push_event(repository={}), id="no time"),
    ],
)
def test_a_push_the_script_cant_read_fails_and_dispatches_nothing(
    gh: Gh, tmp_path: Path, event: dict[str, Any]
) -> None:
    gh.answer(dispatch_routes([closed_pull(128, "claude/issue-30-plan", LANDED)]))
    done = run(gh, tmp_path, ["dispatch"], event)
    assert done.returncode == 1
    assert dispatched(gh) == []
    assert gh.calls() == []


def test_a_dispatch_github_refuses_fails_the_job(gh: Gh, tmp_path: Path) -> None:
    routes = dispatch_routes([closed_pull(128, "claude/issue-30-plan", LANDED)])
    routes[f"POST {DISPATCHES}"] = {"fail": True}
    gh.answer(routes)
    done = run(gh, tmp_path, ["dispatch"], push_event())
    assert done.returncode == 1


# --- rebase: the repositories ------------------------------------------------------------------------


def git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, env=env or GIT_ENV, check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


def index(*rows: str) -> str:
    return "# Decisions\n\n## Index\n\n| # | Title | Status |\n|---|---|---|\n" + "".join(rows)


def record(number: str, title: str, body: str = "Text.") -> str:
    return (
        f"# Decision {number} — {title}\n\n**Status:** Proposed.\n\n"
        f"**Current architecture:** [Area](../area.md).\n\n## Context\n\n{body}\n"
    )


ROW_1 = "| [0001](0001-first.md) | First | Proposed |\n"
ROW_MAINS = "| [0002](0002-mains.md) | Main's | Proposed |\n"
ROW_BRANCH = "| [0002](0002-branch.md) | Branch's | Proposed |\n"
NAV = (
    'front = "README.md"\n\n[[part]]\ntitle = "All"\nentries = [\n  "docs/architecture/area.md",\n'
    '  "docs/architecture/decisions/",\n  "docs/plans/",\n]\n'
)
BASE_TREE = {
    "README.md": "# Site\n\nText.\n",
    "docs/nav.toml": NAV,
    "docs/architecture/area.md": "# Area\n\nDecision 0001 is here.\n",
    INDEX: index(ROW_1),
    f"{DECISIONS}/0001-first.md": record("0001", "First"),
    "docs/plans/README.md": "# Plans\n\nText.\n",
}
MAINS = {
    INDEX: index(ROW_1, ROW_MAINS),
    f"{DECISIONS}/0002-mains.md": record("0002", "Main's"),
    "docs/architecture/area.md": "# Area\n\nDecision 0001 is here, and Decision 0002 is main's.\n",
}
# The plan run's work: a record it numbered 0002, its row where main's went, and a plan naming it.
PLAN_WORK = {
    INDEX: index(ROW_1, ROW_BRANCH),
    f"{DECISIONS}/0002-branch.md": record("0002", "Branch's", "Decision 0002 is this branch's."),
    "docs/plans/work.md": (
        "# Plan: work\n\n**Status:** Active.\n\n"
        "[Decision 0002](../architecture/decisions/0002-branch.md) is the plan's. Decision 0002x is not.\n"
    ),
}


def commit(
    work: Path, files: Mapping[str, str | None], message: str, env: dict[str, str] | None = None
) -> str:
    for name, text in files.items():
        path = work / name
        if text is None:
            git(work, "rm", "-q", "--", name)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git(work, "add", "--", name)
    git(work, "commit", "-q", "-m", message, env=env)
    return git(work, "rev-parse", "HEAD")


AUTHOR_ENV = GIT_ENV | {
    "GIT_AUTHOR_NAME": "An Author",
    "GIT_AUTHOR_EMAIL": "author@example.invalid",
    "GIT_COMMITTER_NAME": "An Author",
    "GIT_COMMITTER_EMAIL": "author@example.invalid",
}


@dataclass
class Remote:
    """GitHub's copy, as a bare repository, and a working copy the test writes it with."""

    bare: Path
    work: Path
    base: str
    main: str

    def heads(self) -> dict[str, str]:
        listed = git(self.bare, "for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ") for line in listed.splitlines())

    def branch(self, name: str, files: Mapping[str, str | None], *, start: str | None = None) -> str:
        git(self.work, "checkout", "-q", "-B", name, start or self.base)
        sha = commit(self.work, files, f"Work on {name}", AUTHOR_ENV)
        git(self.work, "push", "-q", "--force", "origin", f"HEAD:refs/heads/{name}")
        return sha

    def tree_at(self, ref: str, name: str) -> str:
        shown = subprocess.run(
            ["git", "show", f"{ref}:{name}"],
            cwd=self.bare,
            env=GIT_ENV,
            check=True,
            capture_output=True,
            text=True,
        )
        return shown.stdout


@pytest.fixture
def remote(tmp_path: Path) -> Remote:
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    work = tmp_path / "seed"
    git(tmp_path, "init", "-q", "-b", "main", str(work))
    git(work, "config", "user.name", "Seed")
    git(work, "config", "user.email", "seed@example.invalid")
    git(work, "remote", "add", "origin", str(bare))
    base = commit(work, dict(BASE_TREE), "The base")
    main = commit(work, dict(MAINS), "Main's decision")
    git(work, "push", "-q", "origin", "main")
    return Remote(bare, work, base, main)


def open_pull(
    number: int,
    branch: str,
    head: str,
    *,
    login: str = "openantiquity-agent",
    base: str = "main",
    head_repo: str | None = REPO,
) -> dict[str, Any]:
    return {
        "number": number,
        "title": "::error::MARKER",
        "user": {"login": login},
        "head": {"ref": branch, "sha": head, "repo": None if head_repo is None else {"full_name": head_repo}},
        "base": {"ref": base, "repo": {"full_name": REPO}},
    }


def plan_pulls(issue: int) -> str:
    """The list `agent_fix.landed_plan` asks for, of the closed pull requests from the issue's plan branch."""
    return f"repos/{REPO}/pulls?state=closed&head={OWNER}:claude/issue-{issue}-plan&per_page=100&page=1"


def landed_plan_entry(issue: int, landed_as: str) -> dict[str, Any]:
    return {
        "number": 128,
        "merged_at": stamp(PUSH_TIME),
        "merge_commit_sha": landed_as,
        "head": {"ref": f"claude/issue-{issue}-plan", "repo": {"full_name": REPO}},
        "base": {"ref": "main", "repo": {"full_name": REPO}},
    }


def comments_path(number: int) -> str:
    return f"repos/{REPO}/issues/{number}/comments"


def rebase_routes(
    pulls: list[dict[str, Any]], comments: dict[int, list[Any]] | None = None
) -> dict[str, Any]:
    routes: dict[str, Any] = {f"GET {OPEN}": {"json": pulls}}
    for pull in pulls:
        number = pull["number"]
        code = re.fullmatch(r"claude/issue-([0-9]+)", pull["head"]["ref"] or "")
        if code:
            routes[f"GET {plan_pulls(int(code.group(1)))}"] = {"json": []}
        routes[f"GET {comments_path(number)}?per_page=100&page=1"] = {
            "json": (comments or {}).get(number, [])
        }
        routes[f"POST {comments_path(number)}"] = {"json": {}}
    return routes


def rebase(gh: Gh, tmp_path: Path, remote: Remote, **extra: str) -> subprocess.CompletedProcess[str]:
    work = tmp_path / "landed"
    return run(
        gh,
        tmp_path,
        ["rebase", "--remote", str(remote.bare), "--work", str(work)],
        push_event(after=remote.main),
        **extra,
    )


def comments_on(gh: Gh, number: int) -> list[str]:
    return [sent["body"] for sent in gh.posts(comments_path(number))]


# --- rebase: what it mends --------------------------------------------------------------------------


@pytest.fixture
def plan(remote: Remote) -> str:
    return remote.branch("claude/issue-30-plan", dict(PLAN_WORK))


def test_a_plan_that_conflicts_and_clashes_is_rebased_renumbered_checked_and_pushed(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", plan)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr

    after = remote.heads()
    new = after["refs/heads/claude/issue-30-plan"]
    assert new != plan, done.stdout
    # Nothing but the branch it rebased has moved.
    assert {ref: sha for ref, sha in after.items() if ref != "refs/heads/claude/issue-30-plan"} == {
        ref: sha for ref, sha in before.items() if ref != "refs/heads/claude/issue-30-plan"
    }
    assert git(remote.bare, "merge-base", "--is-ancestor", remote.main, new) == ""

    ref = "refs/heads/claude/issue-30-plan"
    listed = git(remote.bare, "ls-tree", "--name-only", f"{ref}:{DECISIONS}").split("\n")
    assert listed == ["0001-first.md", "0002-mains.md", "0003-branch.md", "README.md"]
    # Both rows kept, in number order, the branch's renumbered.
    assert remote.tree_at(ref, INDEX) == index(
        ROW_1, ROW_MAINS, "| [0003](0003-branch.md) | Branch's | Proposed |\n"
    )
    assert remote.tree_at(ref, f"{DECISIONS}/0003-branch.md").startswith("# Decision 0003 — Branch's")
    assert "Decision 0003 is this branch's." in remote.tree_at(ref, f"{DECISIONS}/0003-branch.md")
    assert remote.tree_at(ref, "docs/plans/work.md").endswith(
        "[Decision 0003](../architecture/decisions/0003-branch.md) is the plan's. Decision 0002x is not.\n"
    )
    # A line main wrote still names main's record.
    assert "Decision 0002 is main's." in remote.tree_at(ref, "docs/architecture/area.md")

    log = git(remote.bare, "log", "--format=%an|%cn|%s", f"{remote.main}..{new}").splitlines()
    assert log == [
        f"{BOT}|{BOT}|Renumber the decision records whose numbers main holds",
        f"An Author|{BOT}|Work on claude/issue-30-plan",
    ]

    (body,) = comments_on(gh, 128)
    assert f"<!-- agent-landed: {new} -->" in body
    assert new in body
    assert "0002 is now 0003" in body
    assert "go-ahead" in body
    assert "MARKER" not in done.stdout + done.stderr


def test_the_push_names_the_head_it_started_from_and_the_branch_alone(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    """A push in the remote's own hook records what it was asked."""
    hook = remote.bare / "hooks" / "pre-receive"
    seen = tmp_path / "received"
    hook.write_text(f"#!/bin/sh\ncat >> {seen}\n")
    hook.chmod(0o755)
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", plan)]))
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    (line,) = seen.read_text().splitlines()
    old, new, ref = line.split(" ")
    assert (old, ref) == (plan, "refs/heads/claude/issue-30-plan")
    assert new == remote.heads()[ref]


def test_a_conflict_the_union_settles_without_a_clash_is_rebased_with_no_renumbering(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    row = "| [0003](0003-later.md) | Later | Proposed |\n"
    head = remote.branch(
        "claude/issue-31-plan",
        {INDEX: index(ROW_1, row), f"{DECISIONS}/0003-later.md": record("0003", "Later")},
    )
    gh.answer(rebase_routes([open_pull(129, "claude/issue-31-plan", head)]))
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    ref = "refs/heads/claude/issue-31-plan"
    assert remote.tree_at(ref, INDEX) == index(ROW_1, ROW_MAINS, row)
    assert git(remote.bare, "log", "--format=%s", f"{remote.main}..{ref}").splitlines() == [
        "Work on claude/issue-31-plan"
    ]
    (body,) = comments_on(gh, 129)
    assert "renumbered" not in body


def test_a_clash_without_a_conflict_is_renumbered(gh: Gh, tmp_path: Path, remote: Remote) -> None:
    """A record main's number, whose row went in a line apart from main's."""
    git(remote.work, "checkout", "-q", "main")
    head = remote.branch(
        "claude/issue-32",
        {
            f"{DECISIONS}/0002-other.md": record("0002", "Other"),
            INDEX: index("| [0002](0002-other.md) | Other | Proposed |\n", ROW_1, ROW_MAINS),
        },
        start=remote.main,
    )
    # It sits on main already, so only the clash moves it.
    gh.answer(rebase_routes([open_pull(130, "claude/issue-32", head)]))
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    ref = "refs/heads/claude/issue-32"
    assert "0003-other.md" in git(remote.bare, "ls-tree", "--name-only", f"{ref}:{DECISIONS}")
    (body,) = comments_on(gh, 130)
    assert "0002 is now 0003" in body


# --- rebase: what it leaves alone -------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"login": OWNER}, id="the owner's"),
        pytest.param({"login": "The-Owner"}, id="the owner's in other letters"),
        pytest.param({"head_repo": "stranger/site"}, id="a fork's"),
        pytest.param({"head_repo": None}, id="a deleted fork's"),
        pytest.param({"base": "release"}, id="into another base"),
    ],
)
def test_these_pull_requests_are_left_alone(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str, changes: dict[str, Any]
) -> None:
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", plan, **changes)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads() == before
    assert comments_on(gh, 128) == []


@pytest.mark.parametrize(
    "name",
    [
        "feature",
        "claude",
        "claude/",
        "claude/../main",
        "claude/x.lock",
        "claude/a.lock/b",
        "claude/a//b",
        "claude/-x",
        "claude/x.",
    ],
)
def test_a_head_not_under_claude_is_left_alone(gh: Gh, tmp_path: Path, remote: Remote, name: str) -> None:
    head = remote.branch("plain-work", dict(PLAN_WORK))
    gh.answer(rebase_routes([open_pull(128, name, head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads() == before
    assert comments_on(gh, 128) == []


def test_a_pull_request_only_behind_main_is_left_alone(gh: Gh, tmp_path: Path, remote: Remote) -> None:
    head = remote.branch("claude/issue-33", {"docs/plans/other.md": "# Plan: other\n\n**Status:** Active.\n"})
    gh.answer(rebase_routes([open_pull(131, "claude/issue-33", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads() == before
    assert comments_on(gh, 131) == []


def test_a_branch_that_moved_since_github_listed_it_is_left_alone(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", "f" * 40)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads() == before
    assert comments_on(gh, 128) == []


# --- rebase: what it refuses ------------------------------------------------------------------------


def unchanged_with_one_comment(gh: Gh, remote: Remote, before: dict[str, str], number: int, says: str) -> str:
    assert remote.heads() == before
    (body,) = comments_on(gh, number)
    assert says in body
    assert "by hand" in body
    return body


@pytest.mark.parametrize(
    ("extra", "says"),
    [
        pytest.param({".gitattributes": "* merge=union\n"}, ".gitattributes", id="attributes at the top"),
        pytest.param(
            {"docs/.gitattributes": "*.md filter=x\n"}, ".gitattributes", id="attributes in a folder"
        ),
        pytest.param({".gitmodules": "[submodule]\n"}, ".gitattributes", id="a submodule's file"),
    ],
)
def test_a_branch_whose_tree_could_change_how_git_works_is_refused_and_left_as_it_was(
    gh: Gh, tmp_path: Path, remote: Remote, extra: dict[str, str], says: str
) -> None:
    head = remote.branch("claude/issue-30-plan", PLAN_WORK | extra)
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, says)


def test_attributes_added_and_taken_away_again_on_the_branch_are_refused(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    """Each commit is applied in turn, so a file in any of them counts, not only in the last."""
    git(remote.work, "checkout", "-q", "claude/issue-30-plan")
    commit(remote.work, {".gitattributes": "* merge=union\n"}, "Add")
    head = commit(remote.work, {".gitattributes": None}, "Take away")
    git(remote.work, "push", "-q", "origin", "HEAD:refs/heads/claude/issue-30-plan")
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, ".gitattributes")


def test_a_branch_with_a_symbolic_link_is_refused(gh: Gh, tmp_path: Path, remote: Remote, plan: str) -> None:
    git(remote.work, "checkout", "-q", "claude/issue-30-plan")
    (remote.work / "docs" / "leak.md").symlink_to("/etc/hosts")
    git(remote.work, "add", "docs/leak.md")
    git(remote.work, "commit", "-q", "-m", "Link")
    head = git(remote.work, "rev-parse", "HEAD")
    git(remote.work, "push", "-q", "origin", "HEAD:refs/heads/claude/issue-30-plan")
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, "symbolic link")


def test_a_branch_with_a_submodule_is_refused(gh: Gh, tmp_path: Path, remote: Remote, plan: str) -> None:
    git(remote.work, "checkout", "-q", "claude/issue-30-plan")
    git(remote.work, "update-index", "--add", "--cacheinfo", f"160000,{remote.base},vendor/thing")
    git(remote.work, "commit", "-q", "-m", "Submodule")
    head = git(remote.work, "rev-parse", "HEAD")
    git(remote.work, "push", "-q", "origin", "HEAD:refs/heads/claude/issue-30-plan")
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, "submodule")


def test_a_conflict_the_union_doesnt_settle_leaves_the_branch_and_comments_once_a_head(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    head = remote.branch(
        "claude/issue-34", {"docs/architecture/area.md": "# Area\n\nThe branch's own words.\n"}
    )
    gh.answer(rebase_routes([open_pull(132, "claude/issue-34", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    body = unchanged_with_one_comment(gh, remote, before, 132, "conflict")
    assert f"<!-- agent-landed: {head} -->" in body

    # A second run on the same head posts nothing new.
    gh.log.unlink()
    gh.answer(
        rebase_routes(
            [open_pull(132, "claude/issue-34", head)], {132: [{"user": {"login": BOT}, "body": body}]}
        )
    )
    again = rebase(gh, tmp_path, remote)
    assert again.returncode == 0, again.stdout + again.stderr
    assert remote.heads() == before
    assert comments_on(gh, 132) == []


def test_a_mark_in_someone_elses_comment_doesnt_count(gh: Gh, tmp_path: Path, remote: Remote) -> None:
    head = remote.branch(
        "claude/issue-34", {"docs/architecture/area.md": "# Area\n\nThe branch's own words.\n"}
    )
    forged = {"user": {"login": "a-stranger"}, "body": f"<!-- agent-landed: {head} -->"}
    gh.answer(rebase_routes([open_pull(132, "claude/issue-34", head)], {132: [forged]}))
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert len(comments_on(gh, 132)) == 1


def test_a_rebased_branch_that_fails_mains_docs_checks_is_left_as_it_was(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    head = remote.branch(
        "claude/issue-30-plan", PLAN_WORK | {"docs/plans/work.md": "# Plan: work\n\n[Gone](nowhere.md)\n"}
    )
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, "checks of the docs")


def test_a_refused_push_leaves_the_branch_and_comments(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    hook = remote.bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho '::error::MARKER' >&2\nexit 1\n")
    hook.chmod(0o755)
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", plan)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, "refused the push")
    assert "MARKER" not in done.stdout + done.stderr


def test_one_pull_requests_failure_doesnt_stop_the_next(gh: Gh, tmp_path: Path, remote: Remote) -> None:
    stuck = remote.branch(
        "claude/issue-34", {"docs/architecture/area.md": "# Area\n\nThe branch's own words.\n"}
    )
    plan = remote.branch("claude/issue-30-plan", dict(PLAN_WORK))
    gh.answer(
        rebase_routes(
            [open_pull(132, "claude/issue-34", stuck), open_pull(128, "claude/issue-30-plan", plan)]
        )
    )
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads()["refs/heads/claude/issue-34"] == stuck
    assert remote.heads()["refs/heads/claude/issue-30-plan"] != plan
    assert len(comments_on(gh, 132)) == 1
    assert len(comments_on(gh, 128)) == 1


def test_a_comment_github_refuses_fails_the_job_after_the_others_are_done(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    stuck = remote.branch(
        "claude/issue-34", {"docs/architecture/area.md": "# Area\n\nThe branch's own words.\n"}
    )
    plan = remote.branch("claude/issue-30-plan", dict(PLAN_WORK))
    routes = rebase_routes(
        [open_pull(132, "claude/issue-34", stuck), open_pull(128, "claude/issue-30-plan", plan)]
    )
    routes[f"POST {comments_path(132)}"] = {"fail": True}
    gh.answer(routes)
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 1
    assert remote.heads()["refs/heads/claude/issue-30-plan"] != plan
    assert len(comments_on(gh, 128)) == 1


def test_a_full_page_of_open_pull_requests_fails_and_touches_nothing(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    pulls = [open_pull(n, "claude/issue-30-plan", plan) for n in range(1, 101)]
    gh.answer({f"GET {OPEN}": {"json": pulls}})
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 1
    assert "page" in done.stderr
    assert remote.heads() == before


# --- rebase: nothing of the branch's runs, and nothing of the machine's is read ------------------------


CANARY_HOOK = "#!/bin/sh\ntouch {canary}/$(basename $0)\n"
HOOKS = ("post-checkout", "post-rewrite", "pre-rebase", "pre-push", "reference-transaction", "pre-commit")


@pytest.fixture
def machine_settings(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """Settings of the machine's and user's that would run hooks, filters and a merge driver of their own,
    each of which leaves a file in `canary` when it runs."""
    canary = tmp_path / "canary"
    canary.mkdir()
    hooks = tmp_path / "evil-hooks"
    hooks.mkdir()
    for name in HOOKS:
        path = hooks / name
        path.write_text(CANARY_HOOK.format(canary=canary))
        path.chmod(0o755)
    driver = f"touch {canary}/driver; false"
    config = tmp_path / "evil.gitconfig"
    config.write_text(
        f"[core]\n\thooksPath = {hooks}\n\tattributesFile = {tmp_path / 'evil.attributes'}\n"
        f'[merge "evil"]\n\tdriver = {driver}\n[filter "evil"]\n\tclean = {driver}\n\tsmudge = {driver}\n'
    )
    (tmp_path / "evil.attributes").write_text("* merge=evil filter=evil\n")
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text(config.read_text())
    return (
        {
            "HOME": str(home),
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.hooksPath",
            "GIT_CONFIG_VALUE_0": str(hooks),
            "GIT_DIR": str(tmp_path / "nowhere"),
            "PYTHONSTARTUP": str(tmp_path / "nowhere.py"),
        },
        canary,
    )


def test_no_hook_filter_or_driver_of_the_machines_runs(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str, machine_settings: tuple[dict[str, str], Path]
) -> None:
    settings, canary = machine_settings
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", plan)]))
    done = rebase(gh, tmp_path, remote, **settings)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads()["refs/heads/claude/issue-30-plan"] != plan
    assert sorted(path.name for path in canary.iterdir()) == []


def test_the_branchs_copies_of_the_docs_checks_never_run(gh: Gh, tmp_path: Path, remote: Remote) -> None:
    """The branch's own `doctool.py` and `build-book.py` would leave a file if they ran."""
    canary = tmp_path / "ran"
    planted = f"from pathlib import Path\nPath({str(canary)!r}).touch()\n"
    head = remote.branch(
        "claude/issue-30-plan",
        PLAN_WORK | {"docs/scripts/doctool.py": planted, "docs/scripts/build-book.py": planted},
    )
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads()["refs/heads/claude/issue-30-plan"] != head
    assert not canary.exists()


def test_the_union_merge_is_set_in_the_clones_own_attributes_and_only_while_it_rebases(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", plan)]))
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    clone = tmp_path / "landed" / "clone"
    assert (clone / ".git" / "info" / "attributes").read_text() == ""
    config = git(clone, "config", "--list", "--local")
    assert "core.hookspath=/dev/null" in config.splitlines()
    assert not list(clone.rglob(".gitattributes"))


def test_the_union_line_names_the_decision_index_alone() -> None:
    assert load_script(SCRIPT).UNION_LINE == "/docs/architecture/decisions/README.md merge=union\n"


@pytest.mark.parametrize(
    ("name", "agents"),
    [
        ("claude/issue-30-plan", True),
        ("claude/issue-30", True),
        ("claude/a/b.c", True),
        ("claude/lock", True),
        ("claude/x.locked", True),
        ("claude/x.lock", False),
        ("claude/a.lock/b", False),
        ("claude/x.", False),
        ("claude/.x", False),
        ("claude/-x", False),
        ("claude/a//b", False),
        ("claude/a/", False),
        ("Claude/x", False),
        ("claude/x\n", False),
    ],
)
def test_an_agents_branch_is_named_as_the_words_say(name: str, agents: bool) -> None:
    assert bool(load_script(SCRIPT).AGENT_HEAD.fullmatch(name)) is agents


def test_a_branch_that_cant_be_fetched_is_left_alone_and_said_so(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    gh.answer(rebase_routes([open_pull(128, "claude/gone", "f" * 40)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads() == before
    assert comments_on(gh, 128) == []
    assert "couldn't be fetched" in done.stdout
    assert "isn't at the head" not in done.stdout


def test_a_push_whose_head_isnt_on_main_rebases_nothing(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", plan)]))
    before = remote.heads()
    done = run(
        gh,
        tmp_path,
        ["rebase", "--remote", str(remote.bare), "--work", str(tmp_path / "landed")],
        push_event(after=plan),
    )
    assert done.returncode == 1
    assert remote.heads() == before
    assert comments_on(gh, 128) == []


# --- rebase: the lease --------------------------------------------------------------------------------


def test_a_branch_moved_after_the_fetch_is_kept_and_the_push_is_refused(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    """The plan lookup comes between the fetch and the push, so the stand-in moves the branch there, as
    a fix run pushing at that moment would. A push with `--force` would overwrite the mover's commit."""
    head = remote.branch("claude/issue-35", dict(PLAN_WORK))
    mover = remote.branch("mover", {"docs/plans/moved.md": "# Plan: moved\n"})
    routes = rebase_routes([open_pull(133, "claude/issue-35", head)])
    move = ["git", "--git-dir", str(remote.bare), "update-ref", "refs/heads/claude/issue-35", mover]
    routes[f"GET {plan_pulls(35)}"] = {"json": [], "then": move}
    gh.answer(routes)
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads()["refs/heads/claude/issue-35"] == mover
    (body,) = comments_on(gh, 133)
    assert "GitHub refused the push" in body
    assert "perhaps" not in body
    assert f"<!-- agent-landed: {head} -->" in body


# --- rebase: an issue's code branch and its landed plan -------------------------------------------------


def test_a_code_branch_from_before_its_plan_landed_is_left_with_a_comment(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    """Rebased onto a main that holds the plan, it would read as a build, and a paid build would carry on
    from work written before the plan."""
    head = remote.branch("claude/issue-30", dict(PLAN_WORK))
    routes = rebase_routes([open_pull(134, "claude/issue-30", head)])
    routes[f"GET {plan_pulls(30)}"] = {"json": [landed_plan_entry(30, remote.main)]}
    gh.answer(routes)
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    body = unchanged_with_one_comment(gh, remote, before, 134, "from before the plan")
    assert f"<!-- agent-landed: {head} -->" in body


def test_a_code_branch_that_holds_its_landed_plan_is_rebased(gh: Gh, tmp_path: Path, remote: Remote) -> None:
    head = remote.branch(
        "claude/issue-30",
        {
            f"{DECISIONS}/0002-other.md": record("0002", "Other"),
            INDEX: index("| [0002](0002-other.md) | Other | Proposed |\n", ROW_1, ROW_MAINS),
        },
        start=remote.main,
    )
    routes = rebase_routes([open_pull(134, "claude/issue-30", head)])
    routes[f"GET {plan_pulls(30)}"] = {"json": [landed_plan_entry(30, remote.main)]}
    gh.answer(routes)
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads()["refs/heads/claude/issue-30"] != head
    (body,) = comments_on(gh, 134)
    assert "0002 is now 0003" in body


def test_a_code_branch_of_an_issue_with_no_landed_plan_is_rebased(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    head = remote.branch("claude/issue-30", dict(PLAN_WORK))
    gh.answer(rebase_routes([open_pull(134, "claude/issue-30", head)]))
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    assert remote.heads()["refs/heads/claude/issue-30"] != head
    assert any(plan_pulls(30) in call["args"] for call in gh.calls())


def test_a_code_branch_whose_plan_cant_be_found_is_left_and_said_so(
    gh: Gh, tmp_path: Path, remote: Remote
) -> None:
    head = remote.branch("claude/issue-30", dict(PLAN_WORK))
    routes = rebase_routes([open_pull(134, "claude/issue-30", head)])
    routes[f"GET {plan_pulls(30)}"] = {"fail": True}
    gh.answer(routes)
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 134, "couldn't tell")


# --- rebase: merges and root commits ---------------------------------------------------------------------


def test_a_branch_that_holds_a_merge_is_refused(gh: Gh, tmp_path: Path, remote: Remote, plan: str) -> None:
    """As a maintainer's merge of main into the branch would make it."""
    git(remote.work, "checkout", "-q", "claude/issue-30-plan")
    git(remote.work, "merge", "-q", "--no-ff", "--no-edit", "-X", "ours", "main")
    head = git(remote.work, "rev-parse", "HEAD")
    git(remote.work, "push", "-q", "origin", "HEAD:refs/heads/claude/issue-30-plan")
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, "holds a merge")


def test_a_root_commit_with_a_link_merged_in_and_deleted_in_the_merge_is_refused(
    gh: Gh, tmp_path: Path, remote: Remote, plan: str
) -> None:
    """A rebase would drop the merge and replay the root commit, so the link the merge deleted comes back,
    and a diff of each commit against its parents sees nothing of a root commit."""
    git(remote.work, "checkout", "-q", "--orphan", "rootless")
    git(remote.work, "rm", "-rq", "--cached", ".")
    for path in list(remote.work.iterdir()):
        if path.name != ".git" and path.is_file():
            path.unlink()
    (remote.work / "link").symlink_to("/etc/hosts")
    git(remote.work, "add", "link")
    git(remote.work, "commit", "-q", "-m", "A root with a link")
    git(remote.work, "checkout", "-q", "-f", "claude/issue-30-plan")
    git(remote.work, "merge", "-q", "--no-commit", "--allow-unrelated-histories", "rootless")
    git(remote.work, "rm", "-q", "-f", "link")
    git(remote.work, "commit", "-q", "-m", "Merge, without the link")
    head = git(remote.work, "rev-parse", "HEAD")
    assert "link" not in git(remote.work, "ls-tree", "--name-only", head)
    git(remote.work, "push", "-q", "origin", "HEAD:refs/heads/claude/issue-30-plan")
    gh.answer(rebase_routes([open_pull(128, "claude/issue-30-plan", head)]))
    before = remote.heads()
    done = rebase(gh, tmp_path, remote)
    assert done.returncode == 0, done.stdout + done.stderr
    unchanged_with_one_comment(gh, remote, before, 128, "holds a merge")


def test_a_root_commit_among_a_branchs_commits_is_refused_by_its_own_check(
    remote: Remote, tmp_path: Path
) -> None:
    """A root commit between a branch's merge base and its head comes in by a merge, which is refused
    first. Its own check is held here, given a range with a root and no merge."""
    landed = load_script(SCRIPT)
    git(remote.work, "checkout", "-q", "--orphan", "alone")
    root = commit(remote.work, {"alone.md": "# Alone\n"}, "A root")
    clone = landed.Clone(remote.work, landed.git_env(tmp_path), str(remote.bare))
    with pytest.raises(landed.NotRebasedError, match=r"^root$"):
        landed.refuse_unsafe(clone, remote.main, root)
