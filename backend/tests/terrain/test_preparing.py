"""No request waits for elevation to be added to the mirror, and tiles can't starve the rest of the API."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fieldclub.config import DefraSftpSettings
from fieldclub.terrain.catalogue import SourceTile
from fieldclub.terrain.errors import CredentialsMissingError, SupplyRefusedError
from fieldclub.terrain.grid import tile_at
from fieldclub.terrain.mirror import Fetched, LocalSourceFetcher, SftpFetcher
from fieldclub.terrain.prefetch import Prefetcher
from fieldclub.terrain.refusals import PROFILE_NOTES, TILE_NOTES
from fieldclub.terrain.render import RenderedTile
from fieldclub.terrain.service import HEIGHT_NOTES, Terrain, close_terrain, get_terrain, get_tile_workers
from fieldclub.terrain.sftp import defra_connector
from fieldclub.terrain.workers import TileWorkers
from tests.helpers import BASE_URL, WEB, error_code
from tests.terrain.fakes import TO_LONLAT, local_mirror, local_terrain, write_source_tile

# The middle of SU16nw, by Avebury.
INSIDE = TO_LONLAT.transform(412_505, 167_505)


def plane(east: np.ndarray, north: np.ndarray) -> np.ndarray:
    return 150 + 0.02 * (east - 410_000)


class CountingFetcher:
    """Source files on disk, counting how often each tile is asked for and holding each until released."""

    def __init__(self, root: Path) -> None:
        self.inner = LocalSourceFetcher(root)
        self.calls: list[str] = []
        self.release = threading.Event()

    def fetch(self, tile: SourceTile, work_dir: Path) -> Fetched | None:
        self.calls.append(tile.name)
        assert self.release.wait(30), "the test never let the fetch finish"
        return self.inner.fetch(tile, work_dir)


@pytest.fixture(scope="module")
def sources(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("preparing") / "src"
    write_source_tile(root, "SU16nw", formula=plane)
    return root


@pytest.fixture
def fetcher(sources: Path) -> CountingFetcher:
    return CountingFetcher(sources)


@pytest.fixture
def terrain(sources: Path, fetcher: CountingFetcher, tmp_path: Path) -> Iterator[Terrain]:
    mirror = local_mirror(tmp_path, sources=sources, extra=["SU16ne"], fetchers=[fetcher])
    prefetch = Prefetcher(mirror, 1)
    yield local_terrain(mirror, tmp_path / "tiles", prefetch=prefetch)
    fetcher.release.set()
    prefetch.wait(timeout=60)
    prefetch.close()


@pytest.fixture
def api(app: FastAPI, client: TestClient, terrain: Terrain) -> TestClient:
    app.dependency_overrides[get_terrain] = lambda: terrain
    return client


def prefetch_of(terrain: Terrain) -> Prefetcher:
    assert terrain.prefetch is not None
    return terrain.prefetch


def tile_path(z: int = 15) -> str:
    x, y = tile_at(*INSIDE, z)
    return f"/tiles/lidar/composite/{z}/{x}/{y}.png"


# --------------------------------------------------------------------------
# Map tiles
# --------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["lidar", "dem"])
def test_a_tile_whose_elevation_is_missing_is_answered_at_once_and_fetched_behind(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher, kind: str
) -> None:
    x, y = tile_at(*INSIDE, 15)
    path = f"/tiles/lidar/composite/15/{x}/{y}.png" if kind == "lidar" else f"/tiles/dem/15/{x}/{y}.png"
    started = time.monotonic()
    response = api.get(path)
    # The fetch is held until released, so an answer at all shows the request didn't wait for it.
    assert time.monotonic() - started < 5
    assert response.status_code == 503
    assert error_code(response) == "elevation_preparing"
    assert response.json()["error"]["details"] == {"tiles": ["SU16nw"]}
    assert response.json()["error"]["note"] == TILE_NOTES["elevation_preparing"]
    assert response.headers["retry-after"] == "20"
    assert "no-cache" in response.headers["cache-control"]
    assert prefetch_of(terrain).pending() == {"SU16nw"}
    fetcher.release.set()
    prefetch_of(terrain).wait(timeout=60)
    assert terrain.mirror.has("SU16nw")
    drawn = api.get(path)
    assert drawn.status_code == 200
    assert drawn.headers["content-type"] == "image/png"


def test_a_missing_tile_is_fetched_once_however_many_ask(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher
) -> None:
    for z in (13, 14, 15, 16, 16, 15):
        assert error_code(api.get(tile_path(z))) == "elevation_preparing"
    assert error_code(api.get(tile_path(15).replace("composite", "slope"))) == "elevation_preparing"
    fetcher.release.set()
    prefetch_of(terrain).wait(timeout=60)
    assert fetcher.calls == ["SU16nw"]
    assert api.get(tile_path(16)).status_code == 200


def test_nothing_is_cached_while_a_tile_is_being_prepared(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher, tmp_path: Path
) -> None:
    api.get(tile_path())
    assert not list((tmp_path / "tiles").rglob("*"))


def test_a_tile_whose_fetch_failed_says_so_rather_than_being_prepared_for_ever(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher
) -> None:
    # SU16ne is in the catalogue, but the fetcher has no file for it.
    lon, lat = TO_LONLAT.transform(417_500, 167_500)
    x, y = tile_at(lon, lat, 15)
    path = f"/tiles/lidar/composite/15/{x}/{y}.png"
    fetcher.release.set()
    assert error_code(api.get(path)) == "elevation_preparing"
    prefetch_of(terrain).wait(timeout=60)
    response = api.get(path)
    assert response.status_code == 503
    assert error_code(response) == "elevation_unavailable"
    assert response.json()["error"]["note"] == TILE_NOTES["elevation_unavailable"]


def test_low_zooms_never_ask_for_a_tile_to_be_fetched(api: TestClient, terrain: Terrain) -> None:
    response = api.get(tile_path(12))
    assert response.status_code == 200
    assert prefetch_of(terrain).pending() == frozenset()


def test_the_commands_still_fetch_in_the_foreground(
    sources: Path, fetcher: CountingFetcher, tmp_path: Path
) -> None:
    fetcher.release.set()
    terrain = local_terrain(local_mirror(tmp_path, sources=sources, fetchers=[fetcher]), tmp_path / "tiles")
    x, y = tile_at(*INSIDE, 15)
    assert terrain.renderer.lidar_png("composite", 15, x, y).png
    assert terrain.mirror.has("SU16nw")


# --------------------------------------------------------------------------
# Profiles and points
# --------------------------------------------------------------------------


def line_across(west: float, east: float) -> dict[str, object]:
    start = TO_LONLAT.transform(west, 167_000)
    end = TO_LONLAT.transform(east, 167_000)
    return {"line": {"type": "LineString", "coordinates": [list(start), list(end)]}, "samples": 11}


def test_a_profile_says_the_data_is_being_prepared_instead_of_waiting(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher
) -> None:
    response = api.post("/api/v1/terrain/profile", json=line_across(411_000, 411_400))
    assert response.status_code == 503
    assert error_code(response) == "elevation_preparing"
    assert response.headers["retry-after"] == "20"
    assert response.json()["error"]["note"] == PROFILE_NOTES["elevation_preparing"]
    fetcher.release.set()
    prefetch_of(terrain).wait(timeout=60)
    answered = api.post("/api/v1/terrain/profile", json=line_across(411_000, 411_400))
    assert answered.status_code == 200
    assert all(sample["elevation"] is not None for sample in answered.json()["samples"])


def test_a_point_says_its_data_isnt_mirrored_and_starts_nothing(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher
) -> None:
    lon, lat = INSIDE
    body = api.get("/api/v1/geo/point", params={"lon": lon, "lat": lat}).json()
    # Nothing has asked for the tile, so nothing is preparing it.
    assert body["elevation_status"] == "not_mirrored"
    assert fetcher.calls == []
    assert prefetch_of(terrain).pending() == frozenset()


def test_a_point_says_its_data_is_being_prepared_only_while_it_is(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher
) -> None:
    lon, lat = INSIDE
    assert error_code(api.get(tile_path())) == "elevation_preparing"
    preparing = api.get("/api/v1/geo/point", params={"lon": lon, "lat": lat}).json()
    assert preparing["elevation_status"] == "preparing"
    fetcher.release.set()
    prefetch_of(terrain).wait(timeout=60)
    ready = api.get("/api/v1/geo/point", params={"lon": lon, "lat": lat}).json()
    assert ready["elevation_status"] == "ready"


def test_a_point_whose_data_failed_to_be_added_says_so(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher
) -> None:
    # SU16ne is in the catalogue, but the fetcher has no file for it.
    lon, lat = TO_LONLAT.transform(417_500, 167_500)
    x, y = tile_at(lon, lat, 15)
    fetcher.release.set()
    assert error_code(api.get(f"/tiles/lidar/composite/15/{x}/{y}.png")) == "elevation_preparing"
    prefetch_of(terrain).wait(timeout=60)
    body = api.get("/api/v1/geo/point", params={"lon": lon, "lat": lat}).json()
    assert body["elevation_status"] == "failed"


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------


def test_expected_answers_log_no_error(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher, caplog: pytest.LogCaptureFixture
) -> None:
    """Being prepared, busy and a remembered failure are normal traffic, not failures to report."""
    lon, lat = TO_LONLAT.transform(417_500, 167_500)
    x, y = tile_at(lon, lat, 15)
    failing = f"/tiles/lidar/composite/15/{x}/{y}.png"
    with caplog.at_level("DEBUG"):
        assert error_code(api.get(tile_path())) == "elevation_preparing"
        fetcher.release.set()
        assert error_code(api.get(failing)) == "elevation_preparing"
        prefetch_of(terrain).wait(timeout=60)
        remembered = api.get(failing)
    assert remembered.status_code >= 500
    errors = [record for record in caplog.records if record.levelname in ("ERROR", "CRITICAL")]
    assert errors == []
    assert "Traceback" not in caplog.text
    assert "elevation_preparing" in caplog.text


# --------------------------------------------------------------------------
# Coverage
# --------------------------------------------------------------------------


def test_coverage_says_which_tiles_are_in_the_mirror_yet(
    api: TestClient, terrain: Terrain, fetcher: CountingFetcher
) -> None:
    before = api.get("/api/v1/terrain/coverage")
    assert {f["id"]: f["properties"]["mirrored"] for f in before.json()["features"]} == {
        "SU16nw": False,
        "SU16ne": False,
    }
    fetcher.release.set()
    terrain.mirror.ensure("SU16nw")
    after = api.get("/api/v1/terrain/coverage", headers={"If-None-Match": before.headers["etag"]})
    assert after.status_code == 200
    assert after.headers["etag"] != before.headers["etag"]
    assert {f["id"]: f["properties"]["mirrored"] for f in after.json()["features"]} == {
        "SU16nw": True,
        "SU16ne": False,
    }


# --------------------------------------------------------------------------
# Tiles can't starve the rest of the API
# --------------------------------------------------------------------------


class StuckRenderer:
    """Draws nothing until released, as a tile reading a slow bucket would."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.started = threading.Semaphore(0)

    def lidar_png(self, style: str, z: int, x: int, y: int) -> RenderedTile:
        self.started.release()
        assert self.release.wait(30), "the test never let the tiles finish"
        return RenderedTile(b"png", cacheable=False, version="v")


