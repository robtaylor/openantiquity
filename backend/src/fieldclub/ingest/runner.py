"""Runs a connector and stores what it yields.

One run:

1. takes a lock on the source, so two runs of the same source can't overlap,
2. upserts the `sources` row, so licence and attribution exist before any data,
3. writes an `ingest_runs` row with status `running`,
4. validates each record and upserts in batches on `(source_key, external_id)`,
   committing after every batch,
5. on a full run that finished, deletes the source's rows the run did not see,
6. finishes the `ingest_runs` row and updates `sources.record_count`.

Runs are idempotent. A run that fails records the error and deletes nothing,
so the rows from earlier runs stay. Batches already committed stay too, which
is harmless because the next run upserts them again.

A full run is one with no `bbox` and no `limit`. Only a full run can tell that
a record has gone from the source.

Deleting is the one step that can't be undone. Evidence and investigation
items point at a record by id, the link is cleared when the record goes, and a
record that comes back gets a new id. So a full run that ended cleanly but
short, because upstream truncated its answer, must not be believed. A run that
yields nothing fails. A run that would remove more than
`FIELDCLUB_INGEST_MAX_SHRINK` of what is stored fails too, unless it was started
with `allow_shrink` (`--allow-shrink` on the command line).
"""

from __future__ import annotations

import html
import json
import logging
import math
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from typing import Any, Protocol

import shapely
from shapely.geometry.base import BaseGeometry
from sqlalchemy import (
    Engine,
    LargeBinary,
    Table,
    bindparam,
    delete,
    func,
    literal_column,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from fieldclub.config import get_settings
from fieldclub.db import SessionLocal
from fieldclub.errors import ConflictError, InvalidBboxError
from fieldclub.ingest.base import (
    BBox,
    Connector,
    RecordIn,
    SourceInfo,
    fill_attribution,
    without_empty_parts,
)
from fieldclub.ingest.errors import ConnectorNotConfiguredError as ConnectorNotConfiguredError
from fieldclub.ingest.errors import (
    EmptyIngestError,
    IngestError,
    IngestFailedError,
    InvalidRecordError,
    ShrinkTooLargeError,
)
from fieldclub.models import IngestRun, Record, Source
from fieldclub.models.common import SRID
from fieldclub.schemas import common
from fieldclub.services import record_tiles, roads
from fieldclub.vocab import IngestStatus, Period, RecordCategory

logger = logging.getLogger(__name__)

MAX_EXTERNAL_ID_LENGTH = 500
# The longest name and summary a record keeps. Longer ones are cut, marked with an ellipsis.
MAX_NAME_LENGTH = 500
MAX_SUMMARY_LENGTH = 20_000
MAX_ERROR_LENGTH = 4000
# The kind of error at the start of what `error_text` writes.
_ERROR_KIND = re.compile(r"([A-Za-z_][A-Za-z0-9_]*): ")


def error_text(exc: BaseException) -> str:
    """What `ingest_runs.error` holds for a run that `exc` ended: the kind of error, then its message."""
    return f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH]


def error_kind(error: str | None) -> str | None:
    """The kind of error `error_text` put first, or None when the text names none, as an interrupted run's."""
    kind = _ERROR_KIND.match(error or "")
    return kind.group(1) if kind else None


# First key of the two-part advisory lock. The second is a hash of the source key.
_LOCK_NAMESPACE = 5_867_002

# The shrink check is about shares, and a share of a handful of rows says
# little. A full run may always remove this many.
SHRINK_ALWAYS_ALLOWED = 10

# Columns a re-ingest overwrites. Everything except the identity of the row.
_UPDATED_COLUMNS = (
    "name",
    "summary",
    "category",
    "record_type",
    "monument_types",
    "periods",
    "geom",
    "centroid",
    "precision_m",
    "url",
    "raw",
    "source_updated_at",
    "ingested_at",
)


class IngestBusyError(ConflictError):
    code = "ingest_busy"
    message = "Another ingest run for this source is in progress."


class IngestLockLostError(ConflictError):
    code = "ingest_lock_lost"
    message = "The ingest run lost its lock on the source, so another run may have started."


@dataclass
class RunStats:
    full: bool
    seen: int = 0
    inserted: int = 0
    updated: int = 0
    duplicates: int = 0
    outside_bbox: int = 0
    repaired: int = 0
    deleted: int = 0
    seconds: float = 0.0


