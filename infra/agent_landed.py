#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
# ruff: noqa: T201 - a command-line tool: what it prints is its output
"""After a push to `main`: start the build of each plan the push landed, and rebase each agent pull
request that conflicts with `main`.

    python3 infra/agent_landed.py dispatch
    python3 infra/agent_landed.py rebase [--remote URL] [--work DIR]

`.github/workflows/agent-landed.yml` runs `dispatch` in one job and `rebase` in another on each push to
`main`. `docs/architecture/issue-agent.md` says what each does, and Decision 0064 why.

- `dispatch` lists the commits the push brought, from GitHub's comparison of the event's `before` and
  `after`, and one page of the closed pull requests into `main`, newest updated first. A plan counts as
  landed by the push when its pull request was merged into `main`, its head is `claude/issue-N-plan` in
  this repository, and its `merge_commit_sha` is one of the push's commits. It dispatches
  `agent-fix.yml` on `main` once for each such issue, with the issue's number as the one input. A
  comparison that doesn't list the whole push, or a full page that may not reach back past the push,
  fails it before anything is dispatched.
- `rebase` looks at the open pull requests into `main` whose head is a branch under `claude/` in this
  repository and whose author isn't the repository's owner. An issue's code branch that doesn't hold the
  commit its issue's landed plan landed as is left alone, with a comment, as `agent_fix.kind` calls it
  stale. Each other that conflicts with `main`, or adds a
  decision record whose number `main` holds, is rebased onto `main` in a clone of this script's own, with
  the `union` merge for the decision index set in that clone's `info/attributes` while it rebases. A
  record whose number `main` holds is given the next free one by `doctool.py renumber`, and the bare
  words `Decision NNNN` for its old number are rewritten on the lines the branch added. `main`'s
  `doctool.py lint` and `build-book.py --check` must pass on the result, which is then pushed to that
  branch alone with `--force-with-lease` naming the head it started from. One comment is posted for each
  head: the one pushed, or the one that couldn't be rebased.

Everything GitHub says of a pull request, and everything on a `claude/` branch, is a stranger's. None of
it is printed but through `agent_runner.quoted`, none goes in a comment, and nothing from a branch's tree
runs: git runs with no hook and none of the machine's or the user's settings, a branch that holds a
merge or a root commit, or adds, changes or removes a `.gitattributes` or `.gitmodules`, or adds a
symbolic link or a submodule, is refused, and the two docs checks are this script's own checkout's, given the rebased tree as data.

It reads the event from `GITHUB_EVENT_PATH` and runs `gh`, which reads `GH_TOKEN` and `GH_REPO`, and
`git`. It uses the standard library and `main`'s copies of five scripts beside it: `agent_fix.py` for
`landed_plan`, `agent_issue.py`, `agent_rules.py`, `agent_runner.py` for `quoted`, and `agent_words.py`.

"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

# The copies beside this file are the ones imported, whatever the working folder holds.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_fix
import agent_issue
import agent_runner
import agent_words
from agent_issue import PER_PAGE, AgentIssueError
from agent_rules import BASE_BRANCH, BOT_EMAIL, BOT_NAME

# This script's own checkout of `main`, whose `docs/scripts/` give the docs checks. The workflow never
# writes it, and the branches are cloned elsewhere.
TRUSTED = Path(__file__).resolve().parents[1]
DOCTOOL = TRUSTED / "docs" / "scripts" / "doctool.py"
BUILD_BOOK = TRUSTED / "docs" / "scripts" / "build-book.py"

MAIN_REF = f"refs/heads/{BASE_BRANCH}"
NO_COMMIT = "0" * 40
SHA = re.compile(r"[0-9a-f]{40}")
WORKFLOW = "agent-fix.yml"
# A plan branch, with the issue's number held to ASCII digits and no nought first, as the fix run's
# input is.
PLAN_HEAD = re.compile(r"claude/issue-([1-9][0-9]{0,8})-plan")
# An issue's code branch, held to the same digits.
CODE_HEAD = re.compile(r"claude/issue-([1-9][0-9]{0,8})")
# A branch the rebase may write: under `claude/`, each part letters, digits, `.`, `_` and `-`, starting
# with a letter or a digit, ending with neither `.` nor `.lock`, and at most 100 long.
AGENT_PART = r"(?![^/]*\.lock(?:/|$))[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9_-])?"
AGENT_HEAD = re.compile(rf"claude/{AGENT_PART}(?:/{AGENT_PART}){{0,4}}")
# A push sooner than this, or later than a day from now, isn't one GitHub made.
EARLIEST_PUSH = datetime(2020, 1, 1, tzinfo=UTC)
# A pull request the push landed was merged, and so updated, at about the push's time. A full page whose
# oldest entry was updated earlier than this before the push holds every one the push could have landed.
PAGE_REACH = timedelta(hours=1)

DECISIONS = "docs/architecture/decisions"
INDEX = f"{DECISIONS}/README.md"
DECISION_NAME = re.compile(r"([0-9]{4})-[^/]+\.md")
# Set in the clone's own `info/attributes` while it rebases, and empty otherwise: two rows added at the
# same line of the decision index both stay. The test for a conflict runs without it, as GitHub's does.
UNION_LINE = f"/{INDEX} merge=union\n"
# What a branch may not touch, in any of its commits: each changes how git reads the tree.
GIT_FILES = frozenset({".gitattributes", ".gitmodules"})
SYMLINK_MODE = "120000"
SUBMODULE_MODE = "160000"
COMMITS_MAX = 200
# Each git command and each docs check is given this long.
COMMAND_SECONDS = 300
RENUMBER_MESSAGE = (
    "Renumber the decision records whose numbers main holds\n\n"
    "The workflow that runs after each push to main rebased this branch onto main. Each decision record "
    "the branch added whose number main holds was given the next free number, and the bare words for the "
    "old number on the lines the branch added were changed to match.\n"
)
# The bare words for a decision's number, not a part of a longer word or number.
DECISION_WORDS = re.compile(rb"(?<![A-Za-z0-9_])Decision ([0-9]{4})(?![A-Za-z0-9_])")
HUNK = re.compile(rb"@@ -[0-9]+(?:,[0-9]+)? \+([0-9]+)(?:,([0-9]+))? @@")
CLONE_CONFIG = (
    # Hooks are a program anyone with the clone could name. This clone's are none.
    ("core.hooksPath", "/dev/null"),
    ("core.fsmonitor", "false"),
    ("core.symlinks", "false"),
    ("core.autocrlf", "false"),
    ("submodule.recurse", "false"),
    ("fetch.recurseSubmodules", "false"),
    ("push.recurseSubmodules", "no"),
    ("protocol.ext.allow", "never"),
    ("rerere.enabled", "false"),
    ("commit.gpgSign", "false"),
    ("advice.detachedHead", "false"),
    ("user.name", BOT_NAME),
    ("user.email", BOT_EMAIL),
)


class NotRebasedError(Exception):
    """One pull request can't be rebased, for a reason of `agent_words.NOT_REBASED_WHY`'s, named by key."""


# --- the push ------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Push:
    before: str
    after: str
    at: datetime


def the_push(now: datetime) -> Push:
    """The push the run is for, as the event says, with any doubt an `AgentIssueError`."""
    if os.environ.get("GITHUB_EVENT_NAME", "") != "push":
        raise AgentIssueError("The run wasn't started by a push, so nothing is done.")
    event = agent_issue.the_event()
    if event.get("ref") != MAIN_REF:
        raise AgentIssueError(f"The push wasn't to {BASE_BRANCH}, so nothing is done.")
    before, after = event.get("before"), event.get("after")
    if not isinstance(before, str) or not isinstance(after, str) or not SHA.fullmatch(before):
        raise AgentIssueError("The push doesn't say which commits it moved main between.")
    if not SHA.fullmatch(after) or NO_COMMIT in (before, after):
        raise AgentIssueError("The push doesn't say which commits it moved main between.")
    repository = event.get("repository")
    pushed = repository.get("pushed_at") if isinstance(repository, dict) else None
    if type(pushed) is not int:
        raise AgentIssueError("The push doesn't say when it was made, as a whole number of seconds.")
    if not EARLIEST_PUSH.timestamp() <= pushed <= (now + timedelta(days=1)).timestamp():
        raise AgentIssueError("The push says it was made at a time it can't have been.")
    return Push(before, after, datetime.fromtimestamp(pushed, UTC))


def gh_json(path: str) -> Any:
    try:
        return json.loads(agent_issue.gh("api", path))
    except (ValueError, RecursionError) as failed:
        raise AgentIssueError(f"GitHub's answer for {path.split('?', 1)[0]} isn't JSON.") from failed


def nested(entry: Any, *keys: str) -> Any:
    for key in keys:
        entry = entry.get(key) if isinstance(entry, dict) else None
    return entry


# --- dispatch ------------------------------------------------------------------------------------------


def pushed_commits(repo: str, push: Push) -> set[str]:
    """Every commit the push brought to `main`, from GitHub's comparison, which must list them all."""
    found = gh_json(f"repos/{repo}/compare/{push.before}...{push.after}?per_page={PER_PAGE}&page=1")
    if not isinstance(found, dict) or found.get("status") not in ("ahead", "identical"):
        raise AgentIssueError(
            "GitHub's comparison says the push didn't move main forward, so the commits it landed can't be "
            "told. Nothing is dispatched: a maintainer adds the label agent:fix to each plan's issue."
        )
    commits = found.get("commits")
    total = found.get("total_commits")
    if not isinstance(commits, list) or type(total) is not int or total != len(commits):
        raise AgentIssueError(
            "GitHub's comparison doesn't list every commit of the push. Nothing is dispatched."
        )
    if len(commits) >= PER_PAGE:
        raise AgentIssueError(
            f"GitHub's comparison fills a page of {PER_PAGE} commits, so it may not list the whole push. "
            "Nothing is dispatched: a maintainer adds the label agent:fix to each plan's issue."
        )
    shas = [nested(commit, "sha") for commit in commits]
    if not all(isinstance(sha, str) and SHA.fullmatch(sha) for sha in shas):
        raise AgentIssueError("GitHub's comparison lists a commit without its id. Nothing is dispatched.")
    if found["status"] == "ahead" and push.after not in shas:
        raise AgentIssueError("GitHub's comparison doesn't list the push's own head. Nothing is dispatched.")
    return set(shas)


