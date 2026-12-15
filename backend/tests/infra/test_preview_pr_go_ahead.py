"""`infra/preview_pr.py plan --action=review`: a run started by a review deploys only on a go-ahead.

A go-ahead is a review a maintainer sent that names the pull request's head commit and is an approval,
or a review of kind "Comment" whose body's first line is `/preview` and that was never edited. A review
reaches the previews' workflow through CI's run for it, as a `workflow_run` event that names a head
commit and nothing the script trusts. So the script finds the pull request from that commit, and reads
everything else from GitHub. GitHub replaces a waiting run with a newer one, so the run reads GitHub's
state and not the event: any maintainer's go-ahead naming the head deploys, whatever was sent after it.

`test_preview_pr.py` tests the rest of the script, and `preview_pr_support.py` holds the stand-in `gh`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.infra.preview_pr_support import (
    DOCS,
    EARLIER,
    HEAD,
    LATER,
    OTHER,
    REPO,
    REVIEWS,
    SCRIPT,
    Gh,
    changed,
    described,
    edits,
    gh_env,
    outputs,
    paged,
    permission,
    plan,
    pull,
    ready,
    review,
    reviews,
)
from tests.infra.preview_pr_support import (
    node_id as node_id_of,
)
from tests.infra.support import assert_no_runner_commands, load_script

SCRIPT_MODULE = load_script(SCRIPT)
COMMIT_PULLS = f"repos/{REPO}/commits/{HEAD}/pulls"
REVIEW_PAGES = SCRIPT_MODULE.REVIEW_PAGES
REVIEWERS_ASKED = SCRIPT_MODULE.REVIEWERS_ASKED
COMMAND = SCRIPT_MODULE.GO_AHEAD
# The number of the command review `go_ahead` makes, which `collaborators` says was never edited.
COMMANDED = 501


@pytest.fixture
def gh(tmp_path: Path) -> Gh:
    return Gh(tmp_path)


def listed(gh: Gh, *entries: Any) -> None:
    """The pull requests GitHub lists for the head commit."""
    gh.answer("GET", COMMIT_PULLS, pages=paged(list(entries)))


def collaborators(gh: Gh) -> None:
    """Carol is a maintainer. The robot and Bob are collaborators, as a machine account is: each has
    write access. The robot opened pull request 7, whose head is HEAD, and GitHub lists it for HEAD."""
    ready(gh, "carol")
    permission(gh, "robot", "write")
    permission(gh, "bob", "write")
    listed(gh, described())
    edits(gh, COMMANDED)


def reviewed(gh: Gh, **given: str) -> subprocess.CompletedProcess[str]:
    """`plan` as the workflow runs it for a review: the event names no author, and the sender and the
    actor of a `workflow_run` event aren't read."""
    values = {"action": "review", "sender": "robot", "actor": "robot", "author": ""} | given
    return plan(gh, **values)


def go_ahead(login: str | None, body: Any = COMMAND, number: int = COMMANDED, **given: Any) -> dict[str, Any]:
    """A review of kind "Comment" whose first line is the command."""
    return review(login, state="COMMENTED", body=body, number=number, **given)


def graphql_calls(gh: Gh) -> list[list[str]]:
    return [call for call in gh.calls() if call[1] == "graphql"]


def test_the_command_is_preview() -> None:
    assert COMMAND == "/preview"


def test_the_stand_in_is_the_gh_that_runs(gh: Gh) -> None:
    """The stand-in's folder reaches the script only through the environment it is given."""
    found = subprocess.run(
        ["/bin/sh", "-c", "command -v gh"], env=gh_env(gh), capture_output=True, text=True, check=True
    )
    assert gh.bin.is_absolute()
    assert found.stdout.strip() == str(gh.bin / "gh")


# What a go-ahead is


