"""`.github/workflows/ci.yml` waits for the owner on an agent's pull request.

An agent's pull request is one whose head branch starts `claude/`, in any case, and whose author isn't
the repository's owner. CI's jobs run on a push, on any other pull request, and on an agent's only once
the owner's approving review names its head. The first job, `gate`, decides that from the event alone,
and every other job needs its yes.

The rule is a GitHub expression. Rather than a Python copy of it, which could drift from the file, the
tests evaluate the file's own text with `evaluate` below: a reader of the part of GitHub's expression
language the rule uses, written from GitHub's documentation ("Evaluate expressions in workflows and
actions"). It compares strings without case, as GitHub does, and gives null for a property that isn't
there. Its own tests are at the end.
"""

from __future__ import annotations

import functools
import math
import re
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    WORKFLOWS_DIR,
    event_only_gate,
    jobs,
    load_script,
    load_workflow,
    triggers,
)

NAME = "ci.yml"
preview_pr = load_script(REPO_ROOT / "infra" / "preview_pr.py")
OWNER = "robtaylor"
HEAD = "a" * 40
OLDER = "b" * 40
GATE_STEPS = [{"run": "true"}]


@functools.cache
def workflow() -> dict[Any, Any]:
    return load_workflow(NAME)


# --- a reader of GitHub's expressions -------------------------------------------------------------

TOKEN = re.compile(
    r"\s*(?:(?P<string>'(?:[^']|'')*')|(?P<number>\d+)|(?P<op>==|!=|&&|\|\||[!(),])"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)*))"
)


def tokens(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    at = 0
    end = len(text.rstrip())
    while at < end:
        match = TOKEN.match(text, at)
        assert match is not None, f"the reader doesn't know {text[at:]!r}"
        kind = match.lastgroup
        assert kind is not None
        found.append((kind, match.group(kind)))
        at = match.end()
    return found


def number_of(value: Any) -> float:
    """GitHub's conversion to a number, for comparing values of two types: null and an empty string are
    0, a string that isn't a number is NaN, which equals nothing."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(value)
    except ValueError:
        return math.nan


def text_of(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def equal(left: Any, right: Any) -> bool:
    if isinstance(left, str) and isinstance(right, str):
        return left.lower() == right.lower()
    if type(left) is type(right):
        return left == right
    return number_of(left) == number_of(right)


def truthy(value: Any) -> bool:
    return value not in (None, False, 0, "") and not (isinstance(value, float) and math.isnan(value))


class Reader:
    """Reads one expression against `contexts`, as GitHub would."""

    def __init__(self, text: str, contexts: dict[str, Any]) -> None:
        self.tokens = tokens(text)
        self.at = 0
        self.contexts = contexts

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        token = self.peek()
        assert token is not None, "the expression ends too soon"
        assert value is None or token[1] == value, f"expected {value!r}, found {token[1]!r}"
        self.at += 1
        return token

    def whole(self) -> Any:
        value = self.either()
        assert self.peek() is None, f"the reader stopped at {self.peek()}"
        return value

    def either(self) -> Any:
        value = self.both()
        while self.peek() == ("op", "||"):
            self.take()
            right = self.both()
            value = value if truthy(value) else right
        return value

    def both(self) -> Any:
        value = self.compared()
        while self.peek() == ("op", "&&"):
            self.take()
            right = self.compared()
            value = right if truthy(value) else value
        return value

    def compared(self) -> Any:
        """`!` binds tighter than a comparison, as in GitHub's runner: `!a == b` is `(!a) == b`."""
        value = self.negated()
        if self.peek() in (("op", "=="), ("op", "!=")):
            _, op = self.take()
            right = self.negated()
            same = equal(value, right)
            return same if op == "==" else not same
        return value

    def negated(self) -> Any:
        if self.peek() == ("op", "!"):
            self.take()
            return not truthy(self.negated())
        return self.single()

    def single(self) -> Any:
        kind, value = self.take()
        if (kind, value) == ("op", "("):
            inner = self.either()
            self.take(")")
            return inner
        if kind == "string":
            return value[1:-1].replace("''", "'")
        if kind == "number":
            return int(value)
        assert kind == "name", f"unexpected {value!r}"
        if self.peek() == ("op", "("):
            return self.call(value)
        if value in ("true", "false", "null"):
            return {"true": True, "false": False, "null": None}[value]
        found: Any = self.contexts
        for part in value.split("."):
            found = found.get(part) if isinstance(found, dict) else None
        return found

    def call(self, name: str) -> Any:
        self.take("(")
        given = [self.either()]
        while self.peek() == ("op", ","):
            self.take()
            given.append(self.either())
        self.take(")")
        if name == "startsWith":
            return text_of(given[0]).lower().startswith(text_of(given[1]).lower())
        if name == "format":
            return re.sub(r"\{(\d+)\}", lambda m: text_of(given[1 + int(m[1])]), text_of(given[0]))
        raise AssertionError(f"the reader doesn't know the function {name}")


def evaluate(expression: str, contexts: dict[str, Any]) -> Any:
    """The value of `${{ expression }}`, or of a bare expression as an `if:` holds."""
    inner = expression.strip()
    if inner.startswith("${{"):
        assert inner.endswith("}}"), expression
        assert inner.count("${{") == 1, expression
        inner = inner[3:-2]
    return Reader(inner, contexts).whole()


def interpolated(template: str, contexts: dict[str, Any]) -> str:
    """A string with each `${{ }}` in it replaced by its value, as a concurrency group is."""
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: text_of(evaluate(m[1], contexts)), template)


