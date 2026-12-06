"""What one viewer may do on a finding's page, worked out from the rules the routes enforce.

Each action is answered by running the same check functions its route runs,
in the same order, and catching the error a refusal raises. So an action is
allowed exactly when the route would accept it, and when it isn't, `reason`
is the code the route would answer with:

- `answer`: `PUT /findings/{id}/observation`. `review.check_may_answer`, then
  no answer given yet. A viewer who took their answer back gets
  `answer_withdrawn`: `PUT` with the same `visible` as `my_observation`
  restores it, and any other answer is `answer_final`.
- `add_evidence`: `POST /findings/{id}/evidence`. `findings.check_may_add_evidence`.
- `comment`: `POST /findings/{id}/comments`. Any contributor.
- `edit`: `PATCH /findings/{id}`. `findings.check_keeper`.
- `withdraw`: `POST /findings/{id}/withdraw`. `findings.check_may_withdraw`,
  which is the finder's alone.
- `hand_on`: `PUT /findings/{id}/keeping/offer`. `keeping.check_may_offer`,
  which lets the keeper through and, only for an admin, an orphaned marking,
  so a member is refused with `not_keeper` whatever the keeper's standing.
  Then `keeping.check_not_hidden`.
- `take_keeping`: `POST /findings/{id}/keeping/accept`. `keeping.check_offered`,
  then not withdrawn and not hidden, as `keeping.take` checks.
- `suggest`: `POST /findings/{id}/suggestions`. `suggestions.check_may_suggest`:
  not withdrawn, and not the keeper (`own_marking`).
- `decide_suggestions`: accepting and declining them. `findings.check_keeper`.
- `remove_marking`: `PUT /mod/findings/{id}/marking`. `moderation.check_admin`
  first, then `keeping.check_orphaned`, so a member only ever learns
  `admins_only`.
- `raise_level`: `PUT /findings/{id}/sensitivity` to the next level up.
  `sensitivity.may_change_sensitivity`.
- `lower_level`: `PUT /mod/findings/{id}/sensitivity` to the next level down.
  `moderation.check_moderator`, then `moderation.check_may_set_sensitivity`.
- `hide`, `show`: `POST /mod/findings/{id}/hide` and `.../unhide`.
  `moderation.check_moderator`, then not the moderator's own finding
  (`own_content`), then whether it is hidden already (`already_hidden`,
  `not_hidden`), as `moderation.set_hidden` checks. Only a moderator learns
  whether a finding is hidden.
- `verify`: `POST /evidence/{id}/verify` on an official item someone else
  added. `findings.check_may_verify`, then some item on the page that its
  own `verify` allows (`nothing_to_verify` when none is).

Every route first takes `Contributor`: signed in, not banned, and through the
welcome step. A signed-out viewer gets `unauthorised` for everything, and
someone who hasn't finished the welcome step `onboarding_required`, so the
client can offer sign-in or the welcome sheet where an action would follow.

Each evidence item carries its own `vote` and `verify`, which add the checks
about that item. A few reasons aren't errors a route raises, because there is
nothing to send: `already_answered` (the viewer's answer is given, and its
page says whether it waits for its detail), `answer_withdrawn`,
`highest_level`, `lowest_level` and `nothing_to_verify`.

Nothing here says anything about other people's answers: whether someone may
answer turns on their own answer only.

`person_actions` does the same for what a moderator may do to one person on
`GET /mod/users/{handle}`, from the checks of `POST /mod/users/{handle}/ban`,
`.../unban` and `PUT .../role`: `moderation.check_may_ban`, then whether the
person is banned already (`already_banned`, `not_banned`), and
`moderation.check_role_change` for each role. A deleted account is
`user_not_found` for all of them, as those routes answer, and the role the
person has now is `current_role`, which no route raises. Each refusal
carries the route's own message, so the interface writes none of its own.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields

from fieldclub.auth import onboarding
from fieldclub.config import get_settings
from fieldclub.errors import AppError, UnauthorisedError, UserNotFoundError
from fieldclub.models import Evidence, Finding, Observation, User
from fieldclub.services import findings, keeping, moderation, review, sensitivity, suggestions
from fieldclub.vocab import SENSITIVITY_ORDER, Role, Sensitivity, sensitivity_rank

ALREADY_ANSWERED = "already_answered"
ANSWER_WITHDRAWN = "answer_withdrawn"
HIGHEST_LEVEL = "highest_level"
LOWEST_LEVEL = "lowest_level"
NOTHING_TO_VERIFY = "nothing_to_verify"
CURRENT_ROLE = "current_role"


@dataclass(frozen=True)
class Action:
    allowed: bool
    # The code the route would refuse with, or why there is nothing to do. None when allowed.
    reason: str | None = None
    # The message that goes with `reason`, in the route's words. None when allowed.
    message: str | None = None


@dataclass(frozen=True)
class FindingActions:
    answer: Action
    add_evidence: Action
    comment: Action
    edit: Action
    withdraw: Action
    raise_level: Action
    lower_level: Action
    verify: Action
    hand_on: Action
    take_keeping: Action
    remove_marking: Action
    suggest: Action
    decide_suggestions: Action
    hide: Action
    show: Action


@dataclass(frozen=True)
class EvidenceActions:
    vote: Action
    verify: Action


@dataclass(frozen=True)
class PersonActions:
    ban: Action
    unban: Action
    # Giving the person each role, every role included.
    roles: dict[Role, Action]


class _NothingToDoError(AppError):
    """A reason there is nothing to do, which no route raises."""

    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message, code=code)


def _action(*checks: Callable[[], None]) -> Action:
    """Run the checks in order. The first that raises gives the reason."""
    try:
        for check in checks:
            check()
    except AppError as refused:
        return Action(False, refused.code, refused.message)
    return Action(True)


def _contributor(viewer: User | None) -> tuple[User | None, Action]:
    """The viewer as the `Contributor` dependency lets them through, or why it doesn't."""
    active = sensitivity.active_viewer(viewer)
    if active is None:
        # A banned account's session is refused as signed out, and banning ends its sessions.
        return None, Action(False, UnauthorisedError.code)
    found = _action(lambda: onboarding.check_contributor(active, get_settings()))
    return (active if found.allowed else None), found


