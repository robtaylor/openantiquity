"""`.github/workflows/ci.yml` waits for the owner on a pull request from or into a `claude/` branch.

CI's jobs run on a push, and on a pull request whose head and base branches are both outside `claude/`,
in any case. On one from or into a `claude/` branch they run on a pull request event only when the owner
opened it and sent the event, and otherwise once the owner sends a review that names its head and
approves it or starts `/preview`. The first job, `gate`, decides that from the event alone, and every
other job needs its yes.

The rule is a GitHub expression. Rather than a Python copy of it, which could drift from the file, the
tests evaluate the file's own text with `evaluate` from `support.py`: a reader of the part of GitHub's
expression language the rule uses, written from GitHub's documentation ("Evaluate expressions in
workflows and actions"). It compares strings without case, as GitHub does, and gives null for a
property that isn't there. Its tests are at the end of this file.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import io
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from tests.infra.support import (
    DOCUMENTS_GATE_STEPS,
    DOCUMENTS_OUTPUT,
    REPO_ROOT,
    WORKFLOWS_DIR,
    evaluate,
    event_only_gate,
    install_stand_in,
    interpolated,
    jobs,
    load_script,
    load_workflow,
    script_env,
    steps,
    strings,
    text_of,
    triggers,
    truthy,
)

NAME = "ci.yml"
preview_pr = load_script(REPO_ROOT / "infra" / "preview_pr.py")
agent_rules = load_script(REPO_ROOT / "infra" / "agent_rules.py")
OWNER = "robtaylor"
HEAD = "a" * 40
OLDER = "b" * 40
BASE = "d" * 40
PUSHED = "e" * 40
BEFORE = "f" * 40
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
# The jobs that run on the gate's yes, and those of them a change to documents alone skips.
SUITES = {"backend", "frontend", "browser", "full"}
# The browser tests in fixture mode are dealt out to this many runners (`frontend/playwright.config.ts`).
SHARDS = 4
ALWAYS = {"docs", "infra"}
RUNS = "needs.gate.outputs.run == 'yes'"
RUNS_UNLESS_DOCUMENTS = f"{RUNS} && needs.gate.outputs.only_documents != 'yes'"


@functools.cache
def workflow() -> dict[Any, Any]:
    return load_workflow(NAME)


# --- events ---------------------------------------------------------------------------------------


def github(
    event_name: str, event: dict[str, Any], ref: str = "refs/pull/5/merge", sha: str = PUSHED
) -> dict[str, Any]:
    return {
        "github": {
            "event_name": event_name,
            "repository_owner": OWNER,
            "ref": ref,
            "sha": sha,
            "event": event,
        }
    }


def pull_request(author: str, branch: str, head: str = HEAD, base: str = "main") -> dict[str, Any]:
    return {
        "number": 5,
        "user": {"login": author},
        "head": {"ref": branch, "sha": head},
        "base": {"ref": base, "sha": BASE},
    }


def opened(
    author: str, branch: str, action: str = "opened", base: str = "main", sender: str | None = None
) -> dict[str, Any]:
    """A pull request event, sent by its author unless told otherwise."""
    event = {
        "action": action,
        "sender": {"login": author if sender is None else sender},
        "pull_request": pull_request(author, branch, base=base),
    }
    return github("pull_request", event)


def reviewed(
    author: str = "openantiquity-agent",
    branch: str = "claude/issue-7",
    state: str = "approved",
    reviewer: str = OWNER,
    commit: str = HEAD,
    review_id: int = 101,
    base: str = "main",
    body: str | None = None,
) -> dict[str, Any]:
    event = {
        "action": "submitted",
        "sender": {"login": reviewer},
        "pull_request": pull_request(author, branch, base=base),
        "review": {
            "id": review_id,
            "state": state,
            "user": {"login": reviewer},
            "commit_id": commit,
            "body": body,
        },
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
    pytest.param(reviewed(author=OWNER), True, id="the owner's approval of the owner's claude/ branch"),
    pytest.param(
        opened(OWNER, "claude/x", "synchronize", sender="openantiquity-agent"),
        False,
        id="the agent's push to the owner's claude/ branch",
    ),
    pytest.param(
        opened("openantiquity-agent", "claude/x", "synchronize", sender=OWNER),
        False,
        id="the owner's push to the agent's claude/ branch",
    ),
    pytest.param(
        opened(OWNER, "claude/x", "synchronize", sender="a-stranger"),
        False,
        id="someone else's push to the owner's claude/ branch",
    ),
    pytest.param(
        opened(OWNER, "a-feature", "synchronize", sender="a-stranger"),
        True,
        id="someone else's event on the owner's branch outside claude/",
    ),
    pytest.param(
        opened(OWNER, "a-feature", base="claude/issue-7", sender="openantiquity-agent"),
        False,
        id="the agent's event on the owner's pull request into a claude/ branch",
    ),
    pytest.param(
        reviewed(state="commented", body="/preview"), True, id="the owner's /preview naming the head"
    ),
    pytest.param(
        reviewed(state="commented", body="/preview\nthe map, please"),
        True,
        id="the owner's /preview with more lines",
    ),
    pytest.param(
        reviewed(state="commented", body="/preview", author=OWNER),
        True,
        id="the owner's /preview on the owner's claude/ branch",
    ),
    # Looser than the script, which wants the whole first line, in lower case.
    pytest.param(reviewed(state="commented", body="/PREVIEW"), True, id="/preview in capitals"),
    pytest.param(reviewed(state="commented", body="/previews"), True, id="a word that starts /preview"),
    pytest.param(reviewed(state="commented", body=" /preview"), False, id="/preview after a blank"),
    pytest.param(reviewed(state="commented", body="please /preview"), False, id="/preview after words"),
    pytest.param(reviewed(state="commented", body=""), False, id="an empty comment"),
    pytest.param(reviewed(state="commented"), False, id="a comment with no body"),
    pytest.param(
        reviewed(state="commented", body="/preview", commit=OLDER),
        False,
        id="the owner's /preview naming an older commit",
    ),
    pytest.param(
        reviewed(state="commented", body="/preview", reviewer="a-stranger"),
        False,
        id="someone else's /preview",
    ),
    pytest.param(
        reviewed(state="changes_requested", body="/preview"),
        False,
        id="the owner asking for changes with /preview",
    ),
    pytest.param(
        reviewed(state="commented", body="/preview", branch="a-feature", author="a-stranger"),
        False,
        id="/preview on a pull request outside claude/",
    ),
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


def test_the_gate_comes_first_reads_only_and_decides_from_the_event_alone() -> None:
    every = jobs(workflow())
    assert next(iter(every)) == "gate"
    gate = every["gate"]
    assert set(gate) == {"name", "runs-on", "timeout-minutes", "permissions", "outputs", "steps"}
    assert gate["permissions"] == {"contents": "read"}
    # Room for the checkout's minute and the script's 90 seconds.
    assert gate["timeout-minutes"] == 4
    assert set(gate["outputs"]) == {"run", "only_documents"}
    assert gate["outputs"]["only_documents"] == DOCUMENTS_OUTPUT
    # `run` reads the event and the repository's owner alone. `only_documents` comes from `main`'s
    # script comparing two commits the event names. Neither changes on a re-run.
    assert event_only_gate(gate)


def test_the_gate_s_steps_are_the_documents_steps() -> None:
    """`DOCUMENTS_GATE_STEPS` in `support.py` spells them out, and `event_only_gate` leans on it."""
    assert jobs(workflow())["gate"]["steps"] == [
        {**DOCUMENTS_GATE_STEPS[0], "uses": CHECKOUT},
        DOCUMENTS_GATE_STEPS[1],
    ]


def gate_step(index: int) -> dict[str, Any]:
    return jobs(workflow())["gate"]["steps"][index]


def step_value(name: str, contexts: dict[str, Any]) -> str:
    """The value the gate's documents step is given for `name` on an event."""
    return text_of(evaluate(gate_step(1)["env"][name], contexts))


