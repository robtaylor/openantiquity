"""Each terrain route says, in its own words, why it refused, so the interface keeps none of its own."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fieldclub import errors, ratelimit
from fieldclub.errors import RateLimitedError
from fieldclub.terrain import errors as terrain_errors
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
