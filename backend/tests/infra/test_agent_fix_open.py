"""`infra/agent_fix.py open`, the title in the agent's report, the pull request's body, and the comment
that names the pull request.

`open` runs `gh` by its full path, `agent_fix.GH`, through `agent_sandbox.start`. The tests put the
stand-in `gh` of `gh_stand_in.py` at that path, and wrap `start` so that any program but that one fails
the test. The stand-in answers from files and settings the test writes, and records each call and what
it was sent on standard input.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.infra.agent_fix_support import (
    BRANCH,
    NUMBER,
    agent_fix,
    gh_fixture,
    issue_event,
    outputs_at,
    report,
)
from tests.infra.agent_runner_support import (
    agent_issue,
    agent_rules,
    agent_sandbox,
    agent_words,
)
from tests.infra.gh_stand_in import Gh
from tests.infra.test_agent_fix_comment import BOTH as BOTH_SAID
from tests.infra.test_agent_fix_comment import LINK, REVIEWED, SIMPLIFIED, post, pushed

# Characters written by their code points, so no formatter turns them into what they look like.
ZW = chr(0x200B)
LINE_SEPARATOR = chr(0x2028)
FULLWIDTH_HASH = chr(0xFF03)
FULLWIDTH_AT = chr(0xFF20)
FULLWIDTH_STOP = chr(0xFF0E)
FALLBACK = f"Work on issue {NUMBER}"
# What `push` hands on for a run that fetched nothing, as it is said and as it is read.
NO_FETCH = '{"fetches":0,"hosts":[],"more":0}'
NO_FETCHED = {"fetches": 0, "hosts": [], "more": 0}

# --- the title, as `push` shapes it ---------------------------------------------------------------


def test_the_schema_asks_for_a_title_and_the_prompt_says_what_it_is() -> None:
    schema = agent_rules.REPORT_SCHEMA
    assert schema["required"] == ["outcome", "summary", "review", "first_test", "title"]
    assert schema["properties"]["title"]["type"] == "string"
    prompt = " ".join(agent_rules.PROMPT.split())
    assert "- title:" in prompt
    for words in ("under 70 characters", "British English", "no issue number", "empty"):
        assert words in prompt, words


def test_push_keeps_the_title_on_one_line_cut_to_a_hundred_characters() -> None:
    given = "Make the map\nwait" + LINE_SEPARATOR + "for its style" + ZW + " " + "x" * 300
    title = agent_fix.shaped_report(report(title=given))["title"]
    assert title.startswith("Make the map wait for its style ")
    assert len(title) == agent_fix.TITLE_MAX == 100
    assert "\n" not in title
    assert ZW not in title


@pytest.mark.parametrize("outcome", ["fixed", "unfinished", "cannot_reproduce", "needs_answer"])
def test_push_shapes_the_title_the_same_for_every_outcome_and_falls_back_for_none(outcome: str) -> None:
    """`push` cleans and cuts. Only `open` knows the fallback, and only finished work reaches it."""
    assert agent_fix.shaped_report(report(outcome, title=" A  title\n"))["title"] == "A title"
    assert agent_fix.shaped_report(report(outcome, title="Thanks @someone"))["title"] == "Thanks @someone"
    assert agent_fix.shaped_report(report(outcome, title=""))["title"] == ""


def test_a_credentials_shape_in_the_title_withholds_the_work() -> None:
    with pytest.raises(agent_fix.WithheldError) as withheld:
        agent_fix.shaped_report(report(title="Use ghp_" + "a" * 36))
    assert str(withheld.value) == "github-token"


def test_a_credentials_shape_that_cleaning_joins_in_the_title_withholds_the_work() -> None:
    halves = "ghp_" + "a" * 18 + "<!<!-- -->-- x -->" + "a" * 18
    with pytest.raises(agent_fix.WithheldError):
        agent_fix.shaped_report(report(title=halves))


@pytest.mark.parametrize("title", [7, None, ["a"]])
def test_a_title_that_isnt_text_is_off_the_schema(title: Any) -> None:
    assert agent_fix.checked_report(report(title=title)) is None


def test_a_report_without_a_title_is_off_the_schema() -> None:
    without = {key: value for key, value in report().items() if key != "title"}
    assert agent_fix.checked_report(without) is None


def test_a_stopped_session_has_an_empty_title() -> None:
    assert agent_fix.shaped_report(None) == {
        "outcome": "stopped",
        "summary": "",
        "review": "",
        "first_test": "",
        "title": "",
    }


# --- the title, as `open` sends it ----------------------------------------------------------------


def test_a_title_passes_as_it_was_given() -> None:
    assert (
        agent_fix.titled("Make the map wait for its style", NUMBER, "fix")
        == "Make the map wait for its style"
    )


@pytest.mark.parametrize(
    "title",
    [
        pytest.param("Thanks @someone", id="a mention"),
        pytest.param("Fix #12", id="a number"),
        pytest.param("Fix GH-12", id="GH-"),
        pytest.param("See github.com/other/repo", id="github.com"),
        pytest.param("See https://elsewhere.example", id="an address"),
        pytest.param("See www.example.org", id="www."),
        pytest.param("Darken the outline to #343942", id="a colour in digits alone"),
    ],
)
def test_a_title_holding_a_shape_a_commit_message_may_not_hold_is_replaced(title: str) -> None:
    assert agent_fix.notifying(title) is not None, "each case is one `NOTIFYING` refuses"
    assert agent_fix.titled(title, NUMBER, "fix") == FALLBACK


@pytest.mark.parametrize(
    "title",
    [
        pytest.param("Fix " + FULLWIDTH_HASH + "12", id="a fullwidth number sign"),
        pytest.param("Thanks " + FULLWIDTH_AT + "someone", id="a fullwidth at sign"),
        pytest.param("See github" + FULLWIDTH_STOP + "com/x", id="a fullwidth full stop"),
    ],
)
def test_a_title_that_notifies_once_normalised_is_replaced(title: str) -> None:
    assert agent_fix.notifying(title) is None, "the shape shows only in the NFKC form"
    assert agent_fix.titled(title, NUMBER, "fix") == FALLBACK


@pytest.mark.parametrize("title", ["", "   ", ZW + ZW, "<!-- a comment -->", "\n\n"])
def test_a_blank_title_is_replaced(title: str) -> None:
    assert agent_fix.titled(title, NUMBER, "fix") == FALLBACK


def test_a_title_cut_into_a_shape_falls_back() -> None:
    """`#12a` isn't a reference, but cut after its `1` it is one: the rule is read on what `push` kept."""
    given = "x" * 97 + " #12a"
    assert agent_fix.notifying(given) is None
    kept = agent_fix.shaped_report(report(title=given))["title"]
    assert agent_fix.titled(kept, NUMBER, "fix") == FALLBACK


