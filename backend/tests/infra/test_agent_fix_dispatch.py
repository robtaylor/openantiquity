"""A dispatched build run: `agent-fix.yml` started by `workflow_dispatch` with the input `issue`, once the
issue's plan has landed, and how the gate, `kind`, `branch`, `brief`, `push`, `open` and `comment` each
treat it.

The input is a string that anyone who may dispatch a workflow could set to anything. The scripts read it
from the event's file, through `agent_issue.issue_number`, and hold it to a positive integer. A
dispatched run can start a build of a landed plan, or post the comment that the code branch is stale,
and nothing else. Its brief holds no text of the issue's. The stand-ins are the ones
`test_agent_fix.py` describes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fix_support import (
    BRANCH,
    NUMBER,
    Desk,
    agent_fix,
    commit,
    desk_fixture,
    desk_template_fixture,
    gh_fixture,
    git,
    issue_event,
    run,
    work_and_push,
)
from tests.infra.agent_runner_support import SHA, agent_issue, agent_rules, agent_words
from tests.infra.gh_stand_in import Gh, method_of
from tests.infra.support import set_step_env
from tests.infra.test_agent_fix import write_brief
from tests.infra.test_agent_fix_comment import poster as poster  # a fixture these tests use
from tests.infra.test_agent_fix_comment import pushed
from tests.infra.test_agent_fix_open import created, open_run, pull, unquoted
from tests.infra.test_agent_fix_open import opener as opener  # a fixture these tests use
from tests.infra.test_agent_fix_plan import (
    CLOSED_LIST,
    MERGED_SHA,
    REF_OF_BRANCH,
    after_the_issue,
    branch_is,
    merged,
    named,
)

DISPATCH = "workflow_dispatch"
BOT = "github-actions[bot]"
ISSUE_PATH = "repos/{owner}/{repo}/issues/7"


@pytest.fixture(scope="session")
def desk_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return desk_template_fixture(tmp_path_factory)


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, desk_template: Path) -> Desk:
    return desk_fixture(tmp_path, monkeypatch, desk_template)


@pytest.fixture
def gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Gh:
    return gh_fixture(tmp_path, monkeypatch)


def dispatch_event(issue: Any = "7", sender: str = BOT) -> dict[str, Any]:
    """The event of a dispatch, as GitHub writes it: its inputs, and no issue."""
    return {
        "inputs": {"issue": issue},
        "ref": "refs/heads/main",
        "sender": {"login": sender, "type": "Bot" if sender.endswith("[bot]") else "User"},
        "workflow": ".github/workflows/agent-fix.yml",
    }


def dispatched(
    monkeypatch: pytest.MonkeyPatch, folder: Path, event: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The run's event is a dispatch, as the runner names it, with this event's file."""
    given = dispatch_event() if event is None else event
    path = folder / "dispatch-event.json"
    path.write_text(json.dumps(given))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
    monkeypatch.setenv("GITHUB_EVENT_NAME", DISPATCH)
    return given


def an_issue(**changes: Any) -> dict[str, Any]:
    """The issue as GitHub's API gives it, open and labelled `enhancement`."""
    return {
        "number": NUMBER,
        "state": "open",
        "title": "Offline maps",
        "body": "Please make the map work offline.",
        "labels": named("enhancement"),
        "repository_url": "https://api.github.com/repos/example/site",
        **changes,
    }


# --- the issue's number ---------------------------------------------------------------------------


@pytest.mark.parametrize("given", ["7", "1", "123456789"])
def test_a_dispatch_names_its_issue_by_the_input(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, given: str
) -> None:
    dispatched(monkeypatch, tmp_path, dispatch_event(given))
    assert agent_issue.dispatched()
    assert agent_issue.issue_number() == int(given)


