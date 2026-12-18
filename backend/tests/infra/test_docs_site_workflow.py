"""`.github/workflows/docs-site.yml` publishes `main`'s docs site on the `gh-pages` branch, and a preview
for each pull request that changes the docs.

`publish` builds `main`'s site with `main`'s script and runs `docs/scripts/publish-site.sh`, which pushes
the branch with the workflow's own token. `preview` runs when CI's run ends, decides with `main`'s
`infra/docs_preview.py` whether the pull request's site may be published, fetches the site CI built as
data, checks it, and publishes it under `pr-preview/pr-N/` or takes it away (Decision 0057). Both can
write to the repository, so these tests hold what each may do: what starts it, what it is given, its
steps in order and what each runs. `publish`'s installs of mdBook and d2 are copies of the Docs job's
steps in `ci.yml`, and are compared with those steps, read from `ci.yml` each time. The rules every
workflow keeps, pinned actions, no `${{ }}` in a `run` and no cache in a job that can write, are in
`test_workflows.py` and `test_workflow_caches.py`.
"""

from __future__ import annotations

import functools
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

from tests.infra.support import (
    OWNERS_REVIEW,
    REPO_ROOT,
    evaluate,
    expressions,
    install_stand_in,
    jobs,
    load_workflow,
    script_env,
    secrets_named,
    steps,
    strings,
    triggers,
    truthy,
)

NAME = "docs-site.yml"
BUILD = "uv run docs/scripts/build-book.py --ref main"
PUBLISH = "bash docs/scripts/publish-site.sh site .book/html"
BOT = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
IDENTITY = {
    "GIT_AUTHOR_NAME": BOT,
    "GIT_AUTHOR_EMAIL": BOT_EMAIL,
    "GIT_COMMITTER_NAME": BOT,
    "GIT_COMMITTER_EMAIL": BOT_EMAIL,
}
OWNER = "robtaylor"
REPOSITORY = "robtaylor/openantiquity"
DOWNLOAD = "actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333"
FOR_PUBLISH = "steps.plan.outputs.plan == 'publish'"
FOR_REMOVE = "steps.plan.outputs.plan == 'remove'"
FOR_EITHER = f"{FOR_PUBLISH} || {FOR_REMOVE}"
PR_FROM_PLAN = "${{ steps.plan.outputs.pr }}"
SITE_IN = '"$RUNNER_TEMP/docs-site-in"'


@functools.cache
def workflow() -> dict[Any, Any]:
    return load_workflow(NAME)


@functools.cache
def ci_workflow() -> dict[Any, Any]:
    return load_workflow("ci.yml")


@functools.cache
def agent_fix_workflow() -> dict[Any, Any]:
    return load_workflow("agent-fix.yml")


def publish_steps() -> list[dict[str, Any]]:
    return steps(workflow(), "publish")


def preview_steps() -> list[dict[str, Any]]:
    return steps(workflow(), "preview")


def ci_docs_step(starts: str) -> dict[str, Any]:
    """The Docs job's one step in `ci.yml` with this name, or whose action starts so."""
    found = [
        step
        for step in steps(ci_workflow(), "docs")
        if step.get("name") == starts or str(step.get("uses", "")).startswith(starts)
    ]
    assert len(found) == 1, starts
    return found[0]


def test_it_runs_on_a_push_to_main_by_hand_and_when_ci_s_run_ends() -> None:
    """No `paths`: a push that leaves the docs as they were builds the same tree and pushes nothing. CI's
    run ends whatever its conclusion, and `preview` decides for itself."""
    assert triggers(workflow()) == {
        "push": {"branches": ["main"]},
        "workflow_dispatch": None,
        "workflow_run": {"workflows": ["CI"], "types": ["completed"]},
    }


def test_the_workflow_gives_nothing_and_runs_bash() -> None:
    assert workflow()["permissions"] == {}
    # Named, the shell is bash with pipefail.
    assert workflow()["defaults"] == {"run": {"shell": "bash"}}


