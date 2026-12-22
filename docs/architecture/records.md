# Records and search

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

The record index holds the public heritage records OpenAntiquity may store, beside the map, with the licence and credit of each source. This doc covers the sources and records as the app uses them, record tiles, record search and records near a point, the search box, the links to outside viewers, the live sources a browser asks by itself, and how each is credited, in the backend and the interface. The backend's code is `models/records.py`, `services/records.py`, `services/record_tiles.py`, `services/search.py`, `services/name_rank.py`, `services/geo.py`, `services/context.py`, `credits.py`, `data/` and the routes in `api/records.py`, `api/record_tiles.py`, `api/geo_search.py` and `api/context.py`. The interface's is `frontend/src/features/records/` and `frontend/src/features/search/`. How records get into the index is in [Ingest](ingest.md). The tables' columns and indexes are in [Data model](data-model.md). Heights at a point, `GET /geo/point`, are in [Terrain](terrain.md). How the map draws its layers in general is in [Map](map.md). Every source and its licence is catalogued in [`docs/sources/`](../sources/README.md).

## Sources

A row of `sources` is one external dataset, keyed by a text `key` such as `he-nhle-scheduled-monuments`. A source's licence and attribution are stored before any of its data: the check `licence_and_attribution_given` refuses a blank `licence` or `attribution`.

Each source carries two pairs of terms:

- `licence` and `attribution` are what the research recorded, with its notes. They're the terms in full, for the about page's list of sources and for exports.
- `licence_label`, the licence's short name such as "OGL v3", and `credit`, the line shown beside the map and on a record's page. Both come from `CREDITS` in `fieldclub/credits.py` by the source's key, through `ingest.base.SourceInfo`. `[year]` and `[date]` are filled in when the row is stored. A row stored before it had them is served with its `licence` and `attribution` in their place (`SourceRef._shown_terms` in `schemas/records.py`).

`reuse` says what the licence allows: `open`, `share_alike`, `non_commercial` or `link_only` ([Decision 0004](decisions/0004-field-club-is-non-commercial.md)). `category` is a record category for a source that feeds the index, and any other word for a source of another kind, such as boundaries, place names or elevation. `record_count` and `last_ingest_at` are set by ingest.

### Access modes

`access` is `bulk`, `live` or `deeplink` (`vocab.SourceAccess`, [Decision 0007](decisions/0007-the-record-index-stores-only-what-licences-allow.md)). Every source declares `bulk`, the terrain's included. Live sources and deep links aren't rows of `sources`: they're the two catalogues in `fieldclub/data/`, described under [Live sources and links to other viewers](#live-sources-and-links-to-other-viewers).

A finding's evidence that links a record keeps the record's identifier in `reference` and its address in `url`, with the source's key in `data`, whether the record is stored or not. For a stored record it keeps `record_id` too, which ingest empties when a full run removes the record, and the evidence stays a working reference (`check_evidence_fields` and `add_evidence` in `services/findings.py`). Evidence is described in [Evidence and discussion](evidence-and-discussion.md).

### Disabled sources

A source with `enabled = false` is left out of everything that reads the index: search, records near a point, a record's page, suggested records, the tiles, the cell counts a tile reads, the tile token, `GET /sources` and the credits. The runner writes `enabled` only when it creates a source's row, so switching a source off afterwards is done by hand. Four connectors declare their source disabled: the Wikidata heritage items, whose identifiers are kept as a cross-walk between other sources in `records.raw["identifiers"]` ([Decision 0011](decisions/0011-the-wikidata-cross-walk-is-stored-but-kept-off-the-map.md)), the listed-building polygons, and the points of building preservation notices and of certificates of immunity.

## Records

A row of `records` is one record from one source, unique on `source_key` and `external_id`. It is never edited here, only written again by the next ingest of its source.

