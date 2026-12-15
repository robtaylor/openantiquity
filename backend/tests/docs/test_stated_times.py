"""A document that states when a scheduled workflow runs is held to the workflow.

These tests read documents, so they live here: a change to documents alone skips the Backend job,
and the Docs job runs this folder (docs/architecture/testing.md, "Tests that read documents").
"""

from __future__ import annotations

from tests.infra.support import REPO_ROOT, load_workflow, triggers

LAYOUT = REPO_ROOT / "docs" / "architecture" / "layout-and-conventions.md"


def test_the_layout_states_when_the_credential_check_runs() -> None:
    [cron] = [entry["cron"] for entry in triggers(load_workflow("credential-check.yml"))["schedule"]]
    minute, hour = cron.split()[:2]
    assert f"{int(hour):02d}:{int(minute):02d} UTC" in LAYOUT.read_text(encoding="utf-8")