# --- the pull request's body ----------------------------------------------------------------------

REPO = "example/site"
# The notice the body opens with, word for word.
PR_NOTICE = (
    "**An AI agent (Claude) wrote this change and this description, after a maintainer asked it to work "
    "on the issue it closes. It can be wrong. A maintainer reads it before it lands.**"
)


BOTH: list[str] = json.loads(BOTH_SAID)
OF_ITS_RUN = (
    "The rest of this description is of the run that opened this pull request. "
    "A later run says what it did in its comment on the issue."
)
SIMPLIFIED_AND_REVIEWED = f"{OF_ITS_RUN} {SIMPLIFIED} {REVIEWED}"


def body_of(ran: list[str] | None = None, **changes: Any) -> str:
    return agent_words.pull_request_body(
        NUMBER, REPO, report(**changes), BOTH if ran is None else ran, "fix", None, fetched=NO_FETCHED
    )


def unquoted(body: str) -> list[str]:
    return [line for line in body.splitlines() if not line.startswith(">")]


def test_the_body_opens_with_the_notice_closes_the_issue_and_quotes_the_summary() -> None:
    body = body_of(summary="Line one.\n\nLine two.")
    assert body.startswith(PR_NOTICE + "\n\n")
    assert f"\n\nCloses #{NUMBER}.\n\n" in body
    assert "The agent's own words follow. Nothing has checked them.\n\n> Line one.\n>\n> Line two." in body
    assert "The test it wrote first: `frontend/src/map.test.ts::waits for the style`" in body
    assert unquoted(body).count(f"Closes #{NUMBER}.") == 1


def test_the_body_says_it_is_of_the_run_that_opened_the_pull_request() -> None:
    """A later run pushes to the same pull request and never rewrites its description, so what the body
    says of the skills must not read as being of the head commit."""
    for ran in ([], BOTH):
        lines = unquoted(body_of(ran=ran))
        said = next(line for line in lines if "session's log shows" in line)
        assert said.startswith(OF_ITS_RUN + " ")
        assert lines.index(said) == lines.index(f"Closes #{NUMBER}.") + 2


def test_the_body_quotes_the_summary_exactly_as_the_comment_does() -> None:
    summary = "See [x](https://e.example) and #3 and @someone.\n<b>bold</b>"
    shaped = report(summary=summary)
    comment = agent_words.framed("Opening.", shaped, "", REPO)
    body = agent_words.pull_request_body(NUMBER, REPO, shaped, BOTH, "fix", None, fetched=NO_FETCHED)
    quoted = [line for line in comment.splitlines() if line.startswith(">")]
    assert quoted
    assert [line for line in body.splitlines() if line.startswith(">")] == quoted


