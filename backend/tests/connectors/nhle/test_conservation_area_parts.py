"""The conservation areas export gives an area in several parts as several rows with one id."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import respx
import shapely
from geoalchemy2.shape import to_shape
from shapely.geometry import Polygon
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from fieldclub.ingest import registry
from fieldclub.ingest.adapters.common import Feature
from fieldclub.ingest.base import RecordIn
from fieldclub.ingest.connectors import he_nhle_hub
from fieldclub.ingest.connectors.he_nhle_hub import join_parts
from fieldclub.ingest.runner import run_connector
from fieldclub.models import Record
from tests.connectors.nhle.support import changed_copy, serve_export, worklist_entry

KEY = "he-conservation-areas"
# Aldbourne and Avebury, made into one area of two parts.
ONE_AREA = (
    "UPDATE {table} SET NAME = 'Frampton', DATE_OF_DE = '24/09/1970', LPA = 'Boston' "
    "WHERE NAME IN ('Aldbourne', 'Avebury')"
)


@pytest.fixture(autouse=True)
def own_var_dir(env: Callable[..., None], tmp_path: Path) -> None:
    env(VAR_DIR=str(tmp_path / "var"))


def serve_parts(tmp_path: Path) -> None:
    body = changed_copy("conservation_areas.gpkg", tmp_path / "changed.gpkg", ONE_AREA)
    serve_export(worklist_entry(KEY)["url"], body)


def stored(db: Session) -> list[Record]:
    db.expire_all()
    return list(db.scalars(select(Record).order_by(Record.external_id)).all())


def snapshot(db: Session) -> list[tuple[Any, ...]]:
    return [
        (r.external_id, r.name, r.raw, r.source_updated_at, shapely.to_wkb(to_shape(r.geom)))
        for r in stored(db)
    ]


@respx.mock
def test_rows_sharing_an_id_are_one_record_whose_shape_holds_every_part(db: Session, tmp_path: Path) -> None:
    serve_parts(tmp_path)
    run_connector(registry.get(KEY)())
    records = stored(db)
    assert len(records) == 6
    (frampton,) = [r for r in records if r.name == "Frampton"]
    shape = to_shape(frampton.geom)
    original = {
        f.properties["NAME"]: f.geometry
        for f in he_nhle_hub.read_vector(Path(__file__).parent / "fixtures" / "conservation_areas.gpkg")
    }
    for part in ("Aldbourne", "Avebury"):
        assert shape.buffer(1e-9).covers(original[part])


@respx.mock
def test_the_order_of_the_rows_does_not_change_what_is_stored(
    db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve_parts(tmp_path)
    run_connector(registry.get(KEY)())
    first = snapshot(db)

    db.execute(delete(Record))
    db.commit()
    real = he_nhle_hub.read_vector

    def reversed_rows(*args: Any, **kwargs: Any) -> Iterator[Feature]:
        return iter(list(real(*args, **kwargs))[::-1])

    monkeypatch.setattr(he_nhle_hub, "read_vector", reversed_rows)
    run_connector(registry.get(KEY)())
    second = snapshot(db)
    assert first == second


def test_a_part_with_a_self_crossing_ring_is_still_joined() -> None:
    bow_tie = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])
    far = Polygon([(5, 5), (6, 5), (6, 6)])
    parts = [
        RecordIn(external_id="a", name="A", geom=geom, raw={"n": i}) for i, geom in enumerate((bow_tie, far))
    ]
    joined = join_parts(parts)
    assert joined.geom.is_valid
    assert joined.geom.covers(far)