- `category` is one of `designation`, `monument`, `find`, `event`, `document`, `community` and `map_label`. The API's [`GET /meta`](api.md#the-meta-document) names each, with a label and a colour (`vocab.RECORD_CATEGORIES`). The category picks the colour a record is drawn in and drives the map's and the search's filters. The `map_label` records are the antiquities lettered on the Ordnance Survey six-inch maps of about 1900, from the GB1900 gazetteer.
- `geom` is the record's geometry, of any type. `centroid` is a point that lies on it, never empty (`centroid_not_empty`). Distances and tiles' counts use `centroid`, and tiles' features and the box filters use `geom`.
- `precision_m` is how exact the position is, in metres, when the source says. A record placed only to a 1 km square has 1000. From 1000 up the map and the record's page draw the square, never a point.
- `url` is the record's page at its source. A source that has no page for each record, named in `MATERIAL_VIEWERS` in `services/context.py`, is served with the address of the outside viewer that holds its material, opened at the record's place, and nothing is stored. The one such source today is the GB1900 gazetteer, whose records open the National Library of Scotland's viewer of the old maps at zoom 16 (`RecordResult.url`). A GeoJSON download carries the stored `url` instead, which is empty for a GB1900 record (`record_feature`).
- `record_type`, `monument_types` and `periods` are the source's own words. `raw` keeps what the connector chose to keep of the source's row.
- `search` is a generated `tsvector`: the name weighted `A`, the type terms next and the summary `C` (`models/extras.sql`).

A record whose `record_type` is in `vocab.COVERAGE_RECORD_TYPES`, today only "Mapping project area", says where a source has looked rather than what it found. Its polygon can cover thousands of square kilometres. It is left out of records near a point and suggested records, and stays in search and on the map.

`record_cell_counts` holds how many records of each source and category have their centroid in each cell of the Web Mercator grid, at the levels the low-zoom tiles read. It is derived from `records` and rebuilt for a source after each of its ingest runs (`record_tiles.refresh_counts`, called from `ingest/runner.py`).

### Places and areas

`places` is the gazetteer the search box reads: a name, its `kind`, district, county and nation, a point and a `rank`, where bigger places rank higher. `admin_areas` holds nation and county boundaries, unique on `kind` and `code`. A nation's `code` is its `vocab.Nation` value. Both are filled by the reference loaders described in [Ingest](ingest.md).

`services/geo.py` answers where a point is, from those two tables alone:

- `locate` gives the nation and county whose boundaries cover a point, the smaller area winning where two overlap. A point no nation covers has none, and the grid a point lies on is never taken for its nation.
- `nations_near` gives the nations within `NEAR_NATION_M`, 10 km, nearest first, so a point in the Severn or the Wash gets the nations either side. `nation_of` gives the one nation a geometry lies in, or none when it meets two. A geometry wholly at sea takes the nearest nation within `NEAR_NATION_M`, 10 km.
- `nearest_place` gives the nearest settlement within 10 km (`NEAREST_PLACE_M`), counting places of `rank` 400 and up (`SETTLEMENT_RANK`).
- `check_in_british_isles` refuses a geometry outside a coarse outline of Great Britain, Ireland and their islands, or off both grids, with 422 `outside_british_isles`. The Channel Islands are outside.
- `locality_sources` gives the boundary sources to credit for a nation and county shown (`AREA_SOURCES`).

## The record routes