def steps_run(contexts: dict[str, Any]) -> list[bool]:
    """Whether each of the gate's steps runs on an event, by its `if`."""
    return [truthy(evaluate(step["if"], contexts)) for step in jobs(workflow())["gate"]["steps"]]


def only_documents(contexts: dict[str, Any], written: str | None) -> str:
    """The gate's `only_documents` on an event, when the script would write `written`."""
    outputs = {} if written is None or not all(steps_run(contexts)) else {"only_documents": written}
    return text_of(
        evaluate(
            jobs(workflow())["gate"]["outputs"]["only_documents"],
            {**contexts, "steps": {"changes": {"outputs": outputs}}},
        )
    )


def suites_run(contexts: dict[str, Any], written: str | None) -> bool:
    answer = {"run": "yes", "only_documents": only_documents(contexts, written)}
    return all(
        evaluate(jobs(workflow())[name]["if"], {"needs": {"gate": {"outputs": answer}}}) is True
        for name in SUITES
    )


def test_the_script_compares_the_commits_a_pull_request_names() -> None:
    pushed = opened(OWNER, "a-feature", "synchronize")
    assert (step_value("BASE", pushed), step_value("HEAD", pushed)) == (BASE, HEAD)
    review = reviewed(commit=OLDER)
    assert (step_value("BASE", review), step_value("HEAD", review)) == (BASE, OLDER)
    checkout_ref = gate_step(0)["with"]["ref"]
    assert text_of(evaluate(checkout_ref, pushed)) == BASE


def test_a_push_has_no_base_so_it_never_skips() -> None:
    """A push to `main` compared with the push before it could pass over a code commit whose run was
    cancelled or failed. A pull request into `main` has the fast path already."""
    push = github("push", {"ref": "refs/heads/main", "before": BEFORE}, "refs/heads/main")
    assert step_value("BASE", push) == ""
    assert steps_run(push) == [False, False]
    assert only_documents(push, "yes") == "no"
    assert suites_run(push, "yes")


@pytest.mark.parametrize(
    ("contexts", "runs"),
    [
        pytest.param(opened(OWNER, "a-feature"), True, id="a pull request into main"),
        pytest.param(reviewed(), True, id="a review of a pull request into main"),
        # GitHub compares without case. Only the owner can make a branch outside `claude/`.
        pytest.param(opened(OWNER, "a-feature", base="Main"), True, id="into Main, as GitHub compares"),
        pytest.param(opened(OWNER, "a-feature", base="claude/issue-7"), False, id="into a claude/ branch"),
        pytest.param(
            reviewed(author="a-stranger", branch="a-feature", base="claude/issue-7"),
            False,
            id="a review of one into a claude/ branch",
        ),
        pytest.param(opened(OWNER, "a-feature", base="release"), False, id="into another branch"),
        pytest.param(github("push", {}, "refs/heads/main"), False, id="a push"),
    ],
)
def test_the_script_runs_only_for_a_pull_request_into_main(contexts: dict[str, Any], runs: bool) -> None:
    """A `claude/` branch is one the agent can push the script to, so its copy is never run."""
    assert steps_run(contexts) == [runs, runs]
    assert suites_run(contexts, "yes") is not runs
    assert suites_run(contexts, "no")
    assert suites_run(contexts, None)


