"""Each terrain route says, in its own words, why it refused, so the interface keeps none of its own."""

from __future__ import annotations

from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient

from fieldclub import errors, ratelimit
from fieldclub.errors import RateLimitedError
from fieldclub.terrain import errors as terrain_errors
from fieldclub.terrain.blobs import LockTimeoutError
from fieldclub.terrain.refusals import PROFILE_NOTES, TILE_NOTES
from tests.helpers import error_code

LINE = {"line": {"type": "LineString", "coordinates": [[-1.85, 51.42], [-1.84, 51.42]]}, "samples": 5}

KNOWN_CODES = {
    errors.RateLimitedError.code,
    terrain_errors.TilesBusyError.code,
    terrain_errors.ElevationUnavailableError.code,
    terrain_errors.CredentialsMissingError.code,
    terrain_errors.ElevationPreparingError.code,
    terrain_errors.FetchFailedError.code,
    terrain_errors.SupplyRefusedError.code,
    LockTimeoutError.code,
}


def test_every_note_is_for_a_code_the_terrain_can_refuse_with() -> None:
    assert set(TILE_NOTES) <= KNOWN_CODES
    assert set(PROFILE_NOTES) <= KNOWN_CODES
    assert set(TILE_NOTES) == KNOWN_CODES
    assert {"rate_limited", "elevation_unavailable", "elevation_preparing"} <= set(PROFILE_NOTES)


def test_a_notes_words_are_one_or_two_whole_sentences() -> None:
    for note in [*TILE_NOTES.values(), *PROFILE_NOTES.values()]:
        assert note.endswith((".", "…")), note
        assert note == note.strip()


TILE = ("get", "/tiles/lidar/composite/15/16198/10594.png")
PROFILE = ("post", "/api/v1/terrain/profile")
NO_LOGIN = terrain_errors.CredentialsMissingError
Ask = Callable[[tuple[str, str], errors.AppError], httpx2.Response]


@pytest.fixture
def refused(client: TestClient, limits_on: None, monkeypatch: pytest.MonkeyPatch) -> Ask:
    """Ask `route` with every request refused by `error` from inside the rate limiter.

    The limiter's dependency comes after the `noting` one, so a refusal raised there gets the
    route's note as a refusal from deeper in the route would.
    """

    def ask(route: tuple[str, str], error: errors.AppError) -> httpx2.Response:
        def refuse(self: ratelimit.RateLimiter, key: str, cost: float = 1.0) -> None:
            raise error

        monkeypatch.setattr(ratelimit.RateLimiter, "hit", refuse)
        method, path = route
        return client.get(path) if method == "get" else client.post(path, json=LINE)

    return ask


@pytest.mark.parametrize(
    ("route", "error", "status", "note"),
    [
        (TILE, RateLimitedError(retry_after_s=5), 429, TILE_NOTES["rate_limited"]),
        (PROFILE, RateLimitedError(retry_after_s=5), 429, PROFILE_NOTES["rate_limited"]),
        # The owner's choice of 2026-12-15: another process holding the area's lock is, to the
        # person, an area that can't be read just now.
        (TILE, LockTimeoutError(), 503, TILE_NOTES["elevation_unavailable"]),
        (PROFILE, LockTimeoutError(), 503, PROFILE_NOTES["elevation_unavailable"]),
        (
            PROFILE,
            terrain_errors.CredentialsMissingError(),
            503,
            PROFILE_NOTES["elevation_credentials_missing"],
        ),
        (PROFILE, terrain_errors.SupplyRefusedError(), 503, PROFILE_NOTES["elevation_supply_refused"]),
        (PROFILE, terrain_errors.FetchFailedError(), 502, "The heights along this line couldn't be fetched."),
    ],
)
def test_a_refusal_carries_the_routes_note(
    refused: Ask,
    route: tuple[str, str],
    error: errors.AppError,
    status: int,
    note: str,
) -> None:
    response = refused(route, error)
    assert response.status_code == status
    assert error_code(response) == error.code
    assert response.json()["error"]["note"] == note
    # A visitor's words: no setting is named.
    assert "DEFRA" not in note
    assert "SFTP" not in note


def test_a_refused_rate_limit_keeps_its_wait(
    refused: Ask,
) -> None:
    assert refused(PROFILE, RateLimitedError(retry_after_s=5)).headers["retry-after"] == "5"


def test_a_server_that_gave_up_waiting_for_the_lock_says_what_an_unreadable_area_says() -> None:
    assert LockTimeoutError.code == "elevation_busy"
    assert TILE_NOTES["elevation_busy"] is TILE_NOTES["elevation_unavailable"]
    assert PROFILE_NOTES["elevation_busy"] is PROFILE_NOTES["elevation_unavailable"]
