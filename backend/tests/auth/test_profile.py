"""Changing your own details."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from fieldclub.auth import accounts
from fieldclub.auth.handles import (
    FORMER_HANDLE_PREFIX,
    HandleHeldBackError,
    InvalidDisplayNameError,
    InvalidHandleError,
    claim_handle,
    held_back,
    lock_account,
)
from fieldclub.auth.profile import MAX_SETTINGS_DEPTH, HandleTakenError, update_profile
from fieldclub.errors import UnauthorisedError, ValidationFailedError
from fieldclub.models import ReleasedHandle, User
from tests.helpers import MakeUser, meanwhile, nested


def test_nothing_passed_changes_nothing(db: Session, make_user: MakeUser) -> None:
    user = make_user(handle="QuietBarrow42", bio="Hello")
    update_profile(db, user)
    assert (user.handle, user.display_name, user.bio) == ("QuietBarrow42", "QuietBarrow42", "Hello")


def test_display_name_and_bio(db: Session, make_user: MakeUser) -> None:
    user = make_user()
    update_profile(db, user, display_name="  Rob T  ", bio="  Walks the Ridgeway.  ")
    db.commit()
    assert (user.display_name, user.bio) == ("Rob T", "Walks the Ridgeway.")
    update_profile(db, user, bio="")
    assert user.bio is None
    update_profile(db, user, bio=None)
    assert user.bio is None


@pytest.mark.parametrize("fields", [{"display_name": "   "}, {"display_name": "x" * 61}, {"bio": "x" * 1001}])
def test_limits(db: Session, make_user: MakeUser, fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationFailedError):
        update_profile(db, make_user(), **fields)


def test_changing_handle_carries_an_untouched_display_name_along(db: Session, make_user: MakeUser) -> None:
    fresh = make_user(handle="QuietBarrow42")
    update_profile(db, fresh, handle="RidgewayRob")
    db.commit()
    assert (fresh.handle, fresh.display_name) == ("RidgewayRob", "RidgewayRob")

    named = make_user(handle="MossyCairn7", display_name="Dr Mossy")
    update_profile(db, named, handle="MossyCairn8")
    assert (named.handle, named.display_name) == ("MossyCairn8", "Dr Mossy")


def test_handle_must_be_valid(db: Session, make_user: MakeUser) -> None:
    user = make_user(handle="QuietBarrow42")
    with pytest.raises(InvalidHandleError):
        update_profile(db, user, handle="no spaces allowed")
    with pytest.raises(InvalidHandleError):
        update_profile(db, user, handle="admin")
    assert user.handle == "QuietBarrow42"


def test_a_taken_handle_is_a_conflict_and_leaves_the_user_alone(db: Session, make_user: MakeUser) -> None:
    make_user(handle="RidgewayRob")
    user = make_user(handle="QuietBarrow42")
    with pytest.raises(HandleTakenError) as caught:
        update_profile(db, user, handle="ridgewayrob", bio="New bio")
    assert caught.value.status_code == 409
    assert caught.value.code == "handle_taken"
    db.commit()
    db.refresh(user)
    assert user.handle == "QuietBarrow42"
    assert user.bio is None, "a refused update changes nothing"


def test_changing_only_the_case_of_your_own_handle_is_allowed(db: Session, make_user: MakeUser) -> None:
    user = make_user(handle="quietbarrow42")
    update_profile(db, user, handle="QuietBarrow42")
    db.commit()
    db.refresh(user)
    assert user.handle == "QuietBarrow42"


def test_settings_merge_one_key_at_a_time(db: Session, make_user: MakeUser) -> None:
    user = make_user(settings={"units": "metric", "layer": "composite"})
    update_profile(db, user, settings={"layer": "slope", "sun": {"azimuth": 315}})
    db.commit()
    db.refresh(user)
    assert user.settings == {"units": "metric", "layer": "slope", "sun": {"azimuth": 315}}
    update_profile(db, user, settings={"units": None})
    db.commit()
    db.refresh(user)
    assert user.settings == {"layer": "slope", "sun": {"azimuth": 315}}


def test_settings_have_a_size_limit(db: Session, make_user: MakeUser) -> None:
    with pytest.raises(ValidationFailedError, match="too large"):
        update_profile(db, make_user(), settings={"blob": "x" * 9000})


@pytest.mark.parametrize(
    "name", ["Moderator", "\u202egnp.exe", "a\u200bb", "line\nbreak", "nul\x00byte", "Former member"]
)
def test_display_names_follow_the_display_name_rules(db: Session, make_user: MakeUser, name: str) -> None:
    user = make_user(handle="QuietBarrow42")
    with pytest.raises(InvalidDisplayNameError):
        update_profile(db, user, display_name=name, bio="Not stored either")
    assert (user.display_name, user.bio) == ("QuietBarrow42", None)


def test_a_bio_may_have_line_breaks_but_no_control_characters(db: Session, make_user: MakeUser) -> None:
    user = make_user()
    update_profile(db, user, bio="First line.\n\tSecond line.")
    db.commit()
    assert user.bio == "First line.\n\tSecond line."
    for bad in ("nul\x00byte", "bell\x07", "escape\x1b[31m"):
        with pytest.raises(ValidationFailedError, match="control characters"):
            update_profile(db, user, bio=bad)
    assert user.bio == "First line.\n\tSecond line."


def test_settings_may_nest_only_so_far(db: Session, make_user: MakeUser) -> None:
    user = make_user()
    # The settings object is the first level, so a value may be one level shallower.
    update_profile(db, user, settings={"ok": nested(MAX_SETTINGS_DEPTH - 1)})
    db.commit()
    for depth in (MAX_SETTINGS_DEPTH, 300, 5000):
        with pytest.raises(ValidationFailedError, match="nested more than"):
            update_profile(db, user, settings={"deep": nested(depth)})
    db.refresh(user)
    assert list(user.settings or {}) == ["ok"], "a refused update stores nothing"


@pytest.mark.parametrize(
    "settings",
    [
        {"note": "nul\x00byte"},
        {"nul\x00key": 1},
        {"list": ["fine", {"inner": "bell\x07"}]},
        {"surrogate": "\ud800"},
    ],
)
def test_settings_refuse_text_the_database_cannot_store(
    db: Session, make_user: MakeUser, settings: dict[str, Any]
) -> None:
    with pytest.raises(ValidationFailedError, match="control character"):
        update_profile(db, make_user(), settings=settings)


def test_settings_must_be_plain_json(db: Session, make_user: MakeUser) -> None:
    with pytest.raises(ValidationFailedError, match="plain JSON"):
        update_profile(db, make_user(), settings={"opacity": float("nan")})
    with pytest.raises(ValidationFailedError, match="plain JSON"):
        update_profile(db, make_user(), settings={"when": object()})


def test_a_handle_given_up_is_never_free_for_anyone_else(db: Session, make_user: MakeUser) -> None:
    """Old @mentions and /u/ links mustn't pass to a stranger, however long ago the name was given up."""
    import time_machine

    from fieldclub.auth import profile

    start = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
    owner, stranger = make_user(handle="BarrowBeth"), make_user()
    gone = make_user(handle="GoneGeorge")
    with time_machine.travel(start, tick=False):
        profile.update_profile(db, owner, handle="BethOfTheBarrows")
        db.commit()
        with pytest.raises(HandleHeldBackError):
            profile.update_profile(db, stranger, handle="barrowbeth")
        db.rollback()
        # Whoever gave it up may take it back.
        profile.update_profile(db, owner, handle="BarrowBeth")
        profile.update_profile(db, owner, handle="BethAgain")
        accounts.delete_account(db, gone)
        db.commit()
    # Ten years on, neither name is anyone else's to take.
    with time_machine.travel(start + timedelta(days=3653), tick=False):
        for name in ("BarrowBeth", "GoneGeorge"):
            with pytest.raises(HandleHeldBackError):
                profile.update_profile(db, stranger, handle=name)
            db.rollback()
        profile.update_profile(db, owner, handle="BarrowBeth")
        db.commit()