@pytest.mark.parametrize(
    ("written", "answer"),
    [("yes", "yes"), ("no", "no"), ("", "no"), (None, "no")],
)
def test_the_output_is_no_unless_the_script_says_yes(written: str | None, answer: str) -> None:
    assert only_documents(opened(OWNER, "a-feature"), written) == answer


def test_neither_step_can_hang_the_gate() -> None:
    checkout, step = jobs(workflow())["gate"]["steps"]
    assert checkout["timeout-minutes"] == 1
    assert checkout["continue-on-error"] is True
    assert (
        '  timeout 90 python3 infra/ci_changes.py || echo "only_documents=no" >> "$GITHUB_OUTPUT"\n'
        in step["run"]
    )
    assert step["run"].count('echo "only_documents=no" >> "$GITHUB_OUTPUT"') == 2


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
        pytest.param(
            {
                "steps": [{"run": "true"}],
                "outputs": {"run": "${{ github.event_name == 'push' && 'yes' || 'no' }}"},
            },
            True,
            id="the event alone, and no documents step",
        ),
        pytest.param(
            {"outputs": {"run": "${{ github.event_name == 'push' && 'yes' || 'no' }}"}},
            False,
            id="the documents step and no output from it",
        ),
        pytest.param(
            {"steps": [{"run": "true"}], "outputs": {"run": "yes", "only_documents": DOCUMENTS_OUTPUT}},
            False,
            id="the documents output without its step",
        ),
        pytest.param(
            {"steps": [*DOCUMENTS_GATE_STEPS[:1], {**DOCUMENTS_GATE_STEPS[1], "run": "curl x"}]},
            False,
            id="another step in its place",
        ),
        pytest.param(
            {
                "steps": [
                    {
                        **DOCUMENTS_GATE_STEPS[0],
                        "with": {**DOCUMENTS_GATE_STEPS[0]["with"], "ref": "${{ github.head_ref }}"},
                    },
                    DOCUMENTS_GATE_STEPS[1],
                ]
            },
            False,
            id="a checkout of the pull request's script",
        ),
        pytest.param(
            {
                "steps": [
                    {
                        **DOCUMENTS_GATE_STEPS[0],
                        "with": {**DOCUMENTS_GATE_STEPS[0]["with"], "persist-credentials": True},
                    },
                    DOCUMENTS_GATE_STEPS[1],
                ]
            },
            False,
            id="a checkout that keeps the token",
        ),
        pytest.param(
            {"steps": [*DOCUMENTS_GATE_STEPS, {"run": "true"}]},
            False,
            id="a step more",
        ),
    ],
)
def test_a_gate_is_event_only_when_it_runs_nothing_and_reads_the_event_alone(
    change: dict[str, Any], event_only: bool
) -> None:
    gate = {**jobs(workflow())["gate"], **change}
    assert event_only_gate(gate) is event_only


def test_the_gate_compares_the_branches_with_the_prefix_of_the_fix_run_s_branch() -> None:
    """The fix run pushes to `claude/issue-N`. A change to one fails here until the other follows."""
    compared = set(
        re.findall(
            r"startsWith\(github\.event\.pull_request\.(?:head|base)\.ref,\s*'([^']*)'\)",
            jobs(workflow())["gate"]["outputs"]["run"],
        )
    )
    assert compared == {"claude/"}
    assert agent_rules.branch_of(12).startswith("claude/")


def test_the_gate_s_command_is_the_previews_command() -> None:
    """`preview_pr.py` takes the same word as a maintainer's go-ahead. A change to one fails here until
    the other follows."""
    commands = re.findall(
        r"startsWith\(github\.event\.review\.body,\s*'([^']*)'\)", jobs(workflow())["gate"]["outputs"]["run"]
    )
    assert commands == [preview_pr.GO_AHEAD]


def test_every_other_job_needs_the_gate_and_runs_only_on_its_yes() -> None:
    others = {name: job for name, job in jobs(workflow()).items() if name != "gate"}
    assert set(others) == SUITES | ALWAYS
    for name, job in others.items():
        assert job["needs"] == "gate", name
        assert job["if"] == (RUNS_UNLESS_DOCUMENTS if name in SUITES else RUNS), name


# The shard reaches the command through the environment: no `run` block holds an expression.
E2E = f'pnpm e2e --shard="$SHARD/{SHARDS}"'


def run_steps(job: dict[str, Any]) -> list[str]:
    return [str(step["run"]) for step in job["steps"] if "run" in step]


def test_the_browser_tests_are_dealt_out_to_four_runners_and_one_failing_stops_no_other() -> None:
    """One runner took 22 minutes over them on two workers. Each of four takes its share, and a shard
    that fails leaves the others to finish, so one run shows every failing test."""
    job = jobs(workflow())["browser"]
    assert job["strategy"] == {"fail-fast": False, "matrix": {"shard": list(range(1, SHARDS + 1))}}
    assert job["name"] == f"Browser tests, ${{{{ matrix.shard }}}} of {SHARDS}"
    (step,) = [s for s in job["steps"] if s.get("run") == E2E]
    assert step["env"] == {"SHARD": "${{ matrix.shard }}"}
    assert job["defaults"] == {"run": {"working-directory": "frontend"}}
    # Room for the slowest test to run out its eight minutes twice, so its trace is still uploaded.
    assert job["timeout-minutes"] == 30


def test_a_failing_shard_uploads_its_results_under_a_name_of_its_own() -> None:
    """Two uploads of one name in a run refuse each other, and the second shard's traces would be lost."""
    (upload,) = [
        s
        for s in jobs(workflow())["browser"]["steps"]
        if str(s.get("uses", "")).startswith("actions/upload-artifact@")
    ]
    assert upload["if"] == "failure()"
    assert upload["with"]["name"] == "playwright-results-${{ matrix.shard }}"
    assert upload["with"]["path"] == "frontend/test-results"


