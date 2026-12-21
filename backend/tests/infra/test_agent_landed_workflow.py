"""`.github/workflows/agent-landed.yml` acts on each push to `main`: it starts the build of each plan the
push landed, and rebases each open agent pull request that conflicts with `main`.

These tests are allow-lists in the manner of `test_agent_fix_workflow.py`: each says what one part of the
workflow may be, so anything added to it fails until a test says it may be there.

    dispatch  actions: write, contents: read, pull-requests: read. Lists the plans the push landed and
              dispatches `agent-fix.yml` on `main` once for each, on a run's first attempt alone
    rebase    contents: write, pull-requests: write, a concurrency group of its own. Rebases each agent
              pull request that conflicts with `main`, with `main`'s scripts from a checkout the branch
              can't alter, and comments once for each head

Neither job holds a secret, names an environment, or checks out anything but `main`.
"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
from typing import Any

import pytest

from tests.infra.support import (
    REPO_ROOT,
    WORKFLOWS_DIR,
    evaluate,
    expressions,
    jobs,
    load_script,
    load_workflow,
    secrets_named,
    steps,
    triggers,
)

NAME = "agent-landed.yml"
agent_landed = load_script(REPO_ROOT / "infra" / "agent_landed.py")

CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
ON_MAIN = "github.event_name == 'push' && github.ref == 'refs/heads/main'"
REBASE_GROUP = "agent-landed-rebase"


@functools.cache
def workflow() -> dict[Any, Any]:
    return load_workflow(NAME)


def the_jobs() -> dict[str, dict[str, Any]]:
    return jobs(workflow())


def every_step() -> list[tuple[str, dict[str, Any]]]:
    return [(name, each) for name in the_jobs() for each in steps(workflow(), name)]


def test_it_runs_on_a_push_to_main_alone() -> None:
    assert triggers(workflow()) == {"push": {"branches": ["main"]}}


def test_the_workflow_is_these_keys_and_grants_nothing() -> None:
    """No concurrency at the top: a second push's run would wait behind the first, and a third would
    take the second's place, so a landed plan's dispatch could be dropped."""
    assert set(workflow()) - {"on", True} == {"name", "run-name", "permissions", "jobs"}
    assert workflow()["permissions"] == {}


def test_a_run_has_a_title_of_its_own() -> None:
    """Without one a run is titled with the head commit's message."""
    assert workflow()["run-name"] == "Agent flow after a push to main"


def test_it_has_two_jobs_with_exactly_these_permissions() -> None:
    assert {name: job["permissions"] for name, job in the_jobs().items()} == {
        "dispatch": {"actions": "write", "contents": "read", "pull-requests": "read"},
        "rebase": {"contents": "write", "pull-requests": "write"},
    }


def test_each_job_is_these_keys() -> None:
    common = {"name", "if", "runs-on", "timeout-minutes", "permissions", "steps"}
    assert set(the_jobs()["dispatch"]) == common
    assert set(the_jobs()["rebase"]) == common | {"concurrency"}
    for job in the_jobs().values():
        assert job["runs-on"] == "ubuntu-24.04"
    assert the_jobs()["dispatch"]["timeout-minutes"] == 5
    assert the_jobs()["rebase"]["timeout-minutes"] == 30


def test_only_the_rebase_has_a_concurrency_group_and_it_waits_rather_than_cancels() -> None:
    assert the_jobs()["rebase"]["concurrency"] == {"group": REBASE_GROUP, "cancel-in-progress": False}
    assert "concurrency" not in the_jobs()["dispatch"]


def test_the_dispatch_runs_on_a_push_to_main_on_a_first_attempt_alone() -> None:
    """A run again would start a second paid build of each plan."""
    assert the_jobs()["dispatch"]["if"] == f"{ON_MAIN} && github.run_attempt == 1"
    assert the_jobs()["rebase"]["if"] == ON_MAIN


