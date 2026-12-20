"""Cache writes made after a tile is answered (`terrain/workers.py`)."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from fieldclub.config import get_settings
from fieldclub.storage import LocalStorage
from fieldclub.terrain.service import build_terrain
from fieldclub.terrain.workers import CacheWrites


@pytest.fixture
def writes() -> Iterator[CacheWrites]:
    """One thread, so writes are made in the order handed on, and two may wait."""
    made = CacheWrites(threads=1, backlog=2)
    yield made
    made.close()


def stuck(writes: CacheWrites) -> Callable[[], None]:
    """Hand on a write that holds the one thread until the function given back is called."""
    hold, started = threading.Event(), threading.Event()

    def write() -> None:
        started.set()
        hold.wait(10)

    writes(write)
    assert started.wait(10)
    return hold.set


def settle(writes: CacheWrites) -> None:
    """Wait until every write handed on so far has been made. For a pool with a place free."""
    done = threading.Event()
    writes(done.set)
    assert done.wait(10)


def test_a_write_is_made_on_a_thread_that_isnt_its_callers(writes: CacheWrites) -> None:
    where: list[str] = []
    writes(lambda: where.append(threading.current_thread().name))
    settle(writes)
    assert where[0].startswith("tile-cache")
    assert where[0] != threading.current_thread().name


def test_a_write_that_fails_is_logged_and_the_next_is_still_made(
    writes: CacheWrites, caplog: pytest.LogCaptureFixture
) -> None:
    def fails() -> None:
        raise OSError("the bucket said no")

    made: list[int] = []
    with caplog.at_level(logging.ERROR, logger="fieldclub.terrain.workers"):
        writes(fails)
        writes(lambda: made.append(1))
        settle(writes)
    assert made == [1]
    assert "A tile's cache write failed" in caplog.text
    assert "the bucket said no" in caplog.text


def test_past_its_backlog_a_write_is_made_by_its_caller(writes: CacheWrites) -> None:
    release = stuck(writes)
    waiting: list[int] = []
    # One is being made and two wait, which is the backlog: the next holds no memory waiting.
    last = threading.Event()

    def second() -> None:
        waiting.append(2)
        last.set()

    writes(lambda: waiting.append(1))
    writes(second)
    here: list[str] = []
    writes(lambda: here.append(threading.current_thread().name))
    assert here == [threading.current_thread().name]
    assert waiting == []
    release()
    assert last.wait(10)
    assert waiting == [1, 2]


def test_a_writes_place_is_given_back_once_it_is_made(writes: CacheWrites) -> None:
    where: list[str] = []
    # Far more than the three places, one after another: none is made by its caller.
    for _ in range(12):
        writes(lambda: where.append(threading.current_thread().name))
        settle(writes)
    assert len(where) == 12
    assert threading.current_thread().name not in where


def test_once_closed_writes_waiting_are_dropped_and_a_new_one_is_made_at_once() -> None:
    writes = CacheWrites(threads=1, backlog=4)
    hold, started = threading.Event(), threading.Event()
    thread: list[threading.Thread] = []

    def first() -> None:
        thread.append(threading.current_thread())
        started.set()
        hold.wait(10)

    writes(first)
    assert started.wait(10)
    dropped: list[int] = []
    writes(lambda: dropped.append(1))
    writes.close()
    hold.set()
    here: list[str] = []
    writes(lambda: here.append(threading.current_thread().name))
    assert here == [threading.current_thread().name]
    # Once the one thread has ended, the write that waited was never made.
    thread[0].join(10)
    assert not thread[0].is_alive()
    assert dropped == []


def test_a_write_its_caller_makes_fails_as_one_made_later_does(
    writes: CacheWrites, caplog: pytest.LogCaptureFixture
) -> None:
    def fails() -> None:
        raise OSError("the bucket said no")

    writes.close()
    with caplog.at_level(logging.ERROR, logger="fieldclub.terrain.workers"):
        # No answer depends on how full the backlog was: the tile is served, and the failure logged.
        writes(fails)
    assert "the bucket said no" in caplog.text


def test_the_apis_terrain_caches_later_and_the_commands_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FIELDCLUB_TERRAIN_API_FETCH", "false")
    get_settings.cache_clear()
    storage = LocalStorage(tmp_path / "tiles")
    api = build_terrain(get_settings(), storage=storage, background=True)
    command = build_terrain(get_settings(), storage=storage, background=False)
    try:
        assert isinstance(api.writes, CacheWrites)
        assert command.writes is None
    finally:
        api.close()
        command.close()
        get_settings.cache_clear()
    # Closing the terrain closes its writes: one handed on now is made by its caller.
    here: list[str] = []
    api.writes(lambda: here.append(threading.current_thread().name))
    assert here == [threading.current_thread().name]