def test_the_frontend_job_runs_no_browser_and_the_browser_job_runs_nothing_else() -> None:
    frontend, browser = jobs(workflow())["frontend"], jobs(workflow())["browser"]
    assert run_steps(frontend) == [
        "pnpm install --frozen-lockfile",
        "pnpm test",
        "pnpm typecheck",
        "pnpm lint",
        "pnpm build",
    ]
    assert not any("playwright" in str(step) for step in frontend["steps"])
    assert [
        command
        for command in run_steps(browser)
        if command.startswith("pnpm ") and "playwright" not in command
    ] == [
        "pnpm install --frozen-lockfile",
        E2E,
    ]


@pytest.mark.parametrize(
    ("run", "only_documents", "suites", "always"),
    [
        pytest.param("yes", "no", True, True, id="code changed"),
        pytest.param("yes", "yes", False, True, id="documents alone"),
        pytest.param("yes", "", True, True, id="no answer from the documents step"),
        pytest.param("yes", None, True, True, id="no documents output"),
        pytest.param("yes", "maybe", True, True, id="an odd answer"),
        pytest.param("yes", "YES", False, True, id="yes in capitals, as GitHub compares"),
        pytest.param("no", "no", False, False, id="the gate's no"),
        pytest.param("no", "yes", False, False, id="the gate's no on documents"),
    ],
)
def test_documents_alone_skip_the_suites_and_any_doubt_runs_them(
    run: str, only_documents: str | None, suites: bool, always: bool
) -> None:
    outputs: dict[str, Any] = {"run": run}
    if only_documents is not None:
        outputs["only_documents"] = only_documents
    contexts = {"needs": {"gate": {"outputs": outputs}}}
    for name, job in jobs(workflow()).items():
        if name != "gate":
            assert evaluate(job["if"], contexts) is (suites if name in SUITES else always), name


def test_the_docs_job_runs_the_tests_that_read_documents() -> None:
    docs = jobs(workflow())["docs"]
    runs = [(step.get("run"), step.get("working-directory")) for step in docs["steps"] if "run" in step]
    assert ("uv sync --locked", "backend") in runs
    assert ("uv run pytest tests/docs", "backend") in runs
    assert "services" not in docs, "the tests that read documents need no database"
    # mdBook and then d2 are installed first, so the tests that build a site and render a diagram run.
    assert docs_step("Install mdBook")[0] + 1 == docs_step("Install d2")[0] < docs_step(DOCS_TESTS["run"])[0]


# --- the Docs job's mdBook and d2 -----------------------------------------------------------------
#
# The Docs job installs a pinned mdBook, checked by its hash, so the tests that build a site run there
# (the plan for the docs site, WS4), and a pinned d2 the same way, so the tests that render a diagram
# do (WS5, Decision 0058). Each step's lines are held exactly, and are run below as GitHub runs them,
# against a stand-in for `curl`.

INSTALL_MDBOOK = r"""mkdir "$RUNNER_TEMP/mdbook-bin"
curl --fail --silent --show-error --location \
  --proto '=https' --proto-redir '=https' --max-redirs 5 \
  --max-time 60 --retry 2 --retry-delay 5 --max-filesize 20000000 \
  --user-agent "OpenAntiquity-CI (+https://github.com/robtaylor/openantiquity)" \
  --output "$RUNNER_TEMP/mdbook.tar.gz" \
  "https://github.com/rust-lang/mdBook/releases/download/v${MDBOOK_VERSION}/mdbook-v${MDBOOK_VERSION}-x86_64-unknown-linux-gnu.tar.gz"
echo "${MDBOOK_SHA256}  ${RUNNER_TEMP}/mdbook.tar.gz" | sha256sum --check --strict -
tar -xzf "$RUNNER_TEMP/mdbook.tar.gz" -C "$RUNNER_TEMP/mdbook-bin" mdbook
"$RUNNER_TEMP/mdbook-bin/mdbook" --version
echo "$RUNNER_TEMP/mdbook-bin" >> "$GITHUB_PATH"
"""
INSTALL_D2 = r"""mkdir "$RUNNER_TEMP/d2-bin"
curl --fail --silent --show-error --location \
  --proto '=https' --proto-redir '=https' --max-redirs 5 \
  --max-time 60 --retry 2 --retry-delay 5 --max-filesize 25000000 \
  --user-agent "OpenAntiquity-CI (+https://github.com/robtaylor/openantiquity)" \
  --output "$RUNNER_TEMP/d2.tar.gz" \
  "https://github.com/terrastruct/d2/releases/download/v${D2_VERSION}/d2-v${D2_VERSION}-linux-amd64.tar.gz"
echo "${D2_SHA256}  ${RUNNER_TEMP}/d2.tar.gz" | sha256sum --check --strict -
tar -xzf "$RUNNER_TEMP/d2.tar.gz" -C "$RUNNER_TEMP/d2-bin" --strip-components=2 "d2-v${D2_VERSION}/bin/d2"
"$RUNNER_TEMP/d2-bin/d2" --version
echo "$RUNNER_TEMP/d2-bin" >> "$GITHUB_PATH"
"""
# The size GitHub's record of the release gave on 2026-12-16 for d2-v0.9.0-linux-amd64.tar.gz.
D2_ARCHIVE_BYTES = 18_020_287
DOCS_TESTS = {
    "run": "uv run pytest tests/docs",
    "working-directory": "backend",
    "env": {"DOCS_REQUIRE_MDBOOK": "1", "DOCS_REQUIRE_D2": "1"},
}


