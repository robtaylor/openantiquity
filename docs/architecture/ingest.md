# Ingest, the refresh and jobs

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

Ingest copies outside datasets into OpenAntiquity's database. A connector feeds the record index (`records`), and a reference loader feeds the gazetteer (`places`) or the nation and county boundaries (`admin_areas`). Shared adapters do the reading, a runner does the storing, the nightly refresh decides what is due, and `fieldclub-jobs` is what a scheduler starts. The code is `backend/src/fieldclub/ingest/`, `backend/src/fieldclub/jobs/` and `backend/src/fieldclub/services/refresh.py`. `ingest/` holds the base, the runner, the registry, the errors, the CLI and the `adapters/`, `connectors/` and `reference/` folders. What the record index means, and how records are searched, tiled and shown, is [Records](records.md). The tables are [Data model](data-model.md). The hosting of the jobs, the volume and the hourly machine is [`infra/README.md`](../../infra/README.md). Every source's licence and attribution is catalogued in [`docs/sources/`](../sources/README.md). Only sources whose licence allows a copy are stored ([Decision 0007](decisions/0007-the-record-index-stores-only-what-licences-allow.md)).

## Connectors

A connector subclasses `ingest.base.Connector`, declares its `sources` row as a `SourceInfo`, and implements `fetch(*, bbox=None, limit=None) -> Iterator[RecordIn]`. It holds no credentials and never touches the database. `bbox` and `limit` are hints, and the runner enforces both. `ingest/connectors/README.md` is the guide to writing one.

- **`SourceInfo`** requires a key of lower-case words joined by hyphens, a name, publisher, licence, attribution, category, access and reuse class, asserted in `__post_init__`. `reuse` is `open`, `share_alike`, `non_commercial` or `link_only` and has no default ([Decision 0004](decisions/0004-field-club-is-non-commercial.md)). `enabled` defaults to true. The licence label and credit line shown to a visitor come from `fieldclub.credits` by key when the class doesn't give them. `[year]` and `[date]` in the attribution and credit are filled in when the row is stored (`fill_attribution`), from the date the data was obtained.
- **`RecordIn`** is one record: `external_id`, `name`, `geom`, and optionally `category`, `summary`, `record_type`, `monument_types`, `periods` (`vocab.Period` values), `precision_m`, `url`, `raw` and `source_updated_at`. `geom` is a shapely geometry in WGS84, longitude first.
- **`bounds`** is the box every record must fall in. It is `BRITISH_ISLES`, `(-11.5, 49.0, 2.5, 61.5)`, unless a class overrides it.
- **`is_configured()`** returns false when a setting the source needs is missing. The runner then skips it. Only `wikimedia-wikidata-heritage-items` overrides it: it needs `FIELDCLUB_CONTACT` or `FIELDCLUB_USER_AGENT`, because Wikimedia asks for a contact in the `User-Agent`. Loaders have the same method, and none overrides it.
- **`obtained_at`**, set by `fetch()`, is when the data was obtained upstream, such as a kept download's fetch time. The runner dates the attribution from it.

`ingest.base.in_britain_and_ireland(lon, lat)` and `geometry_in_britain_and_ireland(geom)` are the coarse test the research connectors use to leave out the Continent, which the runner's `BRITISH_ISLES` box still holds. They test against `ISLES_BOX` minus a rough outline of the French and Belgian coast from Cherbourg to Dunkirk.

`ingest/registry.py` holds the connectors. `@register` adds a class under its source key and asserts that no two classes claim one key. `discover()` imports every module under `ingest/connectors/`, so adding a file adds a source. `get(key)` raises `UnknownConnectorError` (`unknown_connector`), and `all_connectors()` lists them in key order.

### A record is a thing

Where a source publishes several features for one thing, its connector joins them into one record.

- `york-her-monuments` reads three layers of York's `LV_LeisureCulture` map service, points, lines and areas, 9,662 features, and stores one record per `MonUID` with every part as one geometry. That is about 5,200 records. A partial run by area finds the monuments in the box, then reads all their parts.
- `ne-historic-parklands-undesignated` joins the parts of one park into a MultiPolygon. Parts of the same name and HER more than `MAX_GAP_M` (2,000 m) apart, or marked distinct in a comment, stay separate parks.

When a source has no identifier of its own, the connector builds one from the fields that name the thing and raises `UpstreamFormatError` when two features give the same one, as `hull-beresford-lost-villages` does with a hash of name and grid reference. The lost villages are placed from their grid references, and the layer's own geometry is used only when the reference doesn't parse.

`FeatureKeys` (`adapters/common.py`) gives stable keys to a layer with no identifier: a hash of the fields that name the feature and its shape. The shape is the reader's native one, in the source's own coordinates to one decimal place, which is a tenth of a metre on the British grid. When the reader has no native shape it is the WGS84 one to seven decimal places. A native shape means a change of PROJ or datum grid doesn't renumber every feature. `distinct_key` tells apart features that share fields and shape but differ in their other attributes, by a hash of those attributes, and returns None for an exact repeat, which the connector skips. The detailed mapping uses it this way.