def test_a_flood_of_slow_tiles_leaves_meta_answered_promptly(
    app: FastAPI, terrain: Terrain, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Far more tiles than the 40 threads every plain endpoint shares.
    flood = 120
    workers = TileWorkers(workers=2, queue=10)
    stuck = StuckRenderer()
    monkeypatch.setattr(terrain, "renderer", stuck)
    app.dependency_overrides[get_terrain] = lambda: terrain
    app.dependency_overrides[get_tile_workers] = lambda: workers

    async def scenario() -> tuple[list[httpx.Response], httpx.Response, float]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, headers=WEB) as http:
            tiles = [
                asyncio.create_task(http.get(f"/tiles/lidar/composite/15/{x}/0.png")) for x in range(flood)
            ]
            # Wait until the tile threads are all taken.
            for _ in range(2):
                assert await asyncio.to_thread(stuck.started.acquire, True, 30)
            started = time.monotonic()
            meta = await http.get("/api/v1/meta")
            took = time.monotonic() - started
            stuck.release.set()
            return await asyncio.gather(*tiles), meta, took

    try:
        responses, meta, took = asyncio.run(scenario())
    finally:
        stuck.release.set()
        workers.close()
    assert meta.status_code == 200
    assert took < 5, f"/meta took {took:.1f} s while tiles were stuck"
    codes = [response.status_code for response in responses]
    assert codes.count(200) == workers.capacity
    turned_away = [response for response in responses if response.status_code == 503]
    assert len(turned_away) == flood - workers.capacity
    assert {error_code(response) for response in turned_away} == {"tiles_busy"}
    assert all(response.headers["retry-after"] == "1" for response in turned_away)
    assert {response.json()["error"]["note"] for response in turned_away} == {TILE_NOTES["tiles_busy"]}
    assert workers.in_hand == 0