@pytest.mark.parametrize(
    "sent",
    [
        review("carol"),
        review("carol", body="Looks right."),
        go_ahead("carol"),
        go_ahead("carol", body="/preview\nThe map's colours, please."),
        go_ahead("carol", body="/preview\r\nthanks"),
        go_ahead("carol", body="/preview  "),
    ],
    ids=[
        "approval",
        "approval-with-words",
        "command",
        "command-then-words",
        "command-crlf",
        "trailing-blanks",
    ],
)
def test_a_maintainer_s_go_ahead_naming_the_head_deploys(gh: Gh, sent: dict[str, Any]) -> None:
    collaborators(gh)
    reviews(gh, sent)

    result = reviewed(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "deploy"}


@pytest.mark.parametrize(
    "body",
    ["", "/PREVIEW", " /preview", "please /preview", "/previews", "/preview please", "\n/preview", None],
)
def test_a_comment_whose_first_line_isnt_the_command_is_no_go_ahead(gh: Gh, body: Any) -> None:
    """CI's expression can only test `startsWith`, without regard to case, so CI is looser than this."""
    collaborators(gh)
    reviews(gh, go_ahead("carol", body=body))

    result = reviewed(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "none"}


@pytest.mark.parametrize("author", ["carol", "robot", "an-agent[bot]", "nobody-github-knows"])
def test_whoever_opened_the_pull_request_a_go_ahead_deploys_it(gh: Gh, author: str) -> None:
    """A maintainer's own pull request too: they can't approve it, but they can send `/preview`."""
    collaborators(gh)
    reviews(gh, go_ahead("carol"))

    assert outputs(reviewed(gh, author=author)) == {"plan": "deploy"}


