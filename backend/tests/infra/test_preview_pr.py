"""`infra/preview_pr.py` decides what a previews run does, and writes the run's comment.

The script's `main` is run in this process against a stand-in `gh` on `PATH`,
which answers `gh api` from a file and records every call. One test runs the
script as a program. Nothing here reaches GitHub.
"""

from __future__ import annotations

import json
import subprocess
import sys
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
    use_env,
)

SCRIPT = REPO_ROOT / "infra" / "preview_pr.py"
REPO = "example/site"
HEAD = "abcdef0" + "1" * 33
OTHER = "0" * 40
MARKER = "<!-- openantiquity-preview -->"
URL = "https://openantiquity-preview-04.fly.dev"
SERVER = "https://github.com"
RUN_URL = f"{SERVER}/{REPO}/actions/runs/123"
COMMIT_LINK = f"[{HEAD}]({SERVER}/{REPO}/commit/{HEAD})"

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
from urllib.parse import parse_qs, urlsplit
args = sys.argv[1:]
with open(os.environ["FAKE_GH_LOG"], "a") as out:
    out.write(json.dumps({"args": args}) + "\n")
with open(os.environ["FAKE_GH_STATE"]) as f:
    state = json.load(f)
assert args[0] == "api", args
method = args[args.index("--method") + 1] if "--method" in args else "GET"
(path,) = [arg for arg in args[1:] if arg.startswith("repos/")]
parts = urlsplit(path)
answer = state.get(f"{method} {parts.path}")
if answer is None:
    sys.exit("gh: Not Found (HTTP 404)")
if "fail" in answer:
    sys.exit(answer["fail"])
if "runs" in answer:
    query = parse_qs(parts.query)
    assert query.get("per_page") == ["100"], path
    (status,) = query.get("status", ["newest"])
    assert status in ("newest", "requested", "waiting", "pending", "queued", "in_progress"), path
    found = answer["runs"].get(status, [])
    if isinstance(found, str):
        sys.exit(found)
    page = int(query["page"][0])
    print(json.dumps({"total_count": len(found), "workflow_runs": found[(page - 1) * 100 : page * 100]}))
elif "pages" in answer:
    query = parse_qs(parts.query)
    assert query.get("per_page") == ["100"], path
    page = int(query["page"][0])
    pages = answer["pages"]
    print(json.dumps(pages[page - 1] if page <= len(pages) else []))
elif "text" in answer:
    print(answer["text"])
else:
    print(json.dumps(answer.get("json", {})))
"""


class Gh:
    """The stand-in's answers, and what it was asked."""

    def __init__(self, root: Path) -> None:
        self.bin = root / "bin"
        install_stand_in(self.bin, "gh", FAKE_GH)
        self.state_path = root / "gh-state.json"
        self.log = root / "gh.jsonl"
        self.answers: dict[str, Any] = {}
        self.save()

    def save(self) -> None:
        self.state_path.write_text(json.dumps(self.answers))

    def answer(self, method: str, path: str, **answer: Any) -> None:
        self.answers[f"{method} {path}"] = answer
        self.save()

    def calls(self) -> list[list[str]]:
        return [call["args"] for call in logged_calls(self.log)]

    def writes(self) -> list[list[str]]:
        return [call for call in self.calls() if "--method" in call]

    def asked(self, path: str) -> int:
        return sum(1 for call in self.calls() if call[1].split("?")[0] == path)


@pytest.fixture
def gh(tmp_path: Path) -> Gh:
    return Gh(tmp_path)


def gh_env(gh: Gh, repo: str = REPO, **extra: str) -> dict[str, str]:
    """The environment GitHub gives a step, with `extra` in place of any of it."""
    given = {
        "FAKE_GH_STATE": str(gh.state_path),
        "FAKE_GH_LOG": str(gh.log),
        "GITHUB_REPOSITORY": repo,
        "GITHUB_SERVER_URL": SERVER,
        "GITHUB_RUN_ID": "123",
    }
    return script_env(gh.bin, drop=("GH_", "GITHUB_", "FLY_"), **(given | extra))


def run(gh: Gh, *args: str, repo: str = REPO, **extra: str) -> subprocess.CompletedProcess[str]:
    return run_main(SCRIPT, args, gh_env(gh, repo, **extra))


def outputs(result: subprocess.CompletedProcess[str]) -> dict[str, str]:
    """What the script printed for `$GITHUB_OUTPUT`."""
    return dict(line.split("=", 1) for line in result.stdout.splitlines())


def permission(gh: Gh, login: str, level: str, kind: str = "User", named: str | None = None) -> None:
    gh.answer(
        "GET",
        f"repos/{REPO}/collaborators/{login}/permission",
        json={"permission": level, "role_name": level, "user": {"login": named or login, "type": kind}},
    )


def files(*names: str | tuple[str, str]) -> list[dict[str, Any]]:
    """Entries of `GET /pulls/N/files`. A pair is a rename, from its first name to its second."""
    found: list[dict[str, Any]] = []
    for name in names:
        if isinstance(name, tuple):
            found.append({"filename": name[1], "previous_filename": name[0], "status": "renamed"})
        else:
            found.append({"filename": name, "status": "modified"})
    return found


def changed(gh: Gh, *pages: list[dict[str, Any]]) -> None:
    gh.answer("GET", f"repos/{REPO}/pulls/7/files", pages=list(pages))


def pull(
    gh: Gh, *, state: str = "open", head: str = HEAD, base: str = "main", head_repo: str | None = REPO
) -> None:
    """What `GET /pulls/7` says of the pull request now."""
    gh.answer(
        "GET",
        f"repos/{REPO}/pulls/7",
        json={
            "state": state,
            "head": {"sha": head, "repo": {"full_name": head_repo} if head_repo else None},
            "base": {"ref": base},
        },
    )


CODE = files("backend/src/fieldclub/main.py")
DOCS = files("docs/DESIGN.md")
FIX_RUNS = f"repos/{REPO}/actions/workflows/agent-fix.yml/runs"
# Every status GitHub gives a run that hasn't finished.
UNFINISHED = ["requested", "waiting", "pending", "queued", "in_progress"]
REVIEW_PAGES = load_script(SCRIPT).REVIEW_PAGES
REVIEWERS_ASKED = load_script(SCRIPT).REVIEWERS_ASKED


def fix_run(issue: int = 12, **given: Any) -> dict[str, Any]:
    """A run of the fix workflow as GitHub lists it, titled as `main`'s workflow titles one for `issue`."""
    run = {"id": 900 + issue, "event": "issues", "status": "in_progress"}
    return run | {"display_title": f"Agent fix for issue {issue}"} | given


def fix_runs(gh: Gh, **listed: list[Any] | str) -> None:
    """What GitHub lists of the fix workflow's runs: under `newest` with no filter, and under each status.

    The two are staged apart because GitHub's are: its list by status lags a run's change of status.
    A string in place of a list is what gh says as that one list fails.
    """
    assert set(listed) <= {"newest", *UNFINISHED}, listed
    gh.answer("GET", FIX_RUNS, runs=listed)


REVIEWS = f"repos/{REPO}/pulls/7/reviews"
EARLIER = "2026-12-01T10:00:00Z"
LATER = "2026-12-01T11:00:00Z"


def review(
    login: str | None, state: str = "APPROVED", commit: str | None = HEAD, at: Any = EARLIER
) -> dict[str, Any]:
    """A review as GitHub lists it. No login is an account that has since been deleted."""
    user = {"login": login, "type": "User"} if login is not None else None
    return {"id": 1, "user": user, "state": state, "commit_id": commit, "submitted_at": at}


def paged(every: list[Any]) -> list[list[Any]]:
    """A list as GitHub pages it, a hundred to a page. One that fills its last page ends with an empty
    page, as GitHub's does."""
    return [every[i : i + 100] for i in range(0, len(every) + 1, 100)]


def reviews(gh: Gh, *listed: Any) -> None:
    """The pull request's reviews as GitHub lists them."""
    gh.answer("GET", REVIEWS, pages=paged(list(listed)))


def ready(gh: Gh, *maintainers: str, changes: list[dict[str, Any]] = CODE) -> None:
    """An open pull request at HEAD, changing `changes`, with each of `maintainers` given the admin role.

    No fix run is unfinished, and nobody has reviewed it.
    """
    pull(gh)
    changed(gh, changes)
    fix_runs(gh)
    reviews(gh)
    for login in maintainers:
        permission(gh, login, "admin")