# --------------------------------------------------------------------------
# Remembered failures and shutting down
# --------------------------------------------------------------------------


class RefusedFetcher:
    def fetch(self, tile: SourceTile, work_dir: Path) -> Fetched | None:
        raise SupplyRefusedError("Defra's bulk supply rejected the user name or password.")


def test_a_refused_supply_is_remembered_under_its_own_code_and_status(tmp_path: Path) -> None:
    mirror = local_mirror(tmp_path, sources=tmp_path / "none", extra=["SU16ne"], fetchers=[RefusedFetcher()])
    prefetch = Prefetcher(mirror, 1)
    try:
        assert prefetch.request(["SU16ne"]) == ["SU16ne"]
        prefetch.wait(timeout=60)
        assert prefetch.failed() == {"SU16ne"}
        with pytest.raises(SupplyRefusedError) as raised:
            prefetch.request(["SU16ne"])
    finally:
        prefetch.close()
    error = raised.value
    assert (error.status_code, error.code) == (503, "elevation_supply_refused")
    assert error.expected
    assert 1 <= int((error.headers or {})["Retry-After"]) <= 60


NO_CREDENTIALS = DefraSftpSettings(defra_sftp_host=None, defra_sftp_user=None, defra_sftp_password=None)


@pytest.fixture
def unconfigured(sources: Path, tmp_path: Path) -> Iterator[Terrain]:
    """A clone's terrain: source files on disk for SU16nw, and no login for the supply that has the rest."""
    supply = SftpFetcher(lambda: defra_connector(NO_CREDENTIALS))
    mirror = local_mirror(
        tmp_path, sources=sources, extra=["SU16ne"], fetchers=[LocalSourceFetcher(sources), supply]
    )
    prefetch = Prefetcher(mirror, 1)
    yield local_terrain(mirror, tmp_path / "tiles", prefetch=prefetch)
    prefetch.wait(timeout=60)
    prefetch.close()