### The National Heritage List layers

The National Heritage List layers subclass `NhleLayer` in `ingest/connectors/he_nhle_hub.py`, which holds the Open Data Hub address, the export address (`hub_export_url`), the Open Government Licence address, Historic England's currency statement and the list-entry link. `NhleLayer.fetch` downloads the layer's GeoPackage export, checks its fields, its CRS (`EPSG:27700`) and its geometry type, and raises when two rows share an id. `he-conservation-areas` is built on `NhleLayer` with its own licence text and an id hashed from authority, name and designation date.

Where a layer comes as points and as polygons of the same entries, one is registered disabled, so no designation is found twice. The listed buildings keep their points, and the building preservation notices and certificates of immunity keep their polygons. A disabled layer's records are stored when it is run by hand and are left out of search, lists and tiles ([Records](records.md)).

Eight more Historic England layers are connectors. Seven are read from ArcGIS FeatureServers: monument extents, project areas, Heritage at Risk 2026, Research Spatial Reports, Turning the Plough 2, the removed designations and the Greater London priority areas. The AIM detailed mapping is read from the Hub's GeoPackage export of about 4.7 GB. Its FeatureServer's pages time out near object id 400,000. The project areas are survey coverage, recorded with a type in `vocab.COVERAGE_RECORD_TYPES`, which nearby results and record suggestions leave out ([Records](records.md)).

### What isn't a connector

Some sources aren't records and have no connector: Natural England's CRoW access land, the National Historic Landscape Characterisation grid and the Forestry Commission's woodland opportunity map. They are map layers, catalogued in [`docs/sources/map-layers.md`](../sources/map-layers.md). HER boundaries isn't a connector either, because `records` has no category for it. `wikimedia-wikidata-heritage-items` is a connector that only cross-walks identifiers. It declares `enabled=False`, so its records stay off the map, tiles and search ([Decision 0011](decisions/0011-the-wikidata-cross-walk-is-stored-but-kept-off-the-map.md)).

## Every connector and loader