def test_one_account_may_take_back_only_its_latest_given_up_handles(db: Session, make_user: MakeUser) -> None:
    """Changing name over and over frees no name, and builds no store of names to go back to."""
    from fieldclub.auth import profile
    from fieldclub.auth.handles import MAX_TAKE_BACK_PER_ACCOUNT

    owner, stranger = make_user(handle="Cycler0"), make_user()
    names = [f"Cycler{i}" for i in range(MAX_TAKE_BACK_PER_ACCOUNT + 3)]
    for name in names[1:]:
        profile.update_profile(db, owner, handle=name)
        db.commit()
    given_up = names[:-1]
    assert all(held_back(db, name, stranger) for name in given_up)
    retired = len(given_up) - MAX_TAKE_BACK_PER_ACCOUNT
    theirs_still = [False] * MAX_TAKE_BACK_PER_ACCOUNT
    assert [held_back(db, name, owner) for name in given_up] == [True] * retired + theirs_still
    for name in ("Cycler0", "cycler0"):
        with pytest.raises(HandleHeldBackError):
            profile.update_profile(db, owner, handle=name)
        db.rollback()
    profile.update_profile(db, owner, handle=given_up[-1])
    db.commit()


def test_a_handle_taken_back_is_no_longer_counted_as_given_up(db: Session, make_user: MakeUser) -> None:
    """Going back to a name doesn't use up one of the three the account may still take back."""
    owner = make_user(handle="NameY")
    for name in ("NameZ", "NameX", "NameW", "NameX"):
        update_profile(db, owner, handle=name)
        db.commit()
    given_up = ["NameW", "NameY", "NameZ"]
    assert db.scalars(select(ReleasedHandle.handle).order_by(ReleasedHandle.handle)).all() == given_up
    assert not any(held_back(db, name, owner) for name in given_up)
    # The name they hold is theirs to respell.
    update_profile(db, owner, handle="namex")
    db.commit()
    assert owner.handle == "namex"