def check_bbox(bbox: BBox) -> BBox:
    """Validate a west, south, east, north box in degrees, by the API's rule (`schemas.common.check_bbox`)."""
    try:
        return common.check_bbox(bbox)
    except InvalidBboxError as exc:
        raise IngestError(exc.message) from None


# How to put each kind of multi-part geometry back together from its members.
def _clean_geometry(record_id: str, geom: Any, bounds: BBox) -> tuple[BaseGeometry, bool]:
    """Check a record's geometry. Returns it in 2D, and whether it had to be repaired."""
    if not isinstance(geom, BaseGeometry):
        raise InvalidRecordError(
            f"Record {record_id}: geom must be a shapely geometry, not {type(geom).__name__}."
        )
    if geom.is_empty:
        raise InvalidRecordError(f"Record {record_id}: the geometry is empty.")
    geom, dropped_empty_parts = without_empty_parts(geom)
    assert not geom.is_empty, "a non-empty geometry has at least one non-empty part"
    geom = shapely.force_2d(geom)
    west, south, east, north = geom.bounds
    if not all(math.isfinite(value) for value in (west, south, east, north)):
        raise InvalidRecordError(f"Record {record_id}: the geometry has coordinates that are not numbers.")
    if not (bounds[0] <= west and bounds[1] <= south and east <= bounds[2] and north <= bounds[3]):
        raise InvalidRecordError(
            f"Record {record_id}: the geometry spans {west:.4f},{south:.4f} to {east:.4f},{north:.4f}, "
            f"outside the expected area {bounds}. Is it in WGS84, longitude first?"
        )
    repaired = dropped_empty_parts
    if not geom.is_valid:
        # Repair can leave empty members behind, so trim again.
        geom, _ = without_empty_parts(shapely.make_valid(geom))
        repaired = True
        if geom.is_empty or not geom.is_valid:
            raise InvalidRecordError(
                f"Record {record_id}: the geometry is invalid and could not be repaired."
            )
    return geom, repaired


# Some sources send names HTML-escaped, a few twice over ("&amp;amp;"). More rounds than this means
# the text really holds an entity's spelling, and it is left as it then stands.
_ENTITY_ROUNDS = 3


def plain_text(text: str) -> str:
    """Text with its HTML character references decoded, however many times over it was escaped.

    Every record's text passes through here as it is stored, so no
    connector has to remember to. DataCite's report titles arrived as
    "Legal &amp; General House".
    """
    for _ in range(_ENTITY_ROUNDS):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return text


def _plain(text: str | None, limit: int | None = None) -> str | None:
    return _cut(plain_text(text), limit) if text else None