def docs_step(named: str) -> tuple[int, dict[str, Any]]:
    """Where the Docs job's one step with this name or this `run` is, and the step."""
    found = [
        (at, step)
        for at, step in enumerate(steps(workflow(), "docs"))
        if named in (step.get("name"), step.get("run"))
    ]
    assert len(found) == 1, named
    return found[0]


def names(program: str) -> Callable[[Any], bool]:
    """Whether a value names `program` as a word of its own, in any case: in `D2_VERSION`, `d2-bin`,
    `DOCS_REQUIRE_MDBOOK` or `Install mdBook`, and not inside a hash."""
    word = re.compile(rf"(?<![0-9a-z]){re.escape(program)}(?![0-9a-z])", re.IGNORECASE)
    return lambda value: any(word.search(text) for text in strings(value))


@pytest.mark.parametrize("program", ["mdbook", "d2"])
def test_the_docs_job_installs_a_pinned_program_before_the_tests_that_read_documents(program: str) -> None:
    tool = INSTALLS[program]
    at, step = docs_step(tool.step)
    # No `if` and no `continue-on-error`: it always runs, and a failure of it fails the job.
    assert step.keys() == {"name", "shell", "env", "run"}
    # With `shell: bash` GitHub stops the step at a failure inside a pipeline too.
    assert step["shell"] == "bash"
    assert step["run"] == tool.run
    assert step["env"].keys() == {f"{tool.pin}_VERSION", f"{tool.pin}_SHA256"}
    assert re.fullmatch(r"\d+\.\d+\.\d+", step["env"][f"{tool.pin}_VERSION"])
    assert re.fullmatch(r"[0-9a-f]{64}", step["env"][f"{tool.pin}_SHA256"])
    assert at < docs_step(DOCS_TESTS["run"])[0]


def test_the_d2_step_s_limit_on_a_download_fits_the_release_s_archive() -> None:
    """d2's archive is 18 MB, so its step has a limit of its own, with room for a later release."""
    words = docs_step("Install d2")[1]["run"].split()
    limit = int(words[words.index("--max-filesize") + 1])
    assert D2_ARCHIVE_BYTES < limit <= 2 * D2_ARCHIVE_BYTES


def test_the_docs_job_s_tests_must_have_mdbook_and_d2() -> None:
    """With the variables, a test that builds a site or renders a diagram fails there, not skips, when
    mdBook or d2 is missing. The step has no `if` and no `continue-on-error` either."""
    assert docs_step(DOCS_TESTS["run"])[1] == DOCS_TESTS


@pytest.mark.parametrize("program", ["mdbook", "d2"])
def test_nothing_else_in_ci_installs_the_program_or_requires_it(program: str) -> None:
    """No step but its install step and the tests' names it, and neither do a job's or the workflow's
    own settings, which reach every step under them."""
    named = names(program)
    ours = {docs_step(INSTALLS[program].step)[0], docs_step(DOCS_TESTS["run"])[0]}
    for at in ours:
        assert named(steps(workflow(), "docs")[at]), "the reader finds the program in its own steps"
    assert not named({key: value for key, value in workflow().items() if key != "jobs"})
    for name, job in jobs(workflow()).items():
        assert not named({key: value for key, value in job.items() if key != "steps"}), name
        for at, step in enumerate(steps(workflow(), name)):
            if name == "docs" and at in ours:
                continue
            assert not named(step), (name, at)


@pytest.mark.parametrize(
    ("program", "text", "named"),
    [
        ("d2", "D2_VERSION", True),
        ("d2", "$RUNNER_TEMP/d2-bin", True),
        ("d2", "DOCS_REQUIRE_D2", True),
        ("d2", "Install d2", True),
        ("d2", "actions/checkout@3d2c42e5aac5ba805825da76410c181273ba90b1", False),
        ("d2", "a0d2", False),
        ("d2", "d21", False),
        ("mdbook", "Install mdBook", True),
        ("mdbook", "MDBOOK_SHA256", True),
        ("mdbook", "$RUNNER_TEMP/mdbook-bin", True),
        ("mdbook", "notmdbooks", False),
    ],
)
def test_the_reader_of_a_program_s_name_finds_the_word_and_not_a_part_of_one(
    program: str, text: str, named: bool
) -> None:
    assert names(program)(text) is named


def test_the_docs_job_caches_no_mdbook() -> None:
    uses = [str(step.get("uses", "")) for step in steps(workflow(), "docs")]
    assert not any(used.startswith("actions/cache") for used in uses)


# --- the Docs job builds and saves a pull request's site -------------------------------------------
#
# Decision 0057: on a pull request or a review, the Docs job's last two steps build the docs with the
# pull request's own builder and save the site as the artifact `docs-site`, which `docs-site.yml`'s
# `preview` job fetches once CI's run has ended. They come after the tests, so a run holds the artifact
# only when the Docs job passed.

FOR_A_PULL_REQUEST = "github.event_name == 'pull_request' || github.event_name == 'pull_request_review'"
BUILD_THE_SITE = {
    "name": "Build the site",
    "if": FOR_A_PULL_REQUEST,
    "env": {
        "HEAD": "${{ github.event.review.commit_id || github.event.pull_request.head.sha }}",
        "PR": "${{ github.event.pull_request.number }}",
    },
    "run": 'uv run docs/scripts/build-book.py --ref "$HEAD" --title "OpenAntiquity (pull request $PR)"',
}
UPLOAD = "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9"
SAVE_THE_SITE = {
    "name": "Save the site",
    "if": FOR_A_PULL_REQUEST,
    "uses": UPLOAD,
    "with": {
        "name": "docs-site",
        "path": ".book/html",
        "retention-days": 1,
        "overwrite": True,
        "if-no-files-found": "error",
    },
}