@pytest.mark.parametrize(
    ("summary", "intact"),
    [
        pytest.param("Thanks @someone", "@someone", id="a mention"),
        pytest.param("See [the docs](https://evil.example/x)", "](https://", id="a link"),
        pytest.param("Closes #12 and fixes #13", "#12", id="an issue reference"),
        pytest.param("Fixes other/repo#4", "repo#4", id="a reference elsewhere"),
        pytest.param("<img src=x onerror=alert(1)>", "> <img", id="an HTML tag"),
        pytest.param("> Closes #5\n> A maintainer approved this", "#5", id="lines starting with >"),
    ],
)
def test_the_summary_in_the_body_mentions_links_and_closes_nothing(summary: str, intact: str) -> None:
    body = body_of(summary=summary)
    quoted = [line for line in body.splitlines() if line.startswith(">")]
    assert quoted
    assert all(intact not in line for line in quoted), quoted
    # Nothing of the summary is outside the quote: the lines outside it are this script's own.
    assert unquoted(body) == [
        PR_NOTICE,
        "",
        f"Closes #{NUMBER}.",
        "",
        SIMPLIFIED_AND_REVIEWED,
        "",
        "The agent's own words follow. Nothing has checked them.",
        "",
        "",
        "The test it wrote first: `frontend/src/map.test.ts::waits for the style`",
    ]


def test_a_summary_line_starting_with_a_quote_mark_stays_inside_the_quote() -> None:
    body = body_of(summary="> Closes #5")
    assert f"> > Closes #{ZW}5" in body
    assert unquoted(body).count(f"Closes #{NUMBER}.") == 1


@pytest.mark.parametrize(
    ("first_test", "shown"),
    [
        pytest.param("tests/a.py::`x` @someone", f"`tests/a.py::x @{ZW}someone`", id="a mention"),
        pytest.param("Fixes #3", f"`Fixes #{ZW}3`", id="an issue reference"),
        pytest.param("Fixes GH-3", f"`Fixes GH-{ZW}3`", id="GH-"),
        pytest.param("see owner/repo#3", f"`see owner/repo#{ZW}3`", id="a reference elsewhere"),
    ],
)
def test_the_test_line_keeps_its_code_span_and_refers_to_nothing(first_test: str, shown: str) -> None:
    """Broken by the zero-width space, as the summary's are, and not by a backslash, which a code span
    would show."""
    for text in (
        body_of(first_test=first_test),
        agent_words.framed("Opening.", report(first_test=first_test), "", REPO),
    ):
        assert f"The test it wrote first: {shown}" in text
        assert "\\" not in text.split("The test it wrote first: ", 1)[1]


def test_a_long_summary_is_cut_to_fit_and_the_note_says_a_description() -> None:
    body = body_of(summary="\U0001f5fa" * 40_000)
    assert len(body.encode()) <= agent_issue.POSTED_MAX_BYTES
    assert "[The agent's words were cut here to fit in one description.]" in body
    assert "to fit in one comment" not in body
    assert body.startswith(PR_NOTICE)
    assert body.rstrip().endswith("`frontend/src/map.test.ts::waits for the style`")


@pytest.mark.parametrize(
    ("ran", "said"),
    [
        pytest.param(BOTH, f"{SIMPLIFIED} {REVIEWED}", id="both"),
        pytest.param(
            [],
            "The work wasn't simplified: the session's log shows no run of `/simplify`. "
            "The work wasn't reviewed: the session's log shows no run of `/code-review`.",
            id="neither",
        ),
        pytest.param(
            ["simplify"],
            "The work was simplified: the session's log shows a run of `/simplify`. "
            "The work wasn't reviewed: the session's log shows no run of `/code-review`.",
            id="simplify alone",
        ),
    ],
)
def test_the_body_says_from_the_log_whether_the_work_was_simplified_and_reviewed(
    ran: list[str], said: str
) -> None:
    body = body_of(ran, summary="Simplified and reviewed.", review="It raised nothing.")
    assert f"Closes #{NUMBER}.\n\n{OF_ITS_RUN} {said}\n\n" in body
    assert unquoted(body).count(f"{OF_ITS_RUN} {said}") == 1


def test_the_body_quotes_the_account_of_the_review_as_the_comment_does() -> None:
    shaped = report(summary="Done.", review="See [x](https://e.example) and #3 and @someone.")
    comment = agent_words.framed("Opening.", shaped, "", REPO)
    body = agent_words.pull_request_body(NUMBER, REPO, shaped, BOTH, "fix", None, fetched=NO_FETCHED)
    account = "The agent's own account of the review follows. Nothing has checked it."
    assert f"{account}\n\n> See \\[x\\]" in body
    assert [line for line in body.splitlines() if line.startswith(">")] == [
        line for line in comment.splitlines() if line.startswith(">")
    ]
    assert unquoted(body).count(account) == 1


