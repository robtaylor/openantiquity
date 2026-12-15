"""`GET /geo/point`: what the map's status bar shows for the spot under the pointer."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from fieldclub.api.deps import Db, TerrainDep
from fieldclub.gridref import GridRefError, to_gridref
from fieldclub.models import Source
from fieldclub.schemas.records import SourceRef, source_ref
from fieldclub.services.geo import locality_sources, locate, nearest_place
from fieldclub.terrain.service import HeightStatus

router = APIRouter(prefix="/geo", tags=["geo"])


class NearbyPlace(BaseModel):
    """The nearest settlement in the gazetteer, for a suggested title such as "Enclosure near Avebury"."""

    name: str
    # The gazetteer's kind, such as Village or Town.
    kind: str
    # Metres, to the nearest metre.
    distance_m: float
    # The gazetteer's source, whose attribution goes with the name. Null if it isn't in the index.
    source: SourceRef | None


class GeoPoint(BaseModel):
    lon: float
    lat: float
    # Such as "SU 1025 6996", or null outside the British and Irish grids.
    grid_ref: str | None
    # A `vocab.Nation` value, or null.
    nation: str | None
    county: str | None
    # Ground height in metres, or null where there is no elevation data.
    elevation: float | None
    # `ready` when the height is from the 1 m data. Where the 1 m data for this
    # spot exists but isn't in the mirror yet, the height, if any, is the
    # national overview's, to the nearest 8 m cell, and the status says why:
    # `preparing` while it is being added (a map tile or profile here asked
    # for it), `failed` while its last attempt's failure is remembered, and
    # `not_mirrored` when nothing has asked for it, and `not_fetched` on a
    # server that can't add it: one that adds nothing to its mirror, or one
    # without the supply's login for a tile only the supply has. `none`
    # outside the 1 m data.
    # This read never waits for data, nor starts fetching it.
    elevation_status: HeightStatus
    # Why the height isn't from the 1 m data, in a sentence, or null when it is (`HEIGHT_NOTES`).
    elevation_note: str | None
    # The boundary sources that gave the nation and county, whose attribution goes with them.
    sources: list[SourceRef]
    # The nearest settlement within 10 km, or null.
    place: NearbyPlace | None


def _nearby(db: Db, lon: float, lat: float) -> NearbyPlace | None:
    near = nearest_place(db, lon, lat)
    if near is None:
        return None
    source = db.get(Source, near.source)
    return NearbyPlace(
        name=near.name,
        kind=near.kind,
        distance_m=round(near.distance_m),
        source=source_ref(source) if source is not None else None,
    )


@router.get("/point", response_model=GeoPoint)
def point(
    db: Db,
    terrain: TerrainDep,
    lon: Annotated[float, Query(ge=-180, le=180)],
    lat: Annotated[float, Query(ge=-90, le=90)],
) -> GeoPoint:
    """Grid reference, nation, county, ground height and the nearest settlement at a WGS84 position."""
    try:
        grid_ref: str | None = to_gridref(lon, lat)
    except GridRefError:
        grid_ref = None
    place = locate(db, lon, lat)
    height = terrain.height_at(lon, lat)
    return GeoPoint(
        lon=lon,
        lat=lat,
        grid_ref=grid_ref,
        nation=place.nation,
        county=place.county,
        elevation=height.elevation,
        elevation_status=height.status,
        elevation_note=height.note,
        sources=[source_ref(source) for source in locality_sources(db, place)],
        place=_nearby(db, lon, lat),
    )