def built_and_saved() -> list[dict[str, Any]]:
    """The Docs job's last two steps, as the file has them."""
    return steps(workflow(), "docs")[-2:]


def test_the_docs_job_ends_by_building_the_site_and_saving_it() -> None:
    *before, build, save = steps(workflow(), "docs")
    assert build == BUILD_THE_SITE
    assert save == SAVE_THE_SITE
    assert before[-1] == DOCS_TESTS, "the site is built only once the tests that read documents pass"


def test_the_site_is_saved_with_the_upload_action_ci_already_pins() -> None:
    pins = {
        str(step["uses"])
        for job in jobs(workflow()).values()
        for step in job.get("steps", [])
        if str(step.get("uses", "")).startswith("actions/upload-artifact@")
    }
    assert pins == {UPLOAD}


def test_the_saved_site_is_the_folder_book_toml_has_the_build_write() -> None:
    book = tomllib.loads((REPO_ROOT / "book.toml").read_text())
    _, save = built_and_saved()
    assert save["with"]["path"] == book["build"]["build-dir"]


@pytest.mark.parametrize(
    ("contexts", "builds"),
    [
        pytest.param(github("push", {"ref": "refs/heads/main"}, "refs/heads/main"), False, id="a push"),
        pytest.param(opened(OWNER, "a-feature"), True, id="a pull request"),
        pytest.param(opened("someone", "claude/x", "synchronize"), True, id="an agent's push"),
        pytest.param(reviewed(), True, id="a review"),
        pytest.param(github("workflow_dispatch", {}, "refs/heads/main"), False, id="started by hand"),
    ],
)
def test_the_site_is_built_and_saved_for_a_pull_request_or_a_review_alone(
    contexts: dict[str, Any], builds: bool
) -> None:
    for step in built_and_saved():
        assert truthy(evaluate(step["if"], contexts)) is builds


@pytest.mark.parametrize(
    ("contexts", "head"),
    [
        pytest.param(opened(OWNER, "a-feature"), HEAD, id="a pull request's head"),
        pytest.param(reviewed(commit=OLDER), OLDER, id="the commit a review names"),
    ],
)
def test_the_build_links_out_at_the_head_and_names_the_pull_request(
    contexts: dict[str, Any], head: str
) -> None:
    build, _ = built_and_saved()
    env = {name: text_of(evaluate(value, contexts)) for name, value in build["env"].items()}
    assert env == {"HEAD": head, "PR": "5"}


def longest_pull_request_number() -> str:
    """The longest number `preview_pr.pull_request` takes."""
    taken = ""
    while True:
        try:
            preview_pr.pull_request(taken + "9")
        except argparse.ArgumentTypeError:
            assert taken, "it takes no number at all"
            return taken
        taken += "9"


def test_the_build_s_title_fits_what_the_builder_takes() -> None:
    """The longest pull request number the previews take still gives a title the builder takes."""
    scripts = REPO_ROOT / "docs" / "scripts"
    # The builder imports doctool from beside itself, as `uv run` gives it.
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    builder = load_script(scripts / "build-book.py")
    build, _ = built_and_saved()
    title = build["run"].split("--title ", 1)[1].strip('"').replace("$PR", longest_pull_request_number())
    assert "$" not in title
    assert not builder.unfit_title(title)


def test_no_job_is_given_more_than_reading_the_repository() -> None:
    """A pull request's own scripts and tests run in these jobs."""
    reading = {"contents": "read"}
    assert workflow()["permissions"] == reading
    for name, job in jobs(workflow()).items():
        assert job.get("permissions", reading) == reading, name
        assert "environment" not in job, name


# Stands in for `curl`: notes each word it was given on a line of its own, copies the archive it is
# handed to the path after `--output`, and ends as it is told.
CURL = """#!/bin/sh
printf '%s\\n' "$@" > "$CURL_LOG"
out=
while [ "$#" -gt 0 ]; do
  if [ "$1" = "--output" ]; then out="$2"; fi
  shift
done
if [ -n "$CURL_ARCHIVE" ]; then cp "$CURL_ARCHIVE" "$out"; fi
exit "${CURL_STATUS:-0}"
"""
STAND_IN_MDBOOK = "#!/bin/sh\necho 'mdbook v1.2.3 (a stand-in)'\n"
STAND_IN_D2 = "#!/bin/sh\necho 'v1.2.3 (a stand-in d2)'\n"
BROKEN = "#!/bin/sh\nexit 1\n"


def archive(members: dict[str, str]) -> bytes:
    """A `.tar.gz` of these programs."""
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w:gz") as tar:
        for name, source in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(source.encode())
            member.mode = 0o755
            tar.addfile(member, io.BytesIO(source.encode()))
    return held.getvalue()


class Install(NamedTuple):
    """A program the Docs job installs: its step's name and exact lines, the folder the step makes
    under RUNNER_TEMP, the start of its pins' names, the file it downloads, and, for version 1.2.3, the
    address it asks for, an archive laid out as the release is, and what the stand-in program in it
    prints."""

    step: str
    run: str
    folder: str
    pin: str
    download: str
    address: str
    release: bytes
    says: str