def plan(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    """Run `plan` as the workflow does, for an automatic run by and for alice unless told otherwise."""
    values = {
        "action": "synchronize",
        "sender": "alice",
        "actor": "alice",
        "author": "alice",
        "head-ref": "feature",
        "head": HEAD,
        "pr": "7",
    } | {name.replace("_", "-"): value for name, value in given.items()}
    # Each joined to its flag, as the workflow gives it, so a value that starts with a hyphen is a value.
    return run(gh, "plan", *(f"--{name}={value}" for name, value in values.items()))


def labelled(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    return plan(gh, action="labeled", **given)


# plan: closing


def test_closing_releases_whoever_closes_and_asks_github_nothing(gh: Gh) -> None:
    result = plan(gh, action="closed", sender="dependabot[bot]", head_ref="claude/x")

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "release"}
    assert gh.calls() == []


# plan: an automatic run


@pytest.mark.parametrize("action", ["opened", "reopened", "synchronize"])
def test_a_maintainer_s_own_branch_deploys_on_its_own(gh: Gh, action: str) -> None:
    ready(gh, "alice")

    result = plan(gh, action=action)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/pulls/7") == 1


def test_a_maintainer_s_change_to_documents_alone_releases(gh: Gh) -> None:
    ready(gh, "alice", changes=DOCS)

    assert outputs(plan(gh)) == {"plan": "release"}


@pytest.mark.parametrize("head_ref", ["claude/fix-the-map", "claude/", "claude/a/b"])
def test_an_agent_s_branch_always_waits_for_the_label(gh: Gh, head_ref: str) -> None:
    """Only the owner can push outside `claude/`, so a branch under it may hold commits nobody has read."""
    ready(gh, "alice")

    result = plan(gh, head_ref=head_ref)

    assert outputs(result) == {"plan": "ask"}


@pytest.mark.parametrize("head_ref", ["Claude/fix", "CLAUDE/fix", "cLaUdE/x"])
def test_an_agent_s_branch_in_any_case_waits_for_the_label(gh: Gh, head_ref: str) -> None:
    """Safe whether or not the ruleset's pattern minds the case of a branch's name."""
    ready(gh, "alice")

    assert outputs(plan(gh, head_ref=head_ref)) == {"plan": "ask"}


@pytest.mark.parametrize("head_ref", ["claude/docs", "feature"])
@pytest.mark.parametrize("who", ["alice", "bob"])
def test_a_change_to_documents_alone_releases_whoever_is_behind_it(gh: Gh, head_ref: str, who: str) -> None:
    """Releasing is always safe, and a slot held for a documents-only pull request is wasted."""
    ready(gh, "alice", changes=DOCS)
    permission(gh, "bob", "read")

    result = plan(gh, head_ref=head_ref, sender=who, actor=who, author=who)

    assert outputs(result) == {"plan": "release"}
    assert gh.asked(f"repos/{REPO}/collaborators/bob/permission") == 0


@pytest.mark.parametrize("head_ref", ["claudex/fix", "feature/claude/x"])
def test_a_branch_merely_like_an_agent_s_is_a_maintainer_s(gh: Gh, head_ref: str) -> None:
    ready(gh, "alice")

    assert outputs(plan(gh, head_ref=head_ref)) == {"plan": "deploy"}


@pytest.mark.parametrize("who", ["sender", "actor", "author"])
def test_an_automatic_deploy_needs_a_maintainer_in_everyone_behind_it(gh: Gh, who: str) -> None:
    """A maintainer who reopens, updates or pushes to someone else's pull request deploys nothing unread.

    Bob is a collaborator, as a machine account is: write access isn't a maintainer's.
    """
    ready(gh, "alice")
    permission(gh, "bob", "write")

    result = plan(gh, **{who: "bob"})

    assert outputs(result) == {"plan": "ask"}
    assert "bob" in result.stderr


def test_a_bot_s_pull_request_waits_for_the_label(gh: Gh) -> None:
    ready(gh, "alice")

    assert outputs(plan(gh, author="an-agent[bot]")) == {"plan": "ask"}


def test_the_branch_s_name_is_never_printed(gh: Gh) -> None:
    """The pusher chose it, so it goes nowhere a runner or a reader might take it for something else."""
    ready(gh, "alice")
    name = "claude/::error::boom$(id)"

    result = plan(gh, head_ref=name)

    assert outputs(result) == {"plan": "ask"}
    assert "::error::" not in result.stdout + result.stderr
    assert "$(id)" not in result.stdout + result.stderr


# plan: the label


@pytest.mark.parametrize("author", ["an-agent[bot]", "x", "carol"])
def test_the_label_deploys_a_branch_outside_claude_whoever_opened_the_pull_request(
    gh: Gh, author: str
) -> None:
    """Only the owner can push there, so every commit on it is a maintainer's and no review is read."""
    ready(gh, "carol")

    result = labelled(gh, sender="carol", actor="carol", author=author, head_ref="feature")

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "deploy"}
    assert gh.asked(REVIEWS) == 0


def test_the_label_on_a_change_to_documents_alone_releases(gh: Gh) -> None:
    ready(gh, "carol", changes=DOCS)

    assert outputs(labelled(gh, sender="carol", actor="carol", author="x")) == {"plan": "release"}


@pytest.mark.parametrize("who", ["sender", "actor"])
def test_the_label_needs_a_maintainer_to_have_added_it_and_run_it(gh: Gh, who: str) -> None:
    """A collaborator's label deploys nothing. Nor does a maintainer's, in a run a collaborator ran again
    in full."""
    ready(gh, "carol")
    permission(gh, "bob", "write")

    given = {"sender": "carol", "actor": "carol", "author": "x"} | {who: "bob"}

    assert outputs(labelled(gh, **given)) == {"plan": "ask"}


# plan: a maintainer's approval names the commit


def collaborators(gh: Gh) -> None:
    """Carol is a maintainer. The robot and Bob are collaborators, as a machine account is: each has
    write access. The robot opened the pull request from a branch under `claude/`."""
    ready(gh, "carol")
    permission(gh, "robot", "write")
    permission(gh, "bob", "write")


def label_on_the_robot_s(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    """Carol's label on the robot's pull request, unless told otherwise."""
    values = {"sender": "carol", "actor": "carol", "author": "robot", "head_ref": "claude/x"} | given
    return labelled(gh, **values)


@pytest.mark.parametrize("head_ref", ["claude/x", "Claude/x", "claude/issue-12"])
def test_the_label_deploys_a_collaborator_s_branch_at_the_commit_a_maintainer_approved(
    gh: Gh, head_ref: str
) -> None:
    collaborators(gh)
    reviews(gh, review("carol"))

    result = label_on_the_robot_s(gh, head_ref=head_ref)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "deploy"}


@pytest.mark.parametrize("head_ref", ["claude/x", "Claude/x", "CLAUDE/issue-12"])
def test_the_label_alone_deploys_nothing_of_a_collaborator_s_branch(gh: Gh, head_ref: str) -> None:
    """A collaborator can push to the branch at any moment, so the label says too little about which
    commit the maintainer read. That holds in any case of the branch's name."""
    collaborators(gh)

    result = label_on_the_robot_s(gh, head_ref=head_ref)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "review"}


def test_an_approval_of_an_earlier_commit_deploys_nothing(gh: Gh) -> None:
    """A push after the approval: the head is no longer the commit the maintainer approved."""
    collaborators(gh)
    reviews(gh, review("carol", commit=OTHER))

    result = label_on_the_robot_s(gh)

    assert outputs(result) == {"plan": "review"}
    assert "another commit" in result.stderr


@pytest.mark.parametrize(
    "approval",
    [
        review("carol", commit=None),
        {key: value for key, value in review("carol").items() if key != "commit_id"},
    ],
    ids=["none", "no-such-key"],
)
def test_an_approval_that_names_no_commit_deploys_nothing(gh: Gh, approval: dict[str, Any]) -> None:
    """GitHub's reference for its API says it gives none once the commit is gone from the repository."""
    collaborators(gh)
    reviews(gh, approval)

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "review"}


@pytest.mark.parametrize("state", ["CHANGES_REQUESTED", "DISMISSED", "SOMETHING_NEW"])
def test_a_maintainer_s_later_review_that_isnt_an_approval_withdraws_theirs(gh: Gh, state: str) -> None:
    collaborators(gh)
    reviews(gh, review("carol"), review("carol", state=state, at=LATER))

    result = label_on_the_robot_s(gh)

    assert outputs(result) == {"plan": "review"}
    assert "isn't an approval" in result.stderr


def test_the_last_review_is_the_one_sent_last_wherever_it_is_listed(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, review("carol", state="CHANGES_REQUESTED", at=LATER), review("carol"))

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "review"}


@pytest.mark.parametrize(
    "later",
    [
        review("carol", state="COMMENTED", commit=OTHER, at=LATER),
        review("carol", state="PENDING", commit=OTHER, at=None),
        review("bob", state="CHANGES_REQUESTED", at=LATER),
        review("a-reviewer[bot]", state="CHANGES_REQUESTED", at=LATER),
        review(None, state="CHANGES_REQUESTED", at=LATER),
    ],
    ids=[
        "a-plain-comment",
        "a-draft-nobody-sent",
        "a-collaborator-s-objection",
        "a-bot-s-objection",
        "a-deleted-account-s-objection",
    ],
)
def test_a_later_review_that_is_no_maintainer_s_verdict_leaves_the_approval_standing(
    gh: Gh, later: dict[str, Any]
) -> None:
    collaborators(gh)
    reviews(gh, review("carol"), later)

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "deploy"}
    # A bot's login is nobody's, so GitHub isn't asked about it.
    assert gh.asked(f"repos/{REPO}/collaborators/a-reviewer[bot]/permission") == 0


@pytest.mark.parametrize("login", ["bob", "a-reviewer[bot]", "robot"])
def test_an_approval_by_anyone_but_a_maintainer_counts_for_nothing(gh: Gh, login: str) -> None:
    """A collaborator's, a bot's, or the author's own, should GitHub ever list one."""
    collaborators(gh)
    reviews(gh, review(login))

    result = label_on_the_robot_s(gh)

    assert outputs(result) == {"plan": "review"}
    assert login in result.stderr


def test_another_maintainer_s_approval_serves_the_one_who_adds_the_label(gh: Gh) -> None:
    collaborators(gh)
    permission(gh, "dave", "admin")
    reviews(gh, review("dave"))

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "deploy"}


def test_another_maintainer_s_later_objection_withdraws_the_approval(gh: Gh) -> None:
    collaborators(gh)
    permission(gh, "dave", "admin")
    reviews(gh, review("carol"), review("dave", state="CHANGES_REQUESTED", at=LATER))

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "review"}


@pytest.mark.parametrize(
    "against", [{"state": "CHANGES_REQUESTED"}, {"commit": OTHER}], ids=["an-objection", "another-commit"]
)
@pytest.mark.parametrize(("approver", "objector"), [("carol", "dave"), ("dave", "carol")])
@pytest.mark.parametrize("approval_listed_first", [True, False])
def test_of_two_maintainers_reviews_sent_in_one_second_the_one_against_counts(
    gh: Gh, against: dict[str, Any], approver: str, objector: str, approval_listed_first: bool
) -> None:
    """Whichever is listed first, and whichever of their names sorts first."""
    collaborators(gh)
    permission(gh, "dave", "admin")
    both = [review(approver), review(objector, **against)]
    reviews(gh, *(both if approval_listed_first else reversed(both)))

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "review"}