def test_writing_a_handle_refuses_one_that_was_given_up(db: Session, make_user: MakeUser) -> None:
    """The hold is kept where a handle is written, so no caller can leave it out."""
    owner, stranger = make_user(handle="BarrowBeth"), make_user(handle="Stranger1")
    update_profile(db, owner, handle="BethOfTheBarrows")
    db.commit()
    assert not claim_handle(db, stranger, "barrowbeth")
    assert stranger.handle == "Stranger1"
    # The development login makes an account by name, and can't make one with it either.
    with pytest.raises(HandleHeldBackError):
        accounts.dev_user(db, "BarrowBeth")
    db.rollback()
    assert db.scalar(select(User.id).where(User.handle == "BarrowBeth")) is None


def test_locking_an_account_keeps_what_was_set_on_it_and_not_yet_saved(
    db: Session, make_user: MakeUser
) -> None:
    """Reading the row again must not throw away a change the caller made and hadn't written."""
    user = make_user(handle="Unsaved1")
    user.bio = "Set and not yet saved."
    lock_account(db, user)
    assert user.bio == "Set and not yet saved."
    db.commit()
    db.expire_all()
    assert user.bio == "Set and not yet saved."


def test_a_request_s_wait_for_a_lock_is_bounded_for_that_request_alone(
    db: Session, make_user: MakeUser, database: Engine
) -> None:
    """`meanwhile` bounds its own request's wait and leaves nothing set on the connection it gives back."""
    user = make_user(handle="Bounded1")
    user_id = user.id
    user.bio = "Held."
    db.flush()

    def ask(other: Session) -> str:
        lock_account(other, other.get_one(User, user_id))
        other.commit()
        return "locked"

    assert meanwhile(database, db, ask) == "locked"
    db.rollback()
    # Every connection the pool is keeping, taken out together so that none is looked at twice.
    pool = database.pool
    assert isinstance(pool, QueuePool)
    kept = [database.connect() for _ in range(pool.checkedin())]
    try:
        assert kept
        assert {conn.execute(text("SHOW lock_timeout")).scalar_one() for conn in kept} == {"0"}
    finally:
        for conn in kept:
            conn.close()


def test_a_handle_given_up_while_a_stranger_asks_for_it_isnt_theirs(
    db: Session, make_user: MakeUser, database: Engine
) -> None:
    """A request already waiting for the name when it is given up doesn't get it.

    The stranger's write waits on the owner's unfinished change. A check made
    before the write would have looked while the release was still unseen.
    """
    owner, stranger = make_user(handle="RaceName"), make_user(handle="Bee1")
    stranger_id = stranger.id
    update_profile(db, owner, handle="RaceOther")

    def ask(other: Session) -> str:
        try:
            update_profile(other, other.get_one(User, stranger_id), handle="RaceName")
        except HandleHeldBackError:
            return "held back"
        other.commit()
        return "taken"

    assert meanwhile(database, db, ask) == "held back"
    assert db.scalar(select(User.handle).where(User.id == stranger_id)) == "Bee1"
    assert db.scalar(select(User.id).where(User.handle == "RaceName")) is None


