"""Each terrain route says, in its own words, why it refused, so the interface keeps none of its own."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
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


@pytest.mark.parametrize(
    ("path", "method", "notes"),
    [
        ("/tiles/lidar/composite/15/16198/10594.png", "get", TILE_NOTES),
        ("/api/v1/terrain/profile", "post", PROFILE_NOTES),
    ],
)
def test_a_refused_rate_limit_carries_the_routes_note(
    app: FastAPI,
    client: TestClient,
    limits_on: None,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    method: str,
    notes: dict[str, str],
) -> None:
    def refuse(self: ratelimit.RateLimiter, key: str, cost: float = 1.0) -> None:
        raise RateLimitedError(retry_after_s=5)

    monkeypatch.setattr(ratelimit.RateLimiter, "hit", refuse)
    response = client.get(path) if method == "get" else client.post(path, json=LINE)
    assert response.status_code == 429
    assert error_code(response) == "rate_limited"
    assert response.json()["error"]["note"] == notes["rate_limited"]
    assert response.headers["retry-after"] == "5"


def test_a_server_that_gave_up_waiting_for_the_lock_says_what_an_unreadable_area_says() -> None:
    """`elevation_busy` means another process is adding the area to the mirror, which the person can't tell
    from an area that can't be read just now. It is the owner's choice of 2026-12-15."""
    assert LockTimeoutError.code == "elevation_busy"
    assert TILE_NOTES["elevation_busy"] is TILE_NOTES["elevation_unavailable"]
    assert PROFILE_NOTES["elevation_busy"] is PROFILE_NOTES["elevation_unavailable"]


@pytest.mark.parametrize(
    ("path", "method", "notes"),
    [
        ("/tiles/lidar/composite/15/16198/10594.png", "get", TILE_NOTES),
        ("/api/v1/terrain/profile", "post", PROFILE_NOTES),
    ],
)
def test_a_refusal_for_a_held_lock_carries_the_routes_note(
    app: FastAPI,
    client: TestClient,
    limits_on: None,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    method: str,
    notes: dict[str, str],
) -> None:
    def refuse(self: ratelimit.RateLimiter, key: str, cost: float = 1.0) -> None:
        raise LockTimeoutError()

    monkeypatch.setattr(ratelimit.RateLimiter, "hit", refuse)
    response = client.get(path) if method == "get" else client.post(path, json=LINE)
    assert response.status_code == 503
    assert error_code(response) == "elevation_busy"
    assert response.json()["error"]["note"] == notes["elevation_unavailable"]