INSTALLS = {
    "mdbook": Install(
        step="Install mdBook",
        run=INSTALL_MDBOOK,
        folder="mdbook-bin",
        pin="MDBOOK",
        download="mdbook.tar.gz",
        address="https://github.com/rust-lang/mdBook/releases/download/v1.2.3/mdbook-v1.2.3-x86_64-unknown-linux-gnu.tar.gz",
        # mdBook's release holds the program at its top; anything else stays in the archive.
        release=archive({"extra": "x\n", "mdbook": STAND_IN_MDBOOK, "zz/more": "x\n"}),
        says="mdbook v1.2.3 (a stand-in)",
    ),
    "d2": Install(
        step="Install d2",
        run=INSTALL_D2,
        folder="d2-bin",
        pin="D2",
        download="d2.tar.gz",
        address="https://github.com/terrastruct/d2/releases/download/v1.2.3/d2-v1.2.3-linux-amd64.tar.gz",
        # d2's release holds the program at d2-v<version>/bin/d2, beside its manual and scripts.
        release=archive(
            {
                "d2-v1.2.3/README.md": "# d2\n",
                "d2-v1.2.3/bin/d2": STAND_IN_D2,
                "d2-v1.2.3/man/d2.1": "d2\n",
                "d2-v1.2.3/scripts/install.sh": "#!/bin/sh\n",
            }
        ),
        says="v1.2.3 (a stand-in d2)",
    ),
}


class Ran(NamedTuple):
    """What a run of the step left."""

    done: subprocess.CompletedProcess[str]
    temp: Path
    # The words `curl` was given, or None when it was never run.
    asked: list[str] | None
    # The names in the folder the step makes, or None when there is no folder.
    holds: list[str] | None
    path_lines: str


