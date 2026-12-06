"""A finding's page says what the viewer may do, and each flag is what its route then really does.

`services.actions` works each flag out from the check functions the routes
run. These tests hold every flag to the route: for every kind of viewer,
level and state, an allowed action succeeds and a refused one fails with the
reason the flag gave.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from fieldclub.models import Evidence, Finding, User
from fieldclub.services import findings
from fieldclub.services.findings import EvidenceFields
from fieldclub.vocab import EvidenceKind, FeatureClass, Sensitivity, Visible
from tests.findings.support import API, add_desk_evidence, answer, create
from tests.helpers import ClientAs, MakeUser, error_code

VIEWERS = ("signed_out", "newcomer", "member", "finder", "trusted", "expert", "moderator")
LEVELS = list(Sensitivity)
NOTHING_TO_DO = {"already_answered", "answer_withdrawn", "highest_level", "lowest_level", "nothing_to_verify"}


class Case:
    """One fresh finding at a level and state, seen by one kind of viewer."""

    def __init__(
        self, db: Session, make_user: MakeUser, client_as: ClientAs, anonymous: TestClient, viewer: str
    ) -> None:
        self.db = db
        self.make_user = make_user
        self.viewer: User | None = None
        if viewer == "newcomer":
            self.viewer = make_user(age_band=None, terms_accepted_at=None)
        elif viewer == "finder":
            self.viewer = make_user()
        elif viewer != "signed_out":
            self.viewer = make_user(viewer)
        self.client = client_as(self.viewer) if self.viewer is not None else anonymous
        self.is_finder = viewer == "finder"

    def finding(self, level: Sensitivity, withdrawn: bool) -> Finding:
        author = self.viewer if self.is_finder and self.viewer is not None else self.make_user()
        finding = create(
            self.db,
            author,
            feature_class=FeatureClass.ENCLOSURE,
            requested_sensitivity=level,
        )
        assert finding.sensitivity == level.value, "an enclosure starts at the level asked for"
        # Evidence by third people.
        self.official, _ = findings.add_evidence(
            self.db,
            findings.lock(self.db, finding),
            self.make_user("trusted"),
            EvidenceFields(kind=EvidenceKind.HER_RECORD, reference="MWI1234"),
        )
        self.desk, _ = add_desk_evidence(self.db, finding, self.make_user("trusted"))
        self.db.commit()
        if withdrawn:
            findings.withdraw_finding(self.db, findings.lock(self.db, finding), self._author(finding))
            self.db.commit()
        return finding

    def _author(self, finding: Finding) -> User:
        author = self.db.get(User, finding.author_id)
        assert author is not None
        return author

    def page(self, finding: Finding) -> dict[str, Any]:
        response = self.client.get(f"{API}/findings/{finding.public_id}")
        assert response.status_code == 200, response.text
        return response.json()


def _holds(flag: dict[str, Any], response: Any, where: str) -> None:
    if flag["allowed"]:
        assert flag["reason"] is None, where
        assert response.status_code < 300, f"{where}: allowed, but {response.status_code} {response.text}"
    else:
        assert response.status_code >= 400, f"{where}: refused as {flag['reason']}, but it worked"
        assert error_code(response) == flag["reason"], where


def _next_level(finding: Finding, step: int) -> str | None:
    """The level next above or below the finding's."""
    order = list(Sensitivity)
    rank = order.index(Sensitivity(finding.sensitivity)) + step
    return order[rank].value if 0 <= rank < len(order) else None


# Each action's route, called as the case's viewer. None when there is nothing to call.
Route = Callable[[Case, Finding], Any]

ROUTES: dict[str, Route] = {
    "answer": lambda c, f: c.client.put(f"{API}/findings/{f.public_id}/observation", json={"visible": "yes"}),
    "add_evidence": lambda c, f: c.client.post(
        f"{API}/findings/{f.public_id}/evidence", json={"kind": "document", "title": "Parish history"}
    ),
    "comment": lambda c, f: c.client.post(f"{API}/findings/{f.public_id}/comments", json={"body": "Hmm."}),
    "edit": lambda c, f: c.client.patch(f"{API}/findings/{f.public_id}", json={"title": "A bank"}),
    "withdraw": lambda c, f: c.client.post(f"{API}/findings/{f.public_id}/withdraw"),
    "raise_level": lambda c, f: c.client.put(
        f"{API}/findings/{f.public_id}/sensitivity", json={"level": _next_level(f, 1)}
    ),
    "lower_level": lambda c, f: c.client.put(
        f"{API}/mod/findings/{f.public_id}/sensitivity",
        json={"level": _next_level(f, -1), "reason": "Checked"},
    ),
    "verify": lambda c, f: c.client.post(f"{API}/evidence/{c.official.id}/verify"),
    "hide": lambda c, f: c.client.post(f"{API}/mod/findings/{f.public_id}/hide", json={"reason": "Spam"}),
    "show": lambda c, f: c.client.post(f"{API}/mod/findings/{f.public_id}/unhide", json={"reason": "Fine"}),
}


