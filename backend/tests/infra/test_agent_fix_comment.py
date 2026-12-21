"""`infra/agent_fix.py comment`, and what the correctness review found across `pack`, `push` and the
comment, against the stand-ins `test_agent_fix.py` describes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fix_support import (
    BRANCH,
    HANDOFF,
    NUMBER,
    Desk,
    agent_fix,
    assert_nothing_pushed,
    commit,
    desk_fixture,
    desk_template_fixture,
    gh_fixture,
    git,
    issue_event,
    report,
    run,
    session,
    work_and_push,
)
from tests.infra.agent_runner_support import SHA, agent_issue, agent_rules, agent_words
from tests.infra.gh_stand_in import Gh, method_of
from tests.infra.support import set_step_env


@pytest.fixture(scope="session")
def desk_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return desk_template_fixture(tmp_path_factory)


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, desk_template: Path) -> Desk:
    return desk_fixture(tmp_path, monkeypatch, desk_template)


@pytest.fixture
def gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Gh:
    return gh_fixture(tmp_path, monkeypatch)


# The notice every comment of the fix run opens with, word for word.
NOTICE = (
    "**An AI agent (Claude) wrote this comment, after a maintainer asked it to work on this issue. "
    "It can be wrong. A maintainer reads its work before anything is done.**"
)


# --- comment --------------------------------------------------------------------------------------


@pytest.fixture
def poster(gh: Gh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Gh:
    event = tmp_path / "event.json"
    event.write_text(json.dumps(issue_event()))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GH_REPO", "example/site")
    monkeypatch.setenv("GH_TOKEN", "a-token-of-the-job")
    for name in agent_words.COMMENT_INPUTS:
        monkeypatch.delenv(name, raising=False)
    # What the gate decided: a fix run unless a test says otherwise.
    monkeypatch.setenv("KIND", "fix")
    return gh


COMMIT = SHA
# What `push` hands on for a run that fetched nothing.
NO_FETCH = '{"fetches":0,"hosts":[],"more":0}'
BOTH = '["simplify","code-review"]'
LINK = "https://github.com/example/site/compare/main...claude/issue-7?expand=1"


def pushed(outcome: str = "fixed", ended: str = "reported", **changes: Any) -> dict[str, str]:
    shaped = {"outcome": outcome, "summary": "", "review": "", "first_test": "", "title": ""}
    if outcome != "stopped":
        shaped = report(outcome)
    return {
        "FIX_RESULT": "success",
        "PUSH_RESULT": "success",
        "PUSHED": "yes",
        "ENDED": ended,
        "BRANCH": BRANCH,
        "COMMIT": COMMIT,
        "COMMITS": "2",
        "FILES": "3",
        "HANDOFF": "yes",
        "REPORT": json.dumps(shaped),
        "SKILLS_RUN": BOTH,
        "PAST_DEADLINE": "no",
        "FETCHED": NO_FETCH,
        # `open` runs for finished work alone, and its tests are in `test_agent_fix_open.py`.
        "OPEN_RESULT": "skipped",
        **changes,
    }


def post(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], settings: dict[str, str]
) -> tuple[int, str, str]:
    """Run `comment` with these inputs, and give its status, the body posted, and what it printed."""
    set_step_env(monkeypatch, settings)
    status = agent_fix.main(["comment"])
    printed = capsys.readouterr()
    [made] = [call for call in poster.calls() if method_of(call) == "POST"]
    assert made["args"] == [
        "api",
        "--method",
        "POST",
        "repos/{owner}/{repo}/issues/7/comments",
        "--input",
        "-",
    ]
    [removed] = [call for call in poster.calls() if method_of(call) == "DELETE"]
    assert removed["args"] == [
        "api",
        "--method",
        "DELETE",
        "repos/{owner}/{repo}/issues/7/labels/agent%3Afix",
    ]
    assert poster.methods()[-1] == "DELETE", "the label goes last"
    body = json.loads(made["sent"])["body"]
    assert body.startswith(NOTICE + "\n\n")
    assert len(body.encode()) <= agent_issue.POSTED_MAX_BYTES
    return status, body, printed.out + printed.err


def test_finished_work_gives_the_summary_the_counts_and_the_link(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed())
    assert status == 0, printed
    assert "pushed 2 commits, changing 3 files, to the branch `claude/issue-7`" in body
    assert "The style loaded after the map." in body
    assert "frontend/src/map.test.ts::waits for the style" in body
    assert LINK in body
    assert "A maintainer reads the diff before opening the pull request" in body
    assert "handoff" not in body


def test_unfinished_work_says_a_handoff_is_on_the_branch_and_how_to_carry_on(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed("unfinished"))
    assert status == 0, printed
    assert "The agent stopped before it finished, and pushed 2 commits" in body
    assert HANDOFF in body
    assert "add the label `agent:fix` again" in body
    assert LINK in body
    assert "The style loaded after the map." in body


@pytest.mark.parametrize(
    ("past", "opening"),
    [
        pytest.param("no", "The agent stopped before it finished, and pushed 2 commits", id="not shown"),
        pytest.param(
            "yes",
            "The agent stopped before it finished, after its deadline had passed, and pushed 2 commits",
            id="shown",
        ),
    ],
)
def test_unfinished_work_names_the_deadline_only_when_the_runner_measured_a_session_that_long(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], past: str, opening: str
) -> None:
    """The agent's report says unfinished whether or not its deadline came, so its word isn't taken. Its
    summary here claims the deadline, and only `push`'s reading of the runner's times can say it."""
    claimed = report("unfinished", summary="Stopped at the deadline.")
    settings = pushed("unfinished", PAST_DEADLINE=past, REPORT=json.dumps(claimed))
    status, body, printed = post(poster, monkeypatch, capsys, settings)
    assert status == 0, printed
    assert opening in body
    assert ("deadline" in body.replace("Stopped at the deadline.", "")) == (past == "yes")
    assert "time limit" not in body


@pytest.mark.parametrize("given", ["", "maybe"])
def test_unfinished_work_without_a_word_on_the_deadline_cant_be_described(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], given: str
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed("unfinished", PAST_DEADLINE=given))
    assert status == 1, printed
    assert body == f"{NOTICE}\n\n{agent_words.UNDESCRIBED}"


def test_work_from_a_session_that_reached_the_time_limit_is_pushed_and_isnt_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(
        poster, monkeypatch, capsys, pushed("stopped", "limit", FIX_RESULT="failure")
    )
    assert status == 0, printed
    assert "The agent's session reached the run's time limit before the agent gave its report." in body
    assert "What the agent had committed was pushed: 2 commits, changing 3 files" in body
    assert "error" not in body
    assert "add the label `agent:fix` again" in body
    assert LINK in body


def test_work_from_a_session_that_ended_in_an_error_is_pushed_and_is_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed("stopped", "error"))
    assert status == 1, printed
    assert "The agent's session ended in an error before the agent gave its report." in body
    assert "What the agent had committed was pushed: 2 commits, changing 3 files" in body
    assert "The run failed, so the owner is told." in body
    assert "time limit" not in body
    assert LINK in body


@pytest.mark.parametrize(
    ("outcome", "said"),
    [
        pytest.param(
            "cannot_reproduce", "couldn't make a test fail for the reason the issue gives", id="cannot"
        ),
        pytest.param("needs_answer", "needs an answer", id="needs an answer"),
    ],
)
def test_an_agent_that_stopped_short_gives_its_summary_and_no_branch(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], outcome: str, said: str
) -> None:
    settings = {
        "FIX_RESULT": "success",
        "PUSH_RESULT": "success",
        "PUSHED": "no",
        "ENDED": "reported",
        "FETCHED": NO_FETCH,
        "REPORT": json.dumps(report(outcome)),
    }
    status, body, printed = post(poster, monkeypatch, capsys, settings)
    assert status == 0, printed
    assert said in body
    assert "Nothing was pushed" in body
    assert "The style loaded after the map." in body
    assert LINK not in body


def test_a_refused_push_gives_the_reason_and_turns_the_run_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    reason = "A commit changes a file under .github/, which the agent may not touch."
    settings = {"FIX_RESULT": "success", "PUSH_RESULT": "success", "REFUSED": reason}
    status, body, _ = post(poster, monkeypatch, capsys, settings)
    assert status == 1
    assert reason in body
    assert "Nothing was pushed" in body


def test_withheld_work_says_so_and_turns_the_run_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = {"FIX_RESULT": "success", "PUSH_RESULT": "success", "WITHHELD": "github-token"}
    status, body, printed = post(poster, monkeypatch, capsys, settings)
    assert status == 1
    assert "withheld" in body
    assert "credential" in body
    assert "github-token" in printed


@pytest.mark.parametrize(
    ("fix", "push_result", "said"),
    [
        pytest.param("failure", "skipped", "failed or ran out of time", id="failed"),
        pytest.param("cancelled", "skipped", "was cancelled", id="cancelled"),
        pytest.param("success", "failure", "failed or ran out of time", id="push failed"),
    ],
)
def test_a_run_that_failed_says_so_and_still_removes_the_label(
    poster: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    fix: str,
    push_result: str,
    said: str,
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, {"FIX_RESULT": fix, "PUSH_RESULT": push_result})
    assert status == 0, printed
    assert said in body
    assert "Nothing was pushed" in body


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"BRANCH": "main"}, id="another branch"),
        pytest.param({"COMMIT": "HEAD"}, id="a commit that isn't one"),
        pytest.param({"COMMITS": "two"}, id="a count that isn't one"),
        pytest.param({"HANDOFF": "maybe"}, id="a handoff that is neither there nor not"),
        pytest.param({"HANDOFF": ""}, id="a handoff not said"),
        pytest.param({"REPORT": "{}"}, id="a report that isn't one"),
        pytest.param({"REPORT": json.dumps(report("cannot_reproduce"))}, id="pushed work said to be short"),
    ],
)
def test_pushed_work_described_wrongly_gives_the_failure_and_turns_the_run_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], changes: dict[str, str]
) -> None:
    status, body, _ = post(poster, monkeypatch, capsys, pushed(**changes))
    assert status == 1
    assert "couldn't be described" in body


def test_the_comment_notifies_nobody_and_links_nothing_elsewhere(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shaped = report(summary="Thanks @someone, see other/repo#3 and https://github.com/other/repo.")
    status, body, printed = post(poster, monkeypatch, capsys, pushed(REPORT=json.dumps(shaped)))
    assert status == 0, printed
    assert "@someone" not in body
    assert "other/repo#3" not in body
    assert "github.com/other" not in body
    assert LINK in body, "the link this run makes is left whole"


def test_a_long_summary_is_cut_to_fit_one_comment(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`push` hands on a summary of at most 30,000 characters as JSON, and `comment` cuts a longer one
    all the same. This one is written as itself and not as escapes, so that it fits in one string of a
    step's environment."""
    shaped = report(summary="\U0001f5fa" * 20_000)
    given = pushed(REPORT=json.dumps(shaped, ensure_ascii=False))
    status, body, printed = post(poster, monkeypatch, capsys, given)
    assert status == 0, printed
    assert "[The answer was cut here to fit in one comment.]" in body
    assert LINK in body