@pytest.mark.parametrize(
    "given",
    [
        pytest.param("", id="empty"),
        pytest.param("0", id="nought"),
        pytest.param("07", id="a leading nought"),
        pytest.param("+7", id="a sign"),
        pytest.param("-7", id="negative"),
        pytest.param(" 7", id="a space before"),
        pytest.param("7 ", id="a space after"),
        pytest.param("7\n", id="a line break after"),
        pytest.param("\u0667", id="an Arabic-Indic seven"),
        pytest.param("\uff17", id="a fullwidth seven"),
        pytest.param("\u00b2", id="a superscript two"),
        pytest.param("7.0", id="a decimal"),
        pytest.param("1e3", id="an exponent"),
        pytest.param("0x7", id="hexadecimal"),
        pytest.param("1234567890", id="ten digits"),
        pytest.param("7; rm -rf ~", id="a command"),
        pytest.param("::error::x", id="a workflow command"),
        pytest.param(7, id="a number and not text"),
        pytest.param(None, id="null"),
        pytest.param(["7"], id="a list"),
    ],
)
def test_an_input_that_isnt_a_plain_positive_number_is_refused_and_never_repeated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, given: Any
) -> None:
    dispatched(monkeypatch, tmp_path, dispatch_event(given))
    with pytest.raises(agent_issue.AgentIssueError) as refused:
        agent_issue.issue_number()
    assert str(refused.value) == "The dispatch's input `issue` isn't an issue's number, so nothing is done."


def test_a_dispatch_without_inputs_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    dispatched(monkeypatch, tmp_path, {"ref": "refs/heads/main"})
    with pytest.raises(agent_issue.AgentIssueError):
        agent_issue.issue_number()


def test_a_dispatch_whose_event_names_an_issue_too_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dispatched(monkeypatch, tmp_path, {**dispatch_event(), "issue": {"number": 8}})
    with pytest.raises(agent_issue.AgentIssueError):
        agent_issue.issue_number()


def test_an_event_of_another_name_is_read_for_its_issue_and_never_its_inputs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    dispatched(monkeypatch, tmp_path)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "issues")
    assert not agent_issue.dispatched()
    with pytest.raises(agent_issue.AgentIssueError):
        agent_issue.issue_number()


@pytest.mark.parametrize("number", [True, 0, -7, "7", 7.0])
def test_a_labels_issue_whose_number_isnt_a_positive_integer_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, number: Any
) -> None:
    path = tmp_path / "event.json"
    path.write_text(json.dumps({**issue_event(), "issue": {"number": number}}))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    with pytest.raises(agent_issue.AgentIssueError):
        agent_issue.issue_number()


def test_a_labels_issue_is_the_events(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "event.json"
    path.write_text(json.dumps(issue_event()))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "issues")
    assert agent_issue.issue_number() == NUMBER


# --- the gate -------------------------------------------------------------------------------------


def gate(
    desk: Desk,
    gh: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    event: dict[str, Any] | None = None,
    issue: Any = None,
    label: str = "agent:fix",
    **env: str,
) -> tuple[str, str]:
    """Run the gate on a dispatch, while GitHub gives `issue` for the issue, and give what it printed to
    its output and to the log."""
    given = dispatched(monkeypatch, desk.root, event)
    sender = given.get("sender", {}).get("login", "")
    settings = {"SENDER": sender, "RUN_ATTEMPT": "1", "RUNNER_DEBUG": ""} | env
    if issue is not None:
        settings["FAKE_GH_ISSUE"] = issue if isinstance(issue, str) else json.dumps(issue)
    set_step_env(monkeypatch, settings)
    assert agent_issue.main(["gate", "--label", label]) == 0, "the gate says no by its answer"
    printed = capsys.readouterr()
    return printed.out, printed.err


