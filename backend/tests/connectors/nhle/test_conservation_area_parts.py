"""Rows of the conservation areas export that share an id are parts of one area."""

from __future__ import annotations

from pathlib import Path

import respx
import shapely
from geoalchemy2.shape import to_shape
from sqlalchemy import select
from sqlalchemy.orm import Session

from fieldclub.ingest.connectors.he_conservation_areas import ConservationAreas
from fieldclub.ingest.runner import run_connector
from fieldclub.models import Record
from tests.connectors.nhle.support import changed_copy, serve_export, worklist_entry

KEY = "he-conservation-areas"
# Two rows of the fixture made into one area, as Frampton is in the export.
ONE_AREA = (
    "UPDATE {table} SET NAME = 'Frampton', DATE_OF_DE = '24/09/1970', LPA = 'Boston' "
    "WHERE OBJECTID IN (889, 892)"
)


def stored(db: Session, tmp_path: Path, *, reverse: bool = False) -> list[Record]:
    body = changed_copy("conservation_areas.gpkg", tmp_path / "parts.gpkg", ONE_AREA)
    if reverse:
        body = changed_copy(
            "conservation_areas.gpkg",
            tmp_path / "reversed.gpkg",
            ONE_AREA + "; UPDATE {table} SET OBJECTID = 100000 - OBJECTID",
        )
    with respx.mock:
        serve_export(worklist_entry(KEY)["url"], body)
        run_connector(ConservationAreas())
    db.expire_all()
    return list(db.scalars(select(Record).order_by(Record.external_id)))


def test_rows_sharing_an_id_are_one_record_whose_shape_holds_every_part(db: Session, tmp_path: Path) -> None:
    records = stored(db, tmp_path)
    assert len(records) == 6
    (frampton,) = [r for r in records if r.name == "Frampton"]
    # Aldbourne and Avebury are kilometres apart, so both stay as separate members.
    assert shapely.get_num_geometries(to_shape(frampton.geom)) == 2


def test_the_stored_data_does_not_depend_on_the_order_of_the_rows(db: Session, tmp_path: Path) -> None:
    forward = [(r.external_id, r.name, to_shape(r.geom).wkt, r.raw) for r in stored(db, tmp_path)]
    for record in db.scalars(select(Record)).all():
        db.delete(record)
    db.commit()
    backward = [
        (r.external_id, r.name, to_shape(r.geom).wkt, r.raw) for r in stored(db, tmp_path, reverse=True)
    ]
    assert forward == backward