def landed_issues(repo: str, push: Push, commits: set[str]) -> list[int]:
    """The issues whose plan the push landed, in order, each once. Raises on any doubt."""
    entries = gh_json(
        f"repos/{repo}/pulls?state=closed&base={BASE_BRANCH}&sort=updated&direction=desc"
        f"&per_page={PER_PAGE}&page=1"
    )
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise AgentIssueError("GitHub's list of closed pull requests isn't a list of them.")
    updated = [agent_issue.when(entry.get("updated_at")) for entry in entries]
    if updated != sorted(updated, reverse=True):
        raise AgentIssueError("GitHub's list of closed pull requests isn't in the order asked for.")
    if len(entries) >= PER_PAGE and updated[-1] >= push.at - PAGE_REACH:
        raise AgentIssueError(
            f"GitHub's list of closed pull requests fills a page of {PER_PAGE} updated within "
            f"{PAGE_REACH} of the push, so it may not hold every plan the push landed. Nothing is "
            "dispatched: a maintainer adds the label agent:fix to each plan's issue."
        )
    issues: set[int] = set()
    for entry in entries:
        head = nested(entry, "head", "ref")
        plan = PLAN_HEAD.fullmatch(head) if isinstance(head, str) else None
        if plan is None or entry.get("merged_at") is None:
            continue
        if nested(entry, "head", "repo", "full_name") != repo:
            continue
        if nested(entry, "base", "ref") != BASE_BRANCH or nested(entry, "base", "repo", "full_name") != repo:
            continue
        landed_as = entry.get("merge_commit_sha")
        if not isinstance(landed_as, str) or not SHA.fullmatch(landed_as):
            raise AgentIssueError(
                f"GitHub didn't say which commit the plan for issue {plan.group(1)} landed as. Nothing is "
                "dispatched."
            )
        if landed_as in commits:
            issues.add(int(plan.group(1)))
    return sorted(issues)