def test_both_jobs_commit_as_github_actions_bot_set_once_for_the_workflow() -> None:
    """A commit needs an author, and a runner has none configured. No job or step says it again, so the
    two jobs can't come to commit as different names."""
    assert workflow()["env"] == IDENTITY
    for name, job in jobs(workflow()).items():
        assert not IDENTITY.keys() & (job.get("env") or {}).keys(), name
        for step in job["steps"]:
            assert not IDENTITY.keys() & (step.get("env") or {}).keys(), (name, step.get("name"))


def test_only_publish_has_a_concurrency_rule_and_a_newer_run_on_its_ref_cancels_the_older() -> None:
    """A `workflow_run` run's ref is `main` whatever started it, so a rule for the whole workflow would
    let a CI run's ending cancel a publish of `main`'s site. A run started on another branch is in a
    group of its own, and cancels nothing of `main`'s."""
    assert "concurrency" not in workflow()
    assert jobs(workflow())["publish"]["concurrency"] == {
        "group": "docs-site-${{ github.ref }}",
        "cancel-in-progress": True,
    }
    assert "concurrency" not in jobs(workflow())["preview"]


def test_the_jobs_are_publish_and_preview_and_no_secret_is_named() -> None:
    assert list(jobs(workflow())) == ["publish", "preview"]
    assert secrets_named(workflow()) == []
    for job in jobs(workflow()).values():
        assert "environment" not in job


# publish


PUBLISH_IF = "github.event_name != 'workflow_run' && github.ref == 'refs/heads/main'"


def test_publish_writes_contents_reads_pull_requests_and_runs_only_for_main() -> None:
    job = jobs(workflow())["publish"]
    shape = {
        key: value for key, value in job.items() if key not in ("steps", "timeout-minutes", "concurrency")
    }
    assert shape == {
        "runs-on": "ubuntu-24.04",
        "permissions": {"contents": "write", "pull-requests": "read"},
        "if": PUBLISH_IF,
    }
    assert 0 < job["timeout-minutes"] <= 15


def github(event_name: str, ref: str = "refs/heads/main", **event: Any) -> dict[str, Any]:
    return {
        "github": {
            "event_name": event_name,
            "ref": ref,
            "repository": REPOSITORY,
            "repository_owner": OWNER,
            "event": event,
        }
    }


@pytest.mark.parametrize(
    ("contexts", "runs"),
    [
        pytest.param(github("push"), True, id="a push to main"),
        pytest.param(github("workflow_dispatch"), True, id="main, by hand"),
        pytest.param(
            github("workflow_dispatch", "refs/heads/a-feature"), False, id="another branch, by hand"
        ),
        # A workflow_run run's ref is main whatever started CI's run.
        pytest.param(github("workflow_run"), False, id="CI's run ending"),
    ],
)
def test_publish_runs_for_a_push_or_by_hand_on_main_alone(contexts: dict[str, Any], runs: bool) -> None:
    assert truthy(evaluate(jobs(workflow())["publish"]["if"], contexts)) is runs


def test_publish_s_steps_are_these_in_this_order_and_it_runs_no_other_script() -> None:
    """The checkout, mdBook, d2, uv and the list of closed pull requests are each compared whole below,
    so none of them holds a `run` of its own. Neither the build nor the publish can be skipped, fail
    unnoticed, or run in another folder or shell."""
    checkout, _mdbook, _d2, uv, build, closed, publish = publish_steps()
    assert str(checkout["uses"]).startswith("actions/checkout@")
    assert str(uv["uses"]).startswith("astral-sh/setup-uv@")
    assert build["run"] == BUILD
    assert closed == CLOSED_STEP
    assert publish["run"] == PUBLISH
    assert build.keys() <= {"name", "run"}
    assert publish.keys() <= {"name", "run"}


def test_the_publish_takes_the_folder_the_build_writes() -> None:
    book = tomllib.loads((REPO_ROOT / "book.toml").read_text())
    assert PUBLISH.endswith(f" site {book['build']['build-dir']}")