def test_a_tile_only_the_supply_has_says_at_once_that_its_login_isnt_set(
    app: FastAPI, client: TestClient, unconfigured: Terrain
) -> None:
    app.dependency_overrides[get_terrain] = lambda: unconfigured
    # SU16ne is in the catalogue and not on disk, so only the supply could provide it.
    lon, lat = TO_LONLAT.transform(417_500, 167_500)
    x, y = tile_at(lon, lat, 15)
    for path in (f"/tiles/lidar/composite/15/{x}/{y}.png", f"/tiles/dem/15/{x}/{y}.png"):
        response = client.get(path)
        assert response.status_code == 503
        assert error_code(response) == "elevation_credentials_missing"
        # The map's notice says this copy of the site can't fetch more, and asks for nothing again.
        assert response.json()["error"]["note"] == TILE_NOTES["elevation_credentials_missing"]
        assert "no-cache" in response.headers["cache-control"]
        # Asking again won't help, so the map isn't told when to.
        assert "retry-after" not in response.headers
    assert prefetch_of(unconfigured).pending() == frozenset()
    assert prefetch_of(unconfigured).failed() == frozenset()


def test_a_profile_over_a_tile_only_the_supply_has_says_so_in_a_visitors_words(
    app: FastAPI, client: TestClient, unconfigured: Terrain
) -> None:
    """Not the developer's message, which names the settings: the panel shows the note."""
    app.dependency_overrides[get_terrain] = lambda: unconfigured
    response = client.post("/api/v1/terrain/profile", json=line_across(416_000, 419_000))
    assert response.status_code == 503
    assert error_code(response) == "elevation_credentials_missing"
    assert response.json()["error"]["note"] == PROFILE_NOTES["elevation_credentials_missing"]
    assert "retry-after" not in response.headers


