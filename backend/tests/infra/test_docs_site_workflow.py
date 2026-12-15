"""`.github/workflows/docs-site.yml` publishes `main`'s docs site on the `gh-pages` branch.

One job builds `main`'s site with `main`'s script and runs `docs/scripts/publish-site.sh`, which pushes
the branch with the workflow's own token. So the job can write to the repository, and these tests hold
what it may do: what starts it, what it is given, its steps in order and what each runs. Its install of
mdBook is a copy of the Docs job's step in `ci.yml`, and is compared with that step, read from `ci.yml`
each time. The rules every workflow keeps, pinned actions, no `${{ }}` in a `run` and no cache in a job
that can write, are in `test_workflows.py` and `test_workflow_caches.py`.
"""

from __future__ import annotations

import functools
import tomllib
from typing import Any

from tests.infra.support import REPO_ROOT, jobs, load_workflow, secrets_named, steps, triggers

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


@functools.cache
def workflow() -> dict[Any, Any]:
    return load_workflow(NAME)


@functools.cache
def ci_workflow() -> dict[Any, Any]:
    return load_workflow("ci.yml")


def publish_steps() -> list[dict[str, Any]]:
    return steps(workflow(), "publish")


def ci_docs_step(starts: str) -> dict[str, Any]:
    """The Docs job's one step in `ci.yml` with this name, or whose action starts so."""
    found = [
        step
        for step in steps(ci_workflow(), "docs")
        if step.get("name") == starts or str(step.get("uses", "")).startswith(starts)
    ]
    assert len(found) == 1, starts
    return found[0]


def test_it_runs_on_a_push_to_main_and_by_hand_whatever_the_push_changed() -> None:
    """No `paths`: a push that leaves the docs as they were builds the same tree and pushes nothing."""
    assert triggers(workflow()) == {"push": {"branches": ["main"]}, "workflow_dispatch": None}


def test_the_workflow_gives_nothing_and_runs_bash() -> None:
    assert workflow()["permissions"] == {}
    # Named, the shell is bash with pipefail.
    assert workflow()["defaults"] == {"run": {"shell": "bash"}}


def test_a_newer_run_on_the_same_ref_cancels_the_older() -> None:
    """A run started on another branch is in a group of its own, and cancels nothing of `main`'s."""
    assert workflow()["concurrency"] == {"group": "docs-site-${{ github.ref }}", "cancel-in-progress": True}


def test_one_job_writes_the_repository_s_contents_and_nothing_more_and_only_on_main() -> None:
    assert list(jobs(workflow())) == ["publish"]
    job = jobs(workflow())["publish"]
    assert {key: value for key, value in job.items() if key not in ("steps", "timeout-minutes")} == {
        "runs-on": "ubuntu-24.04",
        "permissions": {"contents": "write"},
        "if": "github.ref == 'refs/heads/main'",
    }
    assert 0 < job["timeout-minutes"] <= 15
    assert secrets_named(workflow()) == []


def test_the_steps_are_these_in_this_order_and_the_job_runs_no_other_script() -> None:
    """The checkout, mdBook and uv are each compared whole below, so none of them holds a `run` of its own.
    Neither the build nor the publish can be skipped, fail unnoticed, or run in another folder or shell."""
    checkout, _mdbook, uv, build, publish = publish_steps()
    assert str(checkout["uses"]).startswith("actions/checkout@")
    assert str(uv["uses"]).startswith("astral-sh/setup-uv@")
    assert build["run"] == BUILD
    assert publish["run"] == PUBLISH
    assert build.keys() <= {"name", "run"}
    assert publish.keys() <= {"name", "env", "run"}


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


def test_uv_is_ci_s_with_its_cache_off() -> None:
    uv = publish_steps()[2]
    ci_uv = ci_docs_step("astral-sh/setup-uv@")
    assert uv == {
        "uses": ci_uv["uses"],
        "with": {"version": ci_uv["with"]["version"], "enable-cache": False},
    }


def test_the_publish_commits_as_github_actions_bot() -> None:
    assert publish_steps()[4]["env"] == IDENTITY