def _cut(text: str, limit: int | None) -> str:
    return text if limit is None or len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def prepare_row(
    record: RecordIn, info: SourceInfo, bounds: BBox, ingested_at: datetime
) -> tuple[dict[str, Any], bool]:
    """Validate one record and shape it for the upsert. Returns the row and whether geometry was repaired."""
    external_id = record.external_id.strip() if isinstance(record.external_id, str) else ""
    if not external_id or len(external_id) > MAX_EXTERNAL_ID_LENGTH:
        raise InvalidRecordError(
            f"A record from {info.key} has an unusable external_id: {record.external_id!r}."
        )
    name = _cut(plain_text(record.name).strip(), MAX_NAME_LENGTH) if isinstance(record.name, str) else ""
    if not name:
        raise InvalidRecordError(f"Record {external_id}: a record needs a name.")
    try:
        category = RecordCategory(record.category or info.category)
    except ValueError:
        raise InvalidRecordError(
            f"Record {external_id}: {record.category or info.category!r} is not a record category."
        ) from None
    periods = list(record.periods or ())
    unknown = [period for period in periods if period not in Period]
    if unknown:
        raise InvalidRecordError(
            f"Record {external_id}: unknown periods {unknown}. Map them to vocab.Period."
        )
    monument_types = list(record.monument_types or ())
    if any(not isinstance(term, str) or not term.strip() for term in monument_types):
        raise InvalidRecordError(f"Record {external_id}: monument types must be non-empty strings.")
    if record.precision_m is not None and not (math.isfinite(record.precision_m) and record.precision_m > 0):
        raise InvalidRecordError(f"Record {external_id}: precision_m must be a positive number of metres.")
    if record.source_updated_at is not None and record.source_updated_at.tzinfo is None:
        raise InvalidRecordError(f"Record {external_id}: source_updated_at must carry a time zone.")
    if record.raw is not None:
        if not isinstance(record.raw, dict):
            raise InvalidRecordError(f"Record {external_id}: raw must be a JSON object.")
        try:
            json.dumps(record.raw, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise InvalidRecordError(f"Record {external_id}: raw is not valid JSON ({exc}).") from None
    geom, repaired = _clean_geometry(external_id, record.geom, bounds)

    row = {
        "source_key": info.key,
        "external_id": external_id,
        "name": name,
        "summary": _plain(record.summary, MAX_SUMMARY_LENGTH),
        "category": category.value,
        "record_type": _plain(record.record_type),
        "monument_types": [plain_text(term).strip() for term in monument_types] or None,
        "periods": [Period(period).value for period in periods] or None,
        "geom_wkb": shapely.to_wkb(shapely.set_srid(geom, SRID), include_srid=True),
        "precision_m": record.precision_m,
        # A publisher's address goes into a link on the record's page and,
        # through evidence, on a finding's: only http and https are kept.
        "url": common.web_url(record.url),
        "raw": record.raw,
        "source_updated_at": record.source_updated_at,
        "ingested_at": ingested_at,
    }
    return row, repaired


def _records_table() -> Table:
    table = Record.__table__
    assert isinstance(table, Table)
    return table


@cache
def _upsert_statement() -> Any:
    """The batch upsert. Built once: it is the same for every batch of every run."""
    table = _records_table()
    geom = func.ST_GeomFromEWKB(bindparam("geom_wkb", type_=LargeBinary))
    # ST_PointOnSurface always lands on the geometry. A centroid can fall
    # outside a crescent-shaped or ring-shaped one.
    statement = pg_insert(table).values(geom=geom, centroid=func.ST_PointOnSurface(geom))
    statement = statement.on_conflict_do_update(
        index_elements=[table.c.source_key, table.c.external_id],
        set_={column: statement.excluded[column] for column in _UPDATED_COLUMNS},
    )
    # xmax is zero on a row this statement inserted, and set on one it updated.
    return statement.returning(literal_column("(xmax = 0)").label("inserted"))


def _upsert_batch(db: Session, rows: list[dict[str, Any]], stats: RunStats) -> None:
    if not rows:
        return
    inserted = sum(1 for row in db.execute(_upsert_statement(), rows) if row.inserted)
    db.commit()
    stats.inserted += inserted
    stats.updated += len(rows) - inserted
    stats.seen += len(rows)


def upsert_source(db: Session, info: SourceInfo, obtained: datetime | None = None) -> None:
    """Create or refresh the `sources` row. `enabled` is left alone once the row exists.

    The attribution's and the credit's `[year]` and `[date]` are filled from `obtained`, or from now.
    """
    day = (obtained or datetime.now(UTC)).date()
    values = {
        "name": info.name,
        "publisher": info.publisher,
        "licence": info.licence,
        "licence_url": info.licence_url,
        "attribution": fill_attribution(info.attribution, day),
        "licence_label": info.licence_label,
        "credit": fill_attribution(info.credit, day) if info.credit is not None else None,
        "homepage": info.homepage,
        "coverage": info.coverage,
        "category": str(info.category),
        "access": str(info.access),
        "reuse": str(info.reuse),
    }
    statement = pg_insert(Source).values(key=info.key, enabled=info.enabled, **values)
    db.execute(statement.on_conflict_do_update(index_elements=[Source.key], set_=values))


# How often a run uses its lock's connection while records flow. The hosted
# database closes a connection that carries no statement for somewhere between
# half an hour and an hour, even with TCP keepalives, and the lock goes with
# its connection (infra/README.md, "What can only be checked on the real
# platform").
LOCK_CHECK_EVERY_S = 60.0


class LockCheck(Protocol):
    def __call__(self, *, if_due: bool = False) -> None: ...


@contextmanager
def _source_lock(
    engine: Engine, source_key: str, clock: Callable[[], float] = time.monotonic
) -> Iterator[LockCheck]:
    """Hold an advisory lock for the source on a connection of its own.

    A session gives its connection back to the pool at every commit, so the
    lock can't live on the session's connection.

    The lock lasts as long as that connection, which can die unseen while the
    run works on others. Yields a check that raises `IngestLockLostError` once
    it has. Call it before a step that must not overlap another run. Call it
    with `if_due` for every record: it then asks only when
    `LOCK_CHECK_EVERY_S` has passed since it last asked, which keeps the
    connection in use and ends a run that no longer holds its source.
    """
    params = {"namespace": _LOCK_NAMESPACE, "key": source_key}
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        if not conn.scalar(text("SELECT pg_try_advisory_lock(:namespace, hashtext(:key))"), params):
            raise IngestBusyError(f"Another ingest run for {source_key} is in progress.")
        asked_at = clock()

        def still_held(*, if_due: bool = False) -> None:
            nonlocal asked_at
            now = clock()
            if if_due and now - asked_at < LOCK_CHECK_EVERY_S:
                return
            asked_at = now
            # A connection never reconnects by itself, so while it answers it
            # is the session that took the lock, and the lock is still held.
            try:
                conn.execute(text("SELECT 1"))
            except DBAPIError as exc:
                raise IngestLockLostError(f"The lock on {source_key} went with its connection.") from exc

        try:
            yield still_held
        finally:
            try:
                conn.execute(text("SELECT pg_advisory_unlock(:namespace, hashtext(:key))"), params)
            except SQLAlchemyError:
                # A lock whose connection has gone has gone with it.
                logger.warning("Couldn't release the lock on %s: its connection had gone", source_key)


# The reference loaders in `ingest/reference/` take the same lock.
source_lock = _source_lock


def _start_time(db: Session, source_key: str) -> datetime:
    """A start time later than any `ingested_at` the source already has.

    Rows touched by a run carry its start time, and a full run deletes the
    rows that don't. That only works if no older row can share the value.
    """
    now = datetime.now(UTC)
    latest = db.scalar(select(func.max(Record.ingested_at)).where(Record.source_key == source_key))
    if latest is not None and latest >= now:
        now = latest + timedelta(microseconds=1)
    return now


def _ingest(
    db: Session,
    connector: Connector,
    started_at: datetime,
    stats: RunStats,
    bbox: BBox | None,
    limit: int | None,
    batch_size: int,
    still_held: LockCheck,
) -> None:
    info = connector.source
    area = shapely.box(*bbox) if bbox is not None else None
    seen_ids: set[str] = set()
    batch: list[dict[str, Any]] = []
    for record in connector.fetch(bbox=bbox, limit=limit):
        still_held(if_due=True)
        if not isinstance(record, RecordIn):
            raise InvalidRecordError(f"{type(connector).__name__}.fetch() yielded a {type(record).__name__}.")
        row, repaired = prepare_row(record, info, connector.bounds, started_at)
        if area is not None and not area.intersects(shapely.from_wkb(row["geom_wkb"])):
            stats.outside_bbox += 1
            continue
        if row["external_id"] in seen_ids:
            # Paged APIs repeat a record when the data shifts between pages.
            stats.duplicates += 1
            continue
        seen_ids.add(row["external_id"])
        stats.repaired += int(repaired)
        batch.append(row)
        if len(batch) >= batch_size:
            _upsert_batch(db, batch, stats)
            batch = []
            if stats.seen % (batch_size * 20) == 0:
                logger.info("%s: %d records so far", info.key, stats.seen)
        if limit is not None and len(seen_ids) >= limit:
            break
    _upsert_batch(db, batch, stats)


def _finish(
    db: Session, run_id: int, source_key: str, stats: RunStats, status: IngestStatus, error: str | None
) -> None:
    now = datetime.now(UTC)
    db.execute(
        update(IngestRun)
        .where(IngestRun.id == run_id)
        .values(status=status.value, finished_at=now, stats=asdict(stats), error=error)
    )
    count = db.scalar(select(func.count()).select_from(Record).where(Record.source_key == source_key))
    values: dict[str, Any] = {"record_count": count}
    if status is IngestStatus.COMPLETED:
        values["last_ingest_at"] = now
    db.execute(update(Source).where(Source.key == source_key).values(**values))
    # Low-zoom record tiles read stored counts. A failed run may have committed batches, so always.
    record_tiles.refresh_counts(db, source_key)
    if source_key in roads.ROAD_SOURCE_KEYS:
        roads.refresh_roads(db, source_key)
    db.commit()


def _check_shrink(db: Session, source_key: str, started_at: datetime, stats: RunStats) -> None:
    """Refuse to delete when a full run is missing too much of what is stored."""
    stale = db.scalar(
        select(func.count())
        .select_from(Record)
        .where(Record.source_key == source_key, Record.ingested_at != started_at)
    )
    assert stale is not None, "count(*) always returns a row"
    # Every row that was there before the run was either seen again or is stale.
    stored_before = stats.updated + stale
    allowed = max(SHRINK_ALWAYS_ALLOWED, int(stored_before * get_settings().ingest_max_shrink))
    if stale > allowed:
        raise ShrinkTooLargeError(
            f"{source_key} returned {stats.seen} records, and {stale} of the {stored_before} already "
            f"stored are missing from them. Nothing was deleted, in case the source cut its answer "
            f"short. If they really have gone, run again with --allow-shrink."
        )


def run_connector(
    connector: Connector,
    *,
    bbox: BBox | None = None,
    limit: int | None = None,
    batch_size: int | None = None,
    allow_shrink: bool = False,
    session_factory: sessionmaker[Session] | None = None,
) -> IngestRun:
    """Run one connector to completion and return its `ingest_runs` row.

    `allow_shrink` lets a full run delete however many stored records it did
    not see. Without it the run fails when too many are missing.

    Raises `IngestFailedError` after recording a failed run, `IngestBusyError`
    when the source is already being ingested, and
    `ConnectorNotConfiguredError` when the connector lacks a setting it needs.
    """
    info = connector.source
    if not connector.is_configured():
        raise ConnectorNotConfiguredError(f"{info.key} is not configured, so it was skipped.")
    if bbox is not None:
        bbox = check_bbox(bbox)
    assert limit is None or limit >= 1, "limit must be at least 1"
    batch_size = batch_size or get_settings().ingest_batch_size
    assert batch_size >= 1, "batch_size must be at least 1"
    factory = session_factory or SessionLocal
    stats = RunStats(full=bbox is None and limit is None)
    clock = time.monotonic()

    with factory() as db:
        bind = db.get_bind()
        engine = bind if isinstance(bind, Engine) else bind.engine
        with _source_lock(engine, info.key) as still_held:
            upsert_source(db, info)
            # We hold the lock, so a run still marked as running was killed.
            db.execute(
                update(IngestRun)
                .where(IngestRun.source_key == info.key, IngestRun.status == IngestStatus.RUNNING.value)
                .values(status=IngestStatus.FAILED.value, error="Interrupted before it finished.")
            )
            started_at = _start_time(db, info.key)
            # Whether it is of the whole source is written now, so a run that is killed still says.
            run = IngestRun(
                source_key=info.key,
                started_at=started_at,
                status=IngestStatus.RUNNING.value,
                stats={"full": stats.full},
            )
            db.add(run)
            db.commit()
            run_id = run.id
            logger.info("%s: run %d started (%s)", info.key, run_id, "full" if stats.full else "partial")

            try:
                _ingest(db, connector, started_at, stats, bbox, limit, batch_size, still_held)
                if stats.full:
                    if stats.seen == 0:
                        raise EmptyIngestError(
                            f"{info.key} returned no records. Nothing was deleted, in case the source broke."
                        )
                    if not allow_shrink:
                        _check_shrink(db, info.key, started_at, stats)
                    # Deleting can't be undone, and another run would have its own start time.
                    still_held()
                    deleted = db.execute(
                        delete(Record).where(Record.source_key == info.key, Record.ingested_at != started_at)
                    )
                    stats.deleted = int(deleted.rowcount)  # pyright: ignore[reportAttributeAccessIssue]
            except BaseException as exc:
                db.rollback()
                stats.seconds = round(time.monotonic() - clock, 3)
                error = error_text(exc)
                _finish(db, run_id, info.key, stats, IngestStatus.FAILED, error)
                logger.error("%s: run %d failed: %s", info.key, run_id, error)
                if isinstance(exc, Exception):
                    raise IngestFailedError(info.key, run_id, exc) from exc
                raise

            stats.seconds = round(time.monotonic() - clock, 3)
            if connector.obtained_at is not None:
                # The attribution's date is when the data was obtained, which fetch() has now said.
                upsert_source(db, info, connector.obtained_at)
            _finish(db, run_id, info.key, stats, IngestStatus.COMPLETED, None)
            logger.info("%s: run %d completed: %s", info.key, run_id, asdict(stats))
            db.refresh(run)
            return run