| Route | What it gives | Cache |
|---|---|---|
| `GET /records/search` | Records by `q`, repeated `source` and `category`, and `bbox`, paged; `format=geojson` for a download | public, 5 minutes |
| `GET /records/nearby?lon=&lat=` | Records within `radius` metres, 1,000 by default and at most 20,000, nearest first, with `distance_m`; `limit` 1 to 200, 50 by default; `source`, `category` and `format=geojson` as for search | public, 5 minutes |
| `GET /records/{id}` | One record with its geometry, summary, types, periods, dates and source | public, 5 minutes |
| `GET /records/{id}/findings` | The findings whose evidence links the record, among those the viewer sees exactly, oldest first, paged | private |
| `GET /sources` | Every enabled source with its terms, reuse class, access, record count and last ingest | public, 5 minutes |
| `GET /sources/refresh-state` | How the nightly refresh is going, described in [Ingest](ingest.md) | public, 5 minutes |
| `GET /findings/{public_id}/suggested-records` | Records the finding might be, near the position this viewer may see of it; `limit` 1 to 50, 10 by default | private |
| `GET /geo/search?q=` | The search box's answers; `q` of 1 to 200 characters; `limit` 1 to 20, 10 by default | private |
| `GET /context/live-sources` | The live sources the browser may ask | public, a day |
| `GET /context/links?lon=&lat=` | Links to outside viewers at a point; `zoom` 1 to 20, 15 by default | public, an hour |
| `GET /tiles/records/{z}/{x}/{y}.mvt` | Record tiles, outside `/api/v1`, described under [Record tiles](#record-tiles) | immutable with the current token |

Every record leaves the API with its `source_key` and a `source` holding the key, name, publisher, `licence`, `licence_url`, `attribution`, `reuse`, `licence_label` and `credit` (`SourceRef`). A record in a list has `id`, `name`, `category`, `record_type`, a point on it as `lon` and `lat` to 6 places, `precision_m` and `url`. A GeoJSON download is a FeatureCollection whose every feature carries the record's id, source key, external id, name, category, type, `url` and `precision_m`, and its source's `licence`, `licence_url`, `attribution`, `reuse`, `licence_label` and `credit` (`record_feature`). A feature from records near a point carries `distance_m` too.

An unknown category, a `limit` out of range or a `q` longer than 200 characters is 422 `validation_error`. A bad `bbox` is 400 `invalid_bbox` and a bad cursor 400 `invalid_cursor`. A record id that isn't in the index, or whose source is disabled, is 404 `record_not_found`, and an id below 1 is 422.

### Searching by text

`records.search` matches a record when its name starts with the query, when its words match the query's as prefixes, or when its name is spelt like the query. Each of the three uses its own index: a btree on `lower(name)`, the GIN index on `search`, and the trigram index on `name`. Each gives at most `SEARCH_CANDIDATES` matches, 2,200, and only those are ranked, so a common word stays quick. A word that matches more records than that gives an arbitrary few thousand to rank, and its best match may be missed until another word or a smaller area narrows it.

- The query is cleaned first (`clean_query`): control and format characters become spaces, and it is cut to `MAX_QUERY_CHARS`, 200. Its words are folded to lower case in NFKC form, and only letters and digits reach the database: at most 8 words (`MAX_QUERY_WORDS`) of at most 40 characters each. Punctuation alone matches nothing.
- In the full-text match every word of 3 letters or more is a prefix, and a shorter word is matched whole. Stop words drop out.
- The spelling match uses `pg_trgm`'s word similarity at 0.4 (`NAME_SIMILARITY`), and leaves out stop words and words under 3 letters.
- The rank adds how closely the name is spelt like the query, 2 when the name starts with the query, and the full-text rank weighted 4. Without words, records come in name order.
- Paging is by offset, to at most 2,000 (`MAX_OFFSET`), with `limit` up to 200.
- A search slower than 2 s (`SEARCH_TIMEOUT_MS`) is cancelled inside a savepoint and answered 503 `search_timeout`.

### Records near a point

`records.nearby` measures to the nearest part of each record's geometry on the ellipsoid, so a point inside a monument's area is 0 m from it. A box test on `geom`'s index comes first. Records of a coverage type are left out.

### A record and its findings

`GET /records/{id}/findings` lists a finding while its evidence linking the record stands, leaving out withdrawn findings for everyone, hidden ones for all but their finder and moderators, and every finding whose exact position the viewer doesn't see ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)). Each item has `public_id`, the title this viewer may see, `feature_class`, `tier` and `state` (`records.linked_findings`). Who sees what of a finding is in [Sensitivity](sensitivity.md).

### Suggested records

`records.suggest_for_finding` starts from the finding's position as this viewer may see it, never from the exact one: the anchor, or for someone who sees only the 1 km square, the square itself, so everything inside it is 0 m away and ties are broken by the distance from the square's centre. It reads up to 200 records within 500 m (`SUGGEST_RADIUS_M`) and scores each as 0.65 for nearness, falling to nothing at 500 m, plus 0.35 when its name, type or monument types name something of the finding's class (`CLASS_TERMS`, matched as whole words with or without a plural s). For a viewer who may see other people's answers, the community class counts as well ([Decision 0008](decisions/0008-second-looks-are-blind.md)). The answer names its `origin`, with `obscured` and the `square`. The finding's page shows them, in `features/finding/evidence/` ([Evidence and discussion](evidence-and-discussion.md)).

## Record tiles

`GET /tiles/records/{z}/{x}/{y}.mvt` serves the index as Mapbox vector tiles built in PostGIS (`services/record_tiles.py`). Tiles carry no sensitivity, because findings never go into them, and are the same for every viewer.

- **Below zoom 12** (`FEATURES_FROM_ZOOM`) a tile holds layer `record_counts`: the tile cut into a 32 by 32 grid (`GRID`), with one point per category in each cell that has records, carrying `category`, `count` and `sources`, the source keys counted, comma-separated. The counts come from `record_cell_counts` at level `z + 5`. A record is counted where its centroid falls, once however many tiles its outline touches.
- **From zoom 12** a tile holds layer `records`: the records themselves, clipped to the tile with a 64-unit buffer, with `id`, `name`, `category`, `type`, `source`, `reuse` and `precision_m`. A source's terms come from `GET /sources` or `/meta` by the `source` key.
- **A busy tile** from zoom 12 up, holding more than 5,000 records (`MAX_TILE_FEATURES`), gets `record_counts` in place of its records, counted live from `records`.
- A tile with nothing in it is an empty body, which is a valid tile with no layers.
- `category`, comma-separated, limits a tile to those categories. An unknown one is 400 `invalid_tile_filter`. A tile address outside zoom 0 to 22 or the grid is 404 `tile_not_found`.

Every tile carries an ETag. `/meta` gives the tile address with `?v=` and the current token (`tile_token`), which hashes the tile format (`TILE_FORMAT`, 2), the last ingest run to finish in any status, the start of every run still going and the enabled sources. A tile asked for with the current token while no run is going is sent `public, max-age=31536000, immutable`. Any other is sent `public, max-age=3600, stale-while-revalidate=86400`. The route is limited to 2,400 tiles a minute for each address (`TILES_PER_MINUTE`).

## The search box's answers

`GET /geo/search` reads one query as whatever it most likely is (`services/search.py`). It tries, in order:

1. a British or Irish grid reference, such as `SU 1025 6996`, zoomed to suit its precision, with the square's box;
2. a latitude and longitude, such as `51.4286, -1.8542` or `51.43N 1.85W`, where compass letters set the axes and, without them, a pair that only makes sense longitude first in Britain and Ireland is read that way;
3. a British easting and northing, such as `410132 170023`;
4. a finding's public id, placed where this viewer may see it, with its square's box for someone who sees only the square, never found when withdrawn, and found when hidden only by those who may see it;
5. place names from `places`, at most 5 (`PLACE_LIMIT`): names starting with the query, bigger first, and then names spelt like it among at most 2,000 candidates;
6. record names, at most 10 (`RECORD_LIMIT`), read four times over so that one name repeated by a source is shown once.

The first four give at most one result each and come first. Places and records follow, ranked together by `by_name`. A result has a `type`, a `label`, a `detail`, a point, a `bbox` where it is an area, a `zoom` to show it at, a `ref`, `obscured`, and for a place or record its `source`. The `type` is `gridref`, `coordinates`, `finding`, `place` or `record`. The `ref` is a finding's public id, or a place's or record's id. A name search that runs out of time leaves the names out and is logged, not refused.

### How names are ranked

`services/name_rank.py` ranks places and records by three numbers:

1. **Fit**, best first: 5 when the name is the query, or would be without a closing bracket such as "(earthwork)"; 4 when its first part, up to a comma, colon, semicolon or bracket, is; 3 when it starts with the query as whole words; 2 when it starts with it part-way through a word; 1 when it holds the query as whole words; 0 for a match by spelling alone.
2. **Weight**, lower first: places and the national designations are 0, other records 1, and the minor names 2. The national designations (`NATIONAL_SOURCES`) are scheduled monuments, World Heritage Sites, registered parks and gardens, registered battlefields and protected wrecks. The minor names are listed buildings (`MINOR_SOURCES`) and the `document` and `event` categories.
3. **Band**: every name that fits and isn't minor, by fit and then weight; then the minor names that fit, by fit; then the loose matches, by how alike they are, then weight.

`records.search(by_name=True)` orders its matches by the same numbers in SQL (`fit_sql`, `weight_sql`, `band_sql`), so the few records the search box reads are the best by this measure. `tests/records/test_name_rank.py` holds the Python and SQL forms to each other.

## Live sources and links to other viewers

Both catalogues are JSON in `fieldclub/data/`: `live_sources.json`, 22 entries, and `deep_links.json`, 64 entries. They are built from the research work-lists in `docs/sources/worklists/` by `tests/records/context_data.py`, which also adds the credit each live source is shown with (`LIVE_CREDITS`) and the title each link shows (`LINK_TITLES`). `tests/records/test_context.py` checks the files still match what it builds. The server stores nothing from either.

### The live-source catalogue

`GET /context/live-sources` serves the entries marked `shown` and nothing else (`context.shown_live_sources`). An entry the research hasn't settled the credit of, or that isn't in this release, has `shown: false` and isn't served. Today 8 are shown: Historic England's oblique and vertical aerial photographs, the Dartmoor, Wiltshire and Wolverhampton and Walsall HERs, Cambridge's air photographs, and Wikimedia Commons and Wikipedia by place. The Archaeology Data Service catalogue, the nine Know Your Place services and the Exmoor and Aberdeenshire HERs are in the file and withheld.

An entry has `key`, `name`, `publisher`, `coverage`, `endpoint`, `query_pattern` with `{west}`, `{south}`, `{east}` and `{north}`, or `{lat}` and `{lon}`, or `{id}`, the `answer_format` (`geojson`, `ads_search`, `ads_map`, `ads_record` or `mediawiki_query`), `id_field` and `name_field` as dotted paths into one item of the answer, `limit_param` and `max_limit`, `min_zoom`, which every entry asked for an area or a point names and a request by record id leaves null (`tests/records/test_context.py` holds the catalogue to that), `link_template`, and the research's `licence`, `attribution`, `response_fields` and `limits`. What a visitor is shown is `credit`, `licence_label` and `homepage`, with `credit_placement`, `layer` for a credit shown once for the source or `record` for one beside each record, and, where the terms ask for a credit taken from each record, `credit_field`, `preferred_credit_field` and `licence_field`. Every shown entry today says `record`.

The Content-Security-Policy's `connect-src` is built from the hosts of the shown entries (`security.live_source_hosts`), so a host the interface asks has to be a shown entry of `data/live_sources.json` first. The policy itself is described in [API](api.md).

### Links at a point

`GET /context/links` fills in every deep link that takes a position (`for_point`) and covers the point, and gives the point's 8-figure grid reference (`context.links_for`). A link has `key`, `name`, `title` to show, `url`, `coverage`, `shows`, `verified` and `no_frame`. `/meta` names each `coverage`, `shows` and `verified` value as `vocab.link_coverages`, `vocab.link_shows` and `vocab.link_verified`.

- `coverage` is `england`, `scotland`, `wales`, `northern_ireland`, `gb`, `uk` or `wider`. The point's nation, from `admin_areas`, picks which apply. A point at sea within 10 km of one or more nations gets the links of each. Without a nation, a point on the British grid gets every British link, and any other point, the Irish Grid included, only the `wider` ones.
- `shows` is `records`, `historic_maps`, `aerial_photographs`, `lidar`, `photographs` or `other`.
- `verified` is what the research found when it opened the link: `yes`, `redirect_only` or `not_tested`.
- A template on the British grid is filled only for a point on that grid. Degrees go to 5 places.
- A link with a `bounds` box applies only inside it, and a link with its own `zoom` is filled with that, not the one asked for.

Eight links take a position today. The other 56 are templates by a record's id, such as Heritage Gateway, the Portable Antiquities Scheme and trove.scot's places, which no route fills in.

## The records on the map

The records overlay draws both layers of the record tiles, with style layers built in `recordsLayers` in `map/overlayLayers.ts`. Its click, filter and credit behaviour is in `features/records/useRecordsOnMap.ts`.

- **Point records** are small squares in their category's colour, smaller than a finding's marker. Below zoom 15 (`SQUARES_ALL_FROM_ZOOM`) they're thinned so that no two touch, and from 15 every one is drawn.
- **Records with an outline** are drawn from zoom 15 (`OUTLINE_MINZOOM`) as a hairline outline over the faintest fill, so the earthwork inside stays in sight.
- **Counts** are squares numbered with their count when the map has glyphs, never overlapping, the bigger count drawn where two would touch. A count of one has no number, and from 1,000 a count is written in thousands, such as `1.2k`. Which source and switch draw them is in [Map](map.md#record-counts).
- **Records placed only to a square**, with `precision_m` of 1000 or more, get no square of their own. When the main map comes to rest, those in its loaded tiles are drawn in both panes as their dashed square from a GeoJSON source (`impreciseSquares` in `features/records/shape.ts`, the same square a record's page draws).
- **Live records** are hollow squares from another GeoJSON source, and the open record is ringed in the accent colour.

The overlay reads the tiles through two vector sources, one from zoom 12 for single records and busy tiles' counts and one up to zoom 11 for the counts of a zoomed-out view. Those counts are drawn only while "Counts when zoomed out" is on. [Map](map.md) describes the two sources and the switch ([Decision 0036](decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md)). The zoom 12 is `RECORD_FEATURES_FROM_ZOOM` in `map/overlayLayers.ts`, a copy of the backend's `FEATURES_FROM_ZOOM`, since no route serves it.

The Layers panel's chips turn categories and sources off (`RecordFilterControls`), held in `useRecordFilters` as the lists of what is off, so a category or source the catalogue gains later shows. Sources are listed under the category they fill, folded away, each category with "All" and "None". A catalogue source of another kind isn't offered. The filters are applied with `map.setFilter` (`recordLayerFilter` in `filters.ts`). A record is hidden when its source is off, and a count only when every source it names is off.

A click on a record opens `/r/:id`, a click on a count zooms in two levels, and a click on a live record opens the Layers panel at that record. A right click, or a long press where the browser gives one, opens `/elsewhere` for that spot. A click inside an area that fills the whole view doesn't open it: such a record, the extent of a survey for instance, is opened by its outline, and what lies under it is reached through it (`recordTarget`, `spansView`). The pointer is checked at most once a frame and shows a hand over what a click would open. Findings sit above records, as [Findings](findings.md#picking-one-of-overlapping-findings) describes. While a finding is being marked, or a map tool such as the height profile has the clicks, records open nothing.

## A record's page

`/r/:id` shows a record from `GET /records/{id}` (`RecordPage.tsx`). A path that isn't a whole number from 1 up, or a 404 or 422, says there's no record at that address, with a link to the record search.

The page shows the category, the type, the periods by `/meta`'s label where the source used one of its ids, the monument types and the summary. "Where it is" gives the 8-figure grid reference, or for a record placed only to a square no reference, and a sentence on how exact the position is (`precisionText`), with "Show on the map", "Open this spot elsewhere" and adding the record to an investigation. "Findings linked to it" lists `GET /records/{id}/findings`, 20 at a time, each with its pictogram, title, class and step (`LinkedFindings.tsx`). "Where it comes from" gives the source's name and publisher, the licence's short name linking to its terms, the credit line, the source's reference, the dates it changed there and was copied here, and a link to the original (`SourceCredit.tsx`, `OriginalLink.tsx`). A `map_label` record's link says "See it on the old map". The dates are written in the browser's own time zone.

The open record is drawn over the map, and a record with `precision_m` of 1000 or more as its square, dashed, never as a point. When the page opens with the record's middle out of sight, the map goes to it at zoom 16, or 13.5 for a square. When a click on the map opened it, the map stays where the person clicked (`OPENED_FROM_MAP` in `paths.ts`).

Every link from an outside source goes through `safeHref` in `map/safeHref.ts`, so only http and https addresses become links, and every name is rendered as text. Record names are shown with the common HTML entities, such as `&amp;`, decoded in one pass (`decodeEntities` in `text.ts`), because some sources send them that way.

## The record search

`/records` searches `GET /records/search` by words, scope, categories and one source, 25 at a time with "Show more" (`RecordSearchPanel.tsx`). The scope is the map's view, rounded to 0.001°, or everywhere. The words and the view are asked about after they've held still for 300 ms. Each result names its category, type, source and licence. A search the server refuses with 422 is answered with no retry, and a timed-out one suggests another word or the map's view. The results link the same search as a GeoJSON download of up to 200 records, which carries each record's licence.

The search lives in its address, `/records?q=&scope=everywhere&category=&source=`, with the API's names (`searchAddress.ts`). `scope` is written only for `everywhere`. Typing replaces the history entry, any other change adds one, and an address with no search is given the one kept from earlier in `useRecordSearch`. Categories and sources the catalogue doesn't know are dropped, and only the first source is kept.

## Open elsewhere

`/elsewhere?lon=&lat=` lists `GET /context/links` for a spot, or for the middle of the map without one, asked once the map has held still for 500 ms (`OpenElsewherePanel.tsx`). The spot is ringed on the map. The links are grouped by what each viewer `shows`, and within a group the most local first, each under the `title` the server gives it and naming the area it covers. The groups, their order and words, and each area's name and order, come from `/meta`'s `vocab.link_shows` and `vocab.link_coverages`. A kind or an area `/meta` doesn't name goes last under its code. A link not marked `verified: yes` carries a tag with its `vocab.link_verified` label, and each label shown is explained once with its description. A `verified` value `/meta` doesn't name has no tag. Each link opens in a new tab with `rel="noopener noreferrer external"`.

## The search box

`features/search/SearchBox.tsx` is the search field in the shell: an ARIA combobox over `GET /geo/search`, asking for 12 results. It asks 250 ms after typing pauses once there are 2 characters, and Enter asks at once. A search the text has moved past is cancelled.

- Results are grouped by kind, the groups in the order of their first result. The arrow keys move through them, Enter takes one, and Escape closes the list or, with the list closed, clears the field.
- Choosing a result moves the map to it, to the middle of its box where it has one, and opens a record's or a finding's page. A record's `ref` must read as a record id before it becomes an address.
- Enter before choosing takes the first result only when it is a grid reference, coordinates, a finding's id or a place named exactly what was typed (`takesOnEnter`). Otherwise it opens the list.
- The list grows to the foot of the uncovered map and scrolls, with a shade at the end it can scroll towards. "Try again", after a failure the server didn't refuse, and the last option, which opens the record search with the same words, stay at its foot. Under them are the name and licence of each source the results came from.
- A button beside the field opens `/elsewhere` for the middle of the uncovered map.

Both search fields stop at `/meta`'s `limits.records.query_max_chars`, the backend's `MAX_QUERY_CHARS` (200), and a search the server refuses with 422 is answered with no retry. A server that doesn't give it leaves the fields with no limit, and the address's `q` uncut (`queryMaxChars` in `search/api.ts`).

## Live sources in the browser

Live sources are asked by the browser in `features/records/live/` ([Decision 0007](decisions/0007-the-record-index-stores-only-what-licences-allow.md)). Each starts off in every page load. The catalogue is fetched from `GET /context/live-sources` once someone opens the Layers panel's "Live sources" section or a source is on.

An entry is offered when the server marks it `shown` with a `credit` and a `link_template`, its pattern takes a box or a point, its address is https on another site than OpenAntiquity's, and this browser has a reader for its `answer_format`: `geojson`, `ads_search` or `mediawiki_query` (`liveSourceFrom` in `catalogue.ts`). An entry that asks for a single record id isn't offered.

Once a source is on and the map has held still for 600 ms at its `min_zoom` or closer, the source is asked once for that view (`useLiveRecords.ts`). The request sets its `limit_param` to one more than the map draws and no more than `max_limit`, goes straight from the browser with no cookies, and is cancelled if the view changes first. It has 12 s to send its whole answer and at most 5 MB, read as it arrives whether or not it states a length (`client.ts`). Nothing is retried. A source that fails, or whose answer can't be read, is turned off and says why. An answer for one area is used again for 5 minutes.

Each answer is read by the reader for its format (`parse.ts`). A record's name and id come only from the catalogue's `name_field` and `id_field`, never guessed. Those and the credit fields are dotted paths, in which a part that is a number indexes a list. An answer that doesn't fit its reader is unreadable. At most 200 records per source are kept (`MAX_LIVE_RECORDS`), and a source that sent more, or said it held more back, such as ArcGIS's `exceededTransferLimit` or the ADS `total`, is reported as cut short. Names are plain text, cut to 160 characters, and links survive only as http or https addresses.

Live records are drawn as hollow squares and never sent to OpenAntiquity's server. The source's row in the Layers panel lists up to 30 of them with their links. A source on shows the server's `credit` and `licence_label`, never the research's `attribution` and `licence`, where its `credit_placement` says: once for the source when it is `layer`, and beside each listed record when it is `record`, which the interface also takes a missing placement to mean. The source's line says that each record links to its page at the publisher, named as a link to its `homepage` where there is one. Where the terms ask for a credit or licence from each record, each listed record shows it, read from `preferred_credit_field` when the record has it, otherwise `credit_field`, and `licence_field`, as plain text with any HTML taken out.

## Credits on the map

When the main map comes to rest it reports which stored sources its record layers are drawing (`useRecordsOnScreen` in `onScreen.ts`), and the map's credits name only those, each by its short `credit` (`visibleAttributions` in `map/style.ts`). Until it has reported, every enabled source is credited. The credit of each live source with records on the map is added (`useAttributions` in `map/attribution.tsx`). The terms in full, `licence` and `attribution`, are for the about page's list of sources, described in [Interface](interface.md).

## Tests

The backend's tests are in `backend/tests/records/`: the service and routes, tiles, the search box, name ranking, the context catalogues, suggestions and the scheduled monuments, with `bench_record_tiles.py` for timing tiles. `backend/tests/test_credits.py` fails for a declared source with no entry in `CREDITS`. The interface's unit tests are `features/records/records.test.tsx`, `logic.test.ts` and `live/live.test.ts`, and `features/search/SearchBox.test.tsx` and `api.test.ts`. The browser suites are `frontend/e2e/records.spec.ts` and `credits.spec.ts`, the about page's credits in `e2e/reference.spec.ts`, and `frontend/e2e-full/records.spec.ts` against the real API. How each suite runs is in [Testing](testing.md).

## Constraints

- A live source's answer is never sent to or through OpenAntiquity's server, and nothing from it can be searched, counted or joined in the database.
- A host the interface asks for live records must be a shown entry of `data/live_sources.json`, or the Content-Security-Policy refuses the request.
- A text search ranks at most 2,200 candidates from each index and pages to an offset of 2,000. It is cancelled after 2 s.
- A query is cut to 200 characters, 8 words and 40 characters a word.
- Records near a point reach 20 km at most and return at most 200.
- A records tile carries at most 5,000 records. A busier tile carries counts.
- A live source gives at most 200 records per view, within 12 s and 5 MB.
- The interface holds copies of numbers no route serves: the zoom from which records are drawn one by one (12), the precision from which a record is a square (1000 m) and a live source's default lowest zoom (13).

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Sources, records, cell counts, places and admin areas | `backend/src/fieldclub/models/records.py` |
| Credit lines and short licence names | `backend/src/fieldclub/credits.py` |
| Search, records near a point, a record, linked findings, sources, suggestions | `backend/src/fieldclub/services/records.py`, `api/records.py` |
| Record tiles | `backend/src/fieldclub/services/record_tiles.py`, `api/record_tiles.py` |
| The search box's answers and name ranking | `backend/src/fieldclub/services/search.py`, `services/name_rank.py`, `api/geo_search.py` |
| Where a point is | `backend/src/fieldclub/services/geo.py` |
| Live sources and links at a point | `backend/src/fieldclub/services/context.py`, `data/`, `api/context.py` |
| Records on the map, filters and credits | `frontend/src/features/records/useRecordsOnMap.ts`, `filters.ts`, `onScreen.ts`, `RecordLayerControls.tsx` |
| A record's page, the record search, open elsewhere | `frontend/src/features/records/RecordPage.tsx`, `RecordSearchPanel.tsx`, `OpenElsewherePanel.tsx` |
| The search box | `frontend/src/features/search/` |
| Live sources in the browser | `frontend/src/features/records/live/` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| A list entry's words on a record, in [Decision 0067](decisions/0067-a-list-entry-s-words-are-stored-once-keyed-on-its-number-from-the-extract-historic-england-sent.md), proposed | A record from the National Heritage List has no description, address, monument type or period. Historic England sent them as an extract on 2026-12-22 without stating its terms, and nothing is built or loaded | [Plan: a list entry's own words](../plans/a-list-entry-s-own-words.md) |
| Dates on a record's page | Written in the browser's own time zone, so a date can differ by a day between readers | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| The zoom of single records and the precision of a square | `/meta`'s `limits.records` serves `FEATURES_FROM_ZOOM` and `SQUARE_PRECISION_M`, and the interface still holds `RECORD_FEATURES_FROM_ZOOM` and `SQUARE_PRECISION_M` as copies until the deploy after | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| A new live-source host | Must be added to `data/live_sources.json` and shown before the interface can ask it, because the Content-Security-Policy is built from it | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| Withheld live sources, against [Decision 0007](decisions/0007-the-record-index-stores-only-what-licences-allow.md) | The Archaeology Data Service catalogue, the nine Know Your Place services and the Exmoor and Aberdeenshire HERs are in the catalogue with `shown: false`, so not offered | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| Deep links by record id, against Decision 0007 | Heritage Gateway, the Portable Antiquities Scheme, trove.scot's places and the other id templates are in `deep_links.json`, and no route fills them in | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| A GB1900 record's address in a download | A GeoJSON feature carries the stored `url`, empty for GB1900, where the JSON answers carry the old-map viewer's address | [Plan: interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0004 — Field Club is non-commercial](decisions/0004-field-club-is-non-commercial.md)
- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0007 — The record index stores only what licences allow](decisions/0007-the-record-index-stores-only-what-licences-allow.md)
- [Decision 0008 — Second looks are blind](decisions/0008-second-looks-are-blind.md)
- [Decision 0011 — The Wikidata cross-walk is stored but kept off the map](decisions/0011-the-wikidata-cross-walk-is-stored-but-kept-off-the-map.md)
- [Decision 0036 — The map puts findings first, and record counts are a choice](decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md)
- [Decision 0047 — The build contract's choices that no other record explains are kept as one record, a point for each](decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), points 18 and 29 to 31
- [Decision 0067 — A list entry's words are stored once, keyed on its number, from the extract Historic England sent](decisions/0067-a-list-entry-s-words-are-stored-once-keyed-on-its-number-from-the-extract-historic-england-sent.md), proposed