def test_a_point_over_a_tile_only_the_supply_has_says_this_copy_doesnt_fetch_it(
    app: FastAPI, client: TestClient, unconfigured: Terrain
) -> None:
    """The map's notice for that tile says this copy can't fetch more, so the height says the same,
    not that the site hasn't fetched it yet."""
    app.dependency_overrides[get_terrain] = lambda: unconfigured
    lon, lat = TO_LONLAT.transform(417_500, 167_500)
    body = client.get("/api/v1/geo/point", params={"lon": lon, "lat": lat}).json()
    assert body["elevation_status"] == "not_fetched"
    assert body["elevation_note"] == HEIGHT_NOTES["not_fetched"]
    # SU16nw is on disk, so this server can still add it.
    body = client.get("/api/v1/geo/point", params={"lon": INSIDE[0], "lat": INSIDE[1]}).json()
    assert body["elevation_status"] == "not_mirrored"
    assert prefetch_of(unconfigured).pending() == frozenset()


def test_a_tile_on_disk_is_still_prepared_without_the_supplys_login(
    app: FastAPI, client: TestClient, unconfigured: Terrain
) -> None:
    app.dependency_overrides[get_terrain] = lambda: unconfigured
    assert error_code(client.get(tile_path())) == "elevation_preparing"
    prefetch_of(unconfigured).wait(timeout=60)
    assert client.get(tile_path()).status_code == 200


def test_shutting_down_stops_the_background_threads_and_forgets_them(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[str] = []
    monkeypatch.setattr(Prefetcher, "close", lambda self: closed.append("prefetch"))
    monkeypatch.setattr(TileWorkers, "close", lambda self: closed.append("workers"))
    get_terrain.cache_clear()
    get_tile_workers.cache_clear()
    close_terrain()
    # Nothing was built, so nothing is built to be closed.
    assert closed == []
    assert get_terrain.cache_info().currsize == 0
    first = get_tile_workers()
    get_terrain()
    close_terrain()
    assert sorted(closed) == ["prefetch", "workers"]
    assert get_tile_workers() is not first
    close_terrain()


def test_a_tile_on_disk_is_started_even_when_a_tile_only_the_supply_has_is_refused(
    sources: Path, tmp_path: Path
) -> None:
    supply = SftpFetcher(lambda: defra_connector(NO_CREDENTIALS))
    mirror = local_mirror(
        tmp_path, sources=sources, extra=["SU16ne"], fetchers=[LocalSourceFetcher(sources), supply]
    )
    prefetch = Prefetcher(mirror, 1)
    try:
        # A read across both 5 km tiles, the supply's first.
        with pytest.raises(CredentialsMissingError):
            prefetch.request(["SU16ne", "SU16nw"])
        prefetch.wait(timeout=60)
    finally:
        prefetch.close()
    assert mirror.has("SU16nw")
    assert not mirror.has("SU16ne")
