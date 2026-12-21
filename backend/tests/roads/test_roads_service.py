from __future__ import annotations

from shapely.geometry import LineString
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from fieldclub.models import Record, Road, RoadSegment, Source
from fieldclub.services import roads
from tests.helpers import add_record, add_source, count

KEY = "aarhus-itinere-roman-roads"


def segment(db: Session, source: Source, external_id: str, name: str, certainty: str, x: float) -> Record:
    return add_record(
        db,
        source,
        name,
        geom=LineString([(x, 51.0), (x + 0.1, 51.0)]),
        external_id=external_id,
        category="monument",
        raw={
            "name": name if not name.startswith("Roman road segment") else None,
            "segmentCertainty": certainty,
        },
    )


def add_roads_source(db: Session) -> Source:
    return add_source(db, KEY, name="Itiner-e", category="monument")


def test_segments_with_one_name_make_one_road_and_an_unnamed_one_stands_alone(db: Session) -> None:
    source = add_roads_source(db)
    first = segment(db, source, "1", "Watling Street", "Conjectured", -1.0)
    second = segment(db, source, "2", "Watling Street", "Hypothetical", -0.9)
    lone = segment(db, source, "3", "Roman road segment 3", "Hypothetical", 0.5)
    other = add_source(db, "test-designations")
    add_record(db, other, "Watling Street", -1.0, 51.0)

    roads.refresh_roads(db, KEY)

    by_name = {road.name: road for road in db.scalars(select(Road))}
    assert set(by_name) == {"Watling Street", "Roman road segment 3"}
    watling = by_name["Watling Street"]
    assert watling.segment_count == 2
    assert watling.certainties == ["Conjectured", "Hypothetical"]
    assert by_name["Roman road segment 3"].segment_count == 1
    members = {(m.road_id, m.record_id) for m in db.scalars(select(RoadSegment))}
    assert members == {
        (watling.id, first.id),
        (watling.id, second.id),
        (by_name["Roman road segment 3"].id, lone.id),
    }
    assert watling.key != by_name["Roman road segment 3"].key


def test_a_second_run_keeps_road_ids_and_drops_a_road_with_no_segment_left(db: Session) -> None:
    source = add_roads_source(db)
    segment(db, source, "1", "Watling Street", "Conjectured", -1.0)
    gone = segment(db, source, "2", "Fosse Way", "Conjectured", 0.0)
    roads.refresh_roads(db, KEY)
    watling_id = db.scalar(select(Road.id).where(Road.name == "Watling Street"))

    segment(db, source, "4", "Watling Street", "Hypothetical", -0.8)
    db.execute(delete(Record).where(Record.id == gone.id))
    db.flush()
    roads.refresh_roads(db, KEY)

    remaining = {road.name: road for road in db.scalars(select(Road))}
    assert set(remaining) == {"Watling Street"}
    assert remaining["Watling Street"].id == watling_id
    assert remaining["Watling Street"].segment_count == 2
    assert count(db, RoadSegment) == 2