def test_a_repository_named_in_another_case_is_this_one(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    issue = an_issue(repository_url="https://api.github.com/repos/Example/Site")
    out, err = gate(desk, gh, monkeypatch, capsys, issue=issue)
    assert out == "allowed=yes\n", err


@pytest.mark.parametrize("sender", [BOT, "example", "Example"])
def test_a_dispatch_from_the_bot_or_the_owner_on_an_open_issue_is_let_through(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], sender: str
) -> None:
    """The owner is the repository's, from `GH_REPO`. Nobody's permission is asked: the issue is."""
    out, err = gate(desk, gh, monkeypatch, capsys, dispatch_event(sender=sender), an_issue())
    assert out == "allowed=yes\n", err
    assert [call["args"] for call in gh.calls()] == [["api", ISSUE_PATH]]
    assert "Issue 7 is open" in err


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        pytest.param({"RUN_ATTEMPT": "2"}, "re-run", id="a re-run"),
        pytest.param({"RUNNER_DEBUG": "1"}, "debug logging", id="debug logging"),
        pytest.param({"SENDER": "a-collaborator"}, "isn't the workflow's own token", id="anyone else"),
        pytest.param({"SENDER": "dependabot[bot]"}, "isn't the workflow's own token", id="another bot"),
        pytest.param({"SENDER": ""}, "isn't the workflow's own token", id="nobody"),
        pytest.param({"issue": an_issue(state="closed")}, "isn't open", id="a closed issue"),
        pytest.param(
            {"issue": an_issue(pull_request={"url": "x"})}, "is a pull request", id="a pull request"
        ),
        pytest.param({"issue": an_issue(pull_request=None)}, "is a pull request", id="a pull request's key"),
        pytest.param({"issue": an_issue(number=8)}, "isn't that issue", id="another issue"),
        pytest.param(
            {"issue": an_issue(repository_url="https://api.github.com/repos/elsewhere/site")},
            "isn't this repository's",
            id="a transferred issue",
        ),
        pytest.param(
            {"issue": an_issue(repository_url="https://api.github.com/repos/example/site-old")},
            "isn't this repository's",
            id="a repository whose name starts the same",
        ),
        pytest.param({"issue": an_issue(repository_url=None)}, "isn't this repository's", id="no repository"),
        pytest.param({"issue": an_issue(number="7")}, "isn't that issue", id="a number that is text"),
        pytest.param({"issue": "[]"}, "isn't that issue", id="not an issue"),
        pytest.param({"issue": "not json"}, "isn't JSON", id="not JSON"),
        pytest.param({"FAKE_GH_FAIL": "issues/7"}, "gh api failed", id="gh fails"),
        pytest.param({"event": dispatch_event("07")}, "input `issue`", id="a bad input"),
        pytest.param({"label": "agent:look"}, "Only the fix run", id="the look run's gate"),
    ],
)
def test_a_dispatched_gate_says_no_on_any_doubt(
    desk: Desk,
    gh: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    change: dict[str, Any],
    reason: str,
) -> None:
    given = {"issue": an_issue(), **change}
    out, err = gate(desk, gh, monkeypatch, capsys, **given)
    assert out == "allowed=no\n"
    assert reason in err


@pytest.mark.parametrize("given", ["07", "7; true", "::error::x"])
def test_a_dispatched_gate_refuses_a_bad_input_without_asking_or_repeating_it(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], given: str
) -> None:
    out, err = gate(desk, gh, monkeypatch, capsys, dispatch_event(given), an_issue())
    assert out == "allowed=no\n"
    assert gh.calls() == []
    assert given not in err


# --- kind -----------------------------------------------------------------------------------------


def decide(
    desk: Desk,
    gh: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    issue: dict[str, Any],
    pulls: list[Any] | None = None,
) -> tuple[int, dict[str, str], str]:
    """Run `kind` on a dispatch, while GitHub gives this issue and lists these closed pull requests."""
    dispatched(monkeypatch, desk.root)
    (gh.folder / "closed.json").write_text(json.dumps(pulls or []))
    monkeypatch.setenv("FAKE_GH_PULLS", str(gh.folder / "closed.json"))
    monkeypatch.setenv("FAKE_GH_ISSUE", json.dumps(issue))
    monkeypatch.delenv("KIND")
    status, out, err = run(monkeypatch, capsys, ["kind"], GH_REPO="example/site")
    return status, desk.outputs(), out + err