def dispatch(now: datetime) -> int:
    repo = agent_issue.repository()
    push = the_push(now)
    issues = landed_issues(repo, push, pushed_commits(repo, push))
    if not issues:
        print("The push landed no plan, so no build is dispatched.")
        return 0
    for at, number in enumerate(issues):
        sent = json.dumps({"ref": BASE_BRANCH, "inputs": {"issue": str(number)}})
        try:
            agent_issue.gh(
                "api", "--method", "POST", f"repos/{repo}/actions/workflows/{WORKFLOW}/dispatches",
                "--input", "-", send=sent,
            )  # fmt: skip
        except AgentIssueError as failed:
            done = ", ".join(str(each) for each in issues[:at]) or "none"
            raise AgentIssueError(
                f"GitHub refused the dispatch of {WORKFLOW} for issue {number}. "
                f"Dispatched before it: {done}. "
                "A maintainer adds the label agent:fix to the issues of the rest."
            ) from failed
        print(f"Dispatched {WORKFLOW} on {BASE_BRANCH} for issue {number}, whose plan this push landed.")
    return 0


# --- rebase: git --------------------------------------------------------------------------------------


def git_env(home: Path) -> dict[str, str]:
    """An environment for git with none of the machine's or the user's settings, and nothing else of the
    caller's but `PATH`: no `GIT_*`, no system or global file, and a home of its own."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / "config"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }


@dataclass
class Clone:
    """The job's own clone: a repository it made, with its settings in its own `.git/config`."""

    root: Path
    env: dict[str, str]
    remote: str

    def run(
        self, *args: str, check: bool = True, env: dict[str, str] | None = None, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        try:
            done = subprocess.run(
                ["git", *args],
                cwd=cwd or self.root,
                env=env or self.env,
                capture_output=True,
                timeout=COMMAND_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as failed:
            raise AgentIssueError(f"git {args[0]} couldn't be run, or took too long.") from failed
        if check and done.returncode != 0:
            said = agent_runner.quoted(
                done.stderr.decode("utf-8", errors="replace") or "git said nothing", "git"
            )
            raise AgentIssueError(f"git {args[0]} failed:\n{said}")
        return done

    def out(self, *args: str, cwd: Path | None = None) -> bytes:
        return self.run(*args, cwd=cwd).stdout

    def sha(self, rev: str) -> str:
        found = self.out("rev-parse", "--verify", "--end-of-options", f"{rev}^{{commit}}").decode().strip()
        assert SHA.fullmatch(found), "git gives a commit's id"
        return found


def make_clone(work: Path, remote: str) -> Clone:
    work.mkdir(parents=True, exist_ok=True)
    home = work / "home"
    home.mkdir(exist_ok=True)
    root = work / "clone"
    clone = Clone(root, git_env(home), remote)
    clone.run("init", "-q", "-b", BASE_BRANCH, str(root), cwd=work)
    for key, value in CLONE_CONFIG:
        clone.run("config", "--local", key, value)
    attributes = root / ".git" / "info" / "attributes"
    attributes.parent.mkdir(parents=True, exist_ok=True)
    attributes.write_text("")
    return clone


@contextmanager
def union_index(clone: Clone) -> Iterator[None]:
    """The `union` merge for the decision index, in the clone's own `info/attributes`, for one rebase."""
    attributes = clone.root / ".git" / "info" / "attributes"
    attributes.write_text(UNION_LINE)
    try:
        yield
    finally:
        attributes.write_text("")


def push_env(clone: Clone, token: str) -> dict[str, str]:
    """The clone's environment and the token for GitHub, as the header `actions/checkout` writes, in this
    one command's environment."""
    if not clone.remote.startswith("https://github.com/"):
        return clone.env
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return clone.env | {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
    }


# --- rebase: which pull requests -------------------------------------------------------------------------


@dataclass(frozen=True)
class Pull:
    number: int
    branch: str
    head: str


def agent_pulls(repo: str) -> list[Pull]:
    """The open pull requests into `main` from a branch under `claude/` in this repository that the
    repository's owner didn't open. A full page raises, and so does an answer that isn't a list of them."""
    owner = repo.split("/", 1)[0].lower()
    entries = gh_json(
        f"repos/{repo}/pulls?state=open&base={BASE_BRANCH}&sort=created&direction=asc&per_page={PER_PAGE}&page=1"
    )
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        raise AgentIssueError("GitHub's list of open pull requests isn't a list of them.")
    if len(entries) >= PER_PAGE:
        raise AgentIssueError(
            f"GitHub's list of open pull requests fills a page of {PER_PAGE}. Nothing is rebased."
        )
    found = []
    for entry in entries:
        number, branch, head = entry.get("number"), nested(entry, "head", "ref"), nested(entry, "head", "sha")
        login = nested(entry, "user", "login")
        if type(number) is not int or number < 1 or not isinstance(login, str):
            raise AgentIssueError("GitHub listed an open pull request without its number or its author.")
        if login.lower() == owner:
            continue
        if nested(entry, "head", "repo", "full_name") != repo:
            continue
        if nested(entry, "base", "ref") != BASE_BRANCH or nested(entry, "base", "repo", "full_name") != repo:
            continue
        if not isinstance(branch, str) or not AGENT_HEAD.fullmatch(branch) or ".." in branch:
            continue
        if not isinstance(head, str) or not SHA.fullmatch(head):
            raise AgentIssueError(f"GitHub didn't give pull request {number}'s head.")
        found.append(Pull(number, branch, head))
    return found


# --- rebase: one pull request ----------------------------------------------------------------------------


def changed_paths(clone: Clone, base: str, head: str) -> list[tuple[str, str, str]]:
    """Each path every commit between `base` and `head` changed, against each of its parents: its new mode,
    its status and the path. Read with `-z`, so a name is never parsed from quoted text."""
    commits = clone.out("rev-list", f"{base}..{head}").split()
    if len(commits) > COMMITS_MAX:
        raise NotRebasedError("commits")
    found: list[tuple[str, str, str]] = []
    for commit in commits:
        raw = clone.out(
            "diff-tree", "-m", "-r", "-z", "--no-renames", "--no-commit-id", "--raw", commit.decode()
        )
        fields = raw.split(b"\0")
        for at in range(0, len(fields) - 1, 2):
            meta = fields[at].decode("ascii", errors="replace").split()
            if len(meta) == 5 and meta[0].startswith(":"):
                found.append((meta[1], meta[4], fields[at + 1].decode("utf-8", errors="surrogateescape")))
    return found


def refuse_unsafe(clone: Clone, base: str, head: str) -> None:
    """Refuse a branch that holds a merge or a root commit, which a rebase drops or replays and a diff of
    each commit against its parents doesn't fully show, and one any of whose commits touches a file that
    changes how git reads the tree, or adds a symbolic link or a submodule."""
    if clone.out("rev-list", "--min-parents=2", f"{base}..{head}").strip():
        raise NotRebasedError("merge")
    if clone.out("rev-list", "--max-parents=0", f"{base}..{head}").strip():
        raise NotRebasedError("root")
    for mode, _status, path in changed_paths(clone, base, head):
        if path.rsplit("/", 1)[-1] in GIT_FILES:
            raise NotRebasedError("git_files")
        if mode == SYMLINK_MODE:
            raise NotRebasedError("link")
        if mode == SUBMODULE_MODE:
            raise NotRebasedError("submodule")


def refuse_stale(clone: Clone, pull: Pull) -> None:
    """Refuse an issue's code branch that doesn't hold the commit its issue's plan first landed as.

    `agent_fix.kind` calls such a branch stale and starts no build on it. Rebased onto a `main` that holds
    the plan, it would hold that commit and read as a build of the plan. The commit is the one
    `agent_fix.landed_plan` gives `agent_fix.run_kind`, so the two can't name different ones. Any doubt
    in GitHub's answer refuses the branch too."""
    code = CODE_HEAD.fullmatch(pull.branch)
    if code is None:
        return
    repo = agent_issue.repository()
    try:
        landed = agent_fix.landed_plan(repo, int(code.group(1)))
    # The class `agent_fix` raises, which is `agent_issue`'s own wherever one copy of each is loaded.
    except (AgentIssueError, agent_fix.AgentIssueError) as failed:
        print(agent_runner.quoted(str(failed), "plan"))
        raise NotRebasedError("plan_unknown") from failed
    if landed is None:
        return
    _, first_landed, _ = landed
    held = clone.run("merge-base", "--is-ancestor", first_landed, pull.head, check=False)
    if held.returncode == 1:
        raise NotRebasedError("stale")
    if held.returncode != 0:
        raise NotRebasedError("plan_unknown")


def decision_numbers(clone: Clone, rev: str) -> dict[str, set[str]]:
    """Each number a decision record holds at `rev`, archived ones included, with the records' paths."""
    held: dict[str, set[str]] = {}
    for folder in (DECISIONS, f"{DECISIONS}/archive"):
        listed = clone.run("ls-tree", "-z", "--name-only", f"{rev}:{folder}", check=False)
        if listed.returncode != 0:
            continue
        for name in listed.stdout.decode("utf-8", errors="surrogateescape").split("\0"):
            if found := DECISION_NAME.fullmatch(name):
                held.setdefault(found.group(1), set()).add(f"{folder}/{name}")
    return held


def added_decisions(clone: Clone, base: str, rev: str) -> dict[str, str]:
    """The decision records added between `base` and `rev`, in the folder of current ones: path to number."""
    raw = clone.out(
        "diff", "-z", "--name-only", "--no-renames", "--diff-filter=A", base, rev, "--", DECISIONS
    )
    found = {}
    for path in raw.decode("utf-8", errors="surrogateescape").split("\0"):
        folder, _, name = path.rpartition("/")
        if folder == DECISIONS and (number := DECISION_NAME.fullmatch(name)):
            found[path] = number.group(1)
    return found


def clashes(clone: Clone, main: str, base: str, rev: str) -> dict[str, str]:
    """The records added between `base` and `rev` whose number `main` holds in a record of another path."""
    held = decision_numbers(clone, main)
    return {
        path: number
        for path, number in added_decisions(clone, base, rev).items()
        if held.get(number, set()) - {path}
    }


def conflicts(clone: Clone, main: str, head: str) -> bool:
    """Whether `head` conflicts with `main`, as GitHub's own test would find, with no `union` merge."""
    assert (clone.root / ".git" / "info" / "attributes").read_text() == "", "the test runs without the union"
    done = clone.run("merge-tree", "--write-tree", "--no-messages", main, head, check=False)
    if done.returncode not in (0, 1):
        raise AgentIssueError("git merge-tree couldn't test a pull request against main.")
    return done.returncode == 1


def python_script(script: Path, *args: str, clone: Clone) -> subprocess.CompletedProcess[str]:
    """One of `main`'s docs scripts, from this checkout, with Python reading no setting of the caller's
    and git none of the machine's."""
    try:
        return subprocess.run(
            [sys.executable, "-E", "-s", str(script), *args],
            cwd=TRUSTED,
            env=clone.env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=COMMAND_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as failed:
        raise AgentIssueError(f"{script.name} couldn't be run, or took too long.") from failed


def added_lines(clone: Clone, main: str, tree: Path, path: str) -> set[int]:
    """The numbers of the lines of `path` in the work tree that aren't in `main`'s copy."""
    diff = clone.out(
        "diff", "-U0", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color", main, "--",
        f":(literal){path}", cwd=tree,
    )  # fmt: skip
    lines: set[int] = set()
    for found in HUNK.finditer(diff):
        start, count = int(found.group(1)), int(found.group(2) or b"1")
        lines.update(range(start, start + count))
    return lines


def rewrite_words(clone: Clone, main: str, tree: Path, renamed: dict[str, str]) -> None:
    """Change `Decision OLD` to `Decision NEW` on the lines the branch added, in every text file it
    changed, and on no other line."""
    raw = clone.out("diff", "-z", "--name-only", "--no-renames", "--diff-filter=AM", main, "--", cwd=tree)
    wanted = {old.encode(): new.encode() for old, new in renamed.items()}
    for path in raw.decode("utf-8", errors="surrogateescape").split("\0"):
        if not path:
            continue
        where = tree / path
        if where.is_symlink() or not where.is_file() or not where.resolve().is_relative_to(tree.resolve()):
            raise NotRebasedError("link")
        lines = where.read_bytes().splitlines(keepends=True)
        added = added_lines(clone, main, tree, path)
        changed = [
            DECISION_WORDS.sub(lambda m: b"Decision " + wanted.get(m.group(1), m.group(1)), line)
            if at in added
            else line
            for at, line in enumerate(lines, start=1)
        ]
        if changed != lines:
            where.write_bytes(b"".join(changed))


def head_of(clone: Clone, tree: Path) -> str:
    """The commit the work tree `tree` is at."""
    found = clone.out("rev-parse", "--verify", "HEAD^{commit}", cwd=tree).decode().strip()
    assert SHA.fullmatch(found), "git gives a commit's id"
    return found


def renumber(clone: Clone, main: str, tree: Path) -> dict[str, str]:
    """Give each record the branch added whose number `main` holds the next free number, in the order of
    their old numbers, by `doctool.py renumber`, rewrite the old numbers' bare words on the lines the
    branch added, and commit that. Gives each old number with its new one."""
    rebased_head = head_of(clone, tree)
    clashing = clashes(clone, main, main, rebased_head)
    if not clashing:
        return {}
    taken = [int(number) for number in decision_numbers(clone, rebased_head)]
    renamed: dict[str, str] = {}
    for at, (path, old) in enumerate(sorted(clashing.items(), key=lambda item: (item[1], item[0]))):
        new = f"{max(taken) + 1 + at:04d}"
        done = python_script(
            DOCTOOL, "--root", str(tree), "renumber", str(tree / path), "--to", new, clone=clone
        )
        if done.returncode != 0:
            print(agent_runner.quoted(done.stdout + done.stderr, "doctool"))
            raise NotRebasedError("renumber")
        renamed[old] = new
    rewrite_words(clone, main, tree, renamed)
    clone.run("add", "-u", "--", ".", cwd=tree)
    clone.run("commit", "-q", "--no-verify", "-m", RENUMBER_MESSAGE, cwd=tree)
    return renamed


def docs_checks(clone: Clone, tree: Path) -> None:
    for script, args in (
        (DOCTOOL, ("--root", str(tree), "lint")),
        (BUILD_BOOK, ("--check", "--source", str(tree))),
    ):
        done = python_script(script, *args, clone=clone)
        if done.returncode != 0:
            print(f"{script.name} failed on the rebased branch:")
            print(agent_runner.quoted(done.stdout + done.stderr, script.stem))
            raise NotRebasedError("checks")


def rebased(clone: Clone, pull: Pull, main: str, token: str) -> tuple[str, dict[str, str]] | None:
    """Rebase one pull request's branch onto `main`, renumber, check and push it, when it conflicts with
    `main` or adds a decision number `main` holds. Gives the new head and the numbers changed, or None
    when it is left alone. Raises `NotRebasedError` for one it can't rebase."""
    fetched = f"refs/agent-landed/{pull.number}"
    got = clone.run(
        "fetch", "-q", "--no-tags", "--no-recurse-submodules", clone.remote,
        f"+refs/heads/{pull.branch}:{fetched}",
        check=False,
    )  # fmt: skip
    if got.returncode != 0:
        print(f"Pull request {pull.number}'s branch couldn't be fetched, so it is left alone.")
        return None
    if clone.sha(fetched) != pull.head:
        print(f"Pull request {pull.number}'s branch isn't at the head GitHub listed, so it is left alone.")
        return None
    refuse_stale(clone, pull)
    found = clone.run("merge-base", main, pull.head, check=False)
    if found.returncode != 0:
        raise NotRebasedError("history")
    base = found.stdout.decode().strip()
    refuse_unsafe(clone, base, pull.head)
    if not conflicts(clone, main, pull.head) and not clashes(clone, main, base, pull.head):
        print(
            f"Pull request {pull.number} neither conflicts with main nor adds a number main holds, "
            "so it is left alone."
        )
        return None

    tree = clone.root.parent / f"tree-{pull.number}"
    clone.run("worktree", "add", "-q", "--detach", str(tree), pull.head)
    try:
        with union_index(clone):
            done = clone.run(
                "rebase", "-q", "--no-verify", "--no-autosquash", "--no-update-refs", "--onto", main, base,
                check=False, cwd=tree,
            )  # fmt: skip
            if done.returncode != 0:
                clone.run("rebase", "--abort", check=False, cwd=tree)
                raise NotRebasedError("conflict")
        renamed = renumber(clone, main, tree)
        docs_checks(clone, tree)
        new = head_of(clone, tree)
        target = f"refs/heads/{pull.branch}"
        assert AGENT_HEAD.fullmatch(pull.branch), "the rebase pushes to an agent's branch"
        assert target != MAIN_REF, "the rebase never pushes to main"
        pushed = clone.run(
            "push", "--porcelain", "--no-verify", "--no-recurse-submodules",
            f"--force-with-lease={target}:{pull.head}", clone.remote, f"{new}:{target}",
            check=False, env=push_env(clone, token), cwd=tree,
        )  # fmt: skip
        if pushed.returncode != 0:
            raise NotRebasedError("push")
        return new, renamed
    finally:
        clone.run("worktree", "remove", "--force", str(tree), check=False)


def commented_on(repo: str, pull: Pull, head: str) -> bool:
    """Whether the workflow's own account already commented on this head of the pull request."""
    mark = agent_words.rebase_mark(head)
    for entry in agent_issue.pages(f"repos/{repo}/issues/{pull.number}/comments"):
        if nested(entry, "user", "login") == BOT_NAME and mark in str(nested(entry, "body") or ""):
            return True
    return False


def comment(repo: str, pull: Pull, head: str, body: str) -> None:
    if commented_on(repo, pull, head):
        print(f"Pull request {pull.number} has the comment for {head} already.")
        return
    agent_issue.gh(
        "api", "--method", "POST", f"repos/{repo}/issues/{pull.number}/comments", "--input", "-",
        send=json.dumps({"body": body}),
    )  # fmt: skip
    print(f"Commented on pull request {pull.number} about {head}.")


def rebase_all(work: Path, remote: str | None, now: datetime) -> int:
    repo = agent_issue.repository()
    push = the_push(now)
    pulls = agent_pulls(repo)
    if not pulls:
        print("No agent pull request is open into main.")
        return 0
    clone = make_clone(work, remote or f"https://github.com/{repo}.git")
    clone.run(
        "fetch", "-q", "--no-tags", "--no-recurse-submodules", clone.remote, f"+{MAIN_REF}:refs/remotes/main"
    )
    main = push.after
    if clone.run("merge-base", "--is-ancestor", main, "refs/remotes/main", check=False).returncode != 0:
        raise AgentIssueError("The push's head isn't on main any more, so nothing is rebased.")
    token = os.environ.get("GH_TOKEN", "")
    # Each pull request apart: what goes wrong for one is said for it, and the next is still done.
    commented = [one_pull(repo, clone, pull, main, token) for pull in pulls]
    return 0 if all(commented) else 1


def one_pull(repo: str, clone: Clone, pull: Pull, main: str, token: str) -> bool:
    """Rebase one pull request, or leave it, and comment on it once for its head. False when a comment
    that was due couldn't be posted. Every failure before the push leaves the branch as GitHub has it."""
    try:
        done = rebased(clone, pull, main, token)
    except NotRebasedError as refused:
        why = str(refused)
    except Exception as error:
        print(f"Rebasing pull request {pull.number} went wrong:")
        print(agent_runner.quoted(f"{type(error).__name__}: {error}", "error"))
        why = "error"
    else:
        if done is None:
            return True
        new, renamed = done
        print(f"Rebased pull request {pull.number} onto {main}: its head is now {new}.")
        return posted(repo, pull, new, agent_words.rebased_comment(new, main, renamed))
    print(f"Pull request {pull.number} wasn't rebased ({why}); its branch is as it was.")
    return posted(repo, pull, pull.head, agent_words.not_rebased_comment(pull.head, why))


def posted(repo: str, pull: Pull, head: str, body: str) -> bool:
    try:
        comment(repo, pull, head, body)
    except (AgentIssueError, ValueError) as error:
        print(f"Couldn't comment on pull request {pull.number}:")
        print(agent_runner.quoted(str(error), "gh"))
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="After a push to main: dispatch builds, and rebase.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("dispatch", help="dispatch agent-fix.yml once for each plan the push landed")
    rebase_command = commands.add_parser(
        "rebase", help="rebase each agent pull request that conflicts with main"
    )
    rebase_command.add_argument(
        "--remote", help="the repository to fetch and push; GitHub's copy when left out"
    )
    rebase_command.add_argument("--work", type=Path, help="where to clone; under $RUNNER_TEMP when left out")
    args = parser.parse_args(argv)
    now = datetime.now(UTC)
    try:
        if args.command == "dispatch":
            return dispatch(now)
        return rebase_all(args.work or agent_issue.runner_temp() / "agent-landed", args.remote, now)
    except AgentIssueError as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