@pytest.mark.parametrize(
    "answer",
    [{"fail": "gh: boom (HTTP 500)"}, {"text": "not json"}, {"pages": [{"not": "a list"}]}],
    ids=["failing", "not-json", "not-a-list"],
)
def test_a_list_of_reviews_github_doesnt_give_approves_nothing(gh: Gh, answer: dict[str, Any]) -> None:
    """Any doubt is a no, and the run still says what it waits for."""
    collaborators(gh)
    gh.answer("GET", REVIEWS, **answer)

    result = label_on_the_robot_s(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "review"}
    assert "didn't list" in result.stderr
    assert_no_runner_commands(result.stderr)


@pytest.mark.parametrize(
    "unreadable",
    [
        "a review",
        {key: value for key, value in review("carol").items() if key != "state"},
        review("carol") | {"state": 7},
        review("carol", at=None),
        review("carol", at="yesterday"),
        review("carol", at=20261201),
        review("carol", at=f"{EARLIER} or so"),
    ],
    ids=[
        "not-a-review",
        "no-state",
        "a-state-in-digits",
        "no-time",
        "a-time-in-words",
        "a-time-in-digits",
        "a-time-with-more-after-it",
    ],
)
def test_a_review_that_cant_be_read_approves_nothing(gh: Gh, unreadable: Any) -> None:
    """Even beside an approval of the head that can be read."""
    collaborators(gh)
    reviews(gh, review("carol"), unreadable)

    result = label_on_the_robot_s(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "review"}
    assert "can't be read" in result.stderr
    assert_no_runner_commands(result.stderr)


@pytest.mark.parametrize("user", [{}, {"login": 7}, {"login": None}, "carol", 7])
def test_a_review_whose_sender_cant_be_read_approves_nothing(gh: Gh, user: Any) -> None:
    collaborators(gh)
    reviews(gh, review("carol"), review("x", state="COMMENTED") | {"user": user})

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "review"}


@pytest.mark.parametrize(
    "behind", [[], [review("carol", state="CHANGES_REQUESTED", at=LATER)]], ids=["nothing", "an-objection"]
)
def test_reviews_that_fill_every_page_read_approve_nothing(gh: Gh, behind: list[Any]) -> None:
    """What is read holds an approval of the head. A full last page may have a maintainer's later
    objection behind it, and nothing says whether it does."""
    collaborators(gh)
    full = [review("carol", state="COMMENTED")] * 100
    read = [[review("carol"), *full[1:]], *[full] * (REVIEW_PAGES - 1)]
    gh.answer("GET", REVIEWS, pages=[*read, behind])

    result = label_on_the_robot_s(gh)

    assert outputs(result) == {"plan": "review"}
    assert gh.asked(REVIEWS) == REVIEW_PAGES


def test_a_last_page_short_of_full_is_the_end_of_the_reviews(gh: Gh) -> None:
    collaborators(gh)
    full = [review("carol", state="COMMENTED")] * 100
    gh.answer("GET", REVIEWS, pages=[*[full] * (REVIEW_PAGES - 1), [*full[2:], review("carol")]])

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "deploy"}


@pytest.mark.parametrize(
    ("others", "expected"),
    [(REVIEWERS_ASKED - 1, "deploy"), (REVIEWERS_ASKED, "review"), (REVIEWERS_ASKED + 1, "review")],
    ids=["one-fewer", "as-many", "one-more"],
)
def test_an_approval_behind_as_many_other_reviewers_as_are_asked_about_approves_nothing(
    gh: Gh, others: int, expected: str
) -> None:
    """Anyone may review a public pull request, and each reviewer costs GitHub a question."""
    collaborators(gh)
    strangers = [f"stranger-{n}" for n in range(others)]
    reviews(gh, review("carol"), *(review(login, at=LATER) for login in strangers))

    result = label_on_the_robot_s(gh)

    assert outputs(result) == {"plan": expected}
    asked = sum(gh.asked(f"repos/{REPO}/collaborators/{login}/permission") for login in strangers)
    assert asked <= REVIEWERS_ASKED