@pytest.mark.parametrize(
    ("github", "dispatches", "rebases"),
    [
        ({"event_name": "push", "ref": "refs/heads/main", "run_attempt": 1}, True, True),
        ({"event_name": "push", "ref": "refs/heads/main", "run_attempt": 2}, False, True),
        ({"event_name": "push", "ref": "refs/heads/claude/issue-7", "run_attempt": 1}, False, False),
        ({"event_name": "workflow_dispatch", "ref": "refs/heads/main", "run_attempt": 1}, False, False),
    ],
)
def test_the_conditions_go_on_for_these_alone(
    github: dict[str, Any], dispatches: bool, rebases: bool
) -> None:
    context = {"github": github}
    assert bool(evaluate(the_jobs()["dispatch"]["if"], context)) is dispatches
    assert bool(evaluate(the_jobs()["rebase"]["if"], context)) is rebases


def test_no_job_names_a_secret_or_an_environment() -> None:
    assert secrets_named(workflow()) == []
    assert not [name for name, job in the_jobs().items() if "environment" in job]


ENV = {"GH_TOKEN": "${{ github.token }}", "GH_REPO": "${{ github.repository }}"}


def test_the_dispatch_checks_out_mains_scripts_and_runs_one_command() -> None:
    checkout, run = steps(workflow(), "dispatch")
    assert checkout == {
        "name": "Check out main's scripts",
        "uses": CHECKOUT,
        "with": {"sparse-checkout": "infra", "persist-credentials": False},
    }
    assert run == {
        "name": "Dispatch a build for each plan the push landed",
        "id": "dispatch",
        "env": ENV,
        "run": "python3 infra/agent_landed.py dispatch",
    }


def test_the_rebase_checks_out_mains_scripts_and_docs_checks_and_runs_one_command() -> None:
    """`main`'s copies, in the workspace, which the job never writes. The branches are cloned elsewhere."""
    checkout, run = steps(workflow(), "rebase")
    assert checkout == {
        "name": "Check out main's scripts and docs checks",
        "uses": CHECKOUT,
        "with": {"sparse-checkout": "infra\ndocs/scripts\n", "persist-credentials": False},
    }
    assert run == {
        "name": "Rebase each agent pull request that conflicts with main",
        "id": "rebase",
        "env": ENV,
        "run": "python3 infra/agent_landed.py rebase",
    }


def test_the_scripts_that_run_are_in_the_sparse_checkouts() -> None:
    """The rebase runs `doctool.py` and `build-book.py` from its own checkout, beside the script."""
    assert (REPO_ROOT / "infra" / "agent_landed.py").is_file()
    for script in ("doctool.py", "build-book.py"):
        assert (REPO_ROOT / "docs" / "scripts" / script).is_file()
    assert agent_landed.TRUSTED == REPO_ROOT
    # build-book.py reads book.toml at the top of its checkout, which a sparse checkout always holds.
    assert (REPO_ROOT / "book.toml").is_file()


def test_no_checkout_names_a_ref_or_keeps_its_credentials() -> None:
    """So `main`'s commit the push made is what runs, and no token is left on disk."""
    for job, each in every_step():
        if "uses" in each:
            assert each["uses"] == CHECKOUT, job
            assert "ref" not in each["with"], job
            assert each["with"]["persist-credentials"] is False, job


def test_no_run_line_holds_an_expression_or_writes_an_output() -> None:
    for job, each in every_step():
        run = each.get("run", "")
        assert "${{" not in run, job
        assert "GITHUB_OUTPUT" not in run, job
        assert re.fullmatch(r"python3 infra/agent_landed\.py (dispatch|rebase)", run) or not run, job


def test_the_workflow_reads_nothing_from_github_but_these() -> None:
    read = {found for inner in expressions(workflow()) for found in re.findall(r"github(?:\.[\w-]+)+", inner)}
    read |= {found for job in the_jobs().values() for found in re.findall(r"github(?:\.[\w-]+)+", job["if"])}
    assert read == {
        "github.event_name",
        "github.ref",
        "github.run_attempt",
        "github.repository",
        "github.token",
    }


def test_a_step_has_no_keys_but_these() -> None:
    for job, each in every_step():
        assert set(each) <= {"name", "id", "uses", "with", "env", "run"}, job


def test_actionlint_passes_where_it_is_installed() -> None:
    """CI has no actionlint, so this runs only where it is installed."""
    actionlint = shutil.which("actionlint")
    if actionlint is None:
        pytest.skip("actionlint isn't installed here")
    done = subprocess.run(
        [actionlint, str(WORKFLOWS_DIR / NAME)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