@pytest.mark.parametrize("withdrawn", [False, True], ids=["open", "withdrawn"])
@pytest.mark.parametrize("level", LEVELS, ids=[level.value for level in LEVELS])
@pytest.mark.parametrize("action", list(ROUTES))
def test_each_flag_is_what_its_route_does(
    db: Session,
    make_user: MakeUser,
    client_as: ClientAs,
    client: TestClient,
    action: str,
    level: Sensitivity,
    withdrawn: bool,
) -> None:
    seen: set[tuple[bool, str | None]] = set()
    for viewer in VIEWERS:
        case = Case(db, make_user, client_as, client, viewer)
        finding = case.finding(level, withdrawn)
        flag = case.page(finding)["actions"][action]
        where = f"{action} by {viewer} on a {level.value} finding, {'withdrawn' if withdrawn else 'open'}"
        seen.add((flag["allowed"], flag["reason"]))
        if flag["reason"] in NOTHING_TO_DO:
            assert action in {"raise_level", "lower_level"}, where
            assert _next_level(finding, 1 if action == "raise_level" else -1) is None, where
            continue
        _holds(flag, ROUTES[action](case, finding), where)
    assert len(seen) > 1 or action == "comment", f"{action} never varies, so the test proves little"


def test_someone_who_has_answered_has_nothing_to_answer(
    db: Session, make_user: MakeUser, client_as: ClientAs, client: TestClient
) -> None:
    case = Case(db, make_user, client_as, client, "member")
    finding = case.finding(Sensitivity.OPEN, withdrawn=False)
    assert case.page(finding)["actions"]["answer"] == {"allowed": True, "reason": None}
    assert case.viewer is not None
    answer(db, finding, case.viewer, Visible.YES, detail_follows=True)
    assert case.page(finding)["actions"]["answer"] == {"allowed": False, "reason": "already_answered"}
    # A different answer is refused, which is what "nothing to answer" spares the client from finding out.
    response = case.client.put(f"{API}/findings/{finding.public_id}/observation", json={"visible": "no"})
    assert error_code(response) == "answer_final"


def test_someone_who_took_their_answer_back_may_restore_it_and_nothing_else(
    db: Session, make_user: MakeUser, client_as: ClientAs, client: TestClient
) -> None:
    case = Case(db, make_user, client_as, client, "member")
    finding = case.finding(Sensitivity.OPEN, withdrawn=False)
    path = f"{API}/findings/{finding.public_id}/observation"
    assert case.client.put(path, json={"visible": "yes"}).status_code == 200
    assert case.client.delete(path).status_code == 204
    page = case.page(finding)
    assert page["actions"]["answer"] == {"allowed": False, "reason": "answer_withdrawn"}
    assert page["my_observation"]["withdrawn"] is True
    # The same answer restores it, and a different one is refused.
    assert error_code(case.client.put(path, json={"visible": "no"})) == "answer_final"
    assert case.client.put(path, json={"visible": page["my_observation"]["visible"]}).status_code == 200
    assert case.page(finding)["actions"]["answer"] == {"allowed": False, "reason": "already_answered"}


def test_the_finding_offers_verify_only_when_some_item_can_be_verified(
    db: Session, make_user: MakeUser, client_as: ClientAs
) -> None:
    expert = make_user("expert")
    client = client_as(expert)
    finding = create(db, make_user(), feature_class=FeatureClass.ENCLOSURE)
    db.commit()

    def flags() -> tuple[dict[str, Any], list[dict[str, Any]]]:
        page = client.get(f"{API}/findings/{finding.public_id}").json()
        return page["actions"]["verify"], [item["actions"]["verify"] for item in page["evidence"]]

    assert flags() == ({"allowed": False, "reason": "nothing_to_verify"}, [])
    official = EvidenceFields(kind=EvidenceKind.HER_RECORD, reference="MWI1234")
    findings.add_evidence(db, findings.lock(db, finding), expert, official)
    add_desk_evidence(db, finding, make_user("trusted"))
    db.commit()
    verify, items = flags()
    assert verify == {"allowed": False, "reason": "nothing_to_verify"}
    assert not any(item["allowed"] for item in items)
    findings.add_evidence(db, findings.lock(db, finding), make_user("trusted"), official)
    db.commit()
    verify, items = flags()
    assert verify == {"allowed": True, "reason": None}
    assert [item["allowed"] for item in items].count(True) == 1