def test_a_credentials_shape_in_the_body_is_withheld(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shaped = report(summary="key ghp_" + "a" * 36)
    status, body, _ = post(poster, monkeypatch, capsys, pushed(REPORT=json.dumps(shaped)))
    assert status == 1
    assert "aaaaaaaa" not in body
    assert "withheld" in body


def test_a_gh_that_fails_fails_the_run_and_the_label_is_still_asked_to_go(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FAKE_GH_FAIL", "POST")
    status, _, _ = post(poster, monkeypatch, capsys, pushed())
    assert status == 1


# --- comment: whether the work was simplified and reviewed, and the agent's account of the review ----

SIMPLIFIED = "The work was simplified: the session's log shows a run of `/simplify`."
NOT_SIMPLIFIED = "The work wasn't simplified: the session's log shows no run of `/simplify`."
REVIEWED = "The work was reviewed: the session's log shows a run of `/code-review`."
NOT_REVIEWED = "The work wasn't reviewed: the session's log shows no run of `/code-review`."
ACCOUNT = "The agent's own account of the review follows. Nothing has checked it."


@pytest.mark.parametrize(
    ("ran", "said"),
    [
        pytest.param(BOTH, [SIMPLIFIED, REVIEWED], id="both"),
        pytest.param('["simplify"]', [SIMPLIFIED, NOT_REVIEWED], id="simplify alone"),
        pytest.param('["code-review"]', [NOT_SIMPLIFIED, REVIEWED], id="code-review alone"),
        pytest.param("[]", [NOT_SIMPLIFIED, NOT_REVIEWED], id="neither"),
    ],
)
@pytest.mark.parametrize("outcome", ["fixed", "unfinished", "stopped"])
def test_pushed_work_says_from_the_log_whether_it_was_simplified_and_reviewed(
    poster: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ran: str,
    said: list[str],
    outcome: str,
) -> None:
    """The agent's own words claim both, and are quoted. The script's lines say what the log holds."""
    claimed = {**report(outcome if outcome != "stopped" else "fixed"), "outcome": outcome}
    if outcome != "stopped":
        claimed |= {"summary": "Simplified and reviewed.", "review": "The review raised nothing."}
    ended = "limit" if outcome == "stopped" else "reported"
    settings = pushed(outcome, ended, SKILLS_RUN=ran, REPORT=json.dumps(claimed))
    status, body, printed = post(poster, monkeypatch, capsys, settings)
    assert status == 0, printed
    unquoted = [line for line in body.splitlines() if not line.startswith(">")]
    assert " ".join(said) in unquoted
    for line in (SIMPLIFIED, NOT_SIMPLIFIED, REVIEWED, NOT_REVIEWED):
        assert (line in body) is (line in said), line


@pytest.mark.parametrize("outcome", ["cannot_reproduce", "needs_answer"])
def test_a_comment_on_work_not_pushed_says_nothing_of_the_skills(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], outcome: str
) -> None:
    settings = {
        "FIX_RESULT": "success",
        "PUSH_RESULT": "success",
        "PUSHED": "no",
        "ENDED": "reported",
        "FETCHED": NO_FETCH,
        "REPORT": json.dumps(report(outcome)),
        "SKILLS_RUN": "[]",
    }
    status, body, printed = post(poster, monkeypatch, capsys, settings)
    assert status == 0, printed
    assert "/simplify" not in body
    assert "/code-review" not in body


@pytest.mark.parametrize(
    "ran",
    [
        pytest.param("", id="not said"),
        pytest.param("not json", id="not JSON"),
        pytest.param('["dataviz"]', id="another skill"),
        pytest.param('["code-review","simplify"]', id="out of order"),
        pytest.param('["simplify","simplify"]', id="a skill twice"),
        pytest.param('"simplify"', id="text"),
    ],
)
def test_pushed_work_whose_skills_arent_said_as_push_says_them_cant_be_described(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], ran: str
) -> None:
    status, body, _ = post(poster, monkeypatch, capsys, pushed(SKILLS_RUN=ran))
    assert status == 1
    assert "couldn't be described" in body