There are 31 connectors and 3 reference loaders. All 34 have `access` `bulk`, so the refresh considers all of them and passes over a disabled one ([The refresh](#the-refresh)). "Due after" is the source's `max_age`: how old its last completed full run may get before the refresh runs it again. "Kept file" is how long the source's download is reused by a second run (see [Downloads and the kept copy](#downloads-and-the-kept-copy)).

| Source key | Kind | Adapter | Due after | Kept file | Enabled |
|---|---|---|---|---|---|
| `aarhus-itinere-roman-roads` | Connector | `download`, then `files.read_ndjson` | 7 days | `SAME_DAY` | Yes |
| `bern-xronos-radiocarbon` | Connector | `rest`, `RestJson.document` | 7 days | `SAME_DAY` | Yes |
| `datacite-ads-dois` | Connector | `rest`, `RestJson.items` with kept pages | 7 days | Each page 1 day | Yes |
| `he-aim-detailed-mapping` | Connector | `download`, then `files.read_vector` | 7 days | 7 days (`MAX_AGE`) | Yes |
| `he-aim-monument-extents` | Connector | `arcgis` | 7 days | None | Yes |
| `he-aim-project-areas` | Connector | `arcgis` | 7 days | None | Yes |
| `he-conservation-areas` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-de-designated-sites` | Connector | `arcgis` | 7 days | None | Yes |
| `he-greater-london-apas` | Connector | `arcgis` | 7 days | None | Yes |
| `he-heritage-at-risk-2026` | Connector | `arcgis` | 7 days | None | Yes |
| `he-nhle-building-preservation-notices-points` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | No |
| `he-nhle-building-preservation-notices-polygons` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-nhle-certificates-of-immunity-points` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | No |
| `he-nhle-certificates-of-immunity-polygons` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-nhle-listed-buildings-points` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-nhle-listed-buildings-polygons` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | No |
| `he-nhle-protected-wreck-sites` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-nhle-registered-battlefields` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-nhle-registered-parks-and-gardens` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-nhle-scheduled-monuments` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-nhle-world-heritage-sites` | Connector, `NhleLayer` | `download`, then `files.read_vector` | 7 days | `SAME_DAY` | Yes |
| `he-research-spatial-reports` | Connector | `arcgis` | 7 days | None | Yes |
| `he-turning-the-plough-2` | Connector | `arcgis` | 7 days | None | Yes |
| `hull-beresford-lost-villages` | Connector | `arcgis` | 7 days | None | Yes |
| `isaw-pleiades-places` | Connector | `download`, then `files.read_csv` | 7 days | `SAME_DAY` | Yes |
| `ne-historic-parklands-undesignated` | Connector | `arcgis` | 7 days | None | Yes |
| `oxford-edinburgh-atlas-of-hillforts` | Connector | `arcgis` | 7 days | None | Yes |
| `portsmouth-gb1900-gazetteer` | Connector | `download`, then `files.read_csv` | 180 days | 180 days | Yes |
| `ribonline-rib-sites` | Connector | `rest`, `RestJson.document` | 7 days | `SAME_DAY` | Yes |
| `wikimedia-wikidata-heritage-items` | Connector | `sparql`, rows kept as JSON | 7 days | `SAME_DAY` | No |
| `york-her-monuments` | Connector | `arcgis`, `by_object_id=True` | 7 days | None | Yes |
| `ons-counties-2025` | Loader, `admin_areas` | `download`, then `files.read_vector` | 30 days | 30 days | Yes |
| `ons-countries-2025` | Loader, `admin_areas` | `download`, then `files.read_vector` | 30 days | 30 days | Yes |
| `os-open-names` | Loader, `places` | `download`, then `files.read_csv` | 30 days | 30 days | Yes |

"Enabled" is what the class declares. Once a `sources` row exists, its `enabled` column decides, and the runner never changes it (`runner.upsert_source`).

## Adapters

The readers in `ingest/adapters/` yield `Feature` objects: a plain dict of properties and a shapely geometry in WGS84, longitude first. None of them knows the database.

| Module | Reads |
|---|---|
| `arcgis` | `ArcGISLayer`: ArcGIS feature and map service layers in Esri JSON. Counts first, then pages by `resultOffset`, or by ranges of object ids when the layer doesn't paginate or the caller passes `by_object_id=True`. A layer that is a view of several shapes needs `by_object_id=True`, because its offsets count rows it hides |
| `download` | A published file, kept under `var/ingest/<source key>/` and resumed after a dropped connection |
| `files` | `read_vector` for anything OGR reads, through pyogrio in chunks; `read_csv` for CSV, from a file or a zip member; `read_ndjson` |
| `ogr` | The one import of pyogrio, after rasterio (see [Constraints](#constraints)) |
| `wfs` | `WFSLayer`: OGC WFS 2.0, counted with `resultType=hits`, paged with `count` and `startIndex`, with a required unique `sort_by`. No connector uses it today |
| `sparql` | `SparqlQuery`: SPARQL endpoints, paged with `LIMIT` and `OFFSET`, with WKT literals parsed by `wkt_literal` |
| `rest` | `RestJson`: paged JSON by next link or cursor, and single JSON documents |
| `common` | `Polite`, `Tally`, `FeatureKeys`, `cache_dir`, `to_wgs84` and the adapter errors |

`Polite` spaces requests at least `delay_s` apart, 1 s by default. It retries a dropped connection, a timeout, and 408, 429, 500, 502, 503 and 504 (`RETRY_STATUSES`) up to 4 times. It waits a doubling backoff from 2 s, or the `Retry-After` it is given, never more than `max_backoff_s` (120 s). It raises `AdapterError` on any other error status. Requests go through the shared client, which sends the project `User-Agent`.

A paged read can't pass for a whole one. `Tally` counts the distinct features a read gave against the count the service promised, and raises `IncompleteReadError` when fewer arrive. The ArcGIS reader tells features apart by object id, the WFS reader by `sort_by`, and `RestJson.items` by `id_path`. A `RestJson` may be given a `tolerance`, a share it lets the count fall short by.

`RestJson` follows a next page by an address in the answer, `next_url`, such as DataCite's `links.next`, or by a cursor, `cursor` with `cursor_param`. It follows a next-page address only on the scheme, host and port of the first page, without credentials (`_check_same_service`). It makes each request with `follow_redirects=False` and follows a redirect itself, only to the same host, over http or https, with no credentials, at most `MAX_REDIRECTS` (5) times (`_check_redirect`). It stops with an error when a next address or cursor repeats, or after `MAX_PAGES` (5,000). With `cache`, a folder, `items` keeps each page as it arrives and reads it back for `max_age`, a day by default, when it was kept for the same address and parameters.

`ingest/errors.py` holds the errors more than one module raises. With the others ingest raises, they are:

| Error | Code | Raised by |
|---|---|---|
| `IngestError` | `ingest_error` | The base of every error in `ingest/errors.py`, and a bad `--bbox` (`runner.check_bbox`) |
| `InvalidRecordError` | `ingest_invalid_record` | The runner and loaders, for a record or row that breaks the rules |
| `EmptyIngestError` | `ingest_empty` | A full run that yields nothing |
| `ShrinkTooLargeError` | `ingest_shrink_too_large` | A full run that would remove too much |
| `IngestFailedError` | `ingest_failed` | The runner and loaders, after recording a failed run |
| `ConnectorNotConfiguredError` | `ingest_not_configured` | The runner and the refresh, for a source missing a setting |
| `AdapterError` | `ingest_adapter_error` | Every adapter, when upstream can't be read |
| `UpstreamFormatError` | `ingest_upstream_format` | Adapters and connectors, when upstream answers in the wrong shape |
| `IncompleteReadError` | `ingest_incomplete_read` | `Tally`, when fewer distinct features arrive than promised (`adapters/common.py`) |
| `DiskFullError` | `ingest_disk_full` | `download()`, when the disk fills |
| `BBoxNotSupportedError` | `ingest_bbox_not_supported` | A loader that loads whole (`reference/base.py`) |
| `IngestBusyError` | `ingest_busy` | The source lock, when another run holds it (`runner.py`) |
| `IngestLockLostError` | `ingest_lock_lost` | The source lock, once its connection has gone (`runner.py`) |
| `UnknownConnectorError` | `unknown_connector` | `registry.get` |

### Downloads and the kept copy

`adapters.download.download(url, dest, *, client, polite, max_age, max_wait_s, params)` fetches a file to `dest` under `cache_dir(settings, key)`, which is `var/ingest/<source key>/` under `FIELDCLUB_VAR_DIR`. Beside the file it keeps a note, `<name>.json`, of when it was fetched.

1. When `max_age` is given, the file exists and its note says when it was fetched, a copy younger than `max_age` is returned as it is (`from_cache=True`) and nothing is asked.
2. Otherwise the copy and its note are removed before anything is asked of the publisher ([Decision 0043](decisions/0043-a-download-removes-the-copy-it-replaces-before-it-fetches-and-its-partial-file-when-the-disk-fills.md)). That covers a copy past `max_age`, a copy with no note and a call that gives no `max_age`.
3. The new file is written to `<name>.part` and renamed into place only when complete. A dropped connection resumes with `Range` and `If-Range`, so a file that changed upstream meanwhile comes back whole. A body that arrives shorter than promised is never renamed into place.
4. An ArcGIS Hub export that answers 202 while it is rebuilt is asked again after a growing gap, from 10 s up to 120 s, until `max_wait_s` (1,800 s by default, 7,200 s for the detailed mapping).
5. When a write fails because the disk is full, the partial file and its note are removed, or the whole file when the disk fills as its note is written, and `DiskFullError` names the file, the bytes written and the bytes promised. Any other fault in writing leaves the partial file to be resumed.

A refresh therefore needs room for one copy of each file. A fetch that fails leaves no copy of that file on disk.

The kept file's `max_age` is the caller's and isn't the refresh's interval. Most callers pass `SAME_DAY`, 20 hours, so a second run the same day costs the publisher nothing, and a run that failed on what it fetched reads a new file the next night. The detailed mapping keeps its 4.7 GB export for 7 days. The GB1900 gazetteer keeps its file for its 180-day `max_age`, and the loaders for their 30 days. Pages kept by `RestJson.items` don't go through `download()`: each is written to `<page>.part` and renamed.

## The runner

`runner.run_connector(connector, *, bbox, limit, batch_size, allow_shrink, session_factory)` runs one connector and returns its `ingest_runs` row. A full run is one with no `bbox` and no `limit`.

1. It raises `ConnectorNotConfiguredError` when `is_configured()` is false, before anything is touched.
2. It takes a Postgres advisory lock for the source on a connection of its own, or raises `IngestBusyError` (`ingest_busy`, 409). While records flow it uses that connection every `LOCK_CHECK_EVERY_S` (60 s), and raises `IngestLockLostError` (`ingest_lock_lost`) once the lock has gone with its connection. A full run asks that connection once more just before it deletes anything, so a run that has lost its lock never deletes. A loader asks it just before it commits its replaced rows.
3. It upserts the `sources` row, so licence and attribution exist before any data, and marks any of the source's runs still `running` as failed with "Interrupted before it finished.".
4. It writes an `ingest_runs` row with status `running` and `stats.full` set from the start, so a run that is killed still says whether it was of the whole source.
5. It validates each record (`prepare_row`) and upserts in batches on `(source_key, external_id)`, committing after every batch. A batch is `FIELDCLUB_INGEST_BATCH_SIZE` records, 500 by default and 1 to 4,000. A record outside `bbox`, or with an id already seen in the run, is counted and passed over.
6. A full run that saw nothing fails with `EmptyIngestError`. A full run that would remove more than `FIELDCLUB_INGEST_MAX_SHRINK` of the stored records fails with `ShrinkTooLargeError`, unless it was started with `allow_shrink`. The share is 0.25 by default. A run may always remove `SHRINK_ALWAYS_ALLOWED` (10). Otherwise it deletes the source's rows the run didn't touch.
7. It finishes the `ingest_runs` row with `stats` and any error, sets `sources.record_count`, sets `sources.last_ingest_at` on a completed run, and rebuilds the source's stored cell counts for record tiles (`record_tiles.refresh_counts`), on a failed run too.

A failed run records `"<ExceptionType>: <message>"` in `ingest_runs.error`, cut to 4,000 characters (`error_text`), deletes nothing and raises `IngestFailedError`. Batches already committed stay, and the next run upserts them again. Runs are idempotent.

A run's `stats` holds `full`, `seen`, `inserted`, `updated`, `duplicates`, `outside_bbox`, `repaired`, `deleted` and `seconds`.

### What a record must be

`prepare_row` refuses a record with `InvalidRecordError` when its `external_id` is empty or over 500 characters, it has no name, its category isn't a `RecordCategory`, a period isn't a `vocab.Period`, a monument type is empty, `precision_m` isn't a positive number, `source_updated_at` has no zone, `raw` isn't a JSON object, or its geometry fails `_clean_geometry`. That function refuses an empty geometry, removes empty members and empty holes (`without_empty_parts`), drops Z, refuses coordinates that aren't finite or fall outside the connector's `bounds`, and repairs an invalid geometry with `make_valid` or refuses it.

As it is stored, every record's name, summary, type and monument types have their HTML character references decoded up to three rounds deep (`runner.plain_text`). The name is cut to `MAX_NAME_LENGTH` (500) characters and the summary to `MAX_SUMMARY_LENGTH` (20,000), each ending with an ellipsis when cut. The address is kept only when it is an absolute http or https address with a host, no credentials and at most 2,000 characters (`schemas.common.web_url`). The stored `centroid` is `ST_PointOnSurface` of the geometry.

## Reference loaders

A reference loader in `ingest/reference/` subclasses `reference.base.Loader`. It declares its `SourceInfo`, the model it fills, which of that table's rows are its own (`owned()`), and a `fetch(*, bbox)` that yields plain rows with a shapely `geom`. `ingest/reference/__init__.py` registers and discovers loaders as the registry does connectors.

`run_loader(loader, *, bbox, allow_shrink, batch_size, session_factory)` takes the same source lock as a connector, upserts the `sources` row, marks interrupted runs failed and writes an `ingest_runs` row with `stats.full`. In one transaction it deletes the loader's rows, only those meeting the box when `bbox` is given, and inserts what `fetch()` yields, so a search never sees half a table. Each row must have a non-empty, valid geometry inside `BRITISH_ISLES`, and has empty parts removed. A full run that inserts nothing fails. So does one that would lose more than `FIELDCLUB_INGEST_MAX_SHRINK` of the rows it replaces and more than `SHRINK_ALWAYS_ALLOWED` (10), unless `allow_shrink` is given. A failed run rolls back, so the last good run's rows stay. A loader takes no limit. A loader that sets `supports_bbox = False` refuses a box with `BBoxNotSupportedError`.

| Loader | Fills | What it keeps |
|---|---|---|
| `os-open-names` | `places` | Great Britain's populated places, landforms, water, woods and other land cover, and the airports, airfields, harbours and railway stations, about 270,000 of OS Open Names' 3,050,396 rows. Postcodes, roads and buildings are left out. A place's `rank` is its kind in the hundreds, from 9 for a city, 8 a town and 7 a village down to 1, plus 0 to 99 for the diagonal of its bounding box (`kind_rank`, `size_rank`). A new type of entry, or a new kind of place under `populatedPlace`, `landform`, `hydrography` or `landcover`, stops the run with `UpstreamFormatError`. A new kind under `transportNetwork` or `other` is left out. A Welsh or Gaelic second name (`NAME2`) is stored as a place of its own at the same point |
| `ons-countries-2025` | `admin_areas` | ONS's four nations, December 2025, generalised to 20 m, simplified by `SIMPLIFY_M` (20 m) as one coverage so neighbours share their borders, and reaching `SEAWARD_M` (2 km) out to sea where no other area is that close. It loads whole: `supports_bbox` is false |
| `ons-counties-2025` | `admin_areas` | ONS's counties and unitary authorities, December 2025, about 220 areas, made the same way. It loads whole |

How the search box ranks places and records is [Records](records.md). What a finding's page gives of the nation under a 1 km square is [Sensitivity](sensitivity.md).

## The refresh

The rules of the source refresh are in `services/refresh.py`, and `jobs.sources.refresh` runs it.

**What it covers.** `everything()` is every registered connector, then every loader, each in key order. `bulk()` keeps those with `access` `bulk`. A source is passed over, counted as `skipped`, when its `sources` row is disabled, or when no row exists yet and its class declares `enabled=False` (`is_enabled`).

**When a source is due.** A source is due when it has never had a completed full run, or when its last one finished `max_age` ago or longer (`is_due`). A run limited by area or count doesn't count. `max_age` is the class's own `max_age` attribute, or `DEFAULT_MAX_AGE`, 7 days. It must be a positive `timedelta`, and `tests/jobs/test_sources.py` refuses any class that sets less than a week. The GB1900 gazetteer sets 180 days, and the three loaders 30. The refresh runs every night, so a source with the default comes round on the seventh or eighth night. Which one depends on where in the hour Fly starts the machine and how long the sources ahead of it take.

**A run.** `refresh()` writes a `refresh_runs` row with `started_at`, then runs each due source in turn, one at a time, as a full run without `allow_shrink`. A source that isn't configured, or that another process is already ingesting, is `skipped`. One that fails is recorded by the runner as usual, counted as `failed` and left until the next refresh, and the others carry on. At the end the row gets `finished_at` and `stats`, the lists of source keys `ran`, `failed`, `current` and `skipped`. A refresh that is stopped, or raises, is left without `finished_at`. A night with nothing due still writes a finished row ([Decision 0044](decisions/0044-the-refresh-writes-down-each-of-its-runs-and-a-scheduled-workflow-raises-an-issue-when-it-is-behind.md)).

**The constants.**

| Constant | Value | Meaning |
|---|---|---|
| `DEFAULT_MAX_AGE` | 7 days | How old a source's data may get unless its class sets longer |
| `REFRESH_HOUR_UTC` | 3 | The refresh runs in the hour 03:00 to 03:59 UTC |
| `RUN_LIMIT` | 6 hours | The limit a refresh, or one run by hand, is given on Fly. `tests/infra/test_fly_jobs.py` holds it to `infra/fly_jobs.py` |
| `REFRESH_OVER_AFTER` | 7 h 15 min | One hour to start in, `RUN_LIMIT`, and 15 minutes |
| `OVERDUE_AFTER` | 36 hours | How far past its `max_age` a source's data may be before it is overdue |

### The refresh report

`GET /api/v1/sources/refresh-state` gives `services.refresh.report`. Its route is `refresh_state` in `api/records.py`. It needs no sign-in, is the same for everyone and carries the shared cache header ([API](api.md)).

```json
{
  "refresh": {"state": "current", "expected_at": "…", "started_at": "…", "finished_at": "…"},
  "sources": [
    {"source_key": "…", "state": "failed", "last_success_at": "…", "last_run_at": "…", "error": "DiskFullError"}
  ]
}
```

- **The refresh itself** is `current` when a `refresh_runs` row that started at or after `expected_at` has finished, and `overdue` otherwise. `expected_at` is 03:00 UTC of the last night that is over, a night being over `REFRESH_OVER_AFTER` after it starts (`expected_at`). `started_at` and `finished_at` are those of the newest refresh of any night.
- **Each source** the refresh covers, in the order it runs them and leaving out disabled ones, is one of four states, decided in this order:
  - `failed` when its newest run of the whole source failed, or is still `running` more than `RUN_LIMIT` and 15 minutes after it started;
  - `not_loaded` when it has never had a completed full run;
  - `overdue` when its last completed full run is older than its `max_age` plus `OVERDUE_AFTER`, which is what a source the refresh keeps passing over looks like;
  - `current` otherwise.
- `last_success_at` is when its last completed full run finished. `last_run_at` is when its newest run of the whole source finished, or started when it hasn't. A row with no `stats.full` counts as a run of the whole source here.
- `error` is the kind of error a failed run ended with: the exception's type name, read from the start of `ingest_runs.error` (`runner.error_kind`). It never gives the message. A run marked interrupted has no kind, so its `error` is null.

### The refresh check

`.github/workflows/refresh-check.yml` runs `infra/refresh_issue.py` at 10:23 UTC every day, and on demand, with the workflow's own token, allowed `contents: read` and `issues: write`. `tests/infra/test_refresh_issue.py` holds that time to after a night is over.

The script reads the report from `https://openantiquity.org/api/v1/sources/refresh-state`, asking up to 4 times 20 s apart. Something is behind when the refresh is `overdue` or a source is `failed` or `overdue`. It keeps one issue open under the label `refresh-failed`:

- Something is behind and no issue is open: it opens one, assigned to the repository's owner.
- What is behind has changed: it rewrites the issue's title and body and adds a comment saying what changed.
- Nothing has changed: it does nothing.
- Nothing is behind: it closes the issue with a comment.

What the issue was last told is kept in its body in an HTML comment, `<!-- refresh-check: … -->`. An open issue under the label without that line is left alone. A run that can't read the site, gets anything but the report, or finds `gh` failing exits non-zero and raises nothing. A `not_loaded` source raises nothing. How to read the error messages behind an issue is [`infra/README.md`](../../infra/README.md), "What to watch".

## The commands

`fieldclub-ingest` is `ingest/cli.py`.

| Command | What it does | Exit |
|---|---|---|
| `fieldclub-ingest list` | Prints every connector, then every loader: key, category, access, whether it is configured (`READY`) and name | 0 |
| `fieldclub-ingest run <key>` | One full run of a connector, or of a loader when the key is a loader's, and prints its counts | 0 on success, or when the connector isn't configured, which prints why; 1 when the key is unknown, the run failed or another run holds the source |
| `… --bbox W,S,E,N` | A partial run of the records in the box, in degrees, checked by the API's box rule. A connector's partial run adds and updates records, and deletes none. A loader replaces its rows in the box, or refuses when it loads whole. `--bbox -2,51,-1,52` is accepted with its leading minus sign | |
| `… --limit N` | A partial run that stops after N records. A loader refuses it, before anything is touched, because a run that kept N rows would delete the rest | 1 for a loader |
| `… --allow-shrink` | Lets a full run remove more than `FIELDCLUB_INGEST_MAX_SHRINK` of what is stored | |

`fieldclub-jobs` is `jobs/cli.py`. Each job logs a one-line summary and exits 0 when everything it tried worked, or 1 when anything failed, after carrying on with the rest. An exception that escapes a job is logged and exits 1.

| Command | What it does |
|---|---|
| `fieldclub-jobs refresh-sources` | The refresh: runs each enabled bulk connector and loader that is due ([The refresh](#the-refresh)). Exits 1 when any source failed |
| `fieldclub-jobs due` | For a scheduler that starts it every hour. First deletes expired sessions and old sign-in links, as `purge-sign-ins` does. Then asks `jobs.due.what_is_due` and runs the channel scan if due, then the refresh if due. Exits 1 when any of them failed |
| `fieldclub-jobs purge-sign-ins` | Deletes expired sessions and old sign-in links (`auth.sessions.purge`, [Accounts](accounts.md)) |
| `fieldclub-jobs scan-channels [--max-channels N] [--delay SECONDS]` | The channel scan. `--max-channels` defaults to 50, `--delay` to 2 s and must be 0 to 600 |
| `fieldclub-jobs add-channel <channel id> [--title TEXT] [--disable]` | Watches a YouTube channel, or changes one already watched. The id must be `UC` and 22 more characters. `--disable` stops it being scanned |

`jobs/due.py` decides from the database and the clock, keeping nothing between runs:

- The scan is due when some channel is enabled and none has been checked in the last `SCAN_EVERY - SCAN_SLACK`, six hours less one, so five. With the hour Fly takes to start the machine, scans come five to seven hours apart.
- The refresh is due when the hour is `REFRESH_HOUR_UTC`. A second start in that hour finds every source current.

On Fly one machine named `due` is started hourly and runs `fieldclub-jobs due` under a 6-hour `timeout`, with the jobs volume holding `var/` (`infra/fly_jobs.py`, `schedule`). `infra/fly_jobs.py ingest <key>` runs one `fieldclub-ingest run` on its own machine under the same limit. Both are described in [`infra/README.md`](../../infra/README.md), steps 10 and "The jobs", and its "What runs on a timer" says why the chores run there and what starts them.

### The channel scan

`jobs/channels.py` reads, for each enabled row of `watch_channels`, oldest checked first, the channel's public YouTube feed, one channel at a time with `delay_s` between them and at most `max_channels` a run. It sends the stored `ETag` and `Last-Modified` back, so an unchanged feed costs a 304. It reads the feed through `safe_fetch` with a 1 MB cap and 2 redirects, looks at the newest `max_entries` (15) videos, and for every link in a description to `<FIELDCLUB_PUBLIC_URL>/f/<public id>`, with or without `www.`, adds an `auto_detected` mention of that video to that finding with no member against it (`mentions.add_detected`). A finding has one mention per canonical address, so a second scan adds nothing. A channel whose feed fails has its error recorded in `last_error`, and the scan goes on to the next. Every channel reached is stamped `last_checked_at`. What a mention is and how it shows is [Evidence and discussion](evidence-and-discussion.md).

## Tests

The runner, base, registry, CLI, loader base and lock tests are in `backend/tests/ingest/`, the adapters' in `backend/tests/ingest/adapters/` and each connector's, against recorded fixtures, in `backend/tests/connectors/` (`he`, `land`, `names`, `nhle`, `research`). The jobs are tested in `backend/tests/jobs/`, the report's rules in `backend/tests/services/test_refresh.py`, the route in `backend/tests/records/test_records_api.py`, and the issue script and the Fly limits in `backend/tests/infra/`. How the suites run is [Testing](testing.md).

## Constraints

- **GEOS and empty parts.** GEOS treats a polygon with an empty hole as valid and then crashes the whole process in `contains`, `covers`, `within` and `relate` ([libgeos/geos#1604](https://github.com/libgeos/geos/issues/1604)). The fix is in no GEOS release the project ships: `backend/uv.lock` pins shapely 2.2.0, whose wheel bundles GEOS 3.14.1. `ingest.base.without_empty_parts` strips empty members and empty holes from every publisher's shape before it is stored or tested, in the runner and in the loaders, and `schemas.shapes.check_shape` refuses such a shape from a request before shapely sees it. Both guards apply whatever GEOS is installed.
- **pyogrio after rasterio.** rasterio and pyogrio each bundle their own GDAL. When pyogrio's is loaded first, the process aborts the first time rasterio writes a LERC-compressed file, which is how every mirrored elevation tile is stored. `ingest/adapters/ogr.py` imports rasterio before pyogrio and is the only module that imports pyogrio, and ruff's banned-api rule refuses a direct `import pyogrio` elsewhere. `tests/ingest/adapters/test_ogr.py` checks the combination in a fresh process. The fault is in pyogrio 0.13.0's macOS wheel: its GDAL exports the symbols of the LERC built into it, and macOS binds rasterio's own, older LERC to them. It is reported as [geopandas/pyogrio#705](https://github.com/geopandas/pyogrio/issues/705) and fixed by [#706](https://github.com/geopandas/pyogrio/pull/706), which no release carries yet. Linux on arm64 didn't abort in either order when tried on 2026-12-06, and Linux on x86-64, which the site runs on, wasn't tried.
- **One copy of each file.** A refresh needs disk room for one copy of each source's largest file. The hourly machine's volume holds `var/ingest/`, and nothing else prunes it ([`infra/README.md`](../../infra/README.md), step 10).
- **The six-hour limit.** A refresh is stopped after `RUN_LIMIT`: `timeout` sends SIGTERM at the limit and SIGKILL two minutes later (`KILL_AFTER` in `infra/fly_jobs.py`), and nothing in the job catches either. The run it was on is left `running`, shows as failed in the report 15 minutes after the limit, and is marked interrupted by the source's next run. The sources after it wait for the next night.
- **A full run is the only one that deletes.** A record that comes back after being deleted gets a new id, and evidence and investigation links to the old one are cleared. The shrink check guards against a truncated answer, not against a publisher renumbering a share smaller than `FIELDCLUB_INGEST_MAX_SHRINK`.
- **Disabled is the stored row's.** Once a source has a `sources` row, its `enabled` column decides whether the refresh runs it and whether its records show, whatever the class declares.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Connector base, records, source rows, the isles tests, empty parts | `backend/src/fieldclub/ingest/base.py` |
| The registry | `backend/src/fieldclub/ingest/registry.py` |
| The runner | `backend/src/fieldclub/ingest/runner.py` |
| Shared errors | `backend/src/fieldclub/ingest/errors.py` |
| Adapters and downloads | `backend/src/fieldclub/ingest/adapters/` |
| 31 connectors | `backend/src/fieldclub/ingest/connectors/` |
| Reference loaders | `backend/src/fieldclub/ingest/reference/` |
| `fieldclub-ingest` | `backend/src/fieldclub/ingest/cli.py` |
| The refresh's rules and report | `backend/src/fieldclub/services/refresh.py` |
| The refresh | `backend/src/fieldclub/jobs/sources.py` |
| What is due each hour | `backend/src/fieldclub/jobs/due.py` |
| The channel scan | `backend/src/fieldclub/jobs/channels.py` |
| `fieldclub-jobs` | `backend/src/fieldclub/jobs/cli.py` |
| `GET /sources/refresh-state` | `backend/src/fieldclub/api/records.py` |
| The refresh check | `.github/workflows/refresh-check.yml`, `infra/refresh_issue.py` |
| The hourly machine and runs by hand | `infra/fly_jobs.py` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| The LERC abort | The import order stays until a pyogrio release carries the fix. The newest, 0.13.0, doesn't | [geopandas/pyogrio#705](https://github.com/geopandas/pyogrio/issues/705). When a later release is out, raise the pin and run the abort without the order |
| A WFS source | `adapters/wfs.py` is built and tested, and no connector uses it | Not planned |

## Decisions behind this

- [Decision 0004 — Field Club is non-commercial](decisions/0004-field-club-is-non-commercial.md)
- [Decision 0007 — The record index stores only what licences allow](decisions/0007-the-record-index-stores-only-what-licences-allow.md)
- [Decision 0011 — The Wikidata cross-walk is stored but kept off the map](decisions/0011-the-wikidata-cross-walk-is-stored-but-kept-off-the-map.md)
- [Decision 0043 — A download removes the copy it replaces before it fetches, and its partial file when the disk fills](decisions/0043-a-download-removes-the-copy-it-replaces-before-it-fetches-and-its-partial-file-when-the-disk-fills.md)
- [Decision 0044 — The refresh writes down each of its runs, and a scheduled workflow raises an issue when it is behind](decisions/0044-the-refresh-writes-down-each-of-its-runs-and-a-scheduled-workflow-raises-an-issue-when-it-is-behind.md)
- [Decision 0048 — Ingest fails a run rather than store rows it doubts](decisions/0048-ingest-fails-a-run-rather-than-store-rows-it-doubts.md) (Proposed)
- [Decision 0061 — A shape from a client is checked for empty and short parts before GEOS sees it](decisions/0061-a-shape-from-a-client-is-checked-for-empty-and-short-parts-before-geos-sees-it.md) (Proposed)
- [Decision 0066 — A record is one thing on the ground, and landscape datasets are map layers, not records](decisions/0066-a-record-is-one-thing-on-the-ground-and-landscape-datasets-are-map-layers-not-records.md) (Proposed)
- [Decision 0067 — A Historic England feature with no identifier is keyed on its own grid coordinates, and the detailed mapping comes from the Hub's export](decisions/0067-a-historic-england-feature-with-no-identifier-is-keyed-on-its-own-grid-coordinates-and-the-detailed-mapping-comes-from-the-hub-s-export.md) (Proposed)