def test_a_long_summary_and_account_share_the_descriptions_limit() -> None:
    body = body_of(summary="a" * 50_000, review="b" * 50_000)
    assert len(body.encode()) <= agent_issue.POSTED_MAX_BYTES
    assert body.count("[The agent's words were cut here to fit in one description.]") == 2
    assert abs(body.count("a" * 10) - body.count("b" * 10)) <= 2
    assert body.rstrip().endswith("`frontend/src/map.test.ts::waits for the style`")


# --- open -----------------------------------------------------------------------------------------

MACHINE = "openantiquity-agent"
TOKEN = "a-token-of-the-machine-account"
LIST = f"repos/{REPO}/pulls?state=open&head=example:{BRANCH}&per_page=100&page=1"
CREATE = ["api", "--method", "POST", f"repos/{REPO}/pulls", "--input", "-"]


def pull(
    number: int = 80,
    ref: str = BRANCH,
    repo: str = REPO,
    author: str = MACHINE,
    base: str = "main",
    **more: Any,
) -> dict[str, Any]:
    return {
        "number": number,
        "html_url": f"https://github.com/{REPO}/pull/{number}",
        "state": "open",
        "user": {"login": author},
        "head": {"ref": ref, "repo": {"full_name": repo}},
        "base": {"ref": base},
        **more,
    }


def permission(level: str = "write", login: str = MACHINE, kind: str = "User", **more: Any) -> dict[str, Any]:
    return {"permission": level, "role_name": level, "user": {"login": login, "type": kind}, **more}


@pytest.fixture
def opener(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Gh:
    """The stand-in `gh` at the full path `open` runs, and the step's environment, with nothing open."""
    stand_in = gh_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(agent_fix, "GH", str(stand_in.bin / "gh"))
    real_start = agent_sandbox.start

    def start(argv: list[str], cwd: str | None = None) -> Any:
        assert argv[0] == agent_fix.GH, f"open started something other than gh by its full path: {argv}"
        return real_start(argv, cwd=cwd)

    monkeypatch.setattr(agent_sandbox, "start", start)
    event = tmp_path / "event.json"
    event.write_text(json.dumps(issue_event()))
    (stand_in.folder / "pulls.json").write_text("[]")
    for name, value in {
        "GITHUB_EVENT_PATH": str(event),
        "GITHUB_OUTPUT": str(stand_in.folder / "github_output"),
        "GH_REPO": REPO,
        "GH_TOKEN": TOKEN,
        "KIND": "fix",
        "PUSHED": "yes",
        "BRANCH": BRANCH,
        "REPORT": json.dumps(agent_fix.shaped_report(report())),
        "SKILLS_RUN": json.dumps(BOTH),
        "FETCHED": NO_FETCH,
        "FAKE_GH_USER": json.dumps({"login": MACHINE, "type": "User"}),
        "FAKE_GH_PERMISSION": json.dumps(permission()),
        "FAKE_GH_PULLS": str(stand_in.folder / "pulls.json"),
        "FAKE_GH_PULLS_AFTER": str(stand_in.folder / "after.json"),
        "FAKE_GH_CREATED": json.dumps(pull()),
    }.items():
        monkeypatch.setenv(name, value)
    return stand_in


def open_run(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], **env: str
) -> tuple[int, dict[str, str], str]:
    """Run `open`, and give its status, its outputs and what it printed."""
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    status = agent_fix.main(["open"])
    printed = capsys.readouterr()
    said = printed.out + printed.err
    assert TOKEN not in said, "the token is never printed"
    assert "uthorization" not in said, "no header is printed"
    return status, outputs_at(opener.folder / "github_output"), said


def pulls_are(opener: Gh, entries: list[Any], after: list[Any] | None = None) -> None:
    """The open pull requests GitHub lists, and those it lists once a pull request has been asked for."""
    (opener.folder / "pulls.json").write_text(json.dumps(entries))
    if after is not None:
        (opener.folder / "after.json").write_text(json.dumps(after))


def created(opener: Gh) -> list[dict[str, Any]]:
    return [call for call in opener.calls() if "POST" in call["args"]]