def test_the_checkout_takes_main_and_keeps_its_credentials_for_the_push() -> None:
    """Every run, one started again later included, builds `main`'s head as it is then. The action keeps
    the workflow's token for git by default, and the push needs it."""
    checkout = publish_steps()[0]
    assert checkout == {"uses": ci_docs_step("actions/checkout@")["uses"], "with": {"ref": "main"}}


def test_the_mdbook_step_is_the_docs_job_s_word_for_word() -> None:
    """A job that can write may use no action from the checkout, so the step is copied, not shared."""
    assert publish_steps()[1] == ci_docs_step("Install mdBook")


def test_the_d2_step_is_the_docs_job_s_word_for_word() -> None:
    """`publish` renders `main`'s diagrams, with the d2 the Docs job renders a pull request's with."""
    assert publish_steps()[2] == ci_docs_step("Install d2")


def test_uv_is_ci_s_with_its_cache_off() -> None:
    uv = publish_steps()[3]
    ci_uv = ci_docs_step("astral-sh/setup-uv@")
    assert uv == {
        "uses": ci_uv["uses"],
        "with": {"version": ci_uv["with"]["version"], "enable-cache": False},
    }


# The list of closed pull requests, whose previews each publish takes away


CLOSED_RUN = """\
if closed="$(gh api "repos/$GITHUB_REPOSITORY/pulls?state=closed&sort=updated&direction=desc&per_page=100" \\
  --jq '[.[].number] | join(" ")')" && [[ "$closed" =~ ^[0-9\\ ]*$ ]]; then
  echo "PREVIEW_CLOSED=$closed" >> "$GITHUB_ENV"
else
  echo "::warning::GitHub didn't list the closed pull requests, so no preview of one is taken away this time."
fi
"""
CLOSED_STEP = {
    "name": "List the closed pull requests",
    "env": {"GH_TOKEN": "${{ github.token }}"},
    "run": CLOSED_RUN,
}
# Stands in for `gh`: notes what it was asked, prints what it is told, and ends as it is told.
GH = """#!/bin/sh
printf '%s\\n' "$@" > "$GH_LOG"
printf '%s' "$GH_SAYS"
exit "${GH_STATUS:-0}"
"""