EVIDENCE_ROUTES: dict[str, Callable[[Case, Evidence], Any]] = {
    "vote": lambda c, e: c.client.put(f"{API}/evidence/{e.id}/vote", json={"value": 1}),
    "verify": lambda c, e: c.client.post(f"{API}/evidence/{e.id}/verify"),
}


@pytest.mark.parametrize("withdrawn", [False, True], ids=["open", "withdrawn"])
@pytest.mark.parametrize("level", LEVELS, ids=[level.value for level in LEVELS])
@pytest.mark.parametrize("action", list(EVIDENCE_ROUTES))
def test_each_evidence_flag_is_what_its_route_does(
    db: Session,
    make_user: MakeUser,
    client_as: ClientAs,
    client: TestClient,
    action: str,
    level: Sensitivity,
    withdrawn: bool,
) -> None:
    for viewer in VIEWERS:
        for which in ("official", "desk", "own"):
            case = Case(db, make_user, client_as, client, viewer)
            finding = case.finding(level, withdrawn)
            item = {"official": case.official, "desk": case.desk}.get(which)
            if which == "own":
                if case.viewer is None or withdrawn:
                    continue
                item = Evidence(
                    finding_id=finding.id, user_id=case.viewer.id, kind="her_record", stance="supports"
                )
                db.add(item)
                db.commit()
            assert item is not None
            page = case.page(finding)
            flags = next(e["actions"] for e in page["evidence"] if e["id"] == item.id)
            where = f"{action} on {which} evidence by {viewer}, {level.value}, withdrawn={withdrawn}"
            _holds(flags[action], EVIDENCE_ROUTES[action](case, item), where)


def test_a_moderator_may_show_a_hidden_finding_again_and_not_hide_it_twice(
    db: Session, make_user: MakeUser, client_as: ClientAs
) -> None:
    moderator = client_as(make_user("moderator"))
    finding = create(db, make_user(), feature_class=FeatureClass.ENCLOSURE)
    response = moderator.post(f"{API}/mod/findings/{finding.public_id}/hide", json={"reason": "Spam"})
    assert response.status_code == 200, response.text
    actions = moderator.get(f"{API}/findings/{finding.public_id}").json()["actions"]
    assert actions["hide"] == {"allowed": False, "reason": "already_hidden"}
    assert actions["show"] == {"allowed": True, "reason": None}
    again = moderator.post(f"{API}/mod/findings/{finding.public_id}/hide", json={"reason": "Spam"})
    assert error_code(again) == "already_hidden"


def test_a_moderator_is_not_offered_to_hide_their_own_finding(
    db: Session, make_user: MakeUser, client_as: ClientAs
) -> None:
    own = make_user("moderator")
    finding = create(db, own, feature_class=FeatureClass.ENCLOSURE)
    client = client_as(own)
    actions = client.get(f"{API}/findings/{finding.public_id}").json()["actions"]
    assert actions["hide"] == {"allowed": False, "reason": "own_content"}
    assert actions["show"] == {"allowed": False, "reason": "own_content"}
    response = client.post(f"{API}/mod/findings/{finding.public_id}/hide", json={"reason": "Mine"})
    assert error_code(response) == "own_content"


@pytest.mark.parametrize("viewer", ["signed_out", "member", "finder"])
def test_nobody_but_a_moderator_can_tell_a_hidden_finding_by_its_actions(
    db: Session, make_user: MakeUser, client_as: ClientAs, client: TestClient, viewer: str
) -> None:
    finder = make_user()
    reader = {"signed_out": client, "member": client_as(make_user()), "finder": client_as(finder)}[viewer]
    finding = create(db, finder, feature_class=FeatureClass.ENCLOSURE)
    shown = reader.get(f"{API}/findings/{finding.public_id}").json()["actions"]
    moderator = client_as(make_user("moderator"))
    response = moderator.post(f"{API}/mod/findings/{finding.public_id}/hide", json={"reason": "Spam"})
    assert response.status_code == 200, response.text
    page = reader.get(f"{API}/findings/{finding.public_id}")
    if page.status_code == 200:
        # `hide` and `show` read the same either way. `hand_on` was already refused on a hidden
        # finding (`finding_hidden`), to its finder, who is told it is hidden in any case.
        after = page.json()["actions"]
        assert (after["hide"], after["show"]) == (shown["hide"], shown["show"]), viewer
    else:
        # Only its finder may still open a hidden finding: anyone else is told it isn't there.
        assert viewer != "finder", page.text
        assert page.status_code == 404, page.text
