"""`infra/kept_issue.py` keeps one issue open under a label while something is wrong.

`Keeper.keep` is called in this process, with a stand-in `gh` first on `PATH`. The scripts that use it,
`refresh_issue.py` and `credential_issue.py`, are tested end to end in their own files.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import REPO_ROOT, flag, issue_gh, load_script, logged_calls

kept_issue = load_script(REPO_ROOT / "infra" / "kept_issue.py")
KEEPER = kept_issue.Keeper(
    label="a-label",
    description="Something is wrong",
    colour="000000",
    marker="a-check",
    nothing="All is well, and no issue is open.",
    closed="Closed issue {number}: all is well.",
    unchanged="Issue {number} already says what is wrong.",
)
CLOSING = "Nothing is wrong any more."


@dataclass
class Wrong:
    """What is wrong, as `Keeper.keep` asks for it, counting how often the title and body were built."""

    now: dict[str, str]
    built: list[str] = field(default_factory=list)

    def told(self) -> dict[str, str]:
        return self.now

    def title(self) -> str:
        self.built.append("title")
        return f"{len(self.now)} things are wrong"

    def body(self) -> str:
        self.built.append("body")
        return "What is wrong:\n\n" + "\n".join(f"- {key}" for key in sorted(self.now))

    def change(self, before: dict[str, str]) -> str:
        return f"Was {sorted(before)}, is {sorted(self.now)}."


@pytest.fixture
def gh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    stand_in = issue_gh(tmp_path)
    monkeypatch.setenv("PATH", f"{stand_in['bin']}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_GH_LOG", str(stand_in["log"]))
    monkeypatch.delenv("FAKE_GH_FAIL", raising=False)
    monkeypatch.delenv("FAKE_GH_OPEN", raising=False)
    return stand_in


def open_issue(monkeypatch: pytest.MonkeyPatch, *issues: dict[str, Any]) -> None:
    monkeypatch.setenv("FAKE_GH_OPEN", json.dumps(list(issues)))


def ours(told: dict[str, str], number: int = 7) -> dict[str, Any]:
    return {"number": number, "body": f"Words.\n\n{KEEPER.hidden_line(told)}\n"}


def called(gh: dict[str, Path]) -> list[list[str]]:
    return [call["args"][:2] for call in logged_calls(gh["log"])]


def the(gh: dict[str, Path], *words: str) -> dict[str, Any]:
    made = [call for call in logged_calls(gh["log"]) if call["args"][: len(words)] == list(words)]
    assert len(made) == 1, made
    return made[0]


def test_nothing_wrong_and_no_issue_does_nothing(gh: dict[str, Path]) -> None:
    wrong = Wrong({})
    KEEPER.keep(wrong, CLOSING, None)
    assert called(gh) == [["issue", "list"]]
    assert flag(the(gh, "issue", "list")["args"], "--label") == ["a-label"]
    assert wrong.built == [], "nothing is written, so nothing is built"


def test_something_wrong_opens_the_issue_with_the_hidden_line_last(gh: dict[str, Path]) -> None:
    KEEPER.keep(Wrong({"a": "x", "b": "y"}), CLOSING, "the-owner")
    assert called(gh) == [["issue", "list"], ["label", "create"], ["issue", "create"]]
    created = the(gh, "issue", "create")["args"]
    assert flag(created, "--label") == ["a-label"]
    assert flag(created, "--assignee") == ["the-owner"]
    assert flag(created, "--title") == ["2 things are wrong"]
    body = the(gh, "issue", "create")["sent"]
    assert body.startswith("What is wrong:")
    assert body.endswith('\n\n<!-- a-check: {"a": "x", "b": "y"} -->\n')


def test_no_assignee_gives_the_issue_to_nobody(gh: dict[str, Path]) -> None:
    KEEPER.keep(Wrong({"a": "x"}), CLOSING, None)
    assert flag(the(gh, "issue", "create")["args"], "--assignee") == []


def test_an_issue_told_the_same_is_left_alone(gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    open_issue(monkeypatch, ours({"a": "x"}))
    wrong = Wrong({"a": "x"})
    KEEPER.keep(wrong, CLOSING, None)
    assert called(gh) == [["issue", "list"]]
    assert wrong.built == []


def test_a_change_rewrites_the_issue_and_says_what_changed(
    gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    open_issue(monkeypatch, ours({"a": "x"}))
    KEEPER.keep(Wrong({"b": "y"}), CLOSING, None)
    assert called(gh) == [["issue", "list"], ["issue", "edit"], ["issue", "comment"]]
    edited = the(gh, "issue", "edit")
    assert edited["args"][2] == "7"
    assert '<!-- a-check: {"b": "y"} -->' in edited["sent"]
    assert the(gh, "issue", "comment")["sent"] == "Was ['a'], is ['b']."


def test_nothing_wrong_closes_the_issue(gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    open_issue(monkeypatch, ours({"a": "x"}))
    KEEPER.keep(Wrong({}), CLOSING, None)
    assert called(gh) == [["issue", "list"], ["issue", "close"]]
    closed = the(gh, "issue", "close")["args"]
    assert closed[2] == "7"
    assert flag(closed, "--comment") == [CLOSING]


def test_an_issue_without_the_hidden_line_is_someone_elses(
    gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    open_issue(monkeypatch, {"number": 9, "body": "It looks wrong."})
    KEEPER.keep(Wrong({}), CLOSING, None)
    assert called(gh) == [["issue", "list"]]


def test_another_keepers_line_is_not_ours(gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    open_issue(monkeypatch, {"number": 9, "body": '<!-- other-check: {"a": "x"} -->'})
    KEEPER.keep(Wrong({}), CLOSING, None)
    assert called(gh) == [["issue", "list"]]


def test_a_spoiled_hidden_line_is_written_afresh(
    gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    open_issue(monkeypatch, {"number": 7, "body": "<!-- a-check: {not json -->"})
    KEEPER.keep(Wrong({"a": "x"}), CLOSING, None)
    assert called(gh) == [["issue", "list"], ["issue", "edit"], ["issue", "comment"]]


def test_the_last_hidden_line_is_the_one_read(gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """The line is always written last, so an earlier copy planted in the text above it is ignored."""
    planted = f"{KEEPER.hidden_line({})}\n\nWords.\n\n{KEEPER.hidden_line({'a': 'x'})}\n"
    assert KEEPER.last_told(planted) == {"a": "x"}
    open_issue(monkeypatch, {"number": 7, "body": planted})
    KEEPER.keep(Wrong({"a": "x"}), CLOSING, None)
    assert called(gh) == [["issue", "list"]], "the issue already says this, so it isn't edited each day"


def test_the_hidden_line_never_ends_early() -> None:
    told = {"a": "--> <b>"}
    line = KEEPER.hidden_line(told)
    assert line.count("-->") == 1
    assert KEEPER.last_told(line) == told


@pytest.mark.parametrize(
    ("failing", "issues", "wrong"),
    [
        ("issue list", [], {"a": "x"}),
        ("label create", [], {"a": "x"}),
        ("issue create", [], {"a": "x"}),
        ("issue edit", [ours({"a": "x"})], {"b": "y"}),
        ("issue comment", [ours({"a": "x"})], {"b": "y"}),
        ("issue close", [ours({"a": "x"})], {}),
    ],
)
def test_a_gh_that_fails_raises_naming_the_call(
    gh: dict[str, Path],
    monkeypatch: pytest.MonkeyPatch,
    failing: str,
    issues: list[dict[str, Any]],
    wrong: dict[str, str],
) -> None:
    open_issue(monkeypatch, *issues)
    monkeypatch.setenv("FAKE_GH_FAIL", failing)
    with pytest.raises(kept_issue.IssueError, match=f"gh {failing} failed"):
        KEEPER.keep(Wrong(wrong), CLOSING, None)
    assert called(gh)[-1] == failing.split(), "it stops at the call that failed"


def test_a_missing_gh_is_a_clean_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(kept_issue.IssueError, match="gh couldn't be started"):
        KEEPER.keep(Wrong({"a": "x"}), CLOSING, None)


def test_the_caller_gives_the_three_quiet_phrases(
    gh: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert KEEPER.keep(Wrong({}), CLOSING, None) == "All is well, and no issue is open."
    open_issue(monkeypatch, ours({"a": "x"}))
    assert KEEPER.keep(Wrong({"a": "x"}), CLOSING, None) == "Issue 7 already says what is wrong."
    assert KEEPER.keep(Wrong({}), CLOSING, None) == "Closed issue 7: all is well."
