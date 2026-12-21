"""Roads: the segments of a road source grouped by name (Decision 0065).

`refresh_roads` rebuilds one source's roads from its records after each ingest.
A road's key is its source and name, so its id survives a rebuild. A segment
with no name of its own (the connector calls it "Roman road segment <id>") is a
road of one. Both tables are derived and never edited.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

# Sources whose records are road segments, grouped by name.
ROAD_SOURCE_KEYS = frozenset({"aarhus-itinere-roman-roads"})

# The connector's own name for a segment it has none for. `raw.name` is then null or blank.
_NAMED = "NULLIF(btrim(r.raw ->> 'name'), '')"

_UPSERT_ROADS = text(
    f"""
    INSERT INTO roads (source_key, key, name, segment_count, certainties, geom)
    SELECT r.source_key,
           r.source_key || CASE WHEN {_NAMED} IS NULL THEN ':segment:' || r.external_id
                                ELSE ':name:' || {_NAMED} END,
           min(r.name),
           count(*),
           array_remove(
               array_agg(DISTINCT r.raw ->> 'segmentCertainty' ORDER BY r.raw ->> 'segmentCertainty'), NULL
           ),
           ST_Multi(ST_CollectionExtract(ST_Collect(r.geom), 2))
    FROM records r
    WHERE r.source_key = :source
    GROUP BY r.source_key, 2
    ON CONFLICT (key) DO UPDATE SET
        name = EXCLUDED.name, segment_count = EXCLUDED.segment_count,
        certainties = EXCLUDED.certainties, geom = EXCLUDED.geom
    """
)

_CLEAR_SEGMENTS = text(
    "DELETE FROM road_segments WHERE road_id IN (SELECT id FROM roads WHERE source_key = :source)"
)

_FILL_SEGMENTS = text(
    f"""
    INSERT INTO road_segments (record_id, road_id)
    SELECT r.id, roads.id
    FROM records r
    JOIN roads ON roads.key = r.source_key || CASE WHEN {_NAMED} IS NULL THEN ':segment:' || r.external_id
                                                   ELSE ':name:' || {_NAMED} END
    WHERE r.source_key = :source
    """
)

_DROP_EMPTY_ROADS = text(
    """
    DELETE FROM roads
    WHERE source_key = :source AND NOT EXISTS (SELECT 1 FROM road_segments WHERE road_id = roads.id)
    """
)


def refresh_roads(db: Session, source_key: str) -> None:
    """Rebuild one source's roads and their segments. Flushes, never commits."""
    params = {"source": source_key}
    db.execute(_UPSERT_ROADS, params)
    db.execute(_CLEAR_SEGMENTS, params)
    db.execute(_FILL_SEGMENTS, params)
    db.execute(_DROP_EMPTY_ROADS, params)
