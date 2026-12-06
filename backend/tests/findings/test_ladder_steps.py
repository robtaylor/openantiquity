"""A finding's page lists its steps on the ladder, each with its cause, so the timeline asks for nothing more.

A step names the evidence item that caused it, as its `tier_changed` event
does, and never who caused it. A step a second look caused says so and
nothing else (Decision 0008). A change of shape and a change of class share
one cause, so a step never says a protected finding has a shape.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from fieldclub.models import Activity, Finding
from fieldclub.services import activity, findings
from fieldclub.services.findings import EvidenceFields
from fieldclub.vocab import (
    ActivityKind,
    EvidenceKind,
    FeatureClass,
    Outcome,
    Role,
    Sensitivity,
    Stance,
    StepCause,
    Visible,
)
from tests.findings.support import API, answer, create
from tests.helpers import ClientAs, MakeUser


def _steps(viewer: TestClient, finding: Finding) -> list[dict[str, Any]]:
    response = viewer.get(f"{API}/findings/{finding.public_id}")
    assert response.status_code == 200, response.text
    return response.json()["steps"]


def _visit(db: Session, finding: Finding, user: Any) -> int:
    evidence, _ = findings.add_evidence(
        db,
        findings.lock(db, finding),
        user,
        EvidenceFields(
            kind=EvidenceKind.FIELD_VISIT,
            stance=Stance.SUPPORTS,
            outcome=Outcome.SUPPORTS,
            occurred_on=date(2026, 10, 1),
            note="Walked the bank with the farmer's permission.",
        ),
    )
    db.commit()
    return evidence.id


def test_the_page_lists_each_step_oldest_first_with_its_cause(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    finder = make_user(handle="Finder")
    finding = create(db, finder, title="Bank and ditch")
    for handle in ("First", "Second"):
        answer(db, finding, make_user(handle=handle), Visible.YES, feature_class=FeatureClass.ENCLOSURE)
    visit = _visit(db, finding, make_user(Role.TRUSTED, handle="Visitor"))

    for viewer in (client, client_as(finder)):
        steps = _steps(viewer, finding)
        moves = [(step["tier_from"], step["tier_to"], step["cause"], step["evidence_id"]) for step in steps]
        assert moves == [
            ("spotted", "seen", "second_look", None),
            ("seen", "ground_checked", "evidence", visit),
        ]
        # A step names nobody, whatever caused it.
        assert all(
            set(step) == {"id", "at", "tier_from", "tier_to", "cause", "evidence_id"} for step in steps
        )
        assert steps[0]["id"] < steps[1]["id"]


def test_a_vote_says_so_and_names_no_item(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    finder, voter = make_user(handle="Finder"), make_user(handle="Voter")
    finding = create(db, finder, title="Bank")
    visit = _visit(db, finding, finder)
    db.refresh(finding)
    assert finding.tier == "spotted", "the finder's own visit needs an endorsement to count"
    response = client_as(voter).put(f"{API}/evidence/{visit}/vote", json={"value": 1})
    assert response.status_code == 200, response.text

    (step,) = _steps(client, finding)
    assert (step["tier_to"], step["cause"], step["evidence_id"]) == ("ground_checked", "vote", None)


def test_every_step_is_recorded_with_a_cause(db: Session, make_user: MakeUser) -> None:
    """Every path that reassesses names its cause, so no new row is without one."""
    finder = make_user(handle="Finder")
    finding = create(db, finder, title="Mound", feature_class=FeatureClass.ENCLOSURE)
    for handle in ("First", "Second"):
        answer(db, finding, make_user(handle=handle), Visible.YES, feature_class=FeatureClass.ENCLOSURE)
    _visit(db, finding, make_user(Role.TRUSTED, handle="Visitor"))
    rows = db.scalars(select(Activity).where(Activity.kind == "tier_changed")).all()
    assert rows
    assert all(StepCause((row.data or {})["cause"]) for row in rows)


def _record_step(db: Session, finding: Finding, **data: Any) -> None:
    activity.record(
        db, ActivityKind.TIER_CHANGED, None, finding, data={"from": "spotted", "to": "seen", **data}
    )
    db.commit()


def test_a_change_of_shape_reads_as_any_edit_to_everyone(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    """A step a change of shape caused can't say so: to someone who sees only the square,
    it would say the finding has a shape. It shares its cause with a change of class."""
    assert "shape_changed" not in {cause.value for cause in StepCause}
    finder = make_user(handle="Finder")
    finding = create(db, finder, title="Barrow", requested_sensitivity=Sensitivity.PROTECTED)
    _record_step(db, finding, cause="edited")
    assert [step["cause"] for step in _steps(client, finding)] == ["edited"]
    assert [step["cause"] for step in _steps(client_as(finder), finding)] == ["edited"]


def test_steps_this_version_cannot_read_are_served_leniently(
    db: Session, make_user: MakeUser, client: TestClient
) -> None:
    """A step recorded before causes were, or by a newer version, still reads."""
    finding = create(db, make_user(), title="Ring ditch")
    _record_step(db, finding)
    _record_step(db, finding, cause="a_later_cause")
    _record_step(db, finding, evidence_id=41)
    activity.record(
        db,
        ActivityKind.TIER_CHANGED,
        None,
        finding,
        data={"from": "seen", "to": "a_later_tier", "cause": "vote"},
    )
    db.commit()

    steps = _steps(client, finding)
    assert [(step["cause"], step["evidence_id"]) for step in steps] == [
        (None, None),
        (None, None),
        ("evidence", 41),
    ]


def test_a_cause_says_whether_it_names_an_item(db: Session, make_user: MakeUser) -> None:
    finding = create(db, make_user(), title="Mound")
    with pytest.raises(AssertionError, match="names its item"):
        findings.reassess(db, findings.lock(db, finding), make_user(), cause=StepCause.EVIDENCE)
    with pytest.raises(AssertionError, match="names its item"):
        findings.reassess(db, findings.lock(db, finding), make_user(), cause=StepCause.VOTE, evidence_id=1)