def test_a_reviewer_counts_once_and_is_asked_about_once_however_often_they_reviewed(gh: Gh) -> None:
    collaborators(gh)
    often = [review("bob", state="CHANGES_REQUESTED", at=LATER)] * (REVIEWERS_ASKED + 1)
    reviews(gh, review("carol"), *often)

    assert outputs(label_on_the_robot_s(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/collaborators/bob/permission") == 1
    assert gh.asked(f"repos/{REPO}/collaborators/carol/permission") == 1


def test_the_label_on_a_maintainer_s_own_agent_branch_needs_no_review(gh: Gh) -> None:
    """GitHub lets nobody approve their own pull request, so it deploys on the label as before. A
    maintainer opens the pull request for a fix run's branch."""
    ready(gh, "carol")

    result = labelled(gh, sender="carol", actor="carol", author="carol", head_ref="claude/x")

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "deploy"}
    assert gh.asked(REVIEWS) == 0


def test_a_maintainer_s_agent_branch_needs_the_approval_when_github_wont_say_who_they_are(gh: Gh) -> None:
    """Any doubt is a no. Dave is a maintainer, but the question about him fails, so Carol approves his
    pull request before her label deploys it."""
    ready(gh, "carol")
    gh.answer("GET", f"repos/{REPO}/collaborators/dave/permission", fail="gh: boom (HTTP 500)")

    assert outputs(label_on_the_robot_s(gh, author="dave")) == {"plan": "review"}

    reviews(gh, review("carol"))

    assert outputs(label_on_the_robot_s(gh, author="dave")) == {"plan": "deploy"}


@pytest.mark.parametrize("author", ["an-agent[bot]", "nobody-github-knows"])
def test_an_agent_s_branch_opened_by_a_bot_or_a_stranger_needs_the_approval_too(gh: Gh, author: str) -> None:
    ready(gh, "carol")

    assert outputs(label_on_the_robot_s(gh, author=author)) == {"plan": "review"}

    reviews(gh, review("carol"))

    assert outputs(label_on_the_robot_s(gh, author=author)) == {"plan": "deploy"}


@pytest.mark.parametrize("action", ["opened", "reopened", "synchronize"])
def test_a_push_to_a_collaborator_s_agent_branch_asks_for_a_review_and_reads_none(
    gh: Gh, action: str
) -> None:
    collaborators(gh)
    reviews(gh, review("carol"))

    result = plan(gh, action=action, sender="robot", actor="robot", author="robot", head_ref="claude/x")

    assert outputs(result) == {"plan": "review"}
    assert gh.asked(REVIEWS) == 0


def test_a_collaborator_s_push_to_an_agent_branch_a_maintainer_opened_asks_for_the_label(gh: Gh) -> None:
    """As a push to a fix run's pull request would be. The comment mustn't ask the maintainer to approve
    their own pull request, which GitHub refuses."""
    collaborators(gh)

    result = plan(gh, sender="robot", actor="robot", author="carol", head_ref="claude/x")

    assert outputs(result) == {"plan": "ask"}
    assert gh.asked(REVIEWS) == 0


@pytest.mark.parametrize("who", [("sender",), ("actor",), ("sender", "actor")], ids="-".join)
def test_an_approved_head_still_needs_a_maintainer_to_have_added_the_label_and_run_it(
    gh: Gh, who: tuple[str, ...]
) -> None:
    """A collaborator's label deploys nothing. Nor does a maintainer's, in a run a collaborator ran again
    in full. Neither reads the reviews or the fix runs."""
    collaborators(gh)
    reviews(gh, review("carol"))
    fix_runs(gh, in_progress=[fix_run(12)])

    result = label_on_the_robot_s(gh, head_ref="claude/issue-12", **dict.fromkeys(who, "robot"))

    assert outputs(result) == {"plan": "review"}
    assert gh.asked(REVIEWS) == 0
    assert gh.asked(FIX_RUNS) == 0


def test_a_fix_run_holds_a_collaborator_s_branch_before_any_review_is_read(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, review("carol"))
    fix_runs(gh, in_progress=[fix_run(12)])

    result = label_on_the_robot_s(gh, head_ref="claude/issue-12")

    assert outputs(result) == {"plan": "wait"}
    assert gh.asked(REVIEWS) == 0


def test_what_a_review_says_is_never_printed(gh: Gh) -> None:
    """Anyone may send a review, and its body is theirs. The script reads no body today."""
    collaborators(gh)
    reviews(
        gh,
        review("carol") | {"body": "::error::boom"},
        review("x", at=LATER) | {"body": "##[error]boom"},
    )

    result = label_on_the_robot_s(gh)

    assert outputs(result) == {"plan": "deploy"}
    assert "boom" not in result.stdout + result.stderr


# plan: a branch a fix run is writing


def label_by_carol(gh: Gh, head_ref: str = "claude/issue-12") -> subprocess.CompletedProcess[str]:
    """Carol's label on the pull request she opened from the branch, as a maintainer does for a fix run's."""
    return labelled(gh, sender="carol", actor="carol", author="carol", head_ref=head_ref)


@pytest.mark.parametrize("status", UNFINISHED)
@pytest.mark.parametrize("among", ["the newest", "its status"])
def test_the_label_waits_while_a_fix_run_for_the_branch_s_issue_hasnt_finished(
    gh: Gh, status: str, among: str
) -> None:
    """A maintainer who read one commit isn't given a preview of the next one the run pushes.

    The list by status misses a run that has just changed status, and the newest runs miss an old one.
    """
    ready(gh, "carol")
    fix_runs(gh, **{"newest" if among == "the newest" else status: [fix_run(12, status=status)]})

    result = label_by_carol(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "wait"}
    assert "issue 12" in result.stderr


def test_the_label_deploys_once_no_fix_run_is_left_and_every_status_was_asked_for(gh: Gh) -> None:
    ready(gh, "carol")

    result = label_by_carol(gh)

    assert outputs(result) == {"plan": "deploy"}
    asked = [call[1] for call in gh.calls() if call[1].startswith(FIX_RUNS)]
    by_status = [f"{FIX_RUNS}?status={status}&per_page=100&page=1" for status in UNFINISHED]
    assert sorted(asked) == sorted([f"{FIX_RUNS}?per_page=100&page=1", *by_status])


def test_a_finished_fix_run_for_the_branch_s_issue_doesnt_hold_it(gh: Gh) -> None:
    ready(gh, "carol")
    done = [fix_run(12, status="completed", conclusion=how) for how in ("success", "failure", "cancelled")]
    fix_runs(gh, newest=[*done, fix_run(3, status="completed", conclusion="skipped")])

    assert outputs(label_by_carol(gh)) == {"plan": "deploy"}


@pytest.mark.parametrize("status", ["action_required", "Completed", "", None, 7])
def test_a_run_among_the_newest_in_a_state_nobody_foresaw_holds_the_branch(gh: Gh, status: Any) -> None:
    """Only `completed` is finished."""
    ready(gh, "carol")
    fix_runs(gh, newest=[fix_run(12, status=status)])

    assert outputs(label_by_carol(gh)) == {"plan": "wait"}


def test_a_run_among_the_newest_with_no_status_holds_the_branch(gh: Gh) -> None:
    ready(gh, "carol")
    fix_runs(gh, newest=[{"id": 1, "event": "issues", "display_title": "Agent fix for issue 12"}])

    assert outputs(label_by_carol(gh)) == {"plan": "wait"}


def test_only_the_newest_page_is_read_without_a_filter(gh: Gh) -> None:
    """The workflow's finished runs only ever grow in number: the runs by status reach the old ones."""
    ready(gh, "carol")
    fix_runs(gh, newest=[fix_run(3, status="completed")] * 250)

    result = label_by_carol(gh)

    assert outputs(result) == {"plan": "deploy"}
    assert [call[1] for call in gh.calls() if call[1].startswith(f"{FIX_RUNS}?per_page")] == [
        f"{FIX_RUNS}?per_page=100&page=1"
    ]


def test_a_fix_run_for_another_issue_doesnt_hold_the_branch(gh: Gh) -> None:
    ready(gh, "carol")
    fix_runs(
        gh,
        newest=[fix_run(121), fix_run(2, status="queued"), fix_run(12, status="completed")],
        in_progress=[fix_run(3), fix_run(120), fix_run(1)],
        queued=[fix_run(2)],
        pending=[fix_run(112)],
    )

    assert outputs(label_by_carol(gh)) == {"plan": "deploy"}


@pytest.mark.parametrize("event", ["pull_request", "push", "pull_request_target", "workflow_dispatch"])
@pytest.mark.parametrize("among", ["newest", "in_progress"])
@pytest.mark.parametrize("head_ref", ["claude/issue-12", "claude/x"])
def test_a_run_no_label_on_an_issue_started_isnt_a_fix_run(
    gh: Gh, event: str, among: str, head_ref: str
) -> None:
    """A fork's pull request runs its own copy of the workflow's file, under a title of its choosing.

    Only an `issues` event runs `main`'s copy, and only that copy's `push` job can write a branch. So
    a stranger's run holds nothing, whatever it is called and however long it runs.
    """
    ready(gh, "carol")
    theirs = [fix_run(12, event=event), fix_run(3, event=event, display_title="boom-title")]
    fix_runs(gh, **{among: theirs})

    result = label_by_carol(gh, head_ref)

    assert outputs(result) == {"plan": "deploy"}
    assert "boom-title" not in result.stdout + result.stderr


@pytest.mark.parametrize("event", [None, "", "Issues", 7, ["issues"]])
def test_a_run_whose_event_cant_be_read_holds_the_branch(gh: Gh, event: Any) -> None:
    ready(gh, "carol")
    fix_runs(gh, newest=[fix_run(12, event=event)])

    assert outputs(label_by_carol(gh)) == {"plan": "wait"}


def test_a_run_with_no_event_at_all_holds_the_branch(gh: Gh) -> None:
    ready(gh, "carol")
    fix_runs(gh, queued=[{"id": 1, "status": "queued", "display_title": "Agent fix for issue 12"}])

    assert outputs(label_by_carol(gh)) == {"plan": "wait"}


@pytest.mark.parametrize("status", UNFINISHED)
def test_one_list_that_fails_holds_the_branch_though_the_others_answer(gh: Gh, status: str) -> None:
    ready(gh, "carol")
    fix_runs(gh, **{status: "gh: Validation Failed (HTTP 422)"})

    result = label_by_carol(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "wait"}


@pytest.mark.parametrize(
    "title",
    [
        "The map is broken ::error::boom-title",
        "Agent fix",
        "agent fix for issue 3",
        "Agent fix for issue 3 ",
        "Agent fix for issue 03",
        "Agent fix for issue 3\nAgent fix for issue 4",
        "",
        None,
        3,
        ["Agent fix for issue 3"],
    ],
)
def test_a_run_whose_title_names_no_issue_holds_every_branch_of_the_agent_s(gh: Gh, title: Any) -> None:
    """Without `main`'s title a run has its issue's, which anyone writes and which names no branch."""
    ready(gh, "carol")
    fix_runs(gh, queued=[fix_run(3, display_title=title)])

    result = label_by_carol(gh)

    assert outputs(result) == {"plan": "wait"}
    assert "boom-title" not in result.stdout + result.stderr
    assert_no_runner_commands(result.stdout + result.stderr)


def test_a_run_with_no_title_at_all_holds_every_branch_of_the_agent_s(gh: Gh) -> None:
    ready(gh, "carol")
    fix_runs(gh, waiting=[{"id": 1, "event": "issues", "status": "waiting"}])

    assert outputs(label_by_carol(gh)) == {"plan": "wait"}


@pytest.mark.parametrize(
    "answer",
    [
        {"fail": "gh: Resource not accessible by integration (HTTP 403)"},
        {"text": "not json"},
        {"json": []},
        {"json": {}},
        {"json": {"total_count": 0}},
        {"json": {"workflow_runs": {}}},
        {"json": {"workflow_runs": None}},
        {"json": {"workflow_runs": ["Agent fix for issue 3"]}},
        {"json": {"workflow_runs": [None]}},
    ],
)
def test_a_list_of_runs_that_cant_be_read_holds_the_branch(gh: Gh, answer: dict[str, Any]) -> None:
    """Any doubt is a wait: the label is added again once the list can be read."""
    ready(gh, "carol")
    gh.answer("GET", FIX_RUNS, **answer)

    result = label_by_carol(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "wait"}
    assert_no_runner_commands(result.stdout + result.stderr)


def test_a_fix_workflow_github_doesnt_know_holds_the_branch(gh: Gh) -> None:
    ready(gh, "carol")
    del gh.answers[f"GET {FIX_RUNS}"]
    gh.save()

    assert outputs(label_by_carol(gh)) == {"plan": "wait"}


def test_every_page_of_the_runs_is_read(gh: Gh) -> None:
    ready(gh, "carol")
    fix_runs(gh, queued=[fix_run(3)] * 150 + [fix_run(12)])

    assert outputs(label_by_carol(gh)) == {"plan": "wait"}


def test_more_runs_than_are_read_hold_the_branch(gh: Gh) -> None:
    ready(gh, "carol")
    limit = load_script(SCRIPT).RUNS_PAGES
    fix_runs(gh, queued=[fix_run(3)] * (100 * limit))

    result = label_by_carol(gh)

    assert outputs(result) == {"plan": "wait"}
    assert gh.asked(FIX_RUNS) <= 1 + limit * len(UNFINISHED)


@pytest.mark.parametrize(
    "head_ref",
    ["claude/x", "claude/issue-12/more", "claude/issue-", "claude/issue-012", "Claude/issue-12", "CLAUDE/x"],
)
def test_another_branch_under_claude_is_held_by_any_fix_run(gh: Gh, head_ref: str) -> None:
    """Only an issue's own branch says which run writes it."""
    ready(gh, "carol")
    fix_runs(gh, pending=[fix_run(3)])

    assert outputs(label_by_carol(gh, head_ref)) == {"plan": "wait"}


@pytest.mark.parametrize("head_ref", ["issue-12", "feature/claude/issue-12", "claudex/issue-12"])
def test_a_branch_outside_claude_isnt_held_and_github_isnt_asked(gh: Gh, head_ref: str) -> None:
    """No fix run writes it: only the owner can."""
    ready(gh, "carol")
    fix_runs(gh, in_progress=[fix_run(12), fix_run(3, display_title="x")])

    result = label_by_carol(gh, head_ref)

    assert outputs(result) == {"plan": "deploy"}
    assert gh.asked(FIX_RUNS) == 0


def test_a_label_from_someone_who_may_not_deploy_asks_whatever_the_runs(gh: Gh) -> None:
    ready(gh, "carol")
    permission(gh, "bob", "triage")
    fix_runs(gh, in_progress=[fix_run(12)])

    result = labelled(gh, sender="bob", actor="bob", author="carol", head_ref="claude/issue-12")

    assert outputs(result) == {"plan": "ask"}
    assert gh.asked(FIX_RUNS) == 0


def test_an_automatic_run_asks_for_the_label_and_not_about_the_runs(gh: Gh) -> None:
    ready(gh, "alice")
    fix_runs(gh, in_progress=[fix_run(12)])

    result = plan(gh, head_ref="claude/issue-12")

    assert outputs(result) == {"plan": "ask"}
    assert gh.asked(FIX_RUNS) == 0


def test_a_change_to_documents_alone_is_released_whatever_the_runs(gh: Gh) -> None:
    ready(gh, "carol", changes=DOCS)
    fix_runs(gh, in_progress=[fix_run(12)])

    assert outputs(label_by_carol(gh)) == {"plan": "release"}


def test_the_branch_s_name_is_never_printed_while_a_fix_run_holds_it(gh: Gh) -> None:
    ready(gh, "carol")
    fix_runs(gh, queued=[fix_run(3)])

    result = label_by_carol(gh, "claude/::error::boom$(id)")

    assert outputs(result) == {"plan": "wait"}
    assert "::error::" not in result.stdout + result.stderr
    assert "$(id)" not in result.stdout + result.stderr


# plan: the pull request as GitHub has it now


@pytest.mark.parametrize(
    "now",
    [{"state": "closed"}, {"base": "develop"}, {"state": "closed", "head": OTHER}],
    ids=["closed", "retargeted", "closed-and-moved-on"],
)
@pytest.mark.parametrize("action", ["synchronize", "labeled"])
def test_a_pull_request_closed_or_moved_off_main_since_the_event_is_released(
    gh: Gh, now: dict[str, Any], action: str
) -> None:
    """A label on a closed pull request, or a run after its base was changed, gives its slot up."""
    ready(gh, "alice")
    pull(gh, **now)

    result = plan(gh, action=action)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "release"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 0


@pytest.mark.parametrize(
    "now",
    [{"head": OTHER}, {"head_repo": "someone/fork"}, {"head_repo": None}],
    ids=["moved-on", "fork", "no-head-repo"],
)
@pytest.mark.parametrize("action", ["synchronize", "labeled"])
def test_a_run_a_later_one_speaks_for_does_nothing(gh: Gh, now: dict[str, Any], action: str) -> None:
    """A re-run of an old event, or one whose head has moved on, leaves the pull request to the newest run."""
    ready(gh, "alice")
    pull(gh, **now)

    result = plan(gh, action=action)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "none"}
    assert "stale" in result.stderr
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 0