@pytest.mark.parametrize(("sender", "actor"), [("robot", "robot"), ("a-stranger", "bob"), ("", "")])
def test_who_sent_the_event_or_ran_the_run_isnt_read(gh: Gh, sender: str, actor: str) -> None:
    """The go-ahead names the one commit that may deploy, and the workflow's later jobs run for a later
    attempt only when the owner started it."""
    collaborators(gh)
    reviews(gh, go_ahead("carol"))

    assert outputs(reviewed(gh, sender=sender, actor=actor)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/collaborators/robot/permission") == 0


# What was sent after a go-ahead doesn't cancel it


@pytest.mark.parametrize(
    "later",
    [
        review("carol", state="COMMENTED", body="A note on line 4."),
        review("carol", state="CHANGES_REQUESTED"),
        review("bob", state="COMMENTED", body="Nice."),
        go_ahead("bob", number=777),
        review("a-reviewer[bot]", state="COMMENTED"),
        review(None, state="COMMENTED"),
    ],
    ids=[
        "a-maintainer-s-plain-comment",
        "a-maintainer-s-request-for-changes",
        "a-collaborator-s-comment",
        "a-collaborator-s-command",
        "a-bot-s-comment",
        "a-deleted-account-s-comment",
    ],
)
def test_a_review_after_the_go_ahead_leaves_it_standing(gh: Gh, later: dict[str, Any]) -> None:
    """GitHub replaces a waiting run with a newer one, so the run for the go-ahead may never read the
    list, and a later review's run reads it in its place. The state decides, not which event came."""
    collaborators(gh)
    reviews(gh, go_ahead("carol"), later | {"submitted_at": LATER})

    assert outputs(reviewed(gh)) == {"plan": "deploy"}


def test_a_draft_nobody_sent_is_passed_over(gh: Gh) -> None:
    """GitHub lists a draft only to its writer. It has no time, and nobody has sent it."""
    collaborators(gh)
    reviews(gh, review("carol", state="PENDING", commit=HEAD, at=None, body=COMMAND))

    assert outputs(reviewed(gh)) == {"plan": "none"}


def test_a_draft_beside_a_go_ahead_leaves_it_standing(gh: Gh) -> None:
    """A draft has no time, which a sent review must have. It is passed over and not counted unread."""
    collaborators(gh)
    draft = review("carol", state="PENDING", commit=HEAD, at=None, body="", number=77)
    reviews(gh, go_ahead("carol"), draft)

    assert outputs(reviewed(gh)) == {"plan": "deploy"}


def test_an_older_go_ahead_for_the_head_counts_beside_a_newer_one_for_another_commit(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, go_ahead("carol"), review("carol", commit=OTHER, at=LATER))

    assert outputs(reviewed(gh)) == {"plan": "deploy"}


@pytest.mark.parametrize(
    ("strangers", "expected"),
    [(REVIEWERS_ASKED - 1, "deploy"), (REVIEWERS_ASKED, "none"), (REVIEWERS_ASKED + 1, "none")],
    ids=["one-fewer", "as-many", "one-more"],
)
def test_a_go_ahead_behind_as_many_others_as_are_asked_about_is_hidden(
    gh: Gh, strangers: int, expected: str
) -> None:
    """Anyone may review a public pull request, and each reviewer costs GitHub a question. Their
    go-ahead-shaped reviews of the head, newer than the maintainer's, are asked about first."""
    collaborators(gh)
    newer = [go_ahead(f"stranger-{n}", number=600 + n, at=LATER) for n in range(strangers)]
    reviews(gh, review("carol"), *newer)

    result = reviewed(gh)

    assert outputs(result) == {"plan": expected}
    asked = [call[1] for call in gh.calls() if "/collaborators/" in call[1]]
    assert len(asked) <= REVIEWERS_ASKED
    if expected == "none":
        assert f"{REVIEWERS_ASKED} people" in result.stderr
    # A stranger's command costs no question to GraphQL.
    assert graphql_calls(gh) == []


def test_a_reviewer_is_asked_about_once_however_often_they_reviewed(gh: Gh) -> None:
    collaborators(gh)
    often = [go_ahead("bob", number=700 + n, at=LATER) for n in range(REVIEWERS_ASKED + 1)]
    reviews(gh, review("carol"), *often)

    assert outputs(reviewed(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/collaborators/bob/permission") == 1


def test_only_go_ahead_shaped_reviews_of_the_head_are_asked_about(gh: Gh) -> None:
    """However many plain reviews there are, they cost GitHub nothing."""
    collaborators(gh)
    strangers = [review(f"stranger-{n}", state="COMMENTED", at=LATER) for n in range(30)]
    reviews(gh, go_ahead("carol"), *strangers)

    assert outputs(reviewed(gh)) == {"plan": "deploy"}
    asked = [call[1] for call in gh.calls() if "/collaborators/" in call[1]]
    assert asked == [f"repos/{REPO}/collaborators/carol/permission"]


def test_a_deleted_account_s_approval_of_the_head_is_no_go_ahead(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, review(None))

    assert outputs(reviewed(gh)) == {"plan": "none"}


# An edited command


def test_an_edited_command_is_passed_over_and_an_older_unedited_one_still_counts(gh: Gh) -> None:
    """The list gives a body as it is now, and someone else may have written it."""
    collaborators(gh)
    edits(gh, 502, "2026-12-14T20:18:06Z")
    reviews(gh, go_ahead("carol"), go_ahead("carol", number=502, at=LATER))

    result = reviewed(gh)

    assert outputs(result) == {"plan": "deploy"}
    assert "edited" in result.stderr
    assert len(graphql_calls(gh)) == 2


def test_an_edited_command_alone_is_no_go_ahead(gh: Gh) -> None:
    collaborators(gh)
    edits(gh, 502, "2026-12-14T20:18:06Z")
    reviews(gh, go_ahead("carol", number=502))

    assert outputs(reviewed(gh)) == {"plan": "none"}


@pytest.mark.parametrize(
    "answer",
    [
        {"fail": "gh: boom (HTTP 502)"},
        {"text": "not json"},
        {"json": {}},
        {"json": {"data": {"node": None}}},
        {"json": {"data": {"node": {"__typename": "Issue", "databaseId": 502, "lastEditedAt": None}}}},
        {
            "json": {
                "data": {"node": {"__typename": "PullRequestReview", "databaseId": 9, "lastEditedAt": None}}
            }
        },
        {
            "json": {
                "data": {
                    "node": {"__typename": "PullRequestReview", "databaseId": "502", "lastEditedAt": None}
                }
            }
        },
        {"json": {"data": {"node": {"__typename": "PullRequestReview", "databaseId": 502}}}},
        {
            "json": {
                "data": {"node": {"__typename": "PullRequestReview", "databaseId": 502, "lastEditedAt": ""}}
            }
        },
        {
            "json": {
                "data": {"node": {"__typename": "PullRequestReview", "databaseId": 502, "lastEditedAt": 7}}
            }
        },
    ],
    ids=[
        "failing",
        "not-json",
        "no-data",
        "no-node",
        "another-type",
        "another-id",
        "an-id-in-words",
        "no-time-key",
        "an-empty-time",
        "a-time-in-digits",
    ],
)
def test_a_graphql_answer_that_isnt_never_edited_is_no_go_ahead(gh: Gh, answer: dict[str, Any]) -> None:
    collaborators(gh)
    gh.answer("GRAPHQL", node_id_of(502), **answer)
    reviews(gh, go_ahead("carol", number=502))

    result = reviewed(gh)

    assert outputs(result) == {"plan": "none"}
    assert_no_runner_commands(result.stderr)


def test_a_graphql_id_that_is_a_yes_or_no_isnt_review_one_s(gh: Gh) -> None:
    """Python counts `True` equal to 1, and a review's id is a number."""
    collaborators(gh)
    edits(gh, 1, databaseId=True)
    reviews(gh, go_ahead("carol", number=1))

    assert outputs(reviewed(gh)) == {"plan": "none"}


@pytest.mark.parametrize("node", [None, 7, "", "MDU6SXNzdWUx", "PRR_x;y", "PRR_a b", "PRR_" + "a" * 200])
def test_a_node_id_of_the_wrong_shape_is_never_sent(gh: Gh, node: Any) -> None:
    collaborators(gh)
    reviews(gh, go_ahead("carol") | {"node_id": node})

    assert outputs(reviewed(gh)) == {"plan": "none"}
    assert graphql_calls(gh) == []


def test_the_node_id_goes_as_a_variable_and_never_into_the_query(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, go_ahead("carol"))

    assert outputs(reviewed(gh)) == {"plan": "deploy"}
    ((_, _, flag, query, id_flag, given),) = graphql_calls(gh)
    assert (flag, id_flag) == ("-f", "-f")
    assert query == f"query={SCRIPT_MODULE.EDITED_QUERY}"
    assert given == f"id={node_id_of(COMMANDED)}"
    assert node_id_of(COMMANDED) not in query


def test_an_approval_never_asks_graphql(gh: Gh) -> None:
    """An approval's state can't be edited into being."""
    collaborators(gh)
    reviews(gh, review("carol", body="/preview"))

    assert outputs(reviewed(gh)) == {"plan": "deploy"}
    assert graphql_calls(gh) == []


def test_a_stranger_s_command_never_asks_graphql(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, go_ahead("bob"))

    assert outputs(reviewed(gh)) == {"plan": "none"}
    assert graphql_calls(gh) == []


# A go-ahead for another commit


@pytest.mark.parametrize("sent", [review("carol", commit=OTHER), go_ahead("carol", commit=OTHER)])
def test_a_go_ahead_naming_another_commit_asks_for_it_again(gh: Gh, sent: dict[str, Any]) -> None:
    """GitHub records a review against the head as it is when the review is sent. One sent before a
    push names the commit before it, and a page loaded before a push names the newer one."""
    collaborators(gh)
    reviews(gh, sent)

    result = reviewed(gh)

    assert outputs(result) == {"plan": "review"}
    assert "another commit" in result.stderr


def test_a_newest_command_for_another_commit_that_was_edited_asks_for_nothing(gh: Gh) -> None:
    collaborators(gh)
    edits(gh, 502, "2026-12-14T20:18:06Z")
    reviews(gh, go_ahead("carol", number=502, commit=OTHER))

    assert outputs(reviewed(gh)) == {"plan": "none"}


@pytest.mark.parametrize("other", [review("bob", state="COMMENTED"), review("carol", state="COMMENTED")])
def test_a_go_ahead_for_another_commit_sent_in_the_newest_second_beside_another_asks_for_nothing(
    gh: Gh, other: dict[str, Any]
) -> None:
    collaborators(gh)
    reviews(gh, review("carol", commit=OTHER, at=LATER), other | {"submitted_at": LATER})

    assert outputs(reviewed(gh)) == {"plan": "none"}


@pytest.mark.parametrize(
    "newest",
    [review("bob", commit=OTHER), review("carol", state="COMMENTED", commit=OTHER)],
    ids=["a-collaborator-s", "a-plain-comment"],
)
def test_a_go_ahead_for_another_commit_asks_again_only_from_a_maintainer(
    gh: Gh, newest: dict[str, Any]
) -> None:
    collaborators(gh)
    reviews(gh, newest)

    assert outputs(reviewed(gh)) == {"plan": "none"}


def test_an_earlier_go_ahead_for_another_commit_is_passed_over(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, go_ahead("carol", commit=OTHER), go_ahead("carol", at=LATER))

    assert outputs(reviewed(gh)) == {"plan": "deploy"}


@pytest.mark.parametrize(
    "approval",
    [
        review("carol", commit=None),
        {key: value for key, value in review("carol").items() if key != "commit_id"},
    ],
    ids=["none", "no-such-key"],
)
def test_a_go_ahead_that_names_no_commit_deploys_nothing(gh: Gh, approval: dict[str, Any]) -> None:
    """GitHub's reference for its API says it gives none once the commit is gone from the repository."""
    collaborators(gh)
    reviews(gh, approval)

    assert outputs(reviewed(gh)) == {"plan": "review"}


@pytest.mark.parametrize("state", ["DISMISSED", "CHANGES_REQUESTED", "SOMETHING_NEW"])
def test_a_review_that_is_neither_kind_is_no_go_ahead(gh: Gh, state: str) -> None:
    """A dismissed approval among them: GitHub keeps its time and gives it this state."""
    collaborators(gh)
    reviews(gh, review("carol", state=state, body=COMMAND))

    assert outputs(reviewed(gh)) == {"plan": "none"}


@pytest.mark.parametrize("login", ["bob", "robot", "a-reviewer[bot]", "nobody-github-knows"])
def test_a_go_ahead_by_anyone_but_a_maintainer_counts_for_nothing(gh: Gh, login: str) -> None:
    """A collaborator's, the author's own, a bot's, or a stranger's."""
    collaborators(gh)
    reviews(gh, review("carol", state="COMMENTED", body="An old note."), go_ahead(login, at=LATER))

    result = reviewed(gh)

    assert outputs(result) == {"plan": "none"}
    assert login in result.stderr


def test_another_maintainer_s_go_ahead_serves(gh: Gh) -> None:
    collaborators(gh)
    permission(gh, "dave", "admin")
    reviews(gh, go_ahead("dave"))

    assert outputs(reviewed(gh)) == {"plan": "deploy"}


# Any doubt is a no


@pytest.mark.parametrize(
    "answer",
    [{"fail": "gh: boom (HTTP 500)"}, {"text": "not json"}, {"pages": [{"not": "a list"}]}],
    ids=["failing", "not-json", "not-a-list"],
)
def test_a_list_of_reviews_github_doesnt_give_deploys_nothing(gh: Gh, answer: dict[str, Any]) -> None:
    collaborators(gh)
    gh.answer("GET", REVIEWS, **answer)

    result = reviewed(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "none"}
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
        go_ahead("bob", body=7),
        go_ahead("bob", body=["/preview"]),
    ],
    ids=[
        "not-a-review",
        "no-state",
        "a-state-in-digits",
        "no-time",
        "a-time-in-words",
        "a-time-in-digits",
        "a-time-with-more-after-it",
        "a-body-in-digits",
        "a-body-in-a-list",
    ],
)
def test_a_review_that_cant_be_read_deploys_nothing(gh: Gh, unreadable: Any) -> None:
    """Even beside a go-ahead naming the head that can be read."""
    collaborators(gh)
    reviews(gh, unreadable, go_ahead("carol", at=LATER))

    result = reviewed(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "none"}
    assert "can't be read" in result.stderr
    assert_no_runner_commands(result.stderr)


@pytest.mark.parametrize("user", [{}, {"login": 7}, {"login": None}, "carol", 7])
def test_a_review_whose_sender_cant_be_read_deploys_nothing(gh: Gh, user: Any) -> None:
    collaborators(gh)
    reviews(gh, review("x", state="COMMENTED") | {"user": user}, go_ahead("carol", at=LATER))

    assert outputs(reviewed(gh)) == {"plan": "none"}


def test_reviews_that_fill_every_page_read_deploy_nothing(gh: Gh) -> None:
    """A full last page may have a later review behind it, and nothing says whether it does."""
    collaborators(gh)
    full = [review("bob", state="COMMENTED")] * 100
    read = [*[full] * (REVIEW_PAGES - 1), [*full[1:], go_ahead("carol", at=LATER)]]
    gh.answer("GET", REVIEWS, pages=[*read, []])

    assert outputs(reviewed(gh)) == {"plan": "none"}
    assert gh.asked(REVIEWS) == REVIEW_PAGES


def test_a_last_page_short_of_full_is_the_end_of_the_reviews(gh: Gh) -> None:
    collaborators(gh)
    full = [review("bob", state="COMMENTED")] * 100
    gh.answer("GET", REVIEWS, pages=[*[full] * (REVIEW_PAGES - 1), [*full[2:], go_ahead("carol", at=LATER)]])

    assert outputs(reviewed(gh)) == {"plan": "deploy"}


def test_what_a_review_says_is_never_printed(gh: Gh) -> None:
    """Anyone may send a review, and its body is theirs."""
    collaborators(gh)
    reviews(
        gh,
        review("x", state="COMMENTED", body="::error::boom"),
        go_ahead("carol", body="/preview\n##[error]boom", at=LATER),
    )

    result = reviewed(gh)

    assert outputs(result) == {"plan": "deploy"}
    assert "boom" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "sent", [go_ahead("carol"), review("bob", state="COMMENTED")], ids=["go-ahead", "stranger"]
)
def test_a_change_to_documents_alone_is_released_whoever_reviewed(gh: Gh, sent: dict[str, Any]) -> None:
    """As for a push: releasing is always safe, and the reviews aren't read."""
    collaborators(gh)
    changed(gh, DOCS)
    reviews(gh, sent)

    assert outputs(reviewed(gh)) == {"plan": "release"}
    assert gh.asked(REVIEWS) == 0


