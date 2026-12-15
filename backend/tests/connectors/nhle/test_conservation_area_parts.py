"""Rows of the conservation areas export that share an id are the parts of one area."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import respx
from shapely.geometry.base import BaseGeometry

from fieldclub.ingest.base import RecordIn
from fieldclub.ingest.connectors import he_nhle_hub
from fieldclub.ingest.connectors.he_conservation_areas import ConservationAreas
from tests.connectors.nhle.support import FIXTURES, changed_copy, serve_export, worklist_entry

ONE_AREA = "UPDATE {table} SET NAME = 'Frampton', DATE_OF_DE = '24/09/1970', LPA = 'Boston'"


@pytest.fixture(autouse=True)
def own_var_dir(env: Callable[..., None], tmp_path: Path) -> None:
    env(VAR_DIR=str(tmp_path / "var"))


def serve(body: bytes) -> None:
    serve_export(worklist_entry("he-conservation-areas")["url"], body)


def fetch_all() -> list[RecordIn]:
    return list(ConservationAreas().fetch())


def covers(whole: BaseGeometry, part: BaseGeometry) -> bool:
    return part.difference(whole).area < 1e-12


def forget_download(tmp_path: Path) -> None:
    """The export is cached for the day, so a second read in a test starts from an empty `var/`."""
    shutil.rmtree(tmp_path / "var", ignore_errors=True)


@respx.mock
def test_rows_sharing_an_id_are_one_record_whose_shape_holds_every_part(tmp_path: Path) -> None:
    serve((FIXTURES / "conservation_areas.gpkg").read_bytes())
    separate = fetch_all()
    assert len(separate) == 7
    first_two = [r.geom for r in separate if r.name in ("Aldbourne", "Avebury")]
    assert len(first_two) == 2

    forget_download(tmp_path)
    serve(
        changed_copy(
            "conservation_areas.gpkg", tmp_path / "one.gpkg", ONE_AREA + " WHERE rowid IN (889, 892)"
        )
    )
    merged = fetch_all()
    assert len(merged) == 6
    (area,) = [r for r in merged if r.name == "Frampton"]
    assert all(covers(area.geom, part) for part in first_two)


@respx.mock
def test_what_is_stored_does_not_depend_on_the_order_of_the_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve(changed_copy("conservation_areas.gpkg", tmp_path / "one.gpkg", ONE_AREA))
    forward = {r.external_id: (r.geom.wkb, r.raw) for r in fetch_all()}
    assert len(forward) == 1

    real = he_nhle_hub.read_vector

    def backwards(*args: Any, **kwargs: Any) -> Iterator[Any]:
        return iter(reversed(list(real(*args, **kwargs))))

    monkeypatch.setattr(he_nhle_hub, "read_vector", backwards)
    forget_download(tmp_path)
    backward = {r.external_id: (r.geom.wkb, r.raw) for r in fetch_all()}
    assert backward == forward
