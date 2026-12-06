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
from fieldclub.services import activity, findings, review
from fieldclub.services.findings import EvidenceFields
from fieldclub.vocab import (
    ActivityKind,
    EvidenceKind,
    FeatureClass,
    Outcome,
    Role,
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


def test_every_caller_of_reassess_names_its_cause(
    db: Session, make_user: MakeUser, client_as: ClientAs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each path that reassesses passes the cause that is true of it, whatever the tier does."""
    causes: list[str] = []
    real = findings.reassess

    def spy(*args: Any, cause: StepCause, **kwargs: Any) -> Any:
        causes.append(cause.value)
        return real(*args, cause=cause, **kwargs)

    monkeypatch.setattr(findings, "reassess", spy)
    finder, trusted = make_user(handle="Finder"), make_user(Role.TRUSTED, handle="Visitor")
    moderator = make_user(Role.MODERATOR, handle="Mod")
    finding = create(db, finder, title="Mound")
    assert causes.pop() == "created"
    looker = make_user(handle="Looker")
    answer(db, finding, looker, Visible.YES, feature_class=FeatureClass.ENCLOSURE)
    assert causes.pop() == "second_look"
    review.delete_observation(db, finding, looker)
    db.commit()
    assert causes.pop() == "second_look_withdrawn"
    visit = _visit(db, finding, trusted)
    assert causes.pop() == "evidence"
    assert client_as(make_user()).put(f"{API}/evidence/{visit}/vote", json={"value": 1}).status_code == 200
    assert causes.pop() == "vote"
    hid = client_as(moderator).post(f"{API}/mod/evidence/{visit}/hide", json={"reason": "Spam"})
    assert hid.status_code == 200, hid.text
    assert causes.pop() == "moderation"
    _visit(db, finding, trusted)
    causes.clear()
    banned = client_as(moderator).post(f"{API}/mod/users/Visitor/ban", json={"reason": "Spam"})
    assert banned.status_code == 200, banned.text
    assert set(causes) == {"moderation"}
    causes.clear()
    edited = client_as(finder).patch(
        f"{API}/findings/{finding.public_id}", json={"feature_class": "round_barrow"}
    )
    assert edited.status_code == 200, edited.text
    assert causes.pop() == "edited"
    findings.withdraw_finding(db, findings.lock(db, finding), finder)
    db.commit()
    assert causes.pop() == "withdrawn"


def test_a_change_of_shape_reads_as_any_edit_to_everyone(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    """A step a change of shape caused can't say so: to someone who sees only the square,
    it would say the finding has a shape. It shares its cause with a change of class."""
    from tests.findings.test_looked_at import _extend, _line, answered

    finder = make_user(handle="Finder")
    public_id = _line(client_as, finder, sensitivity="protected")
    finding = findings.get_finding(db, public_id, finder)
    answered(db, make_user, finding, role="trusted")
    db.refresh(finding)
    # A tier stored before the engine last changed is the one way a change of shape moves it.
    stale = "probable" if finding.tier != "probable" else "seen"
    finding.tier = stale
    db.commit()
    assert _extend(client_as, finder, public_id, 0, 0, 0.01, 0.03).status_code == 200

    for viewer in (client, client_as(finder)):
        (step,) = _steps(viewer, finding)
        assert (step["tier_from"], step["cause"]) == (stale, "edited")


def _record_step(db: Session, finding: Finding, **data: Any) -> None:
    activity.record(
        db, ActivityKind.TIER_CHANGED, None, finding, data={"from": "spotted", "to": "seen", **data}
    )
    db.commit()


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


def _shown(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What a step says beyond its time, its tiers and its id."""
    return [
        {key: value for key, value in step.items() if key not in {"id", "at", "tier_from", "tier_to"}}
        for step in steps
    ]


def test_whatever_took_something_away_reads_alike_to_everyone(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    """A look taken back, a moderator's hide and a ban give steps that differ only in time and tiers.

    So no step says that a look was taken back, that a moderator acted, or
    which findings a banned person had added to, which tells a ban from a
    deleted account.
    """
    moderator = client_as(make_user(Role.MODERATOR, handle="Mod"))
    finder = make_user(handle="Finder")
    member = client_as(make_user(handle="Reader"))
    taken_back = create(db, finder, title="Taken back")
    lookers = [make_user(handle=f"Looker{n}") for n in range(2)]
    for looker in lookers:
        answer(db, taken_back, looker, Visible.YES, feature_class=FeatureClass.ENCLOSURE)
    review.delete_observation(db, taken_back, lookers[0])
    db.commit()

    hidden = create(db, finder, title="Hidden")
    visit = _visit(db, hidden, make_user(Role.TRUSTED, handle="Visitor"))
    assert moderator.post(f"{API}/mod/evidence/{visit}/hide", json={"reason": "Spam"}).status_code == 200

    after_ban = create(db, finder, title="Banned")
    _visit(db, after_ban, make_user(Role.TRUSTED, handle="Banned"))
    assert moderator.post(f"{API}/mod/users/Banned/ban", json={"reason": "Spam"}).status_code == 200

    for viewer in (client, member, client_as(finder), moderator):
        last = [_shown(_steps(viewer, finding))[-1] for finding in (taken_back, hidden, after_ban)]
        assert last[0] == last[1] == last[2] == {"cause": "taken_away", "evidence_id": None}, last
    # The stored rows keep what happened, for the owner to show later if he chooses.
    stored = [
        db.scalars(
            select(Activity)
            .where(Activity.finding_id == finding.id, Activity.kind == "tier_changed")
            .order_by(Activity.id.desc())
        ).first()
        for finding in (taken_back, hidden, after_ban)
    ]
    assert [(row.data or {}).get("cause") for row in stored if row is not None] == [
        "second_look_withdrawn",
        "moderation",
        "moderation",
    ]


def test_a_banned_persons_steps_stay_and_name_nobody(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    finder, voter = make_user(handle="Finder"), make_user(handle="Voter")
    finding = create(db, finder, title="Bank")
    visit = _visit(db, finding, finder)
    assert client_as(voter).put(f"{API}/evidence/{visit}/vote", json={"value": 1}).status_code == 200
    before = _steps(client, finding)
    moderator = client_as(make_user(Role.MODERATOR))
    assert moderator.post(f"{API}/mod/users/Voter/ban", json={"reason": "Spam"}).status_code == 200
    after = _steps(client, finding)
    # A banned person's vote keeps counting (Decision 0019), so their step stays, and says nothing of them.
    assert after[: len(before)] == before
    assert [step["cause"] for step in before] == ["vote"]
    assert all(set(step) == {"id", "at", "tier_from", "tier_to", "cause", "evidence_id"} for step in after)