# Which pull request the commit is the head of


@pytest.mark.parametrize(
    "others",
    [
        [],
        [described(state="closed")],
        [described(base="develop")],
        [described(head_repo="someone/fork")],
        [described(head_repo=None)],
        [described(head=OTHER)],
        ["7", described() | {"number": "7"}, described() | {"number": True}, described() | {"number": 0}],
    ],
    ids=["none", "closed", "another-base", "a-fork-s", "no-head-repo", "another-head", "unreadable"],
)
def test_a_commit_that_heads_no_open_pull_request_of_ours_into_main_does_nothing(
    gh: Gh, others: list[Any]
) -> None:
    collaborators(gh)
    listed(gh, *others)
    reviews(gh, go_ahead("carol"))

    result = reviewed(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "none"}
    assert gh.asked(REVIEWS) == 0
    assert gh.asked(f"repos/{REPO}/pulls/7") == 1


def test_the_one_pull_request_it_heads_is_found_among_others(gh: Gh) -> None:
    collaborators(gh)
    listed(gh, described(5, state="closed"), described(), described(9, head_repo="someone/fork"))
    reviews(gh, go_ahead("carol"))

    assert outputs(reviewed(gh)) == {"plan": "deploy"}


def test_a_commit_that_heads_two_pull_requests_does_nothing(gh: Gh) -> None:
    """Two branches of ours at one commit, each with a pull request into `main`."""
    collaborators(gh)
    listed(gh, described(), described(8))
    reviews(gh, go_ahead("carol"))

    assert outputs(reviewed(gh)) == {"plan": "none"}
    assert gh.asked(REVIEWS) == 0


