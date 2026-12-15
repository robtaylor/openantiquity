"""No job that holds a secret, an environment or a write permission restores a cache.

A workflow's caches are shared by scope, and a run on `main`, or one started by an
`issues` event or a schedule, reads and writes `main`'s. A cache that a run of
code from a branch, or an agent, could have saved is read by every later job
that restores it. So a job that holds something worth taking restores none.

Every action such a job uses must be in `KNOWN_ACTIONS`, with the inputs that
turn its cache off, so a new action is read before it is let in. The test reads
every file in `.github/workflows/`, so a new workflow is covered without being
listed here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.infra.support import WORKFLOW_FILES, every_job, secrets_named, strings, writes
from tests.infra.test_agent_look_workflow import CLAUDE_ACTION

# Every action a guarded job may use, by its name in lower case without the `@ref`, with the inputs
# and values that turn its cache off. An empty mapping is an action with no cache. Before adding an
# action, read its `action.yml` and documentation at the pinned version.
KNOWN_ACTIONS: dict[str, dict[str, Any]] = {
    "actions/checkout": {},
    "actions/upload-artifact": {},
    "actions/download-artifact": {},
    "astral-sh/setup-uv": {"enable-cache": False},
    "actions/setup-node": {"package-manager-cache": False},
    # Read at commit d305b0f28abc435c6c13fb5a49abec683fbfc74f, which `CLAUDE_ACTION` pins and every
    # workflow must use: its one `uses:` is `oven-sh/setup-bun` with `no-cache: true`, and it sets
    # `BUN_RUNTIME_TRANSPILER_CACHE_PATH` to "0". It holds for that commit alone.
    "anthropics/claude-code-action": {},
    # Unverified for the same reason. It downloads flyctl into the runner's tool folder.
    "superfly/flyctl-actions/setup-flyctl": {},
}


def guarded_jobs() -> list[tuple[str, str, dict[str, Any]]]:
    """Every job that names a secret, has an environment, or may write, in every workflow."""
    return [
        (file, name, job)
        for file, name, job, permissions in every_job()
        if secrets_named(job) or "environment" in job or writes(permissions)
    ]


GUARDED = guarded_jobs()


def cache_faults(job: dict[str, Any]) -> list[str]:
    """What in a job's steps would restore a cache, or isn't known not to."""
    faults = []
    for step in job.get("steps", []):
        if any("type=gha" in text for text in strings(step)):
            faults.append("a build cache of type gha")
        if "uses" not in step:
            continue
        uses = str(step["uses"])
        given = step.get("with") or {}
        if uses.startswith("."):
            faults.append(f"{uses} is a local action, which a guarded job may not use")
            continue
        action = uses.split("@")[0].lower()
        if action not in KNOWN_ACTIONS:
            faults.append(
                f"{uses} isn't in KNOWN_ACTIONS: read its documentation at the pinned version and add it "
                "with the inputs that turn its cache off"
            )
            continue
        off = KNOWN_ACTIONS[action]
        for name, value in off.items():
            if given.get(name) is not value:
                faults.append(f"{uses} without {name}: {value}")
        faults.extend(
            f"{uses} with {name}" for name in given if "cache" in str(name).lower() and name not in off
        )
    return faults


def test_some_jobs_are_guarded() -> None:
    names = {(file, job) for file, job, _ in GUARDED}
    assert ("agent-fix.yml", "fix") in names
    assert ("template-check.yml", "check") in names


@pytest.mark.parametrize(("file", "job_name", "job"), GUARDED, ids=[f"{f}:{j}" for f, j, _ in GUARDED])
def test_a_guarded_job_restores_no_cache(file: str, job_name: str, job: dict[str, Any]) -> None:
    assert cache_faults(job) == [], (file, job_name)


@pytest.mark.parametrize(
    "step",
    [
        pytest.param({"uses": "actions/cache@x"}, id="actions/cache"),
        pytest.param({"uses": "actions/cache/restore@x"}, id="actions/cache/restore"),
        pytest.param({"uses": "Actions/Cache@x"}, id="actions/cache in another case"),
        pytest.param({"uses": "astral-sh/setup-uv@x", "with": {"version": "1"}}, id="setup-uv"),
        pytest.param({"uses": "Astral-SH/Setup-UV@x"}, id="setup-uv in another case"),
        pytest.param(
            {"uses": "actions/setup-node@x", "with": {"package-manager-cache": False, "cache": "npm"}},
            id="setup-node with cache",
        ),
        pytest.param({"uses": "actions/setup-node@x", "with": {"node-version": "24"}}, id="setup-node"),
        pytest.param({"uses": "actions/setup-python@x", "with": {"cache": "pip"}}, id="setup-python"),
        pytest.param({"uses": "./.github/actions/local"}, id="a local action"),
        pytest.param({"uses": "someone/unknown-action@x"}, id="an action not in the table"),
        pytest.param({"run": "docker buildx build --cache-from type=gha ."}, id="a gha build cache"),
    ],
)
def test_the_check_finds_each_way_a_cache_comes_back(step: dict[str, Any]) -> None:
    assert len(cache_faults({"steps": [step]})) >= 1


def test_the_check_passes_actions_with_their_caches_off() -> None:
    fine = [
        {"uses": "actions/checkout@x", "with": {"persist-credentials": False}},
        {"uses": "astral-sh/setup-uv@x", "with": {"enable-cache": False}},
        {"uses": "actions/setup-node@x", "with": {"node-version": "24", "package-manager-cache": False}},
        {"run": "echo no cache"},
    ]
    assert cache_faults({"steps": fine}) == []


def test_an_action_not_in_the_table_says_to_read_its_documentation() -> None:
    [fault] = cache_faults({"steps": [{"uses": "someone/unknown-action@x"}]})
    assert "documentation" in fault


def test_a_workflow_with_no_permissions_counts_as_able_to_write() -> None:
    assert writes(None)
    assert not writes({})
    assert not writes({"contents": "read"})
    assert writes({"contents": "write"})
    assert writes("write-all")
    assert not writes("read-all")


def test_every_workflow_file_is_read() -> None:
    assert len(WORKFLOW_FILES) >= 8
    assert all(isinstance(path, Path) for path in WORKFLOW_FILES)


def pins_of(action: str, workflows: dict[str, Any]) -> list[tuple[str, str]]:
    """Each workflow's `uses:` of `action`, by its name in lower case, as the file and the whole value."""
    return [
        (name, str(step["uses"]))
        for name, workflow in workflows.items()
        for job in (workflow.get("jobs") or {}).values()
        for step in job.get("steps", [])
        if "uses" in step and str(step["uses"]).split("@")[0].lower() == action
    ]


def test_the_claude_action_is_pinned_where_its_row_was_read() -> None:
    """`KNOWN_ACTIONS` holds `anthropics/claude-code-action` for the commit it was read at alone."""
    workflows = {path.name: yaml.safe_load(path.read_text()) for path in WORKFLOW_FILES}
    pins = pins_of("anthropics/claude-code-action", workflows)
    assert pins
    assert {uses for _, uses in pins} == {CLAUDE_ACTION}


def test_a_pin_of_the_claude_action_at_another_commit_is_found() -> None:
    other = {"jobs": {"a": {"steps": [{"uses": "Anthropics/Claude-Code-Action@" + "0" * 40}]}}}
    assert pins_of("anthropics/claude-code-action", {"x.yml": other}) == [
        ("x.yml", "Anthropics/Claude-Code-Action@" + "0" * 40)
    ]