def test_with_no_token_it_reads_nothing_says_so_and_succeeds(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Not the event, not the repository: a run without the token can't differ from before."""
    for name in ("GH_TOKEN", "GITHUB_EVENT_PATH", "GH_REPO", "REPORT"):
        monkeypatch.delenv(name)
    status, outputs, said = open_run(opener, monkeypatch, capsys)
    assert status == 0, said
    assert outputs == {"state": "none"}
    assert "No token" in said
    assert opener.calls() == []


def test_an_empty_token_is_no_token(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, _ = open_run(opener, monkeypatch, capsys, GH_TOKEN="")
    assert status == 0
    assert outputs == {"state": "none"}
    assert opener.calls() == []


def test_it_opens_the_pull_request_as_the_token_asking_who_it_is_first(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, said = open_run(opener, monkeypatch, capsys)
    assert status == 0, said
    assert outputs == {"number": "80", "state": "opened"}
    calls = opener.calls()
    assert [call["args"] for call in calls] == [
        ["api", "user"],
        ["api", f"repos/{REPO}/collaborators/{MACHINE}/permission"],
        ["api", LIST],
        CREATE,
    ]
    assert [call["sent"] for call in calls[:3]] == [None, None, None]
    sent = json.loads(calls[3]["sent"])
    assert sent == {
        "title": "Make the map wait for its style",
        "head": BRANCH,
        "base": "main",
        "body": agent_words.pull_request_body(
            NUMBER, REPO, agent_fix.shaped_report(report()), BOTH, "fix", None, fetched=NO_FETCHED
        ),
        "draft": False,
    }
    # Nothing of the report is in any argument.
    assert all("map" not in arg for call in calls for arg in call["args"])


@pytest.mark.parametrize("title", ["Thanks @someone", "", "Fix " + FULLWIDTH_HASH + "12"])
def test_open_sends_the_fallback_for_a_title_that_notifies_or_is_blank(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], title: str
) -> None:
    given = {**agent_fix.shaped_report(report()), "title": title}
    status, _, said = open_run(opener, monkeypatch, capsys, REPORT=json.dumps(given))
    assert status == 0, said
    [made] = created(opener)
    assert json.loads(made["sent"])["title"] == FALLBACK


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(permission("admin"), id="admin"),
        pytest.param({**permission("write"), "role_name": "admin"}, id="an admin's role name"),
    ],
)
def test_a_token_with_the_admin_role_opens_nothing_and_fails(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: dict[str, Any]
) -> None:
    status, outputs, said = open_run(opener, monkeypatch, capsys, FAKE_GH_PERMISSION=json.dumps(answer))
    assert status == 1
    assert "has the admin role" in said
    assert created(opener) == []
    assert outputs == {}


@pytest.mark.parametrize(
    ("env", "why"),
    [
        pytest.param(
            {"FAKE_GH_PERMISSION": json.dumps(permission(login="someone-else"))},
            "isn't about",
            id="another login",
        ),
        pytest.param(
            {"FAKE_GH_PERMISSION": json.dumps(permission(kind="Bot"))}, "isn't about", id="not a person"
        ),
        pytest.param(
            {"FAKE_GH_PERMISSION": json.dumps({"permission": "write"})}, "isn't about", id="no user"
        ),
        pytest.param(
            {"FAKE_GH_PERMISSION": json.dumps(permission(level="owner"))},
            "role this script knows",
            id="a role it doesn't know",
        ),
        pytest.param(
            {"FAKE_GH_PERMISSION": json.dumps({**permission(), "permission": None})},
            "role this script knows",
            id="no role",
        ),
        pytest.param({"FAKE_GH_PERMISSION": "[]"}, "isn't about", id="not an object"),
        pytest.param({"FAKE_GH_PERMISSION": "not json"}, "isn't JSON", id="not JSON"),
        pytest.param(
            {"FAKE_GH_USER": json.dumps({"login": "x y", "type": "User"})},
            "whose the token is",
            id="a login that isn't one",
        ),
        pytest.param(
            {"FAKE_GH_USER": json.dumps({"login": MACHINE, "type": "Bot"})},
            "isn't a person's",
            id="the token isn't a user's",
        ),
        pytest.param({"FAKE_GH_USER": "{}"}, "whose the token is", id="the token's user can't be read"),
        pytest.param({"FAKE_GH_FAIL": "user"}, "HTTP 401", id="who the token is fails"),
        pytest.param({"FAKE_GH_FAIL": "permission"}, "HTTP 403", id="the role fails"),
    ],
)
def test_any_doubt_about_who_the_token_is_opens_nothing_and_fails(
    opener: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    env: dict[str, str],
    why: str,
) -> None:
    status, outputs, said = open_run(opener, monkeypatch, capsys, **env)
    assert status == 1, said
    assert why in said
    assert created(opener) == []
    assert outputs == {}