def _level_beside(finding: Finding, step: int) -> Sensitivity | None:
    """The level next above (`step` 1) or below (-1) the finding's, or None at the end."""
    assert step in (1, -1), step
    rank = sensitivity_rank(finding.sensitivity) + step
    return SENSITIVITY_ORDER[rank] if 0 <= rank < len(SENSITIVITY_ORDER) else None


def _nothing(code: str, message: str | None = None) -> Callable[[], None]:
    def check() -> None:
        raise _NothingToDoError(code, message)

    return check


def finding_actions(
    finding: Finding,
    viewer: User | None,
    mine: Observation | None,
    evidence: Sequence[Evidence],
    *,
    keeper: User,
) -> FindingActions:
    """What `viewer` may do on `finding`.

    `mine` is the viewer's own answer, if any, and `evidence` the standing
    items the page shows, which `verify` looks through. `keeper` is the
    account that keeps the marking, whatever its standing.
    """
    assert keeper.has_id(findings.keeper_of(finding)), "the keeper passed is the finding's"
    user, refused = _contributor(viewer)
    if user is None:
        return FindingActions(*(refused for _ in fields(FindingActions)))
    assert mine is None or user.has_id(mine.user_id), "`mine` is the viewer's own answer"
    higher, lower = _level_beside(finding, 1), _level_beside(finding, -1)

    def raise_to(level: Sensitivity) -> None:
        if not sensitivity.may_change_sensitivity(finding, user, level):
            raise sensitivity.SensitivityChangeForbiddenError()

    def something_to_verify() -> None:
        for item in evidence:
            if _action(lambda item=item: findings.check_may_verify(finding, user, item)).allowed:
                return
        raise _NothingToDoError(NOTHING_TO_VERIFY)

    def not_own() -> None:
        if user.has_id(finding.author_id):
            raise moderation.OwnContentError()

    # What `set_hidden` checks of a moderator and a finding before its state.
    moderating = (lambda: moderation.check_moderator(user), not_own)

    def unanswered() -> None:
        if mine is not None:
            raise _NothingToDoError(ALREADY_ANSWERED if mine.withdrawn_at is None else ANSWER_WITHDRAWN)

    return FindingActions(
        answer=_action(lambda: review.check_may_answer(finding, user), unanswered),
        add_evidence=_action(lambda: findings.check_may_add_evidence(finding, user)),
        comment=Action(True),
        edit=_action(lambda: findings.check_keeper(finding, user)),
        withdraw=_action(lambda: findings.check_may_withdraw(finding, user)),
        raise_level=_action(
            _nothing(HIGHEST_LEVEL) if higher is None else lambda: raise_to(higher),
        ),
        lower_level=_action(
            lambda: moderation.check_moderator(user),
            _nothing(LOWEST_LEVEL)
            if lower is None
            else lambda: moderation.check_may_set_sensitivity(finding, user, lower),
        ),
        verify=_action(lambda: findings.check_may_verify(finding, user), something_to_verify),
        hand_on=_action(
            lambda: keeping.check_may_offer(finding, keeper, user), lambda: keeping.check_not_hidden(finding)
        ),
        take_keeping=_action(
            lambda: keeping.check_offered(finding, user),
            lambda: findings.check_open(finding),
            lambda: keeping.check_not_hidden(finding),
        ),
        remove_marking=_action(lambda: moderation.check_admin(user), lambda: keeping.check_orphaned(keeper)),
        suggest=_action(lambda: suggestions.check_may_suggest(finding, user)),
        decide_suggestions=_action(lambda: findings.check_keeper(finding, user)),
        hide=_action(*moderating, lambda: _hidden_is(finding, hidden=False)),
        show=_action(*moderating, lambda: _hidden_is(finding, hidden=True)),
    )