def test_a_pull_request_other_than_the_one_the_run_s_group_names_does_nothing(gh: Gh) -> None:
    """The workflow takes the number for its group from the event. A run whose number isn't the pull
    request found here may share another pull request's group, so it does nothing."""
    collaborators(gh)
    gh.answer("GET", f"repos/{REPO}/pulls/8", json=described(8))
    reviews(gh, go_ahead("carol"))

    result = reviewed(gh, pr="8")

    assert outputs(result) == {"plan": "none"}
    assert gh.asked(REVIEWS) == 0


@pytest.mark.parametrize(
    "answer",
    [{"fail": "gh: boom (HTTP 500)"}, {"text": "not json"}, {"pages": [{"not": "a list"}]}],
    ids=["failing", "not-json", "not-a-list"],
)
def test_a_list_of_pull_requests_github_doesnt_give_does_nothing(gh: Gh, answer: dict[str, Any]) -> None:
    collaborators(gh)
    gh.answer("GET", COMMIT_PULLS, **answer)
    reviews(gh, go_ahead("carol"))

    result = reviewed(gh)

    assert result.returncode == 0, result.stderr
    assert outputs(result) == {"plan": "none"}
    assert_no_runner_commands(result.stderr)


def test_a_full_page_of_pull_requests_does_nothing(gh: Gh) -> None:
    collaborators(gh)
    listed(gh, described(), *[described(n, state="closed") for n in range(100, 199)])
    reviews(gh, go_ahead("carol"))

    assert outputs(reviewed(gh)) == {"plan": "none"}