# --- events ---------------------------------------------------------------------------------------


def github(event_name: str, event: dict[str, Any], ref: str = "refs/pull/5/merge") -> dict[str, Any]:
    return {"github": {"event_name": event_name, "repository_owner": OWNER, "ref": ref, "event": event}}


def pull_request(author: str, branch: str, head: str = HEAD, base: str = "main") -> dict[str, Any]:
    return {
        "number": 5,
        "user": {"login": author},
        "head": {"ref": branch, "sha": head},
        "base": {"ref": base},
    }


def opened(author: str, branch: str, action: str = "opened", base: str = "main") -> dict[str, Any]:
    return github("pull_request", {"action": action, "pull_request": pull_request(author, branch, base=base)})


def reviewed(
    author: str = "openantiquity-agent",
    branch: str = "claude/issue-7",
    state: str = "approved",
    reviewer: str = OWNER,
    commit: str = HEAD,
    review_id: int = 101,
    base: str = "main",
) -> dict[str, Any]:
    event = {
        "action": "submitted",
        "pull_request": pull_request(author, branch, base=base),
        "review": {"id": review_id, "state": state, "user": {"login": reviewer}, "commit_id": commit},
    }
    return github("pull_request_review", event)


CASES = [
    pytest.param(github("push", {"ref": "refs/heads/main"}, "refs/heads/main"), True, id="a push to main"),
    pytest.param(opened(OWNER, "claude/x"), True, id="the owner's pull request from claude/x"),
    pytest.param(opened(OWNER, "a-feature"), True, id="the owner's from another branch"),
    pytest.param(opened("openantiquity-agent", "claude/x"), False, id="someone else's from claude/x, opened"),
    pytest.param(
        opened("openantiquity-agent", "claude/x", "synchronize"),
        False,
        id="someone else's from claude/x, pushed",
    ),
    pytest.param(opened("openantiquity-agent", "Claude/x"), False, id="someone else's from Claude/x"),
    pytest.param(opened("a-stranger", "CLAUDE/issue-3"), False, id="a stranger's from CLAUDE/"),
    pytest.param(opened("a-stranger", "a-feature"), True, id="someone else's from another branch"),
    pytest.param(opened("a-stranger", "claudex"), True, id="a branch that only starts with claude"),
    pytest.param(reviewed(), True, id="the owner's approval naming the head"),
    pytest.param(reviewed(state="APPROVED"), True, id="an approval in capitals"),
    pytest.param(reviewed(reviewer="RobTaylor"), True, id="the owner's login in another case"),
    pytest.param(reviewed(commit=OLDER), False, id="the owner's approval naming an older commit"),
    pytest.param(reviewed(state="commented"), False, id="the owner's comment-only review"),
    pytest.param(reviewed(state="changes_requested"), False, id="the owner asking for changes"),
    pytest.param(reviewed(reviewer="a-stranger"), False, id="someone else's approval"),
    pytest.param(reviewed(reviewer="openantiquity-agent"), False, id="the author's own approval"),
    pytest.param(reviewed(author=OWNER), False, id="the owner's approval of the owner's claude/ branch"),
    pytest.param(
        reviewed(branch="a-feature", author="a-stranger"),
        False,
        id="an approval of a pull request not an agent's",
    ),
    pytest.param(
        github("pull_request_review", {"review": {"state": "approved"}}),
        False,
        id="a review with nothing else",
    ),
    pytest.param(github("workflow_dispatch", {}), False, id="an event the rule doesn't name"),
    pytest.param(
        opened("a-stranger", "a-feature", base="claude/issue-7"),
        False,
        id="a stranger's into a claude/ branch",
    ),
    pytest.param(
        opened("a-stranger", "a-feature", base="Claude/issue-7"),
        False,
        id="a stranger's into a Claude/ branch",
    ),
    pytest.param(
        opened(OWNER, "a-feature", base="claude/issue-7"), True, id="the owner's into a claude/ branch"
    ),
    pytest.param(
        reviewed(author="a-stranger", branch="a-feature", base="claude/issue-7"),
        True,
        id="the owner's approval of a stranger's into a claude/ branch",
    ),
    pytest.param(
        reviewed(author="a-stranger", branch="a-feature", base="claude/issue-7", commit=OLDER),
        False,
        id="the owner's approval of an older commit into a claude/ branch",
    ),
]