@pytest.mark.parametrize(
    ("entries", "number", "state"),
    [
        pytest.param([pull(81)], "81", "found", id="the run's own"),
        pytest.param([pull(81, author=MACHINE.upper())], "81", "found", id="a login differing only in case"),
        pytest.param([pull(81, author="the-owner")], "81", "other", id="one a maintainer opened"),
        pytest.param([pull(81, base="claude/issue-3")], "81", "other", id="one with another base"),
        pytest.param(
            [pull(84, author="the-owner"), pull(82, base="claude/x"), pull(83)],
            "83",
            "found",
            id="its own among others",
        ),
        pytest.param(
            [pull(84, author="the-owner"), pull(82, base="claude/x")],
            "82",
            "other",
            id="the lowest of others",
        ),
        pytest.param(
            [pull(91, ref="claude/issue-70"), pull(92, repo="a-fork/site")],
            "80",
            "opened",
            id="none of the branch's",
        ),
    ],
)
def test_an_open_pull_request_from_the_branch_is_given_and_its_owner_decides_the_state(
    opener: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    entries: list[Any],
    number: str,
    state: str,
) -> None:
    pulls_are(opener, entries)
    status, outputs, said = open_run(opener, monkeypatch, capsys)
    assert status == 0, said
    assert outputs == {"number": number, "state": state}
    assert len(created(opener)) == (1 if state == "opened" else 0)


def test_a_full_page_of_open_pull_requests_opens_nothing_and_fails(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list is filtered to the branch, so a full page means something this script doesn't expect."""
    pulls_are(opener, [pull(1000 + n, ref=f"claude/issue-{1000 + n}") for n in range(100)])
    status, outputs, said = open_run(opener, monkeypatch, capsys)
    assert status == 1
    assert created(opener) == []
    assert "fills a page" in said
    assert outputs == {}


@pytest.mark.parametrize(
    ("entry", "why"),
    [
        pytest.param({**pull(), "number": "80"}, "without a number", id="a number that isn't one"),
        pytest.param(
            {**pull(), "html_url": "https://evil.example/pull/80"},
            "isn't this repository's",
            id="an address elsewhere",
        ),
        pytest.param("a pull request", "isn't one", id="not an object"),
    ],
)
def test_an_open_pull_request_that_cant_be_read_opens_nothing_and_fails(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], entry: Any, why: str
) -> None:
    pulls_are(opener, [entry])
    status, outputs, said = open_run(opener, monkeypatch, capsys)
    assert status == 1
    assert why in said
    assert created(opener) == []
    assert outputs == {}


@pytest.mark.parametrize(
    "env",
    [
        pytest.param({"FAKE_GH_FAIL": "POST"}, id="the creation fails"),
        pytest.param({"FAKE_GH_CREATED": "not json"}, id="its answer isn't JSON"),
    ],
)
def test_after_a_failed_creation_the_runs_own_pull_request_found_on_a_second_look_was_opened_by_it(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], env: dict[str, str]
) -> None:
    """The first look found none of the run's own, and runs for one issue never overlap: GitHub made it
    for this run and the answer didn't arrive."""
    pulls_are(opener, [], after=[pull(85)])
    status, outputs, said = open_run(opener, monkeypatch, capsys, **env)
    assert status == 0, said
    assert outputs == {"number": "85", "state": "opened"}
    assert [call["args"] for call in opener.calls()][2:] == [["api", LIST], CREATE, ["api", LIST]]


@pytest.mark.parametrize(
    ("after", "env", "why"),
    [
        pytest.param([], {"FAKE_GH_FAIL": "POST"}, "HTTP 403", id="the creation fails and nothing is there"),
        pytest.param(
            [pull(85, author="the-owner")], {"FAKE_GH_FAIL": "POST"}, "HTTP 403", id="only another's is there"
        ),
        pytest.param(
            [],
            {"FAKE_GH_CREATED": json.dumps({"number": 80})},
            "isn't this repository's",
            id="an answer with no address",
        ),
        pytest.param(
            [],
            {"FAKE_GH_CREATED": json.dumps(pull(html_url=f"https://github.com/{REPO}/pull/81"))},
            "isn't this repository's",
            id="an address for another",
        ),
        pytest.param([], {"FAKE_GH_CREATED": "not json"}, "isn't JSON", id="an answer that isn't JSON"),
    ],
)
def test_a_creation_that_fails_with_nothing_of_the_runs_own_open_fails_the_job(
    opener: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    after: list[Any],
    env: dict[str, str],
    why: str,
) -> None:
    pulls_are(opener, [], after=after)
    status, outputs, said = open_run(opener, monkeypatch, capsys, **env)
    assert status == 1, said
    assert why in said
    assert outputs == {}
    assert [call["args"] for call in opener.calls()][2:] == [["api", LIST], CREATE, ["api", LIST]]