def test_two_changes_by_one_account_at_once_leave_no_name_free(
    db: Session, make_user: MakeUser, database: Engine
) -> None:
    """The second gives up the name the first left the account with, not the one it had loaded."""
    owner, stranger = make_user(handle="LeakX"), make_user()
    owner_id = owner.id
    update_profile(db, owner, handle="LeakY")
    db.commit()
    # Takes LeakX back, which is no longer given up, and gives up LeakY.
    update_profile(db, owner, handle="LeakX")

    def ask(other: Session) -> None:
        update_profile(other, other.get_one(User, owner_id), handle="LeakZ")
        other.commit()

    meanwhile(database, db, ask)
    db.expire_all()
    assert owner.handle == "LeakZ"
    assert [held_back(db, name, stranger) for name in ("LeakX", "LeakY")] == [True, True]
    assert [held_back(db, name, owner) for name in ("LeakX", "LeakY")] == [False, False]


def test_a_change_of_handle_that_waited_for_the_account_s_deletion_is_refused(
    db: Session, make_user: MakeUser, database: Engine
) -> None:
    user = make_user(handle="GoingGwen")
    user_id = user.id
    accounts.delete_account(db, user)

    def ask(other: Session) -> str:
        try:
            update_profile(other, other.get_one(User, user_id), handle="BackAgain")
        except UnauthorisedError:
            return "refused"
        other.commit()
        return "changed"

    assert meanwhile(database, db, ask) == "refused"
    db.expire_all()
    assert user.is_deleted
    assert user.handle.startswith(FORMER_HANDLE_PREFIX)
    held = db.execute(select(ReleasedHandle.handle, ReleasedHandle.user_id)).all()
    assert [tuple(row) for row in held] == [("GoingGwen", None)]


def test_a_deletion_that_waited_for_a_change_of_handle_gives_up_the_new_name(
    db: Session, make_user: MakeUser, database: Engine
) -> None:
    """The name the account has when it is deleted is the one held back, not the one deletion loaded."""
    user = make_user(handle="GoingGwen")
    user_id = user.id
    update_profile(db, user, handle="GwenTheSecond")

    def ask(other: Session) -> None:
        accounts.delete_account(other, other.get_one(User, user_id))
        other.commit()

    meanwhile(database, db, ask)
    db.expire_all()
    assert user.is_deleted
    assert user.handle.startswith(FORMER_HANDLE_PREFIX)
    held = db.execute(select(ReleasedHandle.handle, ReleasedHandle.user_id).order_by(ReleasedHandle.handle))
    assert [tuple(row) for row in held] == [("GoingGwen", None), ("GwenTheSecond", None)]


def test_a_name_someone_holds_is_theirs_to_respell_whatever_was_stored_about_it(
    db: Session, make_user: MakeUser
) -> None:
    """Under the year's hold a name came free with its row left behind, naming who had given it up."""
    before, holder = make_user(handle="BeforeBeth"), make_user(handle="OldName")
    db.add(ReleasedHandle(handle="OldName", released_at=datetime(2025, 1, 1, tzinfo=UTC), user_id=before.id))
    db.commit()
    update_profile(db, holder, handle="oldname")
    db.commit()
    assert holder.handle == "oldname"
    assert db.scalars(select(ReleasedHandle.handle)).all() == []


def test_a_session_reads_what_was_committed_whatever_the_server_s_default(database: Engine) -> None:
    """The hold is read after the write, and counts on seeing a release committed in between."""

    def ask(statement: str) -> Any:
        # A connection of its own each time, given back before the pool is emptied below.
        with database.connect() as conn:
            return conn.execution_options(isolation_level="AUTOCOMMIT").execute(text(statement))

    with database.connect() as conn:
        name = conn.execute(text("SELECT current_database()")).scalar_one()
    assert '"' not in name
    ask(f"ALTER DATABASE \"{name}\" SET default_transaction_isolation = 'repeatable read'")
    try:
        # New connections take the database's default, so drop the pooled ones.
        database.dispose()
        with Session(database) as fresh:
            assert fresh.execute(text("SHOW transaction_isolation")).scalar_one() == "read committed"
    finally:
        ask(f'ALTER DATABASE "{name}" RESET default_transaction_isolation')
        database.dispose()