def gate_answer(contexts: dict[str, Any]) -> Any:
    return evaluate(jobs(workflow())["gate"]["outputs"]["run"], contexts)


@pytest.mark.parametrize(("contexts", "runs"), CASES)
def test_the_rule_runs_ci_on_these_events_and_on_no_others(contexts: dict[str, Any], runs: bool) -> None:
    assert gate_answer(contexts) == ("yes" if runs else "no")


# --- the file -------------------------------------------------------------------------------------


def test_it_runs_on_a_push_to_main_any_pull_request_and_a_submitted_review() -> None:
    assert triggers(workflow()) == {
        "push": {"branches": ["main"]},
        "pull_request": None,
        "pull_request_review": {"types": ["submitted"]},
    }


def test_the_gate_comes_first_holds_nothing_and_decides_from_expressions_alone() -> None:
    every = jobs(workflow())
    assert next(iter(every)) == "gate"
    gate = every["gate"]
    assert set(gate) == {"name", "runs-on", "timeout-minutes", "permissions", "outputs", "steps"}
    assert gate["permissions"] == {}
    assert gate["steps"] == GATE_STEPS, "no checkout, and nothing run but a step GitHub requires"
    assert set(gate["outputs"]) == {"run"}
    # The rule reads the event and the repository's owner, nothing a step wrote and nothing a re-run changes.
    assert event_only_gate(gate)


@pytest.mark.parametrize(
    ("change", "event_only"),
    [
        pytest.param({}, True, id="the event's names alone"),
        pytest.param(
            {"outputs": {"run": "${{ github.run_attempt == 1 && 'yes' || 'no' }}"}}, False, id="run_attempt"
        ),
        pytest.param(
            {
                "outputs": {
                    "run": "${{ github.triggering_actor == github.repository_owner && 'yes' || 'no' }}"
                }
            },
            False,
            id="triggering_actor",
        ),
        pytest.param({"outputs": {"run": "${{ steps.x.outputs.y }}"}}, False, id="a step's output"),
        pytest.param({"outputs": {"run": "${{ vars.RUN }}"}}, False, id="a variable"),
        pytest.param({"steps": [{"run": "true"}, {"run": "curl x"}]}, False, id="a step that runs something"),
        pytest.param({"steps": [{"uses": "actions/checkout@x"}]}, False, id="a checkout"),
        pytest.param({"outputs": {}}, False, id="no output"),
    ],
)
def test_a_gate_is_event_only_when_it_runs_nothing_and_reads_the_event_alone(
    change: dict[str, Any], event_only: bool
) -> None:
    gate = {**jobs(workflow())["gate"], **change}
    assert event_only_gate(gate) is event_only


def test_the_gate_compares_the_branches_with_the_previews_prefix_for_an_agents_branch() -> None:
    """`preview_pr.py` holds the same rule for previews. A change to one fails here until the other
    follows."""
    compared = set(
        re.findall(r"startsWith\([^,]+,\s*'([^']*)'\)", jobs(workflow())["gate"]["outputs"]["run"])
    )
    assert compared == {preview_pr.AGENT_BRANCHES}