def test_a_dispatch_for_a_landed_plan_is_a_build_run_told_the_commit_the_plan_landed_as(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, printed = decide(desk, gh, monkeypatch, capsys, an_issue(), [merged(81)])
    assert status == 0, printed
    assert outputs == {"kind": "build:81", "landed": MERGED_SHA}
    # The labels are GitHub's, read afresh, since a dispatch's event names no issue.
    assert [call["args"] for call in gh.calls()] == [
        ["api", ISSUE_PATH],
        ["api", CLOSED_LIST],
        ["api", REF_OF_BRANCH],
    ]


def test_of_two_plans_landed_a_dispatch_is_told_the_commit_of_the_one_it_builds(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    earlier = merged(80, merged_at="2026-12-09T09:00:00Z", merge_commit_sha="a" * 40)
    status, outputs, printed = decide(desk, gh, monkeypatch, capsys, an_issue(), [earlier, merged(81)])
    assert status == 0, printed
    assert outputs == {"kind": "build:81", "landed": MERGED_SHA}


def test_a_dispatch_whose_code_branch_is_stale_says_so_as_a_labels_run_does(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    branch_is(monkeypatch, "diverged")
    status, outputs, printed = decide(desk, gh, monkeypatch, capsys, an_issue(), [merged(81)])
    assert status == 0, printed
    assert outputs == {"kind": "stale:81"}


@pytest.mark.parametrize(
    ("issue", "pulls", "said"),
    [
        pytest.param(an_issue(labels=named("bug")), [], "isn't labelled enhancement", id="a fix"),
        pytest.param(an_issue(), [], "no plan landed", id="a plan"),
    ],
)
def test_a_dispatch_with_nothing_to_build_starts_nothing_posts_nothing_and_ends_green(
    desk: Desk,
    gh: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    issue: dict[str, Any],
    pulls: list[Any],
    said: str,
) -> None:
    status, outputs, printed = decide(desk, gh, monkeypatch, capsys, issue, pulls)
    assert status == 0, printed
    assert outputs == {"allowed": "no"}
    assert said in printed
    assert "starts nothing and posts nothing" in printed


def test_a_dispatch_for_an_issue_closed_since_the_gate_stops_the_run(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, _ = decide(desk, gh, monkeypatch, capsys, an_issue(state="closed"), [merged(81)])
    assert status == 1
    assert outputs == {}


def test_a_labels_build_is_told_no_commit_and_never_says_allowed(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    event = issue_event()
    event["issue"]["labels"] = named("enhancement")
    (desk.root / "event.json").write_text(json.dumps(event))
    (gh.folder / "closed.json").write_text(json.dumps([merged(81)]))
    monkeypatch.setenv("FAKE_GH_PULLS", str(gh.folder / "closed.json"))
    monkeypatch.delenv("KIND")
    status, _, err = run(monkeypatch, capsys, ["kind"], GH_REPO="example/site")
    assert status == 0, err
    assert desk.outputs() == {"kind": "build:81"}


# --- branch, brief, push and open read the number from the input -----------------------------------


def test_a_dispatched_run_works_on_the_issues_code_branch(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seed = desk.root / "seed"
    made = commit(seed, {"x.txt": "x\n"})
    git(seed, "push", "-q", str(desk.origin), f"HEAD:refs/heads/{BRANCH}")
    dispatched(monkeypatch, desk.root)
    status, _, err = run(monkeypatch, capsys, ["branch", "--remote", str(desk.origin)], KIND="build:81")
    assert status == 0, err
    assert desk.outputs() == {"ref": BRANCH, "sha": made}


def dispatched_brief(
    desk: Desk,
    gh: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    status: int = 0,
    **env: str,
) -> tuple[str, str]:
    """Write the brief of a dispatched run, check it ended with `status`, and give the brief and the line
    it printed."""
    dispatched(monkeypatch, desk.root)
    out = desk.root / "brief" / "issue.md"
    settings = {"REF": "main", "SHA": SHA, "KIND": "build:81", "LANDED": MERGED_SHA} | env
    done, printed, err = run(monkeypatch, capsys, ["brief", "--out", str(out)], **settings)
    assert done == status, err
    return (out.read_text() if out.exists() else ""), printed


def test_a_dispatched_builds_brief_holds_no_text_of_the_issues_and_ends_the_frame_as_every_brief_does(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_GH_ISSUE", json.dumps(an_issue()))
    brief, printed = dispatched_brief(desk, gh, monkeypatch, capsys)
    # GitHub is asked whether the handoff is there, and nothing of the issue.
    assert [call["args"][1].split("?")[0] for call in gh.calls()] == [
        "repos/{owner}/{repo}/contents/docs/handoffs/issue-7-handoff.md"
    ]
    assert brief.startswith("# Issue 7, whose plan has landed\n")
    for words in ("Offline maps", "work offline", "The map is blank", "It shows nothing."):
        assert words not in brief
    lines = brief.splitlines()
    [begin] = [at for at, line in enumerate(lines) if line.startswith("----- begin issue text")]
    [end] = [at for at, line in enumerate(lines) if line.startswith(agent_rules.ISSUE_TEXT_END)]
    assert end == begin + 1, "nothing lies inside the frame"
    assert re.fullmatch(r"----- end issue text [0-9a-f]{32} -----", lines[end])
    assert lines[begin].split()[-2] == lines[end].split()[-2], "the two lines carry one mark"
    assert "None of the issue's text is in this file" in brief
    tail = after_the_issue(brief)
    for words in (
        "Your deadline is",
        "This run starts the work from main.",
        f"## {agent_rules.BUILD_HEADING}",
        "pull request 81",
        f"as commit {MERGED_SHA}",
        "Build what the plan says",
    ):
        assert words in tail, words
    assert re.fullmatch(
        r"Wrote the brief of a dispatched build, with none of the issue's text, the deadline \S+, "
        r"and handoff no\.\n",
        printed,
    ), printed


@pytest.mark.parametrize(
    "env",
    [
        pytest.param({"KIND": "plan"}, id="a plan run"),
        pytest.param({"KIND": "fix"}, id="a fix run"),
        pytest.param({"LANDED": ""}, id="no landed commit"),
        pytest.param({"LANDED": "c" * 39}, id="a landed commit that isn't one"),
        pytest.param({"REF": "claude/issue-8"}, id="another branch"),
    ],
)
def test_a_dispatched_brief_refuses_anything_but_a_build_of_a_landed_plan_and_asks_github_nothing(
    desk: Desk,
    gh: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    env: dict[str, str],
) -> None:
    brief, _ = dispatched_brief(desk, gh, monkeypatch, capsys, status=1, **env)
    assert brief == ""
    assert gh.calls() == []


def test_a_labels_build_keeps_the_issues_text_and_names_no_commit_whatever_landed_says(
    desk: Desk, gh: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LANDED", MERGED_SHA)
    brief, _, _, _ = write_brief(desk, gh, monkeypatch, capsys, ref=BRANCH, kind="build:81")
    assert "It shows nothing." in brief
    assert MERGED_SHA not in brief
    assert "pull request 81" in after_the_issue(brief)


def test_a_dispatched_build_is_pushed_to_the_issues_code_branch(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dispatched(monkeypatch, desk.root)
    monkeypatch.setenv("KIND", "build:81")

    def change(work: Path) -> None:
        commit(work, {"frontend/src/map.ts": "export const map = 3;\n"}, "Build the plan")

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert outputs["pushed"] == "yes"
    assert outputs["branch"] == BRANCH


def test_a_dispatched_builds_pull_request_closes_the_issue_the_input_names(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    dispatched(monkeypatch, tmp_path)
    monkeypatch.setenv("FAKE_GH_CREATED", json.dumps(pull(82, BRANCH)))
    status, outputs, printed = open_run(opener, monkeypatch, capsys, KIND="build:81")
    assert status == 0, printed
    assert outputs == {"number": "82", "state": "opened"}
    [made] = created(opener)
    body = json.loads(made["sent"])["body"]
    assert f"Closes #{NUMBER}." in unquoted(body)


# --- the comment ----------------------------------------------------------------------------------


def posted(
    poster: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    settings: dict[str, str],
) -> tuple[int, str, str]:
    """Run `comment` on a dispatched run, and give its status, the body posted and what it printed. No
    label is removed, since none was added."""
    dispatched(monkeypatch, tmp_path)
    set_step_env(monkeypatch, settings)
    status = agent_fix.main(["comment"])
    printed = capsys.readouterr()
    assert [method_of(call) for call in poster.calls()] == ["POST"]
    [made] = poster.calls()
    assert made["args"][3] == "repos/{owner}/{repo}/issues/7/comments"
    body = json.loads(made["sent"])["body"]
    assert body.startswith(agent_words.DISPATCHED_NOTICE + "\n\n")
    assert agent_words.NOTICE not in body
    return status, body, printed.out + printed.err


def test_the_dispatched_notice_says_the_run_started_without_the_label_to_build_the_landed_plan() -> None:
    """True whether a workflow on `main` or the owner sent the dispatch."""
    assert agent_words.DISPATCHED_NOTICE == (
        "**An AI agent (Claude) wrote this comment, in a run started without the label to build this "
        "issue's plan, which has landed. It can be wrong. A maintainer reads its work before anything is "
        "done.**"
    )
    assert "by itself" not in agent_words.DISPATCHED_NOTICE


def test_a_dispatched_builds_comment_opens_with_its_notice_and_removes_no_label(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, body, printed = posted(poster, monkeypatch, capsys, tmp_path, pushed(KIND="build:81"))
    assert status == 0, printed
    assert "pushed 2 commits, changing 3 files, to the branch `claude/issue-7`" in body
    assert "Posted the comment on issue 7." in printed
    assert "removed the label" not in printed


def test_a_dispatched_stale_build_posts_the_stale_comment_and_removes_no_label(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    settings = dict.fromkeys(agent_words.COMMENT_INPUTS, "")
    settings |= {
        "KIND": "stale:81",
        "FIX_RESULT": "skipped",
        "PUSH_RESULT": "skipped",
        "OPEN_RESULT": "skipped",
    }
    status, body, printed = posted(poster, monkeypatch, capsys, tmp_path, settings)
    assert status == 1, printed
    assert body == (
        f"{agent_words.DISPATCHED_NOTICE}\n\n{agent_words.stale_words('example/site', BRANCH, 81)}"
    )


def test_a_dispatched_run_whose_gate_failed_deciding_says_so_and_removes_no_label(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    settings = dict.fromkeys(agent_words.COMMENT_INPUTS, "")
    status, body, printed = posted(poster, monkeypatch, capsys, tmp_path, settings)
    assert status == 1, printed
    assert body == f"{agent_words.DISPATCHED_NOTICE}\n\n{agent_words.UNDECIDED}"


# --- the words ------------------------------------------------------------------------------------


def test_plan_next_says_landing_the_plan_starts_its_build_and_the_label_carries_one_on() -> None:
    flat = " ".join(agent_words.PLAN_NEXT.split())
    assert "Landing the plan's pull request is the approval, and starts the run that builds" in flat
    assert "a maintainer adds the label `agent:fix` only to have a build carry on" in flat
