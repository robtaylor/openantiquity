"""A finding's page lists its steps on the ladder, each with its cause, so the timeline asks for nothing more.

A step names the evidence item that caused it, as its `tier_changed` event
does, and never who caused it. A step a second look caused says so and
nothing else (Decision 0008). A change of shape and a change of class share
one cause, so a step never says a protected finding has a shape.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import fieldclub
from fieldclub.auth import accounts
from fieldclub.models import Activity, Finding, User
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
from tests.findings.support import API, answer, answered, create, extend_line, line_finding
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


def test_a_change_of_shape_reads_as_any_edit_to_everyone(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    """A step a change of shape caused can't say so: to someone who sees only the square,
    it would say the finding has a shape. It shares its cause with a change of class."""
    finder = make_user(handle="Finder")
    public_id = line_finding(client_as, finder, sensitivity="protected")
    finding = findings.get_finding(db, public_id, finder)
    answered(db, make_user, finding, role="trusted")
    db.refresh(finding)
    # A tier stored before the engine last changed is the one way a change of shape moves it.
    stale = "probable" if finding.tier != "probable" else "seen"
    finding.tier = stale
    db.commit()
    assert extend_line(client_as, finder, public_id, 0, 0, 0.01, 0.03).status_code == 200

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


# --------------------------------------------------------------------------
# What each caller of `reassess` stores, one case for each call site
# --------------------------------------------------------------------------

SRC = Path(fieldclub.__file__).parent


def _reassess_call_sites() -> int:
    """How many places under `backend/src/fieldclub/` call `reassess`."""
    count = 0
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
                count += name == "reassess"
    return count


class Scene:
    """A finding with a visit by a trusted visitor, and the people every case needs."""

    def __init__(self, db: Session, make_user: MakeUser, client_as: ClientAs) -> None:
        self.db, self.client_as = db, client_as
        self.finder = make_user(handle="Finder")
        self.visitor = make_user(Role.TRUSTED, handle="Visitor")
        self.moderator = client_as(make_user(Role.MODERATOR, handle="Mod"))
        self.expert = make_user(Role.EXPERT, handle="Expert")
        self.make_user = make_user
        # What a case's set-up leaves for its act.
        self.looker: User | None = None
        self.record = 0
        self.line = ""
        self.finding = create(db, self.finder, title="Mound")
        self.visit = _visit(db, self.finding, self.visitor)


def _answer(scene: Scene) -> None:
    answer(scene.db, scene.finding, scene.make_user(), Visible.YES, feature_class=FeatureClass.ENCLOSURE)


def _give_a_look(scene: Scene) -> None:
    scene.looker = scene.make_user()
    answer(scene.db, scene.finding, scene.looker, Visible.YES, feature_class=FeatureClass.ENCLOSURE)


def _take_back(scene: Scene) -> None:
    assert scene.looker is not None, "the set-up gave a look"
    review.delete_observation(scene.db, scene.finding, scene.looker)
    scene.db.commit()


def _delete_evidence(scene: Scene) -> None:
    findings.delete_evidence(scene.db, scene.visit, scene.visitor)
    scene.db.commit()


def _add_a_record(scene: Scene) -> None:
    record, _ = findings.add_evidence(
        scene.db,
        findings.lock(scene.db, scene.finding),
        scene.make_user(),
        EvidenceFields(kind=EvidenceKind.HER_RECORD, stance=Stance.SUPPORTS, reference="MWI1234"),
    )
    scene.db.commit()
    scene.record = record.id


def _verify(scene: Scene) -> None:
    findings.verify(scene.db, scene.record, scene.expert)
    scene.db.commit()


def _vote(scene: Scene) -> None:
    response = scene.client_as(scene.make_user()).put(f"{API}/evidence/{scene.visit}/vote", json={"value": 1})
    assert response.status_code == 200, response.text


def _class(scene: Scene) -> None:
    response = scene.client_as(scene.finder).patch(
        f"{API}/findings/{scene.finding.public_id}", json={"feature_class": "round_barrow"}
    )
    assert response.status_code == 200, response.text


def _draw_a_line(scene: Scene) -> None:
    scene.line = line_finding(scene.client_as, scene.finder)
    answered(
        scene.db, scene.make_user, findings.get_finding(scene.db, scene.line, scene.finder), role="trusted"
    )


def _extend(scene: Scene) -> None:
    assert extend_line(scene.client_as, scene.finder, scene.line, 0, 0, 0.01, 0.03).status_code == 200


def _withdraw(scene: Scene) -> None:
    findings.withdraw_finding(scene.db, findings.lock(scene.db, scene.finding), scene.finder)
    scene.db.commit()


def _hide(scene: Scene) -> None:
    response = scene.moderator.post(f"{API}/mod/evidence/{scene.visit}/hide", json={"reason": "Spam"})
    assert response.status_code == 200, response.text


def _ban(scene: Scene) -> None:
    response = scene.moderator.post(f"{API}/mod/users/Visitor/ban", json={"reason": "Spam"})
    assert response.status_code == 200, response.text


def _nothing(scene: Scene) -> None:
    del scene


# One case for each call site of `reassess`: what to set up, the act that reaches the call
# site, and the cause it stores. Only the causes the act itself records are checked.
CALL_SITES: dict[str, tuple[Callable[[Scene], object], Callable[[Scene], object], str]] = {
    "create_finding": (_nothing, lambda scene: create(scene.db, scene.finder, title="Another"), "created"),
    "update_finding": (_nothing, _class, "edited"),
    "apply_shape_change": (_draw_a_line, _extend, "edited"),
    "withdraw_finding": (_nothing, _withdraw, "withdrawn"),
    "add_evidence": (_nothing, lambda scene: _visit(scene.db, scene.finding, scene.visitor), "evidence"),
    "delete_evidence": (_nothing, _delete_evidence, "evidence"),
    "vote": (_nothing, _vote, "vote"),
    "verify": (_add_a_record, _verify, "evidence"),
    "review._reassessed": (_nothing, _answer, "second_look"),
    "review.delete_observation": (_give_a_look, _take_back, "second_look_withdrawn"),
    "moderation.set_hidden": (_nothing, _hide, "moderation"),
    "moderation.reassess_standing": (_nothing, _ban, "moderation"),
}


def test_the_table_has_one_case_for_each_call_site_of_reassess() -> None:
    """A new caller of `reassess` needs a case in `CALL_SITES` saying what cause it stores."""
    assert _reassess_call_sites() == len(CALL_SITES)


@pytest.mark.parametrize("site", list(CALL_SITES))
def test_each_call_site_of_reassess_stores_its_cause(
    db: Session, make_user: MakeUser, client_as: ClientAs, monkeypatch: pytest.MonkeyPatch, site: str
) -> None:
    scene = Scene(db, make_user, client_as)
    causes: list[str] = []
    real = findings.reassess

    def spy(*args: Any, cause: StepCause, **kwargs: Any) -> Any:
        causes.append(cause.value)
        return real(*args, cause=cause, **kwargs)

    monkeypatch.setattr(findings, "reassess", spy)
    setup, act, expected = CALL_SITES[site]
    setup(scene)
    before = len(causes)
    act(scene)
    added = causes[before:]
    assert added, f"{site} didn't reassess"
    assert set(added) == {expected}, (site, added)


# --------------------------------------------------------------------------
# What a finding's page serves of a step's cause
# --------------------------------------------------------------------------

COUNTS_CHANGED = {"cause": "counts_changed", "evidence_id": None}


def _last_step(viewer: TestClient, finding: Finding) -> dict[str, Any]:
    *_, last = _steps(viewer, finding)
    return last


def test_what_changes_what_counts_reads_alike_both_ways_and_to_everyone(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    """A hide, a ban and a look taken back, and an unhide, an unban and a role change, give one cause.

    So no step says that a look was taken back, that a moderator acted, or
    which findings a banned person had added to. The words are true in both
    directions. The stored rows keep what happened.
    """
    meta = client.get(f"{API}/meta").json()["vocab"]["step_causes"]
    assert {cause["id"]: cause["label"] for cause in meta}[
        "counts_changed"
    ] == "What counts towards it changed."
    moderator = client_as(make_user(Role.MODERATOR, handle="Mod"))
    finder = make_user(handle="Finder")
    readers = (client, client_as(make_user(handle="Reader")), client_as(finder), moderator)

    taken_back = create(db, finder, title="Taken back")
    lookers = [make_user() for _ in range(2)]
    for looker in lookers:
        answer(db, taken_back, looker, Visible.YES, feature_class=FeatureClass.ENCLOSURE)
    review.delete_observation(db, taken_back, lookers[0])
    db.commit()

    hidden = create(db, finder, title="Hidden")
    visit = _visit(db, hidden, make_user(Role.TRUSTED, handle="Visitor"))
    banned = create(db, finder, title="Banned")
    _visit(db, banned, make_user(Role.TRUSTED, handle="Banned"))
    promoted = create(db, finder, title="Promoted")
    _visit(db, promoted, make_user(handle="Promoted"))

    def moves(*finds: Finding) -> list[tuple[str, str]]:
        for finding in finds:
            db.refresh(finding)
        return [(step["tier_from"], step["tier_to"]) for step in (_last_step(client, f) for f in finds)]

    assert moderator.post(f"{API}/mod/evidence/{visit}/hide", json={"reason": "Spam"}).status_code == 200
    assert moderator.post(f"{API}/mod/users/Banned/ban", json={"reason": "Spam"}).status_code == 200
    downs = moves(taken_back, hidden, banned)
    assert all(after != before for before, after in downs)
    for reader in readers:
        for finding in (taken_back, hidden, banned):
            assert {
                k: v for k, v in _last_step(reader, finding).items() if k in COUNTS_CHANGED
            } == COUNTS_CHANGED

    assert moderator.post(f"{API}/mod/evidence/{visit}/unhide", json={"reason": "Fine"}).status_code == 200
    assert moderator.post(f"{API}/mod/users/Banned/unban", json={"reason": "Fine"}).status_code == 200
    made = moderator.put(f"{API}/mod/users/Promoted/role", json={"role": "expert", "reason": "Known"})
    assert made.status_code == 200, made.text
    for reader in readers:
        for finding in (hidden, banned, promoted):
            step = _last_step(reader, finding)
            assert step["tier_from"] == "spotted", step
            assert step["tier_to"] != "spotted", step
            assert {k: v for k, v in step.items() if k in COUNTS_CHANGED} == COUNTS_CHANGED
    stored = [
        (row.data or {}).get("cause")
        for row in db.scalars(select(Activity).where(Activity.kind == "tier_changed").order_by(Activity.id))
    ]
    assert {"second_look_withdrawn", "moderation"} <= set(stored)


# --------------------------------------------------------------------------
# A banned person's steps, as the feed lists them
# --------------------------------------------------------------------------


def test_the_page_lists_no_step_the_feed_leaves_out(
    db: Session, make_user: MakeUser, client: TestClient, client_as: ClientAs
) -> None:
    """Every step id on a finding's page is among those `GET /activity?finding=` gives the same reader.

    The feed leaves out a banned actor's rows and keeps a deleted actor's as
    nobody's. A step on the page the feed left out would say its actor is now
    banned, and tell a ban from a deleted account.
    """
    finder, banned, gone = make_user(handle="Finder"), make_user(handle="Banned"), make_user(handle="Gone")
    finding = create(db, finder, title="Bank")
    for _ in range(2):
        answer(db, finding, make_user(), Visible.YES, feature_class=FeatureClass.ENCLOSURE)
    visit = _visit(db, finding, finder)
    for voter, value in ((banned, 1), (banned, 0), (gone, 1)):
        response = client_as(voter).put(f"{API}/evidence/{visit}/vote", json={"value": value})
        assert response.status_code == 200, response.text
    moderator = client_as(make_user(Role.MODERATOR))
    assert moderator.post(f"{API}/mod/users/Banned/ban", json={"reason": "Spam"}).status_code == 200
    accounts.delete_account(db, gone)
    db.commit()
    by_actor = {
        row.id: row.actor_id
        for row in db.scalars(
            select(Activity).where(Activity.kind == "tier_changed", Activity.finding_id == finding.id)
        )
    }
    assert {banned.id, gone.id, None} <= set(by_actor.values())

    for reader in (client, client_as(make_user()), client_as(finder), moderator):
        on_page = {step["id"] for step in _steps(reader, finding)}
        in_feed = {
            item["id"]
            for item in reader.get(
                f"{API}/activity", params={"finding": finding.public_id, "limit": 100}
            ).json()["items"]
        }
        assert on_page <= in_feed, on_page - in_feed
        assert {by_actor[i] for i in on_page} >= {gone.id, None}
        assert banned.id not in {by_actor[i] for i in on_page}