def _hidden_is(finding: Finding, *, hidden: bool) -> None:
    """Refuse as `set_hidden` does when the finding is already as the change would leave it."""
    if (finding.hidden_at is not None) != hidden:
        raise moderation.NotHiddenError() if hidden else moderation.AlreadyHiddenError()


def evidence_actions(finding: Finding, evidence: Evidence, viewer: User | None) -> EvidenceActions:
    """What `viewer` may do with one standing evidence item on `finding`."""
    user, refused = _contributor(viewer)
    if user is None:
        return EvidenceActions(vote=refused, verify=refused)
    return EvidenceActions(
        vote=_action(lambda: findings.check_may_vote(finding, evidence, user)),
        verify=_action(lambda: findings.check_may_verify(finding, user, evidence)),
    )


def person_actions(target: User, moderator: User) -> PersonActions:
    """What `moderator`, already let through as one, may do to `target`."""
    assert moderation.is_moderator(moderator), "only a moderator is told what they may do to someone"

    def present() -> None:
        if target.is_deleted:
            # The routes say there's nobody by the handle. The moderator is looking at the account.
            raise UserNotFoundError("Their account is deleted, so nothing can be changed.")

    def not_banned() -> None:
        if target.is_banned:
            raise moderation.AlreadyBannedError()

    def banned() -> None:
        if not target.is_banned:
            raise moderation.NotBannedError()

    def may_ban() -> None:
        moderation.check_may_ban(moderator, target)

    def give(role: Role) -> Action:
        return _action(
            present,
            lambda: moderation.check_role_change(moderator, target, role),
            _nothing(CURRENT_ROLE, "This is the role they have now.")
            if Role(target.role) is role
            else lambda: None,
        )

    return PersonActions(
        ban=_action(present, may_ban, not_banned),
        unban=_action(present, may_ban, banned),
        roles={role: give(role) for role in Role},
    )