@pytest.mark.parametrize("now", [{"state": "closed"}, {"base": "develop"}], ids=["closed", "retargeted"])
def test_a_review_of_a_pull_request_closed_or_off_main_releases(gh: Gh, now: dict[str, Any]) -> None:
    """A review's run may have taken a waiting closing run's place. Releasing a pull request GitHub
    itself says is closed or off `main` is safe, whatever number the event gave."""
    collaborators(gh)
    pull(gh, **now)
    reviews(gh, review("bob", state="COMMENTED"))

    result = reviewed(gh)

    assert outputs(result) == {"plan": "release"}
    assert gh.asked(COMMIT_PULLS) == 0
    assert gh.asked(REVIEWS) == 0


@pytest.mark.parametrize("now", [{"head": OTHER}, {"head_repo": "someone/fork"}], ids=["moved-on", "fork"])
def test_a_review_whose_pull_request_has_moved_on_does_nothing(gh: Gh, now: dict[str, Any]) -> None:
    """The list names the pull request by the commit, and the pull request, read once, has moved on."""
    collaborators(gh)
    listed(gh, described())
    pull(gh, **now)
    reviews(gh, go_ahead("carol"))

    result = reviewed(gh)

    assert outputs(result) == {"plan": "none"}
    assert gh.asked(REVIEWS) == 0


def test_the_pull_request_is_read_once(gh: Gh) -> None:
    collaborators(gh)
    reviews(gh, go_ahead("carol"))

    assert outputs(reviewed(gh)) == {"plan": "deploy"}
    assert gh.asked(f"repos/{REPO}/pulls/7") == 1


@pytest.mark.parametrize("pr", ["", "0", "7; true"])
def test_a_review_run_with_no_number_is_refused(gh: Gh, pr: str) -> None:
    result = reviewed(gh, pr=pr)

    assert result.returncode == 2
    assert gh.calls() == []