def run_install_step(
    tmp_path: Path, tool: Install, served: bytes | None, *, sha256: str | None = None, curl_status: int = 0
) -> Ran:
    """Run `tool`'s install step in the Docs job, its own text, as GitHub runs a step whose shell is
    `bash`, with a stand-in `curl` that hands over `served`. The version is 1.2.3, and the pin is
    `sha256`, or the hash of `served` when none is given."""
    if shutil.which("sha256sum") is None:
        pytest.skip("sha256sum isn't installed here; GitHub's runners have it")
    bin_dir = tmp_path / "bin"
    install_stand_in(bin_dir, "curl", CURL)
    # A space in the path, which the step's quoting has to carry.
    temp = tmp_path / "runner temp"
    temp.mkdir(exist_ok=True)
    log = tmp_path / "curl-asked"
    handed = tmp_path / "served.tar.gz"
    if served is not None:
        handed.write_bytes(served)
    if sha256 is None:
        sha256 = hashlib.sha256(served or b"").hexdigest()
    github_path = tmp_path / "github-path"
    script = tmp_path / "step.sh"
    script.write_text(docs_step(tool.step)[1]["run"])
    done = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
        env=script_env(
            bin_dir,
            RUNNER_TEMP=str(temp),
            GITHUB_PATH=str(github_path),
            **{f"{tool.pin}_VERSION": "1.2.3", f"{tool.pin}_SHA256": sha256},
            CURL_LOG=str(log),
            CURL_ARCHIVE=str(handed) if served is not None else "",
            CURL_STATUS=str(curl_status),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    folder = temp / tool.folder
    return Ran(
        done=done,
        temp=temp,
        asked=log.read_text().splitlines() if log.exists() else None,
        holds=sorted(entry.name for entry in folder.iterdir()) if folder.is_dir() else None,
        path_lines=github_path.read_text() if github_path.exists() else "",
    )


@pytest.mark.parametrize("program", sorted(INSTALLS))
def test_the_step_puts_the_one_program_in_a_folder_of_its_own_and_that_folder_on_the_path(
    tmp_path: Path, program: str
) -> None:
    """Whatever else the release's archive holds stays in it."""
    tool = INSTALLS[program]
    step = run_install_step(tmp_path, tool, tool.release)

    assert step.done.returncode == 0, step.done
    assert step.holds == [program]
    assert step.path_lines == f"{step.temp}/{tool.folder}\n"
    assert tool.says in step.done.stdout, "the log records the version that runs"
    # The flags are held with the step's lines. A run shows the version reaches the address, and
    # that the path with a space in it stays one word.
    assert step.asked is not None
    assert step.asked[-1] == tool.address
    assert step.asked[step.asked.index("--output") + 1] == f"{step.temp}/{tool.download}"


@pytest.mark.parametrize("program", sorted(INSTALLS))
@pytest.mark.parametrize(
    ("sha256", "curl_status", "served"),
    [
        pytest.param("0" * 64, 0, True, id="another hash: nothing is unpacked"),
        pytest.param(None, 22, False, id="curl fails and gives nothing"),
        # The right bytes are on the disk, and only the shell's stop at a failure ends the step.
        pytest.param(None, 18, True, id="curl fails after the whole archive arrived"),
    ],
)
def test_the_step_fails_on_a_download_that_fails_or_doesn_t_match_and_puts_nothing_on_the_path(
    tmp_path: Path, program: str, sha256: str | None, curl_status: int, served: bool
) -> None:
    tool = INSTALLS[program]
    step = run_install_step(
        tmp_path, tool, tool.release if served else None, sha256=sha256, curl_status=curl_status
    )

    assert step.done.returncode != 0, step.done
    assert step.path_lines == ""
    assert step.holds == []
    assert step.asked is not None, "it got as far as the download"


@pytest.mark.parametrize(
    ("program", "served", "holds"),
    [
        pytest.param(
            "mdbook", archive({"other": STAND_IN_MDBOOK}), [], id="mdbook: the archive holds no mdbook"
        ),
        pytest.param(
            "mdbook", archive({"mdbook": BROKEN}), ["mdbook"], id="mdbook: a program that can't run"
        ),
        pytest.param("d2", archive({"d2": STAND_IN_D2}), [], id="d2: the program at the archive's top"),
        pytest.param("d2", archive({"d2-v9.9.9/bin/d2": STAND_IN_D2}), [], id="d2: another version's folder"),
        pytest.param("d2", archive({"d2-v1.2.3/bin/d2": BROKEN}), ["d2"], id="d2: a program that can't run"),
    ],
)
def test_the_step_fails_on_an_archive_laid_out_otherwise_and_puts_nothing_on_the_path(
    tmp_path: Path, program: str, served: bytes, holds: list[str]
) -> None:
    step = run_install_step(tmp_path, INSTALLS[program], served)

    assert step.done.returncode != 0, step.done
    assert step.path_lines == ""
    assert step.holds == holds
    assert step.asked is not None, "it got as far as the download"


@pytest.mark.parametrize("program", sorted(INSTALLS))
def test_the_step_refuses_a_folder_that_is_already_there(tmp_path: Path, program: str) -> None:
    """Whatever is in the folder would be on the path beside the program."""
    tool = INSTALLS[program]
    planted = tmp_path / "runner temp" / tool.folder / "git"
    planted.parent.mkdir(parents=True)
    planted.write_text("#!/bin/sh\n")

    step = run_install_step(tmp_path, tool, tool.release)

    assert step.done.returncode != 0, step.done
    assert step.path_lines == ""
    assert step.asked is None, "nothing was downloaded"
    assert step.holds == ["git"]


def test_every_checkout_takes_the_reviewed_commit_on_a_review() -> None:
    """On a review GitHub checks out the merge it last made, which can be of an older head. The commit
    the owner approved is the one tested. On a push or a pull request the value is empty, and the
    checkout takes the commit GitHub gives the event, as before."""
    for name, job in jobs(workflow()).items():
        checkouts = [
            s for s in job.get("steps", []) if str(s.get("uses", "")).startswith("actions/checkout@")
        ]
        if name == "gate":
            # `main`'s script, never the pull request's: see `test_the_gate_s_steps_are_the_documents_steps`.
            assert len(checkouts) == 1
            continue
        assert len(checkouts) == 1, name
        assert checkouts[0]["with"] == {"ref": "${{ github.event.review.commit_id }}"}, name
    assert evaluate("${{ github.event.review.commit_id }}", reviewed()) == HEAD
    assert text_of(evaluate("${{ github.event.review.commit_id }}", opened("x", "y"))) == ""


GROUP = (
    "ci-${{ github.event.pull_request.number && format('pr-{0}', github.event.pull_request.number)"
    " || github.ref }}"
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
        assert on_push == "ci-pr-5"
        for state in ("approved", "commented", "changes_requested"):
            assert group_of(reviewed(author=author, branch=branch, state=state)) != on_push
    assert group_of(github("push", {}, "refs/heads/main")) == "ci-refs/heads/main"


def test_each_review_has_a_group_of_its_own() -> None:
    """So a comment-only review never cancels the run an approval started."""
    approval = group_of(reviewed(review_id=101))
    comment = group_of(reviewed(state="commented", review_id=102))
    assert approval == "ci-pr-5-review-101"
    assert comment == "ci-pr-5-review-102"


def test_a_merged_pull_request_s_run_never_cancels_main_s() -> None:
    """Seen on 2026-12-15: a branch was pushed and `main` fast-forwarded to it seconds later. The pull
    request's `synchronize` run, created after the merge, had `refs/heads/main` as its ref, took
    `main`'s group, and cancelled the push's run on `main`. A pull request's run is named by its number."""
    merged = github(
        "pull_request",
        {"action": "synchronize", "pull_request": pull_request(OWNER, "a-feature")},
        "refs/heads/main",
    )
    on_main = group_of(github("push", {"ref": "refs/heads/main"}, "refs/heads/main"))
    assert group_of(merged) == "ci-pr-5"
    assert on_main == "ci-refs/heads/main"
    assert group_of(merged) != on_main


def test_two_pushes_to_one_pull_request_share_a_group() -> None:
    """So the later push cancels the earlier one's run, whatever ref GitHub gives each."""
    first = github(
        "pull_request", {"action": "synchronize", "pull_request": pull_request(OWNER, "a-feature")}
    )
    second = github(
        "pull_request",
        {"action": "synchronize", "pull_request": pull_request(OWNER, "a-feature", head=OLDER)},
        "refs/heads/main",
    )
    assert group_of(first) == group_of(second) == "ci-pr-5"


def test_the_comment_at_the_top_says_where_the_rule_lives() -> None:
    head = (WORKFLOWS_DIR / NAME).read_text().split("\nname:", 1)[0]
    words = " ".join(line.lstrip("# ") for line in head.splitlines())
    for said in (
        "pull request's own copy",
        "collaborator",
        ".github/",
        "approves",
        "`/preview`",
        "startsWith",
        "documents alone",
        "`main`'s copy",
        "A push never skips",
        "could always change this file itself",
        "skipped",
    ):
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
        ("github.event.list[0].number", 5),
        ("github.event.list[1].number", None),
        ("github.event.nothing[0].number", None),
        ("github.event_name == 'push' || github.event_name == 'pull_request'", True),
    ],
)
def test_the_reader_follows_githubs_rules(expression: str, value: Any) -> None:
    assert evaluate(expression, github("pull_request", {"list": [{"number": 5}]})) == value


def test_the_reader_refuses_what_it_doesnt_know() -> None:
    with pytest.raises(AssertionError):
        evaluate("contains(github.ref, 'x')", github("push", {}))
    with pytest.raises(AssertionError):
        evaluate("github.ref ~ 'x'", github("push", {}))
