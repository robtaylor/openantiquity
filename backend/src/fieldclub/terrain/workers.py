"""Drawing terrain tiles on threads of their own, so tiles can't starve the rest of the API.

FastAPI runs every plain `def` endpoint on one shared pool of worker threads
(anyio's, 40 by default). A map asks for a screenful of tiles at once, and
reading and drawing each takes a while, so if tiles ran there a few busy maps
would hold every thread and nothing else, `/meta`, findings or sign-in, would
be answered. The tile endpoints are `async` instead, and hand each tile to
`TileWorkers`:

- at most `workers` tiles are drawn at once, on this pool's own threads;
- at most `queue` more wait their turn, as coroutines on the event loop,
  which hold no thread;
- past that a tile is answered at once with 503 `tiles_busy` and a
  `Retry-After`, rather than waiting behind work its map may have panned
  away from.

So the shared pool is never taken by tiles, and tile work in hand is bounded.

`CacheWrites` is a second pool, for what a tile leaves behind: the API hands it each
write to the tile cache, so a tile is answered without waiting for the bucket.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from fieldclub.terrain.errors import TilesBusyError

logger = logging.getLogger(__name__)

# A write to the tile cache, and what is handed one to make it later.
Write = Callable[[], None]
Later = Callable[[Write], None]


class TileWorkers:
    def __init__(self, workers: int, queue: int) -> None:
        assert workers >= 1, "at least one tile must be drawn at a time"
        assert queue >= 0, "a queue can't be shorter than nothing"
        self.capacity = workers + queue
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="tiles")
        self._guard = threading.Lock()
        self._in_hand = 0

    @property
    def in_hand(self) -> int:
        """Tiles being drawn or waiting their turn."""
        return self._in_hand

    async def run[T](self, draw: Callable[..., T], *args: object) -> T:
        """Draw a tile on this pool, or raise `TilesBusyError` when the pool and its queue are full."""
        with self._guard:
            if self._in_hand >= self.capacity:
                raise TilesBusyError()
            self._in_hand += 1
        try:
            # In a copy of the request's context, so what the drawing logs carries the request's id.
            context = contextvars.copy_context()
            return await asyncio.wrap_future(self._pool.submit(context.run, draw, *args))
        finally:
            with self._guard:
                self._in_hand -= 1

    def close(self) -> None:
        """Draw nothing more, and drop the tiles waiting their turn."""
        self._pool.shutdown(wait=False, cancel_futures=True)


class CacheWrites:
    """Writes to the tile cache made after their tile is answered, on threads of their own.

    At most `backlog` writes wait their turn. Past that a write is made by its caller, which
    bounds the memory the waiting ones hold. A write that fails here is logged, and its tile
    is drawn again when it is next asked for. Once closed, the writes waiting are dropped and
    a new one is made by its caller.
    """

    def __init__(self, threads: int, backlog: int = 64) -> None:
        assert threads >= 1, "at least one write must be made at a time"
        assert backlog >= 0, "a backlog can't be shorter than nothing"
        self._pool = ThreadPoolExecutor(max_workers=threads, thread_name_prefix="tile-cache")
        # One for each write being made or waiting.
        self._room = threading.BoundedSemaphore(threads + backlog)

    def __call__(self, write: Write) -> None:
        """Make `write` later, or now when the backlog is full or the pool is closed."""
        if self._room.acquire(blocking=False):
            try:
                self._pool.submit(self._make, write)
            except RuntimeError:
                # Closed. A write dropped by the closing keeps its place, which nothing needs again.
                self._room.release()
            else:
                return
        self._logged(write)

    @staticmethod
    def _logged(write: Write) -> None:
        """A write that fails costs its tile a place in the cache and no more, whoever makes it."""
        try:
            write()
        except Exception:
            logger.exception("A tile's cache write failed, so the tile is drawn again when next asked for.")

    def _make(self, write: Write) -> None:
        try:
            self._logged(write)
        finally:
            self._room.release()

    def close(self) -> None:
        """Make nothing more here, and drop the writes waiting their turn."""
        self._pool.shutdown(wait=False, cancel_futures=True)