def test_the_account_of_the_review_is_quoted_under_its_own_line_after_the_summary(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body = body_of(
        poster,
        monkeypatch,
        capsys,
        "Line one.",
        review="It raised two.\n\nSee [x](https://e.example) @someone",
    )
    assert status == 0
    assert (
        "The agent's own words follow. Nothing has checked them.\n\n> Line one.\n\n"
        f"{ACCOUNT}\n\n> It raised two.\n>\n> See \\[x\\](https:{ZW}//e.example) @{ZW}someone"
    ) in body
    assert body.index(ACCOUNT) < body.index("The test it wrote first")


def test_an_empty_account_of_the_review_gives_no_line_for_it(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, "Line one.", review="")
    assert status == 0
    assert ACCOUNT not in body


def test_an_account_of_the_review_with_no_summary_is_still_given(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(
        poster,
        monkeypatch,
        capsys,
        pushed(REPORT=json.dumps(report(summary="", review="It raised nothing."))),
    )
    assert status == 0, printed
    assert f"{ACCOUNT}\n\n> It raised nothing." in body
    assert "The agent's own words follow" not in body


def test_a_credentials_shape_in_the_account_of_the_review_is_withheld(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, "Done.", review="key ghp_" + "a" * 36)
    assert status == 1
    assert "aaaaaaaa" not in body
    assert "withheld" in body


@pytest.mark.parametrize(
    ("summary", "review", "cut"),
    [
        pytest.param("a" * 50_000, "b" * 50_000, ["summary", "review"], id="both long"),
        pytest.param("a" * 500, "b" * 70_000, ["review"], id="a short summary leaves the rest to the review"),
        pytest.param(
            "a" * 70_000, "b" * 500, ["summary"], id="a short review leaves the rest to the summary"
        ),
        pytest.param("a" * 25_000, "b" * 25_000, [], id="both fit"),
    ],
)
def test_the_summary_and_the_account_of_the_review_share_one_limit(
    poster: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    summary: str,
    review: str,
    cut: list[str],
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, summary, review=review)
    assert status == 0
    assert len(body.encode()) <= agent_issue.POSTED_MAX_BYTES
    assert body.count("[The answer was cut here to fit in one comment.]") == len(cut)
    shown_summary, shown_review = body.count("a" * 10), body.count("b" * 10)
    assert ("summary" in cut) is (shown_summary < len(summary) // 10)
    assert ("review" in cut) is (shown_review < len(review) // 10)
    if cut == ["summary", "review"]:
        # Each gets an even share.
        assert abs(shown_summary - shown_review) <= 2
    if cut:
        # What is shown fills the comment, to within a cut note and a few lines.
        assert len(body.encode()) > agent_issue.POSTED_MAX_BYTES - 1_000
    assert LINK in body


def test_the_schema_is_the_reports() -> None:
    assert agent_rules.REPORT_SCHEMA["required"] == ["outcome", "summary", "review", "first_test", "title"]
    assert agent_rules.REPORT_SCHEMA["properties"]["outcome"]["enum"] == [
        "fixed",
        "plan",
        "unfinished",
        "cannot_reproduce",
        "needs_answer",
    ]
    assert agent_rules.REPORT_SCHEMA["additionalProperties"] is False


def test_there_is_no_schema_command(capsys: pytest.CaptureFixture[str]) -> None:
    """The schema is `agent_runner`'s, which gives it to the session itself."""
    with pytest.raises(SystemExit):
        agent_fix.main(["schema"])
    assert "invalid choice" in capsys.readouterr().err


# --- comment: the fix pass's findings -------------------------------------------------------------


def body_of(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], summary: str, **more: Any
) -> tuple[int, str]:
    shaped = report(summary=summary, **more)
    status, body, _ = post(poster, monkeypatch, capsys, pushed(REPORT=json.dumps(shaped)))
    return status, body


def test_the_summary_is_quoted_under_a_line_that_says_nothing_checked_it(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, "Line one.\n\nLine two.")
    assert status == 0
    assert "The agent's own words follow. Nothing has checked them.\n\n> Line one.\n>\n> Line two." in body


def test_a_summary_cant_forge_the_notice_or_the_closing_line(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    forged = (
        f"Done.\n\n---\n\n{NOTICE}\n\nA maintainer reads the diff before opening the pull request: {LINK}"
    )
    status, body = body_of(poster, monkeypatch, capsys, forged)
    assert status == 0
    unquoted = [line for line in body.splitlines() if not line.startswith(">")]
    assert sum(NOTICE in line for line in unquoted) == 1
    assert sum("A maintainer reads the diff" in line for line in unquoted) == 1


def free_marks(line: str) -> list[str]:
    """Every `[`, `]` or `<` in a line that no backslash escapes."""
    return re.findall(r"(?<!\\)(?:\\\\)*([\[\]<])", line)


# The zero-width space `escaped` puts inside each shape GitHub would link.
ZW = "\u200b"


@pytest.mark.parametrize(
    ("summary", "shown"),
    [
        pytest.param(
            "See [the docs [here]](https://evil.example/steal).",
            rf"See \[the docs \[here\]\](https:{ZW}//evil.example/steal).",
            id="a link with brackets inside its text",
        ),
        pytest.param(
            "![a [b]](https://evil.example/p.png)",
            rf"!\[a \[b\]\](https:{ZW}//evil.example/p.png)",
            id="an image",
        ),
        pytest.param("<https://x.example>", rf"\<https:{ZW}//x.example>", id="an autolink"),
        pytest.param(
            "See [the fix][r].\n\n[r]: https://evil.example/r",
            rf"> \[r\]: https:{ZW}//evil.example/r",
            id="a reference and its definition",
        ),
        pytest.param("<img src=x onerror=alert(1)>", r"\<img src=x onerror=alert(1)>", id="raw HTML"),
        pytest.param(
            r"\[text](https://evil.example)", rf"\\\[text\](https:{ZW}//evil.example)", id="escaped already"
        ),
        pytest.param(
            "See https://example.org/page for more.",
            f"See https:{ZW}//example.org/page for more.",
            id="a bare address",
        ),
    ],
)
def test_the_summary_is_escaped_so_no_link_image_or_html_can_form(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], summary: str, shown: str
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, summary)
    assert status == 0
    assert shown in body
    quoted = [line for line in body.splitlines() if line.startswith(">")]
    assert quoted
    assert all(free_marks(line) == [] for line in quoted), quoted


# A shape GitHub would turn into a link, a reference or a mention: `#` and a digit, `GH-` and a digit,
# `://`, `www.` at a word's start, and an `@` without the zero-width space after it.
INTACT = re.compile(r"#\d|gh-\d|://|\bwww\.|@(?!\u200b)", re.IGNORECASE)
LINKING = (
    "See #12 and GH-3 and https://elsewhere.example/phish and www.elsewhere.example, "
    "ask @someone or write to name@host.example, gh-4 and WWW.Other.example and a@b."
)


def test_escaping_leaves_no_shape_that_links_refers_or_mentions() -> None:
    assert len(INTACT.findall(LINKING)) == 9
    shown = agent_words.escaped(LINKING)
    assert INTACT.search(shown) is None, shown
    assert shown.replace(ZW, "") == LINKING


@pytest.mark.parametrize("before", ["_", "*", "~", "(", " ", "see_"])
def test_escaping_breaks_www_after_anything_but_a_letter_or_a_digit(before: str) -> None:
    """GitHub makes a link of `www.` after an underscore, an asterisk, a tilde or a bracket as well."""
    shown = agent_words.escaped(f"{before}www.elsewhere.example")
    assert f"www{ZW}." in shown, shown
    assert agent_words.escaped("awww.example") == "awww.example"


def test_the_summary_in_the_comment_links_and_refers_to_nothing(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, LINKING)
    assert status == 0
    quoted = [line for line in body.splitlines() if line.startswith(">")]
    assert quoted
    assert all(INTACT.search(line) is None for line in quoted), quoted


def test_an_ordinary_summary_is_shown_as_it_was_given_but_for_the_escapes(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = (
        "Changed frontend/src/map.ts so tests/test_x.py::test_name passes. "
        "Step 2 of 3 [the plan] took 40 seconds."
    )
    assert agent_words.escaped(summary) == summary.replace("[", "\\[").replace("]", "\\]")
    status, body = body_of(poster, monkeypatch, capsys, summary)
    assert status == 0
    assert "> " + summary.replace("[", "\\[").replace("]", "\\]") in body


def test_a_refusal_links_and_refers_to_nothing(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = {"FIX_RESULT": "success", "PUSH_RESULT": "success", "REFUSED": LINKING}
    status, body, _ = post(poster, monkeypatch, capsys, settings)
    assert status == 1
    assert "and refused: See #" in body
    assert INTACT.search(body) is None, body


def test_a_key_split_by_markdown_in_the_summary_is_withheld(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, "sk-ant-api03-AB**CD**" + "E" * 30)
    assert status == 1
    assert "EEEEEEEE" not in body
    assert "withheld" in body


def test_the_first_test_is_defused_and_shown_as_code(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body = body_of(poster, monkeypatch, capsys, "Done.", first_test="tests/a.py::`x` @someone")
    assert status == 0
    assert "@someone" not in body
    assert "The test it wrote first: `tests/a.py::x @\u200bsomeone`" in body


def test_unfinished_work_with_no_handoff_doesnt_claim_one(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed("unfinished", HANDOFF="no"))
    assert status == 0, printed
    assert f"No handoff is at `{HANDOFF}`" in body
    assert "Its notes for the next run" not in body


def test_a_fix_job_that_failed_before_the_agent_started_says_so(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = {"FIX_RESULT": "failure", "PUSH_RESULT": "success", "PUSHED": "no", "STARTED": "no"}
    status, body, printed = post(poster, monkeypatch, capsys, settings)
    assert status == 0, printed
    assert "The fix job failed before the agent started." in body
    assert "committed nothing" not in body


def test_a_run_cancelled_or_dropped_while_it_waited_says_to_add_the_label_again(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(
        poster, monkeypatch, capsys, {"FIX_RESULT": "cancelled", "PUSH_RESULT": "skipped"}
    )
    assert status == 0, printed
    assert "This run was cancelled." in body
    assert "dropped" not in body
    assert "add the label `agent:fix` again" in body


def test_both_jobs_succeeding_with_nothing_handed_over_turns_the_run_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, _ = post(poster, monkeypatch, capsys, {"FIX_RESULT": "success", "PUSH_RESULT": "success"})
    assert status == 1
    assert "Nothing was pushed" in body


# --- the correctness review's findings ------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "rule"),
    [
        pytest.param("Thanks @someone", "an @", id="a mention"),
        pytest.param("Use @pytest.mark.parametrize", "an @", id="a decorator"),
        pytest.param("Add @dataclass", "an @", id="dataclass"),
        pytest.param("Bump @types/node", "an @", id="a scoped package"),
        pytest.param("Write to name@host.example", "an @", id="an email address"),
        pytest.param(
            "Fix it\n\nCo-authored-by: Jane Doe <12345+janedoe@users.noreply.github.com>",
            "an @",
            id="a co-author on GitHub's noreply address",
        ),
        pytest.param(
            "Fix it\n\nCo-Authored-By: Claude <noreply@anthropic.com>", "an @", id="Claude Code's trailer"
        ),
        pytest.param("Like someone/repo@0123456789abcdef", "an @", id="a commit in another repository"),
        pytest.param("Fixes #12", "by number", id="a number"),
        pytest.param("Fixes #12.", "by number", id="a number at a sentence's end"),
        pytest.param("Fixes GH-12", "GH-", id="GH-"),
        pytest.param("Fixes gh-12", "GH-", id="gh-"),
        pytest.param("See https://github.com/other/repo", "github.com", id="an address on github.com"),
        pytest.param("See https://elsewhere.example/x", "://", id="an address elsewhere"),
        pytest.param("See www.example.org", "www.", id="www."),
        pytest.param("See (WWW.example.org)", "www.", id="WWW. after a bracket"),
        pytest.param("See _www.example.org_", "www.", id="www. after an underscore"),
        pytest.param("Use the_www.example helper", "www.", id="www. inside a name with an underscore"),
        pytest.param("See *www.example.org*", "www.", id="www. after an asterisk"),
        pytest.param("See GitHub.com/someone", "github.com", id="github.com in another case"),
        pytest.param("Darken the outline to #343942", "by number", id="a colour in digits alone"),
        pytest.param("Use #000 for the text", "by number", id="a short colour in digits alone"),
    ],
)
def test_a_commit_message_that_would_notify_or_link_says_which_rule_it_broke(message: str, rule: str) -> None:
    reason = agent_fix.notifying(message)
    assert reason is not None
    assert rule in reason
    assert message not in reason


@pytest.mark.parametrize(
    "message",
    [
        "Set the border to #1f2937",
        "Make the map wait for its style",
        "Stop high-5 from parsing",
        "Keep GH-12a as it was",
        "Darken the outline to the colour 343942",
        "Make tests/test_x.py::test_name pass",
        "Rename awww.py",
    ],
)
def test_an_ordinary_commit_message_passes(message: str) -> None:
    assert agent_fix.notifying(message) is None


def test_a_credentials_shape_in_an_older_commit_alone_is_withheld(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every commit's patch is read, not only the newest or the oldest."""

    def change(work: Path) -> None:
        commit(work, {"notes.txt": "token ghp_" + "a" * 36 + "\n"})
        commit(work, {"frontend/src/map.ts": "export const map = 2;\n"})

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {"withheld": "github-token"}


def test_a_credentials_shape_in_a_file_git_takes_for_binary_is_withheld(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file with a NUL in it is binary to git, whose diff would say only that it differs."""

    def change(work: Path) -> None:
        commit(work, {"notes.dat": "a\x00b\ntoken ghp_" + "a" * 36 + "\n"})

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {"withheld": "github-token"}


# A credential's shape that `main` already holds, as two tracked test files do.
KEY_LINE = "token = 'ghp_" + "a" * 36 + "'\n"


def main_holds_a_key(desk: Desk) -> None:
    seed = desk.root / "seed"
    commit(seed, {"tests/test_keys.py": "one = 1\n" + KEY_LINE + "two = 2\n"}, "Add a test of keys")
    git(seed, "push", "-q", str(desk.origin), "main")


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param("one = 1\n" + KEY_LINE + "two = 3\n", id="the line beside it"),
        pytest.param("one = 1\ntwo = 2\n", id="the line itself, removed"),
    ],
)
def test_a_commit_that_changes_lines_near_a_key_already_on_main_is_pushed(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], lines: str
) -> None:
    """Only what a commit adds is read, not the lines around it or the lines it takes away."""
    main_holds_a_key(desk)

    def change(work: Path) -> None:
        commit(work, {"tests/test_keys.py": lines}, "Change a test of keys")

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert outputs["pushed"] == "yes", outputs


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param("one = 1\n" + KEY_LINE + KEY_LINE.replace("a", "b") + "two = 2\n", id="beside one"),
        pytest.param(KEY_LINE.replace("a", "b"), id="in place of one"),
    ],
)
def test_a_commit_that_adds_a_key_near_one_already_on_main_is_withheld(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], lines: str
) -> None:
    main_holds_a_key(desk)

    def change(work: Path) -> None:
        commit(work, {"tests/test_keys.py": lines}, "Change a test of keys")

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {"withheld": "github-token"}


@pytest.mark.parametrize("removed", [False, True], ids=["added", "removed"])
def test_a_credentials_shape_in_a_path_is_withheld_because_the_paths_are_read_with_the_lines(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], removed: bool
) -> None:
    """A path is printable ASCII, which `forbidden_path` lets through, so it is the tripwire that reads
    it. A commit that removes such a path is withheld too: the path is one the commit touches."""
    named = "notes/ghp_" + "a" * 36 + ".txt"
    if removed:
        seed = desk.root / "seed"
        commit(seed, {named: "x\n"}, "A note")
        git(seed, "push", "-q", str(desk.origin), "main")

    def change(work: Path) -> None:
        commit(work, {named: None} if removed else {named: "x\n"}, "A note")

    status, outputs, printed = work_and_push(desk, monkeypatch, capsys, change)
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {"withheld": "github-token"}


@pytest.mark.parametrize(("fix_result", "red"), [("success", True), ("failure", False)])
def test_a_fix_job_that_failed_before_the_agent_started_is_red_only_if_the_job_said_success(
    monkeypatch: pytest.MonkeyPatch, fix_result: str, red: bool
) -> None:
    for name in agent_words.COMMENT_INPUTS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KIND", "fix")
    monkeypatch.setenv("FIX_RESULT", fix_result)
    monkeypatch.setenv("PUSHED", "no")
    monkeypatch.setenv("STARTED", "no")
    body, shown_red = agent_words.comment_body(NUMBER, "example/site")
    assert "The fix job failed before the agent started." in body
    assert shown_red is red


@pytest.mark.parametrize(
    ("note", "ended"), [("limit", "limit"), (None, "limit"), ("returned", "error"), ("fault", "error")]
)
def test_a_session_that_ended_with_no_report_and_no_commits_pushes_nothing_and_says_so(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    note: str | None,
    ended: str,
) -> None:
    status, outputs, printed = work_and_push(
        desk, monkeypatch, capsys, lambda work: None, messages=session(), note=note
    )
    assert status == 0, printed
    assert_nothing_pushed(desk)
    assert outputs == {
        "pushed": "no",
        "report": json.dumps(
            {"outcome": "stopped", "summary": "", "review": "", "first_test": "", "title": ""},
            separators=(",", ":"),
        ),
        "ended": ended,
        "skills_run": "[]",
        "past_deadline": "no",
        "fetched": "null",
    }


STOPPED_REPORT = json.dumps(
    {"outcome": "stopped", "summary": "", "review": "", "first_test": "", "title": ""}
)


def test_the_comment_on_a_session_that_ended_in_an_error_with_no_commits_says_so_and_is_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = {
        "FIX_RESULT": "success",
        "PUSH_RESULT": "success",
        "PUSHED": "no",
        "ENDED": "error",
        "FETCHED": NO_FETCH,
        "REPORT": STOPPED_REPORT,
    }
    status, body, _ = post(poster, monkeypatch, capsys, settings)
    assert status == 1
    assert "The agent's session ended without a report" in body
    assert "Nothing was pushed" in body
    assert "refused" not in body
    assert "couldn't be described" not in body


def test_the_comment_on_a_session_that_reached_the_time_limit_with_no_commits_says_so_and_isnt_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = {
        "FIX_RESULT": "failure",
        "PUSH_RESULT": "success",
        "PUSHED": "no",
        "ENDED": "limit",
        "FETCHED": NO_FETCH,
        "REPORT": STOPPED_REPORT,
    }
    status, body, printed = post(poster, monkeypatch, capsys, settings)
    assert status == 0, printed
    assert "The agent's session reached the run's time limit before the agent gave its report" in body
    assert "the agent committed nothing" in body
    assert "Nothing was pushed" in body
    assert "error" not in body
    assert "couldn't be described" not in body


@pytest.mark.parametrize(
    ("pushed_", "outcome", "ended"),
    [
        *(
            pytest.param(was, "stopped", ended, id=f"stopped, {ended or 'nothing'}, pushed {was}")
            for was in ("yes", "no")
            for ended in ("reported", "", "timeout")
        ),
        *(
            pytest.param(was, outcome, ended, id=f"{outcome}, {ended or 'nothing'}")
            for was, outcome in (("yes", "fixed"), ("yes", "unfinished"), ("no", "needs_answer"))
            for ended in ("limit", "error", "")
        ),
    ],
)
def test_an_ending_that_doesnt_go_with_the_report_cant_be_described(
    poster: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pushed_: str,
    outcome: str,
    ended: str,
) -> None:
    settings = pushed(outcome, ended, PUSHED=pushed_)
    status, body, _ = post(poster, monkeypatch, capsys, settings)
    assert status == 1
    assert "couldn't be described" in body


def test_push_without_a_repository_ends_as_a_refusal(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("GH_REPO")
    status, _, err = run(monkeypatch, capsys, ["push"])
    assert status == 1, err
    assert set(desk.outputs()) == {"refused"}