def test_another_action_does_nothing(gh: Gh) -> None:
    ready(gh, "alice")

    assert outputs(plan(gh, action="edited")) == {"plan": "none"}


def test_a_pull_request_github_wont_describe_fails_and_says_nothing(gh: Gh) -> None:
    gh.answer("GET", f"repos/{REPO}/pulls/7", fail="gh: Server Error (HTTP 502)")

    result = plan(gh)

    assert result.returncode != 0
    assert result.stdout == ""


@pytest.mark.parametrize("head", ["abc123", HEAD[:7], HEAD[:39], HEAD + "0", HEAD.upper(), ""])
def test_a_head_that_isnt_a_whole_commit_is_refused(gh: Gh, head: str) -> None:
    result = plan(gh, head=head)

    assert result.returncode != 0
    assert result.stdout == ""
    assert gh.calls() == []


@pytest.mark.parametrize("pr", ["0", "7; true", "-1", "07", ""])
def test_a_pull_request_that_isnt_a_number_is_refused(gh: Gh, pr: str) -> None:
    result = plan(gh, pr=pr)

    assert result.returncode != 0
    assert gh.calls() == []


@pytest.mark.parametrize("repo", ["example/site/../other", "example", ""])
def test_a_repository_that_isnt_one_is_refused(gh: Gh, repo: str) -> None:
    result = run(
        gh,
        "plan",
        "--action=closed",
        "--sender=a",
        "--actor=a",
        "--author=a",
        "--head-ref=f",
        f"--head={HEAD}",
        "--pr=7",
        repo=repo,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert gh.calls() == []


# plan: who is a maintainer


def test_a_maintainer_may_deploy(gh: Gh) -> None:
    ready(gh)
    permission(gh, "alice", "admin")

    assert outputs(plan(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/collaborators/alice/permission") == 1


@pytest.mark.parametrize("level", ["write", "read", "triage", "none", "maintain", ""])
def test_anyone_else_may_not(gh: Gh, level: str) -> None:
    """GitHub gives the `maintain` role as `write` in this field, so a `maintain` here is new: no."""
    ready(gh)
    permission(gh, "alice", level)

    assert outputs(plan(gh)) == {"plan": "ask"}


def test_both_gates_mean_the_same_by_a_maintainer() -> None:
    """Each script runs alone, so each holds the role's name itself."""
    look = load_script(REPO_ROOT / "infra" / "agent_issue.py").MAINTAINER
    assert load_script(SCRIPT).MAINTAINER == look == "admin"


def test_a_login_github_doesnt_know_may_not(gh: Gh) -> None:
    ready(gh)

    assert outputs(plan(gh)) == {"plan": "ask"}


@pytest.mark.parametrize(
    "answer",
    [
        {"text": "not json"},
        {"json": []},
        {"json": {"permission": "admin"}},
        {"json": {"permission": ["admin"], "user": {"login": "alice", "type": "User"}}},
    ],
)
def test_an_answer_that_cant_be_read_means_no(gh: Gh, answer: dict[str, Any]) -> None:
    ready(gh)
    gh.answer("GET", f"repos/{REPO}/collaborators/alice/permission", **answer)

    assert outputs(plan(gh)) == {"plan": "ask"}


def test_a_failing_call_means_no(gh: Gh) -> None:
    ready(gh)
    gh.answer("GET", f"repos/{REPO}/collaborators/alice/permission", fail="gh: Server Error (HTTP 502)")

    assert outputs(plan(gh)) == {"plan": "ask"}


@pytest.mark.parametrize("login", ["github-actions[bot]", "dependabot[bot]", "an-agent[bot]"])
def test_a_bot_may_not_and_github_isnt_asked_about_it(gh: Gh, login: str) -> None:
    ready(gh)

    assert outputs(labelled(gh, sender=login, actor=login)) == {"plan": "ask"}
    assert gh.asked(f"repos/{REPO}/collaborators/{login}/permission") == 0


def test_an_account_github_calls_a_bot_may_not(gh: Gh) -> None:
    ready(gh)
    permission(gh, "alice", "admin", kind="Bot")

    assert outputs(plan(gh)) == {"plan": "ask"}


def test_an_answer_about_someone_else_means_no(gh: Gh) -> None:
    ready(gh)
    permission(gh, "alice", "admin", named="mallory")

    assert outputs(plan(gh)) == {"plan": "ask"}


def test_the_login_is_matched_without_regard_to_case(gh: Gh) -> None:
    ready(gh)
    permission(gh, "Alice", "admin", named="alice")

    assert outputs(plan(gh, sender="Alice", actor="Alice", author="Alice")) == {"plan": "deploy"}


@pytest.mark.parametrize("login", ["", "a/../b", "-alice", "alice bob", "a" * 40, "alice\n"])
def test_a_login_that_isnt_one_may_not_and_github_isnt_asked_about_it(gh: Gh, login: str) -> None:
    ready(gh, "alice")

    assert outputs(plan(gh, actor=login)) == {"plan": "ask"}
    asked = {call[1] for call in gh.calls() if "/collaborators/" in call[1]}
    assert asked == {f"repos/{REPO}/collaborators/alice/permission"}


def test_one_person_named_three_times_is_asked_about_once(gh: Gh) -> None:
    ready(gh, "alice")

    plan(gh)

    assert gh.asked(f"repos/{REPO}/collaborators/alice/permission") == 1


# plan: whether more than documents changed


@pytest.mark.parametrize(
    "names",
    [
        ["backend/src/fieldclub/main.py"],
        ["docs/DESIGN.md", "frontend/src/app.ts"],
        ["infra/fly/preview.toml"],
        ["infra/Dockerfile"],
        ["README.markdown"],
        # The Dockerfile copies these folders whole, so a `.md` in them is part of the build.
        ["frontend/src/content/guide.md"],
        ["frontend/public/notes.md"],
        ["backend/src/fieldclub/templates/mail.md"],
    ],
)
def test_a_change_outside_the_documents_is_more_than_documents(gh: Gh, names: list[str]) -> None:
    ready(gh, "alice", changes=files(*names))

    assert outputs(plan(gh)) == {"plan": "deploy"}


@pytest.mark.parametrize(
    "names",
    [
        ["docs/DESIGN.md"],
        ["README.md", "backend/NOTES.md", "frontend/README.md"],
        [".github/workflows/ci.yml"],
        # A branch's copy of the previews' workflow never runs, so it is a document like the others.
        [".github/workflows/preview.yml"],
        [],
    ],
)
def test_a_change_to_documents_alone_is_documents(gh: Gh, names: list[str]) -> None:
    ready(gh, "alice", changes=files(*names))

    assert outputs(plan(gh)) == {"plan": "release"}


@pytest.mark.parametrize(
    "rename",
    [("backend/src/fieldclub/old.py", "docs/old.py"), ("docs/new.py", "backend/src/fieldclub/new.py")],
)
def test_a_renamed_file_counts_under_both_its_names(gh: Gh, rename: tuple[str, str]) -> None:
    ready(gh, "alice", changes=files(rename))

    assert outputs(plan(gh)) == {"plan": "deploy"}


def test_every_page_of_the_list_is_read(gh: Gh) -> None:
    ready(gh, "alice")
    changed(gh, files(*(f"docs/page-{n}.md" for n in range(100))), files("docs/last.md", "infra/Dockerfile"))

    assert outputs(plan(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 2


def test_a_full_last_page_asks_for_the_next(gh: Gh) -> None:
    ready(gh, "alice")
    changed(gh, files(*(f"docs/page-{n}.md" for n in range(100))))

    assert outputs(plan(gh)) == {"plan": "release"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 2


def test_a_list_cut_off_at_github_s_limit_is_more_than_documents(gh: Gh) -> None:
    """GitHub lists 3000 files at most, 30 pages of 100. What it leaves out could be anything."""
    ready(gh, "alice")
    changed(gh, *[files(*(f"docs/{page}-{n}.md" for n in range(100))) for page in range(30)])

    assert outputs(plan(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/pulls/7/files") == 30


def test_a_failing_list_fails_and_says_nothing(gh: Gh) -> None:
    ready(gh, "alice")
    gh.answer("GET", f"repos/{REPO}/pulls/7/files", fail="gh: Server Error (HTTP 502)")

    result = plan(gh)

    assert result.returncode != 0
    assert result.stdout == ""


@pytest.mark.parametrize(
    "page",
    [
        {"not": "a list"},
        [{"filename": 3}],
        ["docs/a.md"],
        [{"filename": "docs/a.md", "previous_filename": 7}],
    ],
)
def test_a_list_that_cant_be_read_fails(gh: Gh, page: Any) -> None:
    ready(gh, "alice")
    gh.answer("GET", f"repos/{REPO}/pulls/7/files", pages=[page])

    result = plan(gh)

    assert result.returncode != 0
    assert result.stdout == ""


def test_the_script_runs_as_a_program_as_the_workflow_runs_it(gh: Gh) -> None:
    """The one test that starts the script as its own process."""
    ready(gh, "alice")
    command = [sys.executable, str(SCRIPT), "plan", "--action=synchronize", "--sender=alice", "--actor=alice"]
    command += ["--author=alice", "--head-ref=feature", f"--head={HEAD}", "--pr=7"]

    result = subprocess.run(command, env=gh_env(gh), capture_output=True, text=True, timeout=60, check=False)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "plan=deploy\n"


# same-build

# The commit the slot's app serves, as `claim` read it from Fly.
SERVED = "5e" * 20
COMPARE = f"repos/{REPO}/compare/{SERVED}...{HEAD}"


def compared(gh: Gh, *names: str | tuple[str, str], status: str = "ahead") -> None:
    """What GitHub's comparison of the served commit with the head says."""
    gh.answer("GET", COMPARE, json={"status": status, "ahead_by": 1, "files": files(*names)})


PR_FILES = f"repos/{REPO}/pulls/7/files"


def same_build(
    gh: Gh, action: str = "synchronize", serves: str = SERVED, head: str = HEAD, pr: str = "7", **extra: str
) -> subprocess.CompletedProcess[str]:
    """Run `same-build` for pull request 7, which changes code and documents and leaves the Dockerfile
    alone, unless the test said otherwise."""
    if f"GET {PR_FILES}" not in gh.answers:
        changed(gh, files("backend/src/fieldclub/main.py", "docs/DESIGN.md"))
    return run(
        gh, "same-build", f"--pr={pr}", f"--serves={serves}", f"--head={head}", f"--action={action}", **extra
    )


def builds(result: subprocess.CompletedProcess[str]) -> str:
    """What `same-build` printed for `$GITHUB_OUTPUT`, having passed and printed that one line."""
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1, result.stdout
    assert_no_runner_commands(result.stdout + result.stderr)
    return outputs(result)["build"]


@pytest.mark.parametrize(
    "names",
    [
        ["docs/DESIGN.md"],
        ["README.md", "backend/NOTES.md", ".github/workflows/ci.yml"],
        [("docs/old.md", "docs/new.md")],
    ],
)
def test_a_push_of_documents_alone_since_the_served_commit_builds_nothing(gh: Gh, names: list[Any]) -> None:
    compared(gh, *names)

    assert builds(same_build(gh)) == "no"
    assert gh.asked(COMPARE) == 1


@pytest.mark.parametrize("action", ["opened", "reopened", "labeled", "closed", "edited", ""])
def test_any_action_but_a_push_builds_and_asks_github_nothing(gh: Gh, action: str) -> None:
    """A maintainer who adds the label is asking for a deploy, and opening or reopening is a first build."""
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, action)) == "yes"
    assert gh.calls() == []


@pytest.mark.parametrize(
    "names",
    [
        ["docs/DESIGN.md", "backend/src/fieldclub/main.py"],
        ["frontend/src/content/guide.md"],
        ["infra/Dockerfile", "README.md"],
        # A file moved from the code into docs/ left the code, and one moved out of docs/ joined it.
        [("backend/src/fieldclub/old.py", "docs/old.py")],
        [("docs/new.py", "backend/src/fieldclub/new.py")],
    ],
)
def test_a_push_with_more_than_documents_since_the_served_commit_builds(gh: Gh, names: list[Any]) -> None:
    compared(gh, *names)

    assert builds(same_build(gh)) == "yes"


@pytest.mark.parametrize("status", ["diverged", "behind", "identical", "", "AHEAD"])
def test_a_served_commit_the_head_isnt_simply_ahead_of_builds(gh: Gh, status: str) -> None:
    """After a force-push the comparison leaves out what the served commit had and the head dropped."""
    compared(gh, "docs/DESIGN.md", status=status)

    assert builds(same_build(gh)) == "yes"


def test_as_many_files_as_github_lists_builds(gh: Gh) -> None:
    """GitHub's comparison lists 300 files at most. What it leaves out could be anything."""
    compared(gh, *(f"docs/page-{n}.md" for n in range(300)))

    assert builds(same_build(gh)) == "yes"


def test_one_short_of_github_s_limit_is_read_whole(gh: Gh) -> None:
    compared(gh, *(f"docs/page-{n}.md" for n in range(299)))

    assert builds(same_build(gh)) == "no"


def test_a_comparison_with_no_files_builds(gh: Gh) -> None:
    compared(gh)

    assert builds(same_build(gh)) == "yes"


@pytest.mark.parametrize(
    "answer",
    [
        {"text": "not json"},
        {"json": []},
        {"json": {"status": "ahead"}},
        {"json": {"status": "ahead", "files": "docs/a.md"}},
        {"json": {"status": "ahead", "files": ["docs/a.md"]}},
        {"json": {"status": "ahead", "files": [{"filename": 3}]}},
        {"json": {"status": "ahead", "files": [{"status": "modified"}]}},
        {"json": {"status": "ahead", "files": [{"filename": "docs/a.md", "previous_filename": 7}]}},
        {"json": {"files": [{"filename": "docs/a.md"}]}},
        {"fail": "gh: Server Error (HTTP 502)"},
        {"fail": "gh: boom\n::set-output name=build::no\nnow ##[set-output name=build]no"},
    ],
)
def test_an_answer_that_cant_be_read_or_a_failed_call_builds(gh: Gh, answer: dict[str, Any]) -> None:
    gh.answer("GET", COMPARE, **answer)

    assert builds(same_build(gh)) == "yes"


@pytest.mark.parametrize(
    "name",
    [
        "infra/Dockerfile",
        "Dockerfile",
        "frontend/Dockerfile.dev",
        "infra/dockerfile",
        ".dockerignore",
        "infra/Dockerfile.dockerignore",
        ("infra/Dockerfile", "infra/old/build-file"),
        ("docs/notes.txt", "infra/.dockerignore"),
    ],
)
def test_a_pull_request_that_changes_what_the_image_takes_in_builds(gh: Gh, name: Any) -> None:
    """The build uses the pull request's own Dockerfile and ignore file, which could take in `docs/`.
    The comparison says documents alone, and the pull request's own list says otherwise."""
    compared(gh, "docs/DESIGN.md")
    changed(gh, files("backend/src/fieldclub/main.py", name))

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 1


def test_the_pull_request_s_files_are_read_after_the_comparison_and_every_page(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")
    changed(gh, files(*(f"docs/page-{n}.md" for n in range(100))), files("infra/Dockerfile"))

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 2


def test_the_pull_request_s_files_arent_read_when_the_comparison_already_builds(gh: Gh) -> None:
    compared(gh, "backend/src/fieldclub/main.py")

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 0


@pytest.mark.parametrize(
    "answer",
    [
        {"fail": "gh: Server Error (HTTP 502)\n::set-output name=build::no"},
        {"pages": [{"not": "a list"}]},
        {"pages": [[{"filename": 3}]]},
        {"pages": [["infra/Dockerfile"]]},
        {"pages": [[{"filename": "docs/a.md", "previous_filename": 7}]]},
        {"text": "not json"},
    ],
)
def test_a_list_of_the_pull_request_s_files_that_cant_be_read_builds(gh: Gh, answer: dict[str, Any]) -> None:
    compared(gh, "docs/DESIGN.md")
    gh.answer("GET", PR_FILES, **answer)

    assert builds(same_build(gh)) == "yes"


def test_a_list_of_the_pull_request_s_files_cut_off_at_github_s_limit_builds(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")
    changed(gh, *[files(*(f"docs/{page}-{n}.md" for n in range(100))) for page in range(30)])

    assert builds(same_build(gh)) == "yes"
    assert gh.asked(PR_FILES) == 30


@pytest.mark.parametrize("pr", ["", "0", "07", "7; true", "x", "7\n::error::x"])
def test_a_pull_request_that_isnt_a_number_builds_and_asks_github_nothing(gh: Gh, pr: str) -> None:
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, pr=pr)) == "yes"
    assert gh.calls() == []


def test_a_comparison_github_doesnt_have_builds(gh: Gh) -> None:
    assert builds(same_build(gh)) == "yes"
    assert gh.asked(COMPARE) == 1


@pytest.mark.parametrize(
    ("serves", "head"),
    [
        ("abc123", HEAD),
        (SERVED.upper(), HEAD),
        (SERVED[:39], HEAD),
        ("", HEAD),
        (f"{SERVED}\n::set-output name=build::no", HEAD),
        (SERVED, HEAD.upper()),
        (SERVED, "../../x"),
        (SERVED, f"{HEAD}...{SERVED}"),
    ],
)
def test_ids_that_arent_whole_commits_build_and_ask_github_nothing(gh: Gh, serves: str, head: str) -> None:
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, serves=serves, head=head)) == "yes"
    assert gh.calls() == []


def test_the_head_the_slot_already_serves_builds_and_asks_github_nothing(gh: Gh) -> None:
    """A run again for the commit served. The slot's preview may be whatever its claim left."""
    assert builds(same_build(gh, serves=HEAD, head=HEAD)) == "yes"
    assert gh.calls() == []


@pytest.mark.parametrize(
    "name",
    [
        "backend/src/x\n::set-output name=build::no",
        "::error::backend/x.py",
        "backend/##[set-output name=build]no.py",
        "backend/x\r::warning::y.py",
    ],
)
def test_a_file_s_name_never_reaches_the_output_or_the_log_raw(gh: Gh, name: str) -> None:
    compared(gh, "docs/DESIGN.md", name)

    assert builds(same_build(gh)) == "yes"


def test_a_document_s_hostile_name_is_still_only_a_document(gh: Gh) -> None:
    compared(gh, "docs/a\n::set-output name=build::yes.md", "docs/##[error]b.md")

    assert builds(same_build(gh)) == "no"


def test_a_repository_that_isnt_one_builds_and_asks_github_nothing(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")

    assert builds(same_build(gh, GITHUB_REPOSITORY="example/site/../other")) == "yes"
    assert gh.calls() == []


def test_a_push_after_one_whose_run_did_nothing_is_compared_with_what_the_slot_serves(gh: Gh) -> None:
    """Push A changed code, and its run did nothing because the head had moved on to push B, which
    changed documents alone. The slot still serves the commit from before A. Compared with B's own
    `before`, which is A, B looks like documents alone. Compared with what is served, it isn't."""
    push_a = "a" * 40
    compared(gh, "backend/src/fieldclub/main.py", "docs/DESIGN.md")
    gh.answer(
        "GET",
        f"repos/{REPO}/compare/{push_a}...{HEAD}",
        json={"status": "ahead", "files": files("docs/DESIGN.md")},
    )

    assert builds(same_build(gh, serves=SERVED)) == "yes"
    assert gh.asked(COMPARE) == 1
    assert gh.asked(f"repos/{REPO}/compare/{push_a}...{HEAD}") == 0
    # Had the slot served A, the same push would have built nothing.
    assert builds(same_build(gh, serves=push_a)) == "no"


def test_same_build_runs_as_a_program_as_the_workflow_runs_it(gh: Gh) -> None:
    compared(gh, "docs/DESIGN.md")
    changed(gh, files("backend/src/fieldclub/main.py", "docs/DESIGN.md"))
    command = [sys.executable, str(SCRIPT), "same-build", "--pr", "7", "--serves", SERVED, "--head", HEAD]
    command += ["--action", "synchronize"]

    result = subprocess.run(command, env=gh_env(gh), capture_output=True, text=True, timeout=60, check=False)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "build=no\n"


# comment


CLOSED = {"action": "closed", "plan": "release", "slots_result": "success", "deploy_result": "skipped"}


def comment(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    """Run `comment` as the workflow does: for a run that deployed and woke its preview, unless told not."""
    values = {
        "pr": "7",
        "head": HEAD,
        "action": "synchronize",
        "plan": "deploy",
        "slots-result": "success",
        "deploy-result": "success",
        "full": "",
        "url": URL,
    } | {name.replace("_", "-"): value for name, value in given.items()}
    return run(gh, "comment", *(f"--{name}={value}" for name, value in values.items()))


def comments(
    gh: Gh,
    *existing: dict[str, Any],
    state: str = "open",
    head: str = HEAD,
    base: str = "main",
    before: int = 0,
) -> None:
    """The pull request as it is now, and its comments: `before` of other people's, then `existing`."""
    pull(gh, state=state, head=head, base=base)
    others = [{"id": 1000 + n, "user": {"login": "someone"}, "body": "hello"} for n in range(before)]
    gh.answer("GET", f"repos/{REPO}/issues/7/comments", pages=paged([*others, *existing]))
    gh.answer("POST", f"repos/{REPO}/issues/7/comments", json={})
    for found in existing:
        gh.answer("PATCH", f"repos/{REPO}/issues/comments/{found['id']}", json={})


def ours(comment_id: int, body: str = f"{MARKER}\nold") -> dict[str, Any]:
    return {"id": comment_id, "user": {"login": "github-actions[bot]"}, "body": body}


def body_of(call: list[str]) -> str:
    (body,) = [call[i + 1].removeprefix("body=") for i, arg in enumerate(call) if arg == "-f"]
    return body


def written(gh: Gh) -> str:
    """The one comment the run wrote, made or edited."""
    (write,) = gh.writes()
    body = body_of(write)
    assert body.startswith(MARKER + "\n")
    return body


def test_a_preview_that_answers_is_given_with_its_whole_commit_and_address(gh: Gh) -> None:
    comments(gh)

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    (post,) = gh.writes()
    assert post[:4] == ["api", "--method", "POST", f"repos/{REPO}/issues/7/comments"]
    body = written(gh)
    assert f"Preview of {COMMIT_LINK}: {URL}" in body
    assert "live site's last nightly copy" in body


SERVED_LINK = f"[{SERVED}]({SERVER}/{REPO}/commit/{SERVED})"
# A run whose `slots` job kept the preview: its `deploy` job was skipped.
KEPT = {"deploy_result": "skipped", "kept": SERVED}


def test_a_kept_preview_says_which_commit_it_still_serves_and_why(gh: Gh) -> None:
    comments(gh, ours(9))

    result = comment(gh, **KEPT)

    assert result.returncode == 0, result.stderr
    (patch,) = gh.writes()
    assert patch[2] == "PATCH"
    body = written(gh)
    assert (
        f"At {COMMIT_LINK} the preview at {URL} still serves the build of {SERVED_LINK}, because only "
        "documents have changed since, so nothing was built."
    ) in body
    assert "live site's last nightly copy" in body
    for wrong in ("failed", "no preview", "Removing", "label"):
        assert wrong not in body


def test_a_kept_preview_gets_a_comment_where_there_was_none(gh: Gh) -> None:
    comments(gh)

    comment(gh, **KEPT)

    (post,) = gh.writes()
    assert post[2] == "POST"
    assert SERVED_LINK in written(gh)


@pytest.mark.parametrize("now", [{"head": OTHER}, {"state": "closed"}], ids=["moved-on", "closed"])
def test_a_kept_preview_of_a_pull_request_that_has_moved_on_writes_nothing(
    gh: Gh, now: dict[str, Any]
) -> None:
    comments(gh, ours(9), **now)

    result = comment(gh, **KEPT)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_preview_kept_but_with_no_address_says_it_failed(gh: Gh) -> None:
    comments(gh)

    comment(gh, url="", **KEPT)

    assert f"The preview of {COMMIT_LINK} failed." in written(gh)


@pytest.mark.parametrize("kept", ["abc123", SERVED.upper(), f"{SERVED}\n::error::x"])
def test_a_kept_commit_that_isnt_a_whole_one_is_refused(gh: Gh, kept: str) -> None:
    comments(gh)

    result = comment(gh, **(KEPT | {"kept": kept}))

    assert result.returncode != 0
    assert gh.calls() == []
    assert_no_runner_commands(result.stdout + result.stderr)


def test_the_comment_already_made_is_edited(gh: Gh) -> None:
    someone = {"id": 5, "user": {"login": "mallory"}, "body": f"{MARKER}\nfake"}
    comments(gh, someone, ours(9), ours(11))

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    (patch,) = gh.writes()
    assert patch[:4] == ["api", "--method", "PATCH", f"repos/{REPO}/issues/comments/9"]


def test_another_comment_of_the_bot_s_isnt_taken_for_it(gh: Gh) -> None:
    comments(gh, ours(9, body="Something else"))

    comment(gh)

    (post,) = gh.writes()
    assert post[2] == "POST"


def test_a_run_that_may_not_deploy_asks_for_a_maintainer_s_reading_and_the_label(gh: Gh) -> None:
    comments(gh)

    result = comment(gh, plan="ask", slots_result="skipped", deploy_result="skipped", url="")

    assert result.returncode == 0, result.stderr
    body = written(gh)
    assert COMMIT_LINK in body
    assert "waits for a maintainer" in body
    assert "`preview` label" in body
    assert "agent's run has finished" in body
    # Write access isn't what it takes: a collaborator has it, and their label deploys nothing.
    assert "write access" not in body


WAIT = {"action": "labeled", "plan": "wait", "slots_result": "skipped", "deploy_result": "skipped", "url": ""}
REVIEW = WAIT | {"plan": "review"}


def test_a_run_that_waits_for_a_review_says_what_a_maintainer_does(gh: Gh) -> None:
    comments(gh)

    result = comment(gh, **REVIEW)

    assert result.returncode == 0, result.stderr
    body = written(gh)
    assert COMMIT_LINK in body
    assert "waits for a maintainer" in body
    assert "approves that commit" in body
    assert "`preview` label" in body
    # A review is recorded against the newest commit, whatever the page showed.
    assert "reload" in body


def test_a_wait_for_a_review_of_a_pull_request_closed_since_writes_nothing(gh: Gh) -> None:
    comments(gh, ours(9), state="closed")

    result = comment(gh, **REVIEW)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_label_added_while_a_fix_run_writes_the_branch_is_told_why_there_is_no_preview(gh: Gh) -> None:
    comments(gh)

    result = comment(gh, **WAIT)

    assert result.returncode == 0, result.stderr
    (post,) = gh.writes()
    assert post[2] == "POST"
    body = written(gh)
    assert COMMIT_LINK in body
    assert "fix run" in body
    assert "has finished" in body
    assert "`preview` label" in body
    # A pull request someone else opened needs the approval before the label is added again.
    assert "a maintainer approves that commit" in body
    assert "fly.dev" not in body


def test_the_wait_is_written_over_the_comment_already_there(gh: Gh) -> None:
    comments(gh, ours(9, body=f"{MARKER}\nPreview of an earlier commit: {URL}"))

    comment(gh, **WAIT)

    (patch,) = gh.writes()
    assert patch[:4] == ["api", "--method", "PATCH", f"repos/{REPO}/issues/comments/9"]
    assert "fix run" in written(gh)


def test_a_wait_for_a_pull_request_closed_since_writes_nothing(gh: Gh) -> None:
    comments(gh, ours(9), state="closed")

    result = comment(gh, **WAIT)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


@pytest.mark.parametrize("action", ["synchronize", "labeled"])
def test_a_change_to_documents_alone_makes_no_new_comment(gh: Gh, action: str) -> None:
    comments(gh)

    comment(gh, action=action, plan="release", slots_result="success", deploy_result="skipped", url="")

    assert gh.writes() == []


def test_a_change_to_documents_alone_says_so_in_the_comment_there_is_and_never_asks_for_the_label(
    gh: Gh,
) -> None:
    comments(gh, ours(9))

    comment(gh, plan="release", slots_result="success", deploy_result="skipped", url="")

    body = written(gh)
    assert "changes only documents, so it has no preview" in body
    assert COMMIT_LINK in body
    assert "label" not in body


@pytest.mark.parametrize("action", ["synchronize", "labeled", "closed"])
def test_a_run_a_later_one_speaks_for_writes_no_comment(gh: Gh, action: str) -> None:
    """`none` means one thing: a later run speaks for the pull request."""
    comments(gh, ours(9))

    result = comment(gh, action=action, plan="none", slots_result="skipped", deploy_result="skipped", url="")

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_release_for_a_label_on_a_closed_pull_request_says_it_is_closed(gh: Gh) -> None:
    comments(gh, ours(9), state="closed")

    comment(gh, url="", **(CLOSED | {"action": "labeled"}))

    assert "This pull request is closed, and has no preview now." in written(gh)


def test_a_release_for_a_pull_request_whose_base_isnt_main_says_so(gh: Gh) -> None:
    comments(gh, ours(9), base="develop")

    comment(gh, url="", **(CLOSED | {"action": "synchronize"}))

    body = written(gh)
    assert "This pull request's base isn't `main`, so it has no preview." in body
    assert "documents" not in body


def test_the_comment_is_found_on_a_later_page(gh: Gh) -> None:
    comments(gh, ours(9), before=150)

    comment(gh)

    (patch,) = gh.writes()
    assert patch[:4] == ["api", "--method", "PATCH", f"repos/{REPO}/issues/comments/9"]


def test_a_closed_pull_request_without_a_comment_gets_none(gh: Gh) -> None:
    comments(gh, state="closed")

    result = comment(gh, url="", **CLOSED)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


def test_a_closed_pull_request_s_comment_says_so(gh: Gh) -> None:
    comments(gh, ours(9), state="closed")

    comment(gh, url="", **CLOSED)

    body = written(gh)
    assert "This pull request is closed, and has no preview now." in body
    assert COMMIT_LINK in body


@pytest.mark.parametrize("action", ["closed", "synchronize"])
def test_a_release_that_failed_says_so(gh: Gh, action: str) -> None:
    comments(gh, state="closed" if action == "closed" else "open")

    comment(gh, url="", **(CLOSED | {"action": action, "slots_result": "failure"}))

    body = written(gh)
    assert "Removing the preview failed, so its slot is still held." in body
    assert RUN_URL in body
    assert COMMIT_LINK in body


def test_all_ten_taken_says_so(gh: Gh) -> None:
    comments(gh)

    comment(gh, full="true", url="", deploy_result="skipped")

    body = written(gh)
    assert "All ten previews are taken" in body
    assert COMMIT_LINK in body


@pytest.mark.parametrize(
    ("slots", "deploy"),
    [("failure", "skipped"), ("success", "failure"), ("success", "skipped"), ("success", "cancelled")],
)
def test_a_preview_that_failed_says_so_with_the_run(gh: Gh, slots: str, deploy: str) -> None:
    comments(gh)

    comment(gh, slots_result=slots, deploy_result=deploy)

    assert f"The preview of {COMMIT_LINK} failed. The run says why: {RUN_URL}" in written(gh)


@pytest.mark.parametrize("plan_given", ["", "something"])
def test_a_run_that_couldnt_decide_says_so_with_the_run(gh: Gh, plan_given: str) -> None:
    comments(gh)

    comment(gh, plan=plan_given, slots_result="skipped", deploy_result="skipped", url="")

    body = written(gh)
    assert COMMIT_LINK in body
    assert RUN_URL in body
    assert "label" not in body


def test_a_run_that_couldnt_decide_says_so_even_of_a_closed_pull_request(gh: Gh) -> None:
    """A run that failed before it could release may have left the slot held."""
    comments(gh, ours(9), state="closed")

    comment(gh, plan="", slots_result="skipped", deploy_result="skipped", url="")

    (patch,) = gh.writes()
    assert patch[2] == "PATCH"
    assert "couldn't decide" in written(gh)


@pytest.mark.parametrize("now", [{"head": OTHER}, {"state": "closed"}], ids=["moved-on", "closed"])
def test_a_run_for_a_pull_request_as_it_no_longer_is_writes_nothing(gh: Gh, now: dict[str, Any]) -> None:
    """A later run speaks for the pull request now, so this one doesn't write over it."""
    comments(gh, ours(9), **now)

    result = comment(gh)

    assert result.returncode == 0, result.stderr
    assert gh.writes() == []


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("head", "abc123"),
        ("head", HEAD.upper()),
        ("url", "https://example.com"),
        ("url", "https://openantiquity-preview-04.fly.dev/x"),
        ("pr", "x"),
    ],
)
def test_a_value_that_isnt_what_it_should_be_is_refused(gh: Gh, name: str, value: str) -> None:
    comments(gh)

    result = comment(gh, **{name: value})

    assert result.returncode != 0
    assert gh.calls() == []


@pytest.mark.parametrize(
    "environ",
    [{"GITHUB_SERVER_URL": "javascript:alert(1)"}, {"GITHUB_RUN_ID": "1 2"}, {"GITHUB_RUN_ID": ""}],
)
def test_a_run_address_that_isnt_one_is_refused(gh: Gh, environ: dict[str, str]) -> None:
    comments(gh)

    result = run(gh, "comment", "--pr=7", f"--head={HEAD}", "--action=closed", "--plan=release", **environ)

    assert result.returncode != 0
    assert gh.calls() == []


# unlabel


def test_the_preview_label_is_taken_off(gh: Gh) -> None:
    gh.answer("DELETE", f"repos/{REPO}/issues/7/labels/preview", json=[])

    result = run(gh, "unlabel", "--pr", "7")

    assert result.returncode == 0, result.stderr
    assert gh.calls() == [["api", "--method", "DELETE", f"repos/{REPO}/issues/7/labels/preview"]]


def test_a_label_already_gone_is_not_an_error(gh: Gh) -> None:
    result = run(gh, "unlabel", "--pr", "7")

    assert result.returncode == 0, result.stderr


def test_any_other_failure_to_take_it_off_fails(gh: Gh) -> None:
    gh.answer("DELETE", f"repos/{REPO}/issues/7/labels/preview", fail="gh: Forbidden (HTTP 403)")

    result = run(gh, "unlabel", "--pr", "7")

    assert result.returncode != 0
    assert "403" in result.stderr


# What reaches the runner's log


GH_SAYS = "gh: boom\n::set-output name=plan::deploy\nnow ##[set-output name=plan]deploy"


def test_what_gh_says_when_it_fails_is_never_a_command(gh: Gh) -> None:
    """A line on standard error that the runner took for set-output would set `plan`."""
    gh.answer("GET", f"repos/{REPO}/pulls/7", fail=GH_SAYS)

    result = plan(gh)

    assert result.returncode == 1
    assert result.stdout == ""
    assert_no_runner_commands(result.stdout + result.stderr)
    assert "boom" in result.stderr


def test_what_gh_says_when_a_permission_call_fails_is_never_a_command(gh: Gh) -> None:
    ready(gh)
    gh.answer("GET", f"repos/{REPO}/collaborators/alice/permission", fail=GH_SAYS)

    result = plan(gh)

    assert outputs(result) == {"plan": "ask"}
    assert_no_runner_commands(result.stdout + result.stderr)


def test_what_gh_says_when_a_comment_fails_is_never_a_command(gh: Gh) -> None:
    comments(gh)
    gh.answer("POST", f"repos/{REPO}/issues/7/comments", fail=GH_SAYS)

    result = comment(gh)

    assert result.returncode == 1
    assert_no_runner_commands(result.stdout + result.stderr)


@pytest.mark.parametrize("value", ["##[error]x", "7\n::error::x"])
def test_a_value_quoted_back_in_a_usage_error_is_never_a_command(gh: Gh, value: str) -> None:
    result = plan(gh, pr=value)

    assert result.returncode == 2
    assert gh.calls() == []
    assert_no_runner_commands(result.stdout + result.stderr)


def test_an_error_nobody_foresaw_is_printed_safely_and_fails(
    gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = load_script(SCRIPT)

    def broken(*_: Any) -> None:
        raise ValueError("::error::boom ##[warning]x")

    monkeypatch.setattr(script, "unlabel", broken)
    use_env(monkeypatch, gh_env(gh))

    assert script.main(["unlabel", "--pr=7"]) == 1

    out, err = capsys.readouterr()
    assert "ValueError" in err
    assert_no_runner_commands(out + err)


# Strings spelled in two places


def copied_whole() -> set[str]:
    """Every folder of the repository the Dockerfile copies whole, from its `COPY` lines."""
    found: set[str] = set()
    for line in (REPO_ROOT / "infra" / "Dockerfile").read_text().splitlines():
        words = line.split()
        if not words or words[0] != "COPY":
            continue
        sources = [word for word in words[1:] if not word.startswith("--")][:-1]
        found |= {source.rstrip("/") + "/" for source in sources if (REPO_ROOT / source).is_dir()}
    return found


def test_every_folder_the_dockerfile_copies_whole_is_built_not_documents() -> None:
    folders = copied_whole()
    assert "backend/src/" in folders
    assert folders <= set(load_script(SCRIPT).BUILT_FOLDERS)


def test_a_markdown_file_the_jobs_image_carries_is_more_than_documents(gh: Gh) -> None:
    ready(gh, "alice", changes=files("infra/jobs/README.md"))

    assert outputs(plan(gh)) == {"plan": "deploy"}
