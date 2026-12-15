"""The words a terrain route gives with each refusal, so the interface keeps none of its own.

A refusal's `message` is for a log or a developer and is the same for a map
tile and a height profile. The `note` is for the person looking at the map or
the profile, and the route that refuses knows which of the two it is. It goes
in the error envelope beside `message` (`AppError.note`).

A code with no entry gets no note, and the interface then says nothing of its
own about it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping

from fieldclub.errors import AppError

_NO_SUPPLY = "No terrain here yet. This copy of the site can't fetch more, so these parts stay blank."
# `elevation_busy` is said as `elevation_unavailable` is: the server gave up waiting for the lock
# another process holds while it adds the area to the mirror, which the person can't tell apart.
_TILE_UNREADABLE = "Some of the terrain here can't be read just now."
_PROFILE_UNREADABLE = "The heights along this line can't be read just now."
# A profile's own words for a supply this server can't use: the map's say "these parts stay blank".
_PROFILE_NO_SUPPLY = (
    "The heights along this line aren't here yet, and this copy of the site can't fetch them."
)

# What a refused map tile means. The first sentence stands alone, and the
# interface follows it with whether the tile is being asked for again.
TILE_NOTES: Mapping[str, str] = {
    "tiles_busy": "The terrain server is busy.",
    "rate_limited": "The map has asked for a lot of terrain at once.",
    "elevation_unavailable": _TILE_UNREADABLE,
    "elevation_busy": _TILE_UNREADABLE,
    "elevation_preparing": "Preparing the terrain here…",
    "elevation_fetch_failed": "Some of the terrain here couldn't be fetched.",
    "elevation_credentials_missing": _NO_SUPPLY,
    "elevation_supply_refused": _NO_SUPPLY,
}

# What a refused height profile means, in a profile's own words: a tile's words
# speak of "the terrain here". Every refusal a visitor may meet has one. Left out are
# the server's own faults (`data_integrity_error`, `config_error`), and a line
# that can't be profiled, whose message already says what to change.
PROFILE_NOTES: Mapping[str, str] = {
    "rate_limited": "Too many height profiles have been asked for just now.",
    "elevation_unavailable": _PROFILE_UNREADABLE,
    "elevation_busy": _PROFILE_UNREADABLE,
    "elevation_fetch_failed": "The heights along this line couldn't be fetched.",
    "elevation_credentials_missing": _PROFILE_NO_SUPPLY,
    "elevation_supply_refused": _PROFILE_NO_SUPPLY,
    "elevation_preparing": "The heights along this line are being added now.",
}


def noting(notes: Mapping[str, str]) -> Callable[[], AsyncIterator[None]]:
    """A dependency for a route that gives each refusal it raises the note `notes` holds for its code.

    List it before any other dependency of the route, so it sees their
    refusals too. The error is copied, not changed, because the prefetcher
    re-raises remembered failures to a map tile and a profile alike.
    """

    async def dependency() -> AsyncIterator[None]:
        try:
            yield
        except AppError as error:
            note = notes.get(error.code)
            if note is None:
                raise
            # Not `copy.copy`: some errors take arguments their copy would be rebuilt without.
            noted = type(error).__new__(type(error))
            noted.__dict__.update(error.__dict__)
            noted.args = error.args
            noted.note = note
            raise noted from error

    return dependency