def test_every_other_job_needs_the_gate_and_runs_only_on_its_yes() -> None:
    others = {name: job for name, job in jobs(workflow()).items() if name != "gate"}
    assert set(others) == {"backend", "frontend", "full", "docs", "infra"}
    for name, job in others.items():
        assert job["needs"] == "gate", name
        assert job["if"] == "needs.gate.outputs.run == 'yes'", name


def test_every_checkout_takes_the_reviewed_commit_on_a_review() -> None:
    """On a review GitHub checks out the merge it last made, which can be of an older head. The commit
    the owner approved is the one tested. On a push or a pull request the value is empty, and the
    checkout takes the commit GitHub gives the event, as before."""
    for name, job in jobs(workflow()).items():
        checkouts = [
            s for s in job.get("steps", []) if str(s.get("uses", "")).startswith("actions/checkout@")
        ]
        if name == "gate":
            assert checkouts == []
            continue
        assert len(checkouts) == 1, name
        assert checkouts[0]["with"] == {"ref": "${{ github.event.review.commit_id }}"}, name
    assert evaluate("${{ github.event.review.commit_id }}", reviewed()) == HEAD
    assert text_of(evaluate("${{ github.event.review.commit_id }}", opened("x", "y"))) == ""


GROUP = (
    "ci-${{ github.ref }}"
    "${{ github.event_name == 'pull_request_review' && format('-review-{0}', github.event.review.id) || '' }}"
)


def test_the_concurrency_group_is_this() -> None:
    assert workflow()["concurrency"] == {"group": GROUP, "cancel-in-progress": True}
    assert [name for name, job in jobs(workflow()).items() if "concurrency" in job] == []


def group_of(contexts: dict[str, Any]) -> str:
    return interpolated(workflow()["concurrency"]["group"], contexts)


def test_a_review_never_shares_a_group_with_a_push_or_a_pull_request() -> None:
    """So a review never cancels a run a push started, on any pull request."""
    for author, branch in (("openantiquity-agent", "claude/x"), (OWNER, "a-feature")):
        on_push = group_of(opened(author, branch, "synchronize"))
        assert on_push == "ci-refs/pull/5/merge"
        for state in ("approved", "commented", "changes_requested"):
            assert group_of(reviewed(author=author, branch=branch, state=state)) != on_push
    assert group_of(github("push", {}, "refs/heads/main")) == "ci-refs/heads/main"


def test_each_review_has_a_group_of_its_own() -> None:
    """So a comment-only review never cancels the run an approval started."""
    approval = group_of(reviewed(review_id=101))
    comment = group_of(reviewed(state="commented", review_id=102))
    assert approval == "ci-refs/pull/5/merge-review-101"
    assert comment == "ci-refs/pull/5/merge-review-102"


def test_the_comment_at_the_top_says_where_the_rule_lives() -> None:
    head = (WORKFLOWS_DIR / NAME).read_text().split("\nname:", 1)[0]
    words = " ".join(line.lstrip("# ") for line in head.splitlines())
    for said in ("pull request's own copy", "collaborator", ".github/", "approving review"):
        assert said in words, said


# --- the reader itself ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expression", "value"),
    [
        ("'a' == 'A'", True),
        ("'a' != 'A'", False),
        ("startsWith('Claude/x', 'claude/')", True),
        ("startsWith(github.nothing, 'claude/')", False),
        ("github.nothing == 'x'", False),
        ("github.nothing != 'x'", True),
        ("!github.nothing", True),
        ("!github.nothing == 'x'", False),
        ("!(github.nothing == 'x')", True),
        ("github.nothing == ''", True),
        ("github.nothing == 'abc'", False),
        ("'' == 0", True),
        ("'abc' == 0", False),
        ("'x' && 'yes' || 'no'", "yes"),
        ("'' && 'yes' || 'no'", "no"),
        ("(true && !(false || false)) && 'yes' || 'no'", "yes"),
        ("format('-review-{0}', 12)", "-review-12"),
        ("'it''s'", "it's"),
        ("github.event_name == 'push' || github.event_name == 'pull_request'", True),
    ],
)
def test_the_reader_follows_githubs_rules(expression: str, value: Any) -> None:
    assert evaluate(expression, github("pull_request", {})) == value


def test_the_reader_refuses_what_it_doesnt_know() -> None:
    with pytest.raises(AssertionError):
        evaluate("contains(github.ref, 'x')", github("push", {}))
    with pytest.raises(AssertionError):
        evaluate("github.ref ~ 'x'", github("push", {}))