def run_closed_step(
    tmp_path: Path, says: str, status: int = 0
) -> tuple[subprocess.CompletedProcess[str], str]:
    """The step's own shell, run as GitHub runs it, against a stand-in for `gh`: its result, and what it
    wrote to `$GITHUB_ENV`."""
    bin_dir = tmp_path / "bin"
    install_stand_in(bin_dir, "gh", GH)
    environment = tmp_path / "github-env"
    environment.touch()
    done = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", CLOSED_STEP["run"]],
        env=script_env(
            bin_dir,
            drop=("GH_", "GITHUB_"),
            GITHUB_REPOSITORY=REPOSITORY,
            GITHUB_ENV=str(environment),
            GH_LOG=str(tmp_path / "asked"),
            GH_SAYS=says,
            GH_STATUS=str(status),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return done, environment.read_text()


def test_the_closed_pull_requests_go_to_the_publish_in_one_request(tmp_path: Path) -> None:
    done, written = run_closed_step(tmp_path, "41 40 7")

    assert done.returncode == 0, done.stderr
    assert written == "PREVIEW_CLOSED=41 40 7\n"
    asked = (tmp_path / "asked").read_text().splitlines()
    assert asked == [
        "api",
        f"repos/{REPOSITORY}/pulls?state=closed&sort=updated&direction=desc&per_page=100",
        "--jq",
        '[.[].number] | join(" ")',
    ]


def test_no_closed_pull_request_writes_an_empty_list(tmp_path: Path) -> None:
    done, written = run_closed_step(tmp_path, "")

    assert done.returncode == 0, done.stderr
    assert written == "PREVIEW_CLOSED=\n"


@pytest.mark.parametrize(
    ("says", "status"),
    [
        ("", 1),
        ("41 40", 1),
        ("41\nPATH=/tmp", 0),
        ("41 x", 0),
        ("::error::x", 0),
    ],
    ids=["gh fails", "gh fails after printing", "a second line", "not a number", "a command"],
)
def test_a_failed_or_odd_answer_leaves_the_list_empty_says_so_and_the_publish_goes_on(
    tmp_path: Path, says: str, status: int
) -> None:
    done, written = run_closed_step(tmp_path, says, status)

    assert done.returncode == 0, done.stderr
    assert written == ""
    assert done.stdout.startswith("::warning::GitHub didn't list the closed pull requests")
    assert "::error::" not in done.stdout


# preview

PREVIEW_IF = (
    "github.event_name == 'workflow_run' && "
    "github.event.workflow_run.head_repository.full_name == github.repository && "
    "github.event.workflow_run.pull_requests[0].number && "
    "(github.event.workflow_run.event == 'pull_request' || "
    f"(github.event.workflow_run.event == 'pull_request_review' && {OWNERS_REVIEW}))"
)
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
# The whole of `main`, as `publish` checks it out. The checkout keeps the workflow's token for git, which
# the push needs, and is whole because `publish-site.sh` stages the site through the checkout's git.
PREVIEW_CHECKOUT = {"uses": CHECKOUT, "with": {"ref": "main"}}


def test_preview_holds_four_permissions_no_environment_and_runs_only_for_ci_s_ending() -> None:
    job = jobs(workflow())["preview"]
    shape = {key: value for key, value in job.items() if key not in ("steps", "timeout-minutes")}
    assert shape == {
        "runs-on": "ubuntu-24.04",
        "permissions": {"contents": "write", "actions": "read", "pull-requests": "write", "pages": "read"},
        "if": PREVIEW_IF,
    }
    assert 0 < job["timeout-minutes"] <= 15


def ci_ran(
    event: str = "pull_request",
    *,
    head_repository: str | None = REPOSITORY,
    numbers: tuple[int, ...] = (7,),
    actor: str = "alice",
    triggering_actor: str | None = None,
    event_name: str = "workflow_run",
) -> dict[str, Any]:
    """The contexts of a run started when CI's run, for `event`, ended."""
    run = {
        "id": 555,
        "event": event,
        "head_sha": "a" * 40,
        "head_repository": {"full_name": head_repository} if head_repository else None,
        "pull_requests": [{"number": number} for number in numbers],
        "actor": {"login": actor},
        "triggering_actor": {"login": triggering_actor or actor},
    }
    return github(event_name, workflow_run=run)


@pytest.mark.parametrize(
    ("contexts", "runs"),
    [
        pytest.param(ci_ran(), True, id="a pull request's run"),
        pytest.param(ci_ran(actor="mallory"), True, id="a stranger's push: plan decides"),
        pytest.param(ci_ran(head_repository="stranger/openantiquity"), False, id="a fork's"),
        pytest.param(ci_ran(head_repository="ROBTAYLOR/OpenAntiquity"), True, id="ours, in another case"),
        pytest.param(ci_ran(head_repository=None), False, id="a deleted fork's"),
        pytest.param(ci_ran(numbers=()), False, id="no pull request named"),
        pytest.param(ci_ran(numbers=(7, 8)), True, id="two named: plan checks the first"),
        pytest.param(ci_ran("push"), False, id="a push to main"),
        pytest.param(ci_ran("workflow_dispatch"), False, id="CI started by hand"),
        pytest.param(ci_ran("pull_request_review", actor=OWNER), True, id="the owner's review"),
        pytest.param(ci_ran("pull_request_review", actor="mallory"), False, id="a stranger's review"),
        pytest.param(
            ci_ran("pull_request_review", actor=OWNER, triggering_actor="mallory"),
            False,
            id="the owner's review run again by someone else",
        ),
        pytest.param(
            ci_ran("pull_request_review", actor="mallory", triggering_actor=OWNER),
            False,
            id="a stranger's review run again by the owner",
        ),
        pytest.param(ci_ran(event_name="push"), False, id="a push to main, not CI's run"),
        pytest.param(ci_ran(event_name="workflow_dispatch"), False, id="by hand"),
    ],
)
def test_preview_runs_for_ci_s_run_for_this_repository_s_pull_request_or_the_owner_s_review(
    contexts: dict[str, Any], runs: bool
) -> None:
    assert truthy(evaluate(jobs(workflow())["preview"]["if"], contexts)) is runs


@pytest.mark.parametrize(
    ("contexts", "runs"),
    [
        pytest.param(ci_ran("pull_request_review", actor=OWNER), True, id="the owner, and the owner again"),
        pytest.param(
            ci_ran("pull_request_review", actor=OWNER, triggering_actor="mallory"), False, id="owner, another"
        ),
        pytest.param(
            ci_ran("pull_request_review", actor="mallory", triggering_actor=OWNER), False, id="another, owner"
        ),
        pytest.param(
            ci_ran("pull_request_review", actor=OWNER, numbers=()), False, id="no pull request named"
        ),
    ],
)
def test_a_review_s_run_starts_this_job_exactly_when_it_starts_the_app_previews(
    contexts: dict[str, Any], runs: bool
) -> None:
    """Both workflows run on CI's run for a review, and act for the same reviews."""
    decide = jobs(load_workflow("preview.yml"))["decide"]["if"]
    assert truthy(evaluate(decide, contexts)) is runs
    assert truthy(evaluate(jobs(workflow())["preview"]["if"], contexts)) is runs


PLAN_STEP = {
    "name": "Decide what the run does",
    "id": "plan",
    "env": {
        "GH_TOKEN": "${{ github.token }}",
        "EVENT": "${{ github.event.workflow_run.event }}",
        "HEAD_SHA": "${{ github.event.workflow_run.head_sha }}",
        "PR": "${{ github.event.workflow_run.pull_requests[0].number }}",
        "RUN_ID": "${{ github.event.workflow_run.id }}",
        "ACTOR": "${{ github.event.workflow_run.actor.login }}",
        "TRIGGERING_ACTOR": "${{ github.event.workflow_run.triggering_actor.login }}",
    },
    "run": (
        'python3 infra/docs_preview.py plan --event="$EVENT" --head="$HEAD_SHA" --pr="$PR" --run="$RUN_ID"'
        ' --actor="$ACTOR" --triggering-actor="$TRIGGERING_ACTOR" >> "$GITHUB_OUTPUT"'
    ),
}
FETCH_STEP = {
    "name": "Fetch the site CI built",
    "if": FOR_PUBLISH,
    "uses": DOWNLOAD,
    "with": {
        "name": "docs-site",
        "path": "${{ runner.temp }}/docs-site-in",
        "run-id": "${{ github.event.workflow_run.id }}",
        "github-token": "${{ github.token }}",
    },
}
CHECK_STEP = {
    "name": "Check the site",
    "if": FOR_PUBLISH,
    "run": f"python3 infra/docs_preview.py check {SITE_IN}",
}
PREVIEW_PUBLISH_STEP = {
    "name": "Publish the preview",
    "if": FOR_PUBLISH,
    "env": {"PR": PR_FROM_PLAN},
    "run": f'bash docs/scripts/publish-site.sh preview "$PR" {SITE_IN}',
}
PREVIEW_REMOVE_STEP = {
    "name": "Take the preview away",
    "if": FOR_REMOVE,
    "env": {"PR": PR_FROM_PLAN},
    "run": 'bash docs/scripts/publish-site.sh remove "$PR"',
}
COMMENT_STEP = {
    "name": "Say so on the pull request",
    "if": FOR_EITHER,
    "env": {
        "GH_TOKEN": "${{ github.token }}",
        "PLAN": "${{ steps.plan.outputs.plan }}",
        "PR": PR_FROM_PLAN,
        "HEAD_SHA": "${{ github.event.workflow_run.head_sha }}",
    },
    "run": 'python3 infra/docs_preview.py comment --pr="$PR" --head="$HEAD_SHA" --plan="$PLAN"',
}


def test_preview_s_steps_are_these_in_this_order() -> None:
    """Only the checkout and the plan have no `if`, so everything after runs on the plan's word. The
    closed-list step is `publish`'s, word for word, with that `if`."""
    checkout, plan, fetch, check, closed, publish, remove, comment = preview_steps()
    assert checkout == PREVIEW_CHECKOUT
    assert plan == PLAN_STEP
    assert fetch == FETCH_STEP
    assert check == CHECK_STEP
    assert closed == CLOSED_STEP | {"if": FOR_EITHER}
    assert publish == PREVIEW_PUBLISH_STEP
    assert remove == PREVIEW_REMOVE_STEP
    assert comment == COMMENT_STEP


def test_the_site_is_fetched_with_the_download_action_agent_fix_pins() -> None:
    pins = {
        str(step["uses"])
        for job in jobs(agent_fix_workflow()).values()
        for step in job.get("steps", [])
        if str(step.get("uses", "")).startswith("actions/download-artifact@")
    }
    assert pins == {DOWNLOAD}


def test_the_preview_checks_out_main_s_copy_of_the_actions_ci_pins() -> None:
    assert PREVIEW_CHECKOUT["uses"] == ci_docs_step("actions/checkout@")["uses"]


def test_the_preview_s_checkout_is_publish_s_and_isn_t_sparse() -> None:
    assert preview_steps()[0] == publish_steps()[0]
    assert not {"sparse-checkout", "sparse-checkout-cone-mode"} & preview_steps()[0]["with"].keys()


@pytest.mark.parametrize("plan", ["none", "remove", "", None, "PUBLISHED"])
def test_nothing_is_fetched_checked_or_published_unless_the_plan_is_publish(plan: str | None) -> None:
    outputs = {} if plan is None else {"plan": plan}
    contexts = {"steps": {"plan": {"outputs": outputs}}}
    _, _, fetch, check, _, publish, _, _ = preview_steps()
    for step in (fetch, check, publish):
        assert not truthy(evaluate(step["if"], contexts)), step["name"]


@pytest.mark.parametrize(
    ("plan", "ran"),
    [
        (
            "publish",
            [
                "Fetch the site CI built",
                "Check the site",
                "List the closed pull requests",
                "Publish the preview",
                "Say so on the pull request",
            ],
        ),
        ("remove", ["List the closed pull requests", "Take the preview away", "Say so on the pull request"]),
        ("none", []),
    ],
)
def test_each_plan_runs_its_own_steps(plan: str, ran: list[str]) -> None:
    contexts = {"steps": {"plan": {"outputs": {"plan": plan}}}}
    started = [
        step.get("name", "the checkout")
        for step in preview_steps()
        if "if" not in step or truthy(evaluate(step["if"], contexts))
    ]
    assert started == ["the checkout", "Decide what the run does", *ran]


def test_nothing_after_the_plan_reads_the_pull_request_from_the_event() -> None:
    """The number passed on is the one `plan` checked."""
    assert not any("pull_requests" in text for text in strings(preview_steps()[2:]))


def test_preview_runs_no_script_but_docs_preview_py_and_publish_site_sh() -> None:
    """Nothing from the fetched site is run, put on the path or read as settings."""
    commands = [str(step["run"]) for step in preview_steps() if "run" in step]
    for command in commands:
        if command == CLOSED_RUN:
            continue
        first = command.split()[:2]
        assert first in (["python3", "infra/docs_preview.py"], ["bash", "docs/scripts/publish-site.sh"]), (
            command
        )
    texts = strings(preview_steps())
    assert not any("GITHUB_PATH" in text for text in texts)
    assert not any("docs-site-in" in text and "GITHUB_ENV" in text for text in texts)


def test_every_value_from_the_event_reaches_a_step_through_env_or_with() -> None:
    for step in preview_steps():
        assert "${{" not in str(step.get("run", "")), step.get("name")
        for inner in expressions({key: value for key, value in step.items() if key in ("env", "with")}):
            assert inner.startswith(("github.", "steps.plan.outputs.", "runner.temp")), inner