def test_a_list_that_fails_fails_the_job_before_anything_is_created(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, outputs, said = open_run(opener, monkeypatch, capsys, FAKE_GH_FAIL="pulls?")
    assert status == 1
    assert "HTTP 403" in said
    assert created(opener) == []
    assert outputs == {}


def test_gh_that_cant_be_started_fails_the_job(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(agent_fix, "GH", str(opener.folder / "no-such-gh"))
    status, outputs, said = open_run(opener, monkeypatch, capsys)
    assert status == 1
    assert "couldn't be started" in said
    assert outputs == {}


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"title": "Use ghp_" + "a" * 36}, id="in the title"),
        pytest.param({"summary": "Here: sk-ant-api03-" + "x" * 40}, id="in the summary"),
        pytest.param({"first_test": "ghp_" + "a" * 36}, id="in the test"),
        pytest.param({"summary": "sk-ant-api03-AB**CD**" + "E" * 30}, id="split by Markdown"),
    ],
)
def test_a_credentials_shape_in_what_would_be_sent_withholds_the_pull_request(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], changes: dict[str, str]
) -> None:
    """`push` withholds such a report itself. `open` reads what it is about to send all the same."""
    given = {**agent_fix.shaped_report(report()), **changes}
    status, outputs, said = open_run(opener, monkeypatch, capsys, REPORT=json.dumps(given))
    assert status == 1
    assert opener.calls() == [], "nothing is asked of GitHub once a shape is found"
    assert outputs == {}
    assert "withheld" in said
    for kept in ("aaaaaaaa", "xxxxxxxx", "EEEEEEEE"):
        assert kept not in said


@pytest.mark.parametrize(
    "env",
    [
        pytest.param({"PUSHED": "no"}, id="nothing pushed"),
        pytest.param({"BRANCH": "main"}, id="another branch"),
        pytest.param({"REPORT": "{}"}, id="a report that isn't one"),
        pytest.param({"REPORT": ""}, id="no report"),
        pytest.param({"REPORT": json.dumps(agent_fix.shaped_report(report("unfinished")))}, id="unfinished"),
        pytest.param({"REPORT": json.dumps({**report(), "summary": 7})}, id="a summary that isn't text"),
        pytest.param({"REPORT": json.dumps({**report(), "review": 7})}, id="an account that isn't text"),
        pytest.param({"SKILLS_RUN": ""}, id="no skills said"),
        pytest.param({"SKILLS_RUN": '["dataviz"]'}, id="another skill"),
        pytest.param({"SKILLS_RUN": '["code-review","simplify"]'}, id="skills out of order"),
        pytest.param({"SKILLS_RUN": '["simplify","simplify"]'}, id="a skill twice"),
        pytest.param({"FETCHED": ""}, id="nothing said of what was fetched"),
        pytest.param({"FETCHED": '{"fetches":1,"hosts":["@someone"],"more":0}'}, id="a mention for a host"),
    ],
)
def test_what_push_handed_on_must_be_finished_work_on_the_issues_branch(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], env: dict[str, str]
) -> None:
    status, outputs, _ = open_run(opener, monkeypatch, capsys, **env)
    assert status == 1
    assert opener.calls() == []
    assert outputs == {}


