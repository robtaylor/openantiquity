"""Terrain map tiles, mounted at the root so a CDN can cache them by path.

`GET /tiles/lidar/{style}/{z}/{x}/{y}.png` is a rendered visualisation and
`GET /tiles/dem/{z}/{x}/{y}.png` is elevation in Terrarium encoding, both 512
pixels. Every response carries an ETag, and a `Server-Timing` header that
says where the tile's time went, in milliseconds: `wait` for a thread, each
step of making it (`render.Steps`), and `other`, the rest of its thread's time.

The URLs in `/meta` carry `?v=`, a token of the style version, the elevation
format and the data editions (`render.tile_version`). A tile asked for with
the current token is sent as immutable, because anything that could change
it changes the token, rebuilding the national overview included. Without the
token, or with an old one, it is cached for an hour. A tile drawn from a
source that is still filling, such as a low-zoom tile over tiles mirrored
since the overview was built, is never immutable: it is sent `no-cache`, so a
browser asks again and gets a 304 until it changes. An address outside the
served range answers 404 `tile_not_found` (or `zoom_out_of_range`).

No tile waits for elevation to be added to the mirror. A tile that needs a
5 km tile the mirror lacks is answered at once with 503
`elevation_preparing`, a `Retry-After` and `no-cache`, while the tile is
fetched in the background (`terrain/prefetch.py`); asking again after the
wait draws it. These endpoints are `async` and draw each tile on threads of
their own (`terrain/workers.py`), so tiles never hold the threads the rest of
the API runs on. When those threads and their queue are full, a tile is
answered 503 `tiles_busy` with a `Retry-After`.

Each address may ask for `TILES_PER_MINUTE` terrain tiles a minute, counted
together, so one client can't hold every tile thread and every request slot
by asking for tiles nobody has drawn yet. One map panned and zoomed hard asks
for about 1,200, and a household, a school or a mobile network puts several
people behind one address, so the limit is twice that. The tile threads'
queue, not this limit, is what keeps drawing within the server's means.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from starlette.responses import Response

from fieldclub.api.deps import IfNoneMatch, TerrainDep, body_etag, not_modified
from fieldclub.ratelimit import rate_limit_by_address
from fieldclub.terrain.refusals import TILE_NOTES, noting
from fieldclub.terrain.render import RenderedTile
from fieldclub.terrain.service import get_tile_workers
from fieldclub.terrain.workers import TileWorkers

MOUNT_AT_ROOT = True

# Left out of the OpenAPI schema: the frontend takes tile URLs from /meta, not
# from the generated client, and the schema documents the /api/v1 API.
TILES_PER_MINUTE = 2400
router = APIRouter(
    prefix="/tiles",
    tags=["tiles"],
    include_in_schema=False,
    dependencies=[
        Depends(noting(TILE_NOTES)),
        Depends(rate_limit_by_address("terrain_tiles", TILES_PER_MINUTE, per_seconds=60)),
    ],
)

IMMUTABLE = "public, max-age=31536000, immutable"
UNVERSIONED = "public, max-age=3600"
CHANGING = "no-cache"

VersionParam = Annotated[str | None, Query(alias="v")]
Workers = Annotated[TileWorkers, Depends(get_tile_workers)]


def cache_control(tile: RenderedTile, asked: str | None) -> str:
    if not tile.cacheable:
        return CHANGING
    # The token of the build the tile was drawn from, so a rebuild can't be cached under an old token.
    return IMMUTABLE if asked == tile.version else UNVERSIONED


def server_timing(tile: RenderedTile, seconds: float) -> str:
    """Where a tile's time went, as a `Server-Timing` header, in milliseconds: `wait`, the part of the
    `seconds` it was awaited that its thread didn't take, which is the wait for a thread and for the
    event loop to take the answer back; each step of making it; and `other`, what its thread spent
    outside every step."""
    stepped = sum(took for _, took in tile.steps)
    parts = (
        ("wait", max(0.0, seconds - tile.seconds)),
        *tile.steps,
        ("other", max(0.0, tile.seconds - stepped)),
    )
    return ", ".join(f"{name};dur={took * 1000:.1f}" for name, took in parts)


async def _tile(
    workers: TileWorkers,
    asked: str | None,
    if_none_match: str | None,
    draw: Callable[..., RenderedTile],
    *args: object,
) -> Response:
    began = time.perf_counter()
    tile = await workers.run(draw, *args)
    headers = {
        "Cache-Control": cache_control(tile, asked),
        "ETag": body_etag(tile.png),
        "Server-Timing": server_timing(tile, time.perf_counter() - began),
    }
    return not_modified(if_none_match, headers) or Response(tile.png, media_type="image/png", headers=headers)


@router.get("/lidar/{style}/{z}/{x}/{y}.png", response_class=Response)
async def lidar_tile(
    style: str,
    z: int,
    x: int,
    y: int,
    terrain: TerrainDep,
    workers: Workers,
    v: VersionParam = None,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """A terrain visualisation. Transparent where there is no elevation."""
    return await _tile(workers, v, if_none_match, terrain.renderer.lidar_png, style, z, x, y)


@router.get("/dem/{z}/{x}/{y}.png", response_class=Response)
async def dem_tile(
    z: int,
    x: int,
    y: int,
    terrain: TerrainDep,
    workers: Workers,
    v: VersionParam = None,
    if_none_match: IfNoneMatch = None,
) -> Response:
    """Elevation in Terrarium encoding, opaque everywhere, sea level far from any data."""
    return await _tile(workers, v, if_none_match, terrain.renderer.dem_png, z, x, y)