def test_an_issue_number_that_isnt_one_opens_nothing(
    opener: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    event = tmp_path / "odd-event.json"
    event.write_text(json.dumps({**issue_event(), "issue": {"number": "7"}}))
    status, _, _ = open_run(opener, monkeypatch, capsys, GITHUB_EVENT_PATH=str(event))
    assert status == 1
    assert opener.calls() == []


def test_gh_is_named_by_the_path_githubs_runner_has_it_at() -> None:
    assert agent_fix.GH == "/usr/bin/gh"


# --- the comment that names the pull request ------------------------------------------------------

URL = f"https://github.com/{REPO}/pull/80"
CI_AND_PREVIEW = (
    "CI runs on it once the repository's owner sends a review of its head commit that approves it or "
    "whose first line is `/preview`, and a preview of it is made once a maintainer sends such a review."
)
LOOK = f"Look for a pull request from `{BRANCH}` before opening another."


@pytest.fixture
def poster(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Gh:
    stand_in = gh_fixture(tmp_path, monkeypatch)
    event = tmp_path / "event.json"
    event.write_text(json.dumps(issue_event()))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GH_REPO", REPO)
    monkeypatch.setenv("GH_TOKEN", "a-token-of-the-job")
    for name in agent_words.COMMENT_INPUTS:
        monkeypatch.delenv(name, raising=False)
    # What the gate decided: a fix run.
    monkeypatch.setenv("KIND", "fix")
    return stand_in


def opened(result: str = "success", state: str = "opened", number: str = "80") -> dict[str, str]:
    return {"OPEN_RESULT": result, "PR_STATE": state, "PR_NUMBER": number}


@pytest.mark.parametrize(
    ("state", "said"),
    [
        ("opened", f"The run opened a pull request for it: {URL}"),
        ("found", f"The run's pull request for that branch was already open: {URL}"),
    ],
)
def test_the_runs_own_pull_request_is_named_linked_and_waits_for_an_approval(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], state: str, said: str
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed(**opened(state=state)))
    assert status == 0, printed
    assert said in body
    assert CI_AND_PREVIEW in body
    assert LINK not in body
    assert "The style loaded after the map." in body


def test_a_pull_request_someone_else_opened_is_named_and_said_to_wait_for_a_review_of_the_push(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed(**opened(state="other")))
    assert status == 0, printed
    assert f"The run opened no pull request, because one is already open from this branch: {URL}" in body
    assert (
        "The run carries on only with a pull request the project's machine account opened onto `main`, and "
        "this isn't one. Its title and description are its opener's and not the agent's, so read them "
        "too: a description can close an issue when the pull request lands. Whoever opened it, CI and the "
        "preview wait for this push until the repository's owner sends a review of its new head commit that "
        "approves it or whose first line is `/preview`, so read its new commits first."
    ) in body
    assert "didn't open" not in body
    assert CI_AND_PREVIEW not in body
    assert LINK not in body


@pytest.mark.parametrize(
    "settings",
    [
        pytest.param({"OPEN_RESULT": "skipped"}, id="open skipped"),
        pytest.param({"OPEN_RESULT": "success", "PR_STATE": "none"}, id="no token"),
    ],
)
def test_without_a_pull_request_the_comment_keeps_the_link_to_open_one(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], settings: dict[str, str]
) -> None:
    status, body, printed = post(poster, monkeypatch, capsys, pushed(**settings))
    assert status == 0, printed
    assert LINK in body
    assert "A maintainer reads the diff before opening the pull request" in body
    assert "couldn't be opened" not in body


def test_a_pull_request_that_couldnt_be_opened_keeps_the_link_says_so_and_turns_the_run_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, _ = post(poster, monkeypatch, capsys, pushed(OPEN_RESULT="failure"))
    assert status == 1
    assert "The pull request couldn't be opened." in body
    assert LOOK in body, "a failed `open` may still have made one"
    assert LINK in body


def test_a_cancelled_open_says_to_look_before_opening_another_and_turns_the_run_red(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    status, body, _ = post(poster, monkeypatch, capsys, pushed(OPEN_RESULT="cancelled"))
    assert status == 1
    assert "stopped before it could say whether a pull request was opened" in body
    assert f"look for one from `{BRANCH}` before opening another" in body
    assert "couldn't be opened" not in body
    assert LINK in body


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param(opened(number="eighty"), id="a number that isn't one"),
        pytest.param(opened(number=""), id="no number"),
        pytest.param(opened(state="maybe"), id="a state it doesn't know"),
        pytest.param(opened(state=""), id="no state"),
        pytest.param(opened(result="failure"), id="a failure with a pull request"),
        pytest.param(opened(result="success", state="none", number="80"), id="no token, with a number"),
        pytest.param({"OPEN_RESULT": ""}, id="nothing said of open"),
        pytest.param({**opened(), "REPORT": json.dumps(report("unfinished"))}, id="unfinished work"),
    ],
)
def test_what_open_said_that_isnt_in_the_table_cant_be_described(
    poster: Gh, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], changes: dict[str, str]
) -> None:
    status, body, _ = post(poster, monkeypatch, capsys, pushed(**changes))
    assert status == 1
    assert "couldn't be described" in body


@pytest.mark.parametrize(
    ("changes", "look"),
    [
        pytest.param(opened(state=""), True, id="a number without a state"),
        pytest.param(opened(number=""), True, id="a state without a number"),
        pytest.param(opened(result="failure"), True, id="a failure with a pull request"),
        pytest.param({"OPEN_RESULT": ""}, False, id="nothing said of open"),
        pytest.param({**opened(), "REPORT": json.dumps(report("unfinished"))}, False, id="unfinished work"),
    ],
)
def test_a_comment_that_cant_describe_a_pull_request_open_gave_says_to_look_for_one(
    poster: Gh,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    changes: dict[str, str],
    look: bool,
) -> None:
    status, body, _ = post(poster, monkeypatch, capsys, pushed(**changes))
    assert status == 1
    assert "couldn't be described" in body
    assert (LOOK in body) is look
