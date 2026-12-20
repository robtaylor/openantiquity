# Terrain

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

Terrain is OpenAntiquity's own drawing of the ground: England's 1 m LIDAR elevation, held in a mirror of cloud-optimised GeoTIFFs, rendered on the server into archaeological visualisations and Terrarium elevation tiles, and read for point heights, height profiles and a coverage layer ([Decision 0049](decisions/0049-terrain-tiles-are-rendered-from-raw-elevation-and-the-map-opens-on-multi-direction-shade.md)). The backend's code is `backend/src/fieldclub/terrain/`, with the routes in `api/tiles.py`, `api/terrain.py` and `api/geo_point.py`, and the terrain views of the layer catalogue in `layers.py`. The sources themselves are catalogued in [LIDAR sources](../sources/lidar.md) and [England LIDAR bulk supply](../sources/lidar-england-bulk-supply.md). [Map](map.md) holds how the map draws terrain, its notices and its terrain tools, the height profile panel among them. The full route list, the error envelope and the rate limiter are in [API](api.md). Where the mirror is hosted is in [infra/README.md](../../infra/README.md).

## The catalogue

`terrain/catalogue.py` lists every 5 km tile of England's 2022 composite DTM in Defra's bulk supply: 5,877 tiles, each with the size in bytes of its source GeoTIFF, packaged as `terrain/data/england-dtm-2022.tsv`. `england_catalogue()` asserts the count. A tile is named by its 10 km square and quadrant: `SU16nw` covers eastings 410000 to 415000 and northings 165000 to 170000. `normalise_name` turns `su16NW` into `SU16nw` and refuses anything else with `invalid_tile_name`.

The catalogue's edition is `england-dtm-2022` (`ENGLAND_EDITION`), and it is part of every cache key. A tile that isn't in the catalogue has no data, so nothing is ever fetched for it and no network call is made to learn that. `Catalogue.covering(bounds)` gives the listed tiles a British National Grid box touches.

## The mirror

Elevation is read only from the mirror (`terrain/mirror.py`, Decision 0049 point 4). It is a folder of `<tile>.tif` files: a local directory in development, or `s3://bucket/prefix`, which GDAL reads through `/vsis3/`. Each file is a COG made by `cog.to_cog`:

- 512-pixel blocks (`BLOCK_SIZE`);
- LERC_ZSTD with a maximum error of 1 cm (`MAX_Z_ERROR_M = 0.01`), or lossless ZSTD with predictor 3 where the installed GDAL can't write LERC (`lerc_supported`);
- three internal overviews at 2, 4 and 8 m, averaged, each a whole number of pixels so neighbouring tiles' overviews share one grid.

`COG_FORMAT = "c1"` names the encoding. The mirror's edition is the catalogue's edition and the format, `england-dtm-2022.c1` (`Mirror.edition`). A conversion is written to a temporary file, read back by `check_cog`, compared with the source's grid, and only then renamed into place.

The mirror only adds files and never replaces one. `MirrorStore.publish` uploads with `replace=False`, which in a bucket is a single PUT sent with `If-None-Match: *`, followed by a check that the stored size is the size sent. Another server that published the same tile first has done the job.

### Adding a tile

`Mirror.ensure(name)` returns the path GDAL should open, adding the tile first when it is missing:

1. A name not in the catalogue answers None.
2. A tile the mirror holds answers its path. Tiles once seen are remembered in the process. No code removes a mirror file.
3. A tile that failed lately is refused at once with `elevation_unavailable`, unless `retry_failed=True`, which `fieldclub-terrain mirror` passes. The failures it remembers are in the table below.
4. A mirror with no fetchers adds nothing: it raises `elevation_unavailable` before any lock is written.
5. Otherwise the tile is added under three locks: a `threading.Lock` per tile in the process, an `fcntl` file lock at `<work dir>/locks/<tile>.lock` across processes, and, for a mirror in a bucket, an `ObjectLock` at `locks/<tile>.lock` in the bucket across machines. Whoever held the lock first may have added the tile, so it is looked for again.

Adding tries each fetcher in order. `LocalSourceFetcher` takes `<tile>_DTM_1m.tif` from `FIELDCLUB_TERRAIN_SOURCE_DIR` when its size matches the catalogue's. `SftpFetcher` downloads it from Defra's bulk supply. Downloads in one process are limited to `FIELDCLUB_TERRAIN_FETCH_CONCURRENCY` at once. The source is converted to `<work dir>/<tile>.cog.tif`, published, and any failure record for the tile is deleted. A downloaded source is deleted afterwards.

A source GDAL can't read (`cog.UNREADABLE_ERRORS`) is set aside and the next fetcher is tried: a local file is renamed with `.unreadable` added, and a download is deleted. The mirror remembers two kinds of failure:

| Failure | Raised as | Not fetched again for | Remembered where |
|---|---|---|---|
| Every copy found was unreadable | `SourceUnreadableError`, 500 `data_integrity_error` | 6 hours (`UNREADABLE_RETRY_S`) | In the process, and as `failed/<tile>.json` in the mirror's folder, so every server sharing it waits too |
| The download failed | `FetchFailedError`, 502 `elevation_fetch_failed` | 5 minutes (`FETCH_RETRY_S`) | In the process only |

While a failure is remembered, `ensure` and `Mirror.refuse_if_failed` raise 503 `elevation_unavailable`, marked expected, with no `Retry-After`. A refused login or a wrong host key is neither: the fetcher pauses instead (see the next section).

### The bulk supply

`terrain/sftp.py` reads Defra's SFTP bulk supply, from `composite/2022/GeoTiffs/1m/DTM` (`catalogue.REMOTE_DIR`). The server's habits are described in [England LIDAR bulk supply](../sources/lidar-england-bulk-supply.md). The code:

- reads each file in windows of 8 MiB (`WINDOW_BYTES`), reopening the file handle for each, in requests of 32 KiB;
- writes to `<name>.part` and resumes from what that holds, renaming it into place only when its size matches both the server's and the catalogue's;
- gives up a read or a connection attempt after 60 s of silence (`READ_TIMEOUT`), and sends a keepalive every 30 s;
- after a failed attempt waits 2 s, doubling up to 60 s, and gives up after 5 failures in a row with no bytes gained (`MAX_FAILURES`);
- pins the host key from `DEFRA_SFTP_KNOWN_HOSTS`, refusing any host whose key isn't in it;
- keeps sessions open between tiles in a `SessionPool`, at most `FIELDCLUB_TERRAIN_FETCH_CONCURRENCY` idle.

No log line or error names the host, the port or the credentials, and no error chains the transport's exception.

`defra_connector` raises 503 `elevation_credentials_missing` before any connection when `DEFRA_SFTP_HOST`, `DEFRA_SFTP_USER` or `DEFRA_SFTP_PASSWORD` isn't set, and 500 `config_error` when the pinned host key file doesn't exist. A refused login or a host key that isn't the pinned one raises 503 `elevation_supply_refused` (`SupplyRefusedError`). `SftpFetcher` then fails every fetch at once with the same error for 15 minutes (`REFUSAL_PAUSE`), so no tile sends Defra a login attempt of its own.

### Folders in a bucket

`terrain/blobs.py` gives the mirror and the overview one `Folder` interface over a local directory (`LocalFolder`) or a bucket prefix (`S3Folder`). A bucket is reached through the S3 interface with the credentials the settings require; the storage settings are in [Layout and conventions](layout-and-conventions.md).

- `create` writes only if nothing is there (`If-None-Match: *`). `replace_if` and `delete_if` send `If-Match` with the ETag `stat` gave. A 412 is a refusal, and so is a 409, which S3 answers while another conditional write to the object is under way.
- A 404 means "no object" only when its code is `NoSuchKey` (`storage.s3_refusal`). A missing bucket or a refused key is an error, so a misnamed bucket fails at its first read and isn't taken for an empty folder (`NoSuchBucket`).
- `ObjectLock` is the lock for a bucket. Whoever creates `locks/<tile>.lock` holds it, and a heartbeat thread rewrites it every quarter of `FIELDCLUB_TERRAIN_LOCK_STALE_S` (90 s by default). Every write carries a random value, so its ETag is new each time. A refused rewrite is tried again while the lock still names its holder, so only another owner, or none, ends a heartbeat. A waiter polls from 0.5 s, doubling up to 5 s. A lock not rewritten for `FIELDCLUB_TERRAIN_LOCK_STALE_S` is removed by its ETag, so a take-over can only remove the very lock it saw stale, and the waiters race to create it again. A waiter that has waited `FIELDCLUB_TERRAIN_LOCK_WAIT_S` (120 s) raises 503 `elevation_busy` (`LockTimeoutError`).

`configure_gdal_for_s3` gives GDAL the endpoint from `AWS_ENDPOINT_URL_S3`: its host as `AWS_S3_ENDPOINT`, `AWS_HTTPS` as the address says, and `AWS_VIRTUAL_HOSTING=FALSE`, none of them a secret. It writes them into the process's environment, where GDAL finds them on every thread. The API's lifespan (`main._lifespan`) and `terrain.cli.main` call it before starting any thread, and every `S3Folder` calls it again ([Decision 0027](decisions/0027-the-web-app-never-fetches-elevation-and-a-deploy-checks-the-mirror-first.md)).

## The national overview

Zooms below 13 read one national COG at 8 m instead of the 1 m tiles (`terrain/national.py`, `terrain/overview.py`, [Decision 0012](decisions/0012-the-national-overview-is-built-from-our-own-mirror.md)).

**Building.** `fieldclub-terrain national build` runs `national.Builder`:

1. The tiles the mirror holds are grouped into 50 km chunks (`CHUNK_M`).
2. A chunk file at `<work dir>/national/chunks/<col>-<row>.tif` that lacks some of its tiles is read back, the missing tiles' 8 m pixels are pasted in with the same windowed read the mirror's readers use (`sources.paste`), and it is written to a new file and renamed into place. Chunks are lossless ZSTD and record their tiles and edition in the tags `FIELDCLUB_TILES` and `FIELDCLUB_EDITION`. A chunk of another edition is started again.
3. A VRT lays the chunks on a grid whose edges are multiples of 512 m (`ALIGN_M`) from the British National Grid origin, and it is written as one COG with six overviews, 16 to 512 m, leaving blocks with no data unwritten (`SPARSE_OK`).
4. The COG is uploaded as `england-<build>.tif`, where `<build>` is a hash of the format, the mirror's edition and the tiles it holds (`build_id`), and `national.json` is replaced to name it.
5. Build files other than the new one and the one it replaced are removed. Only names `filename_for` makes are ever removed.

So a build reads only tiles no chunk holds yet, and an interrupted build resumes at the next unfinished chunk. A build of the same tiles as the current one reports it is up to date and writes nothing. An empty mirror raises 500 `overview_nothing_to_build`. One build runs at a time per work directory, by a file lock that answers 409 `overview_build_running`, and per bucket, by the lock object `locks/build.lock`. Each build starts by removing the staged files a killed build left. All of England needs about 8 GB of local disk: 4.2 GB of chunks, kept between builds, and the 3.5 GB COG staged before upload.

**Reading.** `Overview.snapshot()` reads `national.json` at most once a minute (`REFRESH_S = 60`) and hands out one `OverviewSnapshot` per build. A manifest that can't be read keeps the build already in use. A map tile takes one snapshot for everything it does, so its pixels, its cache key and its URL token name the same build. The snapshot's edition is `<mirror edition>.n1-<build>`, or `...n1-none` before any build (`overview_edition`).

A low-zoom read is cacheable when the build holds every 5 km tile it touches, with the sampler's margin. Where it touches tiles the build doesn't hold, the mirror's tiles mirrored since the build, and the mirrored tiles beside them, are read at the overview's levels and drawn over it, uncached. Past 64 such tiles in view (`MAX_FALLBACK_TILES`) the mirror isn't read, and those tiles draw after the next build. A read that touches a tile neither holds is uncacheable too. Low zooms never fetch.

`Overview.mirrored()` lists the mirror at most once a minute, whether or not the listing succeeds, and keeps the last good listing. It is None until a listing has succeeded.

## Reading elevation onto a map grid

`terrain/sources.py` reads elevation onto any Web Mercator window through `CogMosaicSource`, which implements the `ElevationSource` interface: `read(bounds, width, height)` returns float32 metres with NaN for no data, and `cacheable_for(...)` says whether that read can change under its edition. `CogMosaicSource.grid` opens its files with `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`, so GDAL opens each by its name alone. Left to itself it first lists the file's folder, which for a mirror in a bucket is thousands of files, and looks there for files kept beside the one asked for. A mirror and a national folder hold none. The option covers these reads alone: a command that reads a source file as Defra supplied it still sees the files beside it.

- Each output pixel's centre is projected to the British National Grid. From zoom 10 up (`LATTICE_MINZOOM`) the projection is worked out on a lattice every 16 global pixels and interpolated.
- The elevation there is a cubic B-spline over the 4 by 4 cells round it. A pixel with any no-data cell among the 16 is NaN. A pixel's value depends on its global index alone, so neighbouring tiles agree on the pixels they share.
- Only pixels inside `ENGLAND_WGS84 = (-7.0, 49.8, 2.1, 55.9)` are projected. Everything outside is no data and reads no file.
- The level read is the coarsest of 1, 2, 4, 8, 40, 200 and 1,000 m (`MIRROR_RESOLUTIONS`) no coarser than the zoom's nominal ground resolution, and no finer than the files. Each divides 5 km, so tiles never share a cell.
- A window whose projected box is more than 1.5 times its Web Mercator size, or a fetching read that would touch more than 9 tiles (`MAX_FETCHED_TILES`), raises 500 `elevation_read_too_large`. Neither happens for a real tile or profile, so either is a bug.

`mirror_source(mirror, ...)` builds the 1 m source in three forms. With a `Prefetcher`, as the API has, a read starts adding what is missing in the background and raises `elevation_preparing`. With `fetch` and no prefetcher, as the commands have, it adds what is missing first, several tiles side by side. With `fetch=False`, as point heights use, tiles not yet mirrored read as no data and the source isn't cacheable.

## Styles and rendering

### Visualisations

`terrain/visualise.py` holds pure numpy reimplementations of the Relief Visualization Toolbox's algorithms and presets: `hillshade`, `multi_hillshade`, `slope`, `local_relief`, `sky_view_and_openness`, the blends `blend_multiply`, `blend_overlay` and `blend_luminosity`, `vat` with the `VAT_GENERAL` and `VAT_FLAT` presets, and `combined_vat`. Each takes elevation in metres and the ground resolution per row, and returns an array of the input's shape. Stretches are fixed and linear and never depend on a tile's own values, so neighbouring tiles match (Decision 0049 point 3).

`terrain/styles.py` defines the served styles. Kernel radii are in ground metres and become pixels per zoom at the reference latitude of 52.5° N (`grid.nominal_ground_resolution`), with a floor in pixels.

| Style id | Version | What it draws | Radius | Stretch |
|---|---|---|---|---|
| `composite` | 2 | Combined VAT: VAT general and VAT flat, half each | 10 m, at least 5 px; and 20 m, at least 10 px, ignoring the nearest 40% | The presets' |
| `local_relief` | 2 | Simple local relief model | 10 m, 3 to 50 px | ±2 m at 10 m, widened in proportion to the radius used |
| `sky_view` | 2 | Sky-view factor | 10 m, at least 5 px | 0.7 to 1.0 |
| `multi_shade` | 1 | Hillshade lit from 315°, 22.5° and 90° in red, green and blue, at 35° | None | 0 to 1 |
| `slope` | 2 | Slope, inverted so steep ground is dark | None | 0 to 25° |
| `openness` | 3 | Positive openness | 10 m, at least 5 px | 85 to 93° |

`DEFAULT_STYLE = "multi_shade"` is the view the map opens on and the one `fieldclub-terrain warm` renders unless told otherwise. A style's buffer is its largest radius in pixels plus one, and the elevation buffer at a zoom is the largest of all the styles' (`elevation_buffer`).

### Drawing a tile

`terrain/render.py`'s `TileRenderer` draws 512-pixel tiles at zooms 7 to 16 (`MINZOOM`, `MAXZOOM`). From zoom 13 (`FINE_MINZOOM`) the source is the 1 m mirror, with the overview as the Terrarium tile's fill. Below 13 it is the overview (`Terrain.select`). One `Selection` is chosen per request.

A tile's elevation is read once, with the elevation buffer round it, and cached in `Storage` under `elevation/e2/<edition>/b<buffer>/<z>/<x>/<y>.npy.z`, a zlib-compressed numpy array, or the marker `empty` when it has no data. Every style and the Terrarium tile are made from that one array, so switching style never reads the mirror again. Rendered PNGs are cached under `lidar/<style>/v<version>/e2/<edition>/<z>/<x>/<y>.png` and `dem/v2/e2/<edition>/<z>/<x>/<y>.png`, the DEM key naming the fill's edition too when the fill drew part of it. A cache entry never expires in the code. Nothing is cached when the read raises, or when the selection isn't cacheable.

The API answers a tile before it caches it. Its `Terrain` gives the renderer a `CacheWrites` (`terrain/workers.py`), which makes each write of an elevation array or a PNG on a thread of its own, with as many of them as there are tile threads. At most 64 more wait, and past that the tile's own thread makes the write, which bounds the memory the waiting ones hold. A write that fails is logged whichever thread makes it, and the tile is drawn again when it is next asked for. So for a moment after a tile is answered, another request for it, or for another style of it, draws from the mirror again. The commands' `Terrain` has no `CacheWrites`: a tile `warm` draws is in the cache before the next is drawn.

The elevation array is made read-only once it is read, since it may be packed for the cache while the tile is drawn from it. The cache is the `tiles` namespace of `Storage` (`storage.get_storage("tiles")`); its backends are described in [Layout and conventions](layout-and-conventions.md).

- **A style tile** with no data at all is a fully transparent PNG. Otherwise it is greyscale or RGB, with an alpha channel only where some pixels have no data.
- **A Terrarium tile** is opaque everywhere, as MapLibre expects, in steps of 1/256 m. A no-data pixel within the buffer's width of data takes the height of the nearest pixel with data (`fill_near_gaps`), so a gap up to twice the buffer wide is filled. Further out it takes the national overview's height, and where nothing has one, 0 m (`NODATA_ELEVATION_M`). Sea level is right for the sea and wrong elsewhere: it makes a step at the Welsh and Scottish borders, and the 2022 composite has no tiles over 351 km² of the North York Moors (SE89 and SE99sw), so the DEM draws a pit there with cliffs at its edge. The styles draw such gaps transparent.

### Versions and URL tokens

Each tile URL in the API's [`GET /meta`](api.md#the-meta-document) carries `?v=`, made by `render.tile_version(kind, editions)`: a hash of the style id and its version, `ELEVATION_FORMAT = "e2"`, the mirror's edition and the overview's edition. A Terrarium tile's token uses `dem` and `DEM_VERSION = "2"` in place of the style. The token changes whenever a tile of that kind could change: a style's parameters, the way elevation is read, the catalogue, the mirror's encoding, or a rebuilt overview. A rebuild changes the token of every terrain tile, zoom 13 and up included, while the server-side keys of high-zoom style tiles stay valid. `tests/terrain/test_versions.py` fingerprints each style's pixels and the elevation read, and fails when pixels change without a version.

`Terrain.url_versions()` reads the editions once for `/meta`. When the overview's manifest can't be read, it gives the tokens of no build (`default_editions`), so `/meta` still answers and no URL it offers is sent as immutable.

## Tile routes

`GET /tiles/lidar/{style}/{z}/{x}/{y}.png` and `GET /tiles/dem/{z}/{x}/{y}.png` (`api/tiles.py`) are mounted at the root, outside the OpenAPI schema. The interface takes their addresses from `/meta`.

### Answers and caching

Every tile carries a strong ETag, a hash of its bytes (`deps.body_etag`), and answers an `If-None-Match` that names it with an empty 304 repeating the ETag and the cache policy (`deps.not_modified`, which the coverage route uses too).

Every tile also carries `Server-Timing`, which says where its time went, in milliseconds and in the order taken (`render.Steps`, `tiles.server_timing`). `wait` is the time the tile waited for a tile thread, and then for the event loop to take the answer back. Then come the steps of making it, and last `other`, what its thread spent outside every step:

| Step | What it times |
|---|---|
| `select` | Choosing the sources, and whether the tile may be cached. Once a minute this reads the overview's manifest from its folder, and the tiles drawn at that moment wait for it |
| `cache` | Looking for the finished tile in the cache |
| `elev-cache` | Looking for the tile's elevation in the cache |
| `elev-decode` | Unpacking the elevation the cache held |
| `read` | Reading the elevation from the mirror or the overview |
| `elev-store` | Packing the elevation and caching it. On the API, handing that on to be done after the answer |
| `draw` | Drawing the style |
| `fill` | Filling a height tile's near gaps |
| `fill-cache`, `fill-read` | For a height tile that takes the overview's heights: looking for the tile keyed with the overview's edition, and reading the overview |
| `encode` | Making the PNG |
| `store` | Caching the PNG. On the API, handing that on |

A step that wasn't taken isn't named, so a tile served from the cache names `wait`, `select`, `cache` and `other` alone.

| The tile | `Cache-Control` |
|---|---|
| Cacheable, asked for with the token of the editions it was drawn from | `public, max-age=31536000, immutable` |
| Cacheable, asked for without a token or with another | `public, max-age=3600` |
| Not cacheable: a low-zoom tile, or a DEM tile's overview fill, over tiles the build doesn't hold | `no-cache` |

### Refusals

Each refusal is in the error envelope that [API](api.md) describes. Errors carry no cache policy of their own, so the API sends them `private, no-cache`.

| Status and code | When | `Retry-After` |
|---|---|---|
| 404 `unknown_style` | The style id isn't in `STYLES` | |
| 404 `zoom_out_of_range` | `z` is outside 7 to 16 | |
| 404 `tile_not_found` | `x` or `y` isn't on the zoom's grid | |
| 422 `validation_error` | `z`, `x` or `y` isn't a whole number | |
| 429 `rate_limited` | The address has asked for more than 2,400 terrain tiles in a minute, lidar and DEM counted together and keyed on the address alone (`TILES_PER_MINUTE`) | Yes |
| 503 `tiles_busy` | The tile workers and their queue are full | 1 s |
| 503 `elevation_preparing` | From zoom 13, a 5 km tile the tile needs isn't mirrored, and it has been started in the background. `details.tiles` names the missing tiles | 20 s (`PREPARING_RETRY_S`) |
| 502 `elevation_fetch_failed` | That tile's background download failed in the last minute | The seconds left of that minute |
| 503 `elevation_supply_refused` | The supply refused the login or showed the wrong host key in the last minute | The same |
| 503 `elevation_credentials_missing` | The supply's credentials aren't set and no source file on disk has the tile. Answered at once, and nothing is started (`Mirror.refuse_if_not_set_up`) | |
| 503 `elevation_busy` | On a bucket mirror, the background attempt waited longer than `FIELDCLUB_TERRAIN_LOCK_WAIT_S` for another server's fetch in the last minute | The same |
| 503 `elevation_unavailable` | The background attempt failed some other way in the last minute, or this server adds nothing; or, past that minute, the mirror still remembers the tile's failure | The seconds left of the minute; none from the mirror's own memory |
| 500 `data_integrity_error` | Every copy of the tile was unreadable, in the last minute. For six hours after, `elevation_unavailable` | The seconds left of the minute |
| 500 `config_error` | The pinned host key file is missing, in the last minute | The same |
| 500 `elevation_read_too_large` | A read would touch more than 9 tiles. A bug | |

A tile that touches several 5 km tiles is refused whole while any of them is missing.

Each refusal of a map tile also carries `error.note`, a sentence for the person looking at the map, in the words of `TILE_NOTES` (`terrain/refusals.py`): one for `tiles_busy`, `rate_limited`, `elevation_unavailable`, `elevation_preparing`, `elevation_fetch_failed`, the same two sentences for `elevation_credentials_missing` and `elevation_supply_refused`, and for `elevation_busy` the sentence `elevation_unavailable` has, from the same constant, since a person can't tell a lock another process holds from an area that can't be read just now. A profile's refusals carry the words of `PROFILE_NOTES`, a profile's own, since a tile's words speak of the terrain here: for `rate_limited`, `elevation_unavailable`, `elevation_preparing` and `elevation_fetch_failed`, for `elevation_busy` the sentence `elevation_unavailable` has, and one sentence shared by `elevation_credentials_missing` and `elevation_supply_refused`. A profile refused for `data_integrity_error` or `config_error`, faults of the server's own, has no note, nor has a map tile refused with a code `TILE_NOTES` doesn't list. `invalid_profile` names what to change in its message. The profile panel shows the note before the message, which is for a developer. After `rate_limited`, `elevation_unavailable`, `elevation_busy` or `elevation_preparing` with a wait of 30 s or less it says the note and that it is asking again, and asks once more. After one of those four with a longer wait or none, it says the note, "Try again in a moment." and offers "Try again". After any other refusal it offers "Try again" too, except for a supply that isn't set up and for a line that can't be profiled (400, "That line can't be profiled") ([Map](map.md)). `LockTimeoutError` carries no `Retry-After` of its own. In the API it is raised only in the prefetcher's background attempt, so a route meets `elevation_busy` as the prefetcher's replay of that remembered failure, whose `Retry-After` is the seconds left of its minute: a profile is asked again on its own only when that is 30 s or less. Raised directly, as the commands meet it, it names no wait. The notes are added by the `noting` dependency listed first on the tile router and on the profile route, so the rate limit's refusal gets one too. The interface shows `note` whole, in bold, as the lead of the map's notice, and adds only its own words about asking again ("Asking again in a moment." or "Those parts are blank for now."), except for a supply that isn't set up, which gets nothing after its note. It holds no words for a refusal itself: with no note it says nothing.

### Never waiting

No request waits for a tile to be added to the mirror ([Decision 0016](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md)). `Prefetcher.request(names)` (`terrain/prefetch.py`) does three things for each named tile the mirror lacks:

1. raises the failure of the tile's last background attempt, while it is remembered: for 60 s (`FAILURE_MEMORY_S`), as a copy of the same class, code and status, marked expected, with a `Retry-After` of the seconds left;
2. asks the mirror's own longer memory of failures (`Mirror.refuse_if_failed`), which other servers sharing a bucket write too;
3. starts adding the tile on a pool of `FIELDCLUB_TERRAIN_FETCH_CONCURRENCY` threads of its own, unless it is already being added.

A tile refused by any of these, or by `Mirror.refuse_if_not_set_up` ([A backend without the supply's login](#a-backend-without-the-supplys-login)), starts nothing, but the request goes on to start the other tiles before it raises the first refusal. Otherwise it returns the tiles still missing, and the read raises `elevation_preparing` naming them. A background attempt that raises something other than an `AppError` is remembered as `elevation_unavailable`. A background failure that is an `AppError` is logged as a warning when it happens, and any other at ERROR with its traceback. Answering it again is logged at INFO without a traceback, as every expected 5xx is.

`Terrain.close()` stops the prefetcher's pool. On shutdown the API's lifespan calls `terrain.service.close_terrain()`, which cancels queued fetches and tile draws. A fetch already running isn't waited for, and the next request for its tile starts it again.

### Tile workers

The tile endpoints are `async` and hand each tile to `TileWorkers` (`terrain/workers.py`), so a tile never runs on the thread pool the rest of the API shares. At most `FIELDCLUB_TERRAIN_RENDER_WORKERS` tiles are drawn at once, on the pool's own threads, and at most `FIELDCLUB_TERRAIN_RENDER_QUEUE` more wait their turn. Past that a tile is answered 503 `tiles_busy` at once. On Fly there are 12 threads and a queue of 8: a cold tile spends its time waiting for the bucket and not on a core, so a small screen of them is drawn at once. Each draw runs in a copy of the request's context, so what it logs carries the request's id. `tests/terrain/test_preparing.py` fills the workers and their queue with stuck tiles and gets `/meta` answered at once.

The map asks again after a `Retry-After`, and draws a tile refused with `elevation_supply_refused` or `elevation_credentials_missing` blank without asking again. That client is described in [Map](map.md).

## Where the API adds nothing

`build_terrain` gives the API a `Prefetcher` and a mirror with fetchers, unless `FIELDCLUB_TERRAIN_API_FETCH` is false, when the mirror has no fetchers and writes nothing to its folder, locks included. The commands always fetch, in the foreground. The web app on Fly runs with it false and holds no supply login (Decision 0027, `fly.toml`).

On such a server a map tile or profile that needs a missing tile is answered `elevation_preparing` the first time, because the prefetcher starts an attempt. The attempt fails at once with `elevation_unavailable`, logged as a warning, and the tile is then answered 503 `elevation_unavailable` for the rest of the minute. After the minute the cycle starts again.

Such a server lists the mirror when it starts, on a thread of its own so a slow bucket can't hold it up (`main._look_at_the_mirror`). Whenever a listing finds the catalogue tiles it lacks have changed, it logs an error naming up to 20 of them, and "The mirror holds every tile again" when none are missing (`Overview._say_what_is_lacking`). It never refuses to start over them.

### A backend without the supply's login

A backend with `FIELDCLUB_TERRAIN_API_FETCH` true and no `DEFRA_SFTP_*` credentials draws what its mirror folder holds, and what it can convert from source files in `FIELDCLUB_TERRAIN_SOURCE_DIR`. For any other tile from zoom 13, every request is answered 503 `elevation_credentials_missing` at once, with no `Retry-After`, and nothing is started. Before it starts a background attempt, `Prefetcher.request` asks `Mirror.refuse_if_not_set_up`, which raises from `Mirror.missing_login`. That goes through the fetchers in order as a fetch would: a `LocalSourceFetcher` with no file of the tile's name is passed over, and `SftpFetcher.missing_login` builds the connector, which refuses a missing login before any connection, and returns its error. Until a login is set the connector is built on each ask, and with it the settings are read again, `.env` files included (`get_defra_sftp_settings`), so a login added there is seen without a restart. Any other fetcher, or a source file on disk, leaves the tile to be prepared as usual. Point heights over such tiles say `not_fetched`, as the map's notice for them says this copy of the site can't fetch more: `Terrain._missing_status` asks `Mirror.missing_login` too. A login the supply refused, or a fault of the set-up such as a missing host key file, is left for a fetch to report, and a point there still says `not_mirrored`.

The mirror and source folders sit under `var/`, which git ignores, so a fresh clone holds no tiles. A contributor without the supply's login sees every 1 m tile refused, and the map draws those tiles blank with the notice that this copy of the site can't fetch more ([Map](map.md)). Low-zoom style tiles are transparent, and low-zoom Terrarium tiles flat at 0 m, until an overview is built from tiles someone supplied.

## Point heights: `GET /geo/point`

`GET /api/v1/geo/point?lon=&lat=` (`api/geo_point.py`) answers what the map's status bar shows for the spot under the pointer:

| Field | Holds |
|---|---|
| `lon`, `lat` | As asked |
| `grid_ref` | Such as `SU 1025 6996`, or null off the British and Irish grids |
| `nation`, `county` | From the boundary tables (`services.geo.locate`), or null |
| `sources` | The boundary sources that gave the nation and county, for their attribution |
| `place` | The nearest settlement within 10 km, with its kind, distance to the metre and source, or null |
| `elevation` | Ground height in metres to the centimetre, or null |
| `elevation_status` | Where the height came from |
| `elevation_note` | Why the height isn't from the 1 m data, in a sentence (`terrain.service.HEIGHT_NOTES`), or null for `ready` |

`lon` must be within ±180 and `lat` within ±90, or the request is 422 `validation_error`. The route has no rate limit of its own.

The height comes from `Terrain.height_at`, which never fetches and never starts a fetch. It reads the 1 m mirror without fetching. Where that has no height, it reads the national overview at 8 m and says why the 1 m data didn't answer:

| `elevation_status` | Means | `elevation` |
|---|---|---|
| `ready` | The height is from the 1 m data | The 1 m height |
| `preparing` | A 1 m tile under the point isn't mirrored, and is being added in the background because a map tile or profile asked for it | The overview's, or null |
| `failed` | A 1 m tile under the point isn't mirrored, and its last background attempt's failure is remembered | The overview's, or null |
| `not_mirrored` | A 1 m tile under the point isn't mirrored, nothing has asked for it lately, and this server could add it | The overview's, or null |
| `not_fetched` | A 1 m tile under the point isn't mirrored, and this server can't add any that is missing (`Mirror.missing_login`): its mirror adds nothing (`Mirror.adds_tiles` is false, as with `FIELDCLUB_TERRAIN_API_FETCH` off), or only the supply has the tile and its login isn't set | The overview's, or null |
| `none` | Off the British National Grid, or no catalogue tile under the point is missing from the mirror | The overview's, or null |

The status bar shows `elevation_note` as the reason ([Map](map.md)).

## Height profiles: `POST /terrain/profile`

`POST /api/v1/terrain/profile` (`api/terrain.py`, `Terrain.profile`) gives ground heights at evenly spaced samples along a line.

```json
{"line": {"type": "LineString", "coordinates": [[-1.854, 51.428], [-1.850, 51.429]]}, "samples": 200}
```

The answer is `length_m`, `resolution_m` and `samples`, each with `distance_m`, `elevation`, `lon` and `lat`. `elevation` is metres above Ordnance Datum Newlyn to the centimetre, or null where there is no data. The line is measured on the British National Grid. It is read no finer than the spacing of its samples, at the coarsest of the mirror's levels no coarser than that, and `resolution_m` is the level actually read: 1, 2, 4, 8, 40, 200 or 1,000 m. A profile reads the 1 m mirror with the prefetcher, so it never waits for a tile either.

| Limit | Value | Constant | Refused with |
|---|---|---|---|
| Points in the line | 2 to 200 | `MAX_PROFILE_VERTICES` | 422 `validation_error` |
| Samples | 2 to 1,000, 200 by default | `MAX_PROFILE_SAMPLES` | 422 `validation_error` |
| Length | More than 0, at most 5 km | `MAX_PROFILE_M` | 400 `invalid_profile` |
| Every point on the British National Grid | | | 400 `invalid_profile` |
| Profiles a minute | 30 per member, or per address when signed out | `rate_limit("terrain_profile", 30, per_seconds=60)` | 429 `rate_limited` |

A profile across a tile that isn't mirrored is refused as a map tile is, with `elevation_preparing` and the remembered failures in the table under [Tile routes](#refusals). The route is a plain `def` and runs on the API's shared pool, not the tile workers, so it never answers `tiles_busy`. `/meta`'s `limits.profile` gives the points and samples caps, so the interface keeps no copy of them. `MAX_PROFILE_M` is not served: the interface doesn't use it.

## Coverage: `GET /terrain/coverage`

`GET /api/v1/terrain/coverage?bbox=` (`terrain/coverage.py`) is a GeoJSON FeatureCollection with the catalogue's `edition` and one square per 5 km tile that touches the box, or every tile without one (Decision 0049 point 7). Each feature's id is its tile name, and its properties are `tile`, `capture` (`2022 composite`), `resolution_m` (1), `years` and `mirrored`, whether the mirror holds it yet.

`years` are the years the surveys behind the tile were flown, oldest first, empty where the survey index has none. They come from `terrain/data/england-dtm-2022-years.tsv`, which `fieldclub-terrain years build` writes from the Environment Agency's survey index (`terrain/years.py`). A survey that spans several tiles counts for each it overlaps by more than 1,000 m² (`MIN_OVERLAP_M2`). Nothing is fetched when the route is asked.

The answer is `public, max-age=60` with an ETag made from the catalogue's edition, the years file's edition and the mirrored tiles (`coverage_edition`), and answers 304 to a matching `If-None-Match`. While the mirror has never been listed it is 503 `elevation_unavailable`.

## What `/meta` says about terrain

`/meta` (`api/meta.py`) carries the terrain views and two terrain facts, built from the terrain service:

- **The views.** `layers.py` makes one raster view per style in `LIDAR_STYLES`, with its title and description, at `/tiles/lidar/<style>/{z}/{x}/{y}.png?v=<token>`, 512-pixel tiles, zooms 7 to 16, and the Environment Agency's 2022 attribution. `multi_shade` is the default view. The raking-light view and the DEM source, `/tiles/dem/{z}/{x}/{y}.png?v=<token>` with Terrarium encoding, sit beside them. `build_layers` takes the terrain service's `url_versions()`.
- **`terrain`** (`TerrainState`): `fine_minzoom` (13), `catalogue_tiles` (5,877), `mirrored_tiles` (null until the mirror has been listed), and `overview` with `built` (null when the manifest can't be read), `built_at`, `tiles` and `covers_mirror`, whether the build holds every tile the mirror holds.

The meta document as a whole is [API](api.md)'s.

## The commands

`fieldclub-terrain` (`terrain/cli.py`) fills the mirror, builds the overview, warms the cache and reports. The commands build the terrain service with `background=False`, so they fetch in the foreground.

| Command | Does |
|---|---|
| `mirror <tiles…>`, `--bbox=…` or `--all` | Lists the mirror once and adds the tiles it lacks, `--concurrency` at a time (1 to 4, default 2), retrying tiles that failed lately. Stops starting tiles after `elevation_supply_refused`, `elevation_credentials_missing` or 5 failures in a row (`MIRROR_FAILURES_IN_A_ROW`). Exits 1 when any failed or weren't tried |
| `national build` | Builds the overview, `--workers` 1 to 16, default 4 |
| `warm --bbox=…` | Renders and caches the DEM and `--styles` over a box at `--zooms`, `--concurrency` at a time (1 to 16, default 4). The styles default to `multi_shade` and the zooms to 13-16 |
| `years build` | Writes the capture years from the survey index, to `--out` or the packaged file |
| `sources` | Writes the LIDAR `sources` rows |
| `info` | The edition, the mirror, how much of the catalogue it holds, and the overview's build |
| `check` | Whether the mirror holds the catalogue and one tile reads through GDAL on a thread of its own. It only looks |

`mirror`, `national`, `years` and `sources` write the `sources` rows first, which needs the database; `--skip-sources` leaves that to a later `fieldclub-terrain sources`. The first Ctrl-C or SIGTERM starts no new job, lets the jobs in hand finish, and says what was left, and the same command resumes. A run stopped so exits 130 and says how many jobs were done, failed and not started. A second Ctrl-C exits at once, leaving bucket locks to go stale. Any other refusal prints its message and exits 1.

`check` fails when more catalogue tiles are missing than `FIELDCLUB_TERRAIN_CHECK_ALLOW_MISSING` (0 by default), or when the tile it reads can't be read. `fieldclub-release` (`release.py`), which a deploy runs before replacing any machine, runs `check` first and creates the schema only when it passes (Decision 0027). How a deploy uses it is in [infra/README.md](../../infra/README.md).

## Attribution

The two LIDAR datasets the terrain stores or shows have `sources` rows, written by `terrain/attribution.register_sources`: `defra-lidar-composite-dtm-2022-1m`, the composite in the mirror and the overview, and `defra-lidar-survey-index-catalogues`, the source of the capture years. Both are Open Government Licence v3.0, category `elevation`, access `bulk`. The terrain views in `layers.py` carry the same attribution.

## Settings

| Setting | Default | Holds |
|---|---|---|
| `FIELDCLUB_TERRAIN_MIRROR` | `<var dir>/lidar/england/mirror` | The mirror: a local folder or `s3://bucket/prefix` |
| `FIELDCLUB_TERRAIN_SOURCE_DIR` | `<var dir>/lidar/england/dtm-2022` | Defra's source files already on disk, converted instead of fetched. Empty to fetch every tile |
| `FIELDCLUB_TERRAIN_NATIONAL` | `<var dir>/lidar/england/national` | The overview's folder: local or `s3://` |
| `FIELDCLUB_TERRAIN_WORK_DIR` | `<var dir>/lidar/england/work` | Where downloads, conversions, chunks and file locks are kept |
| `FIELDCLUB_TERRAIN_FETCH_CONCURRENCY` | 2, from 1 to 8 | Downloads at once in one process, and the background pool's threads |
| `FIELDCLUB_TERRAIN_API_FETCH` | true | Whether the API adds tiles to the mirror |
| `FIELDCLUB_TERRAIN_CHECK_ALLOW_MISSING` | 0 | Tiles `check` lets be missing |
| `FIELDCLUB_TERRAIN_RENDER_WORKERS` | 4, from 1 to 32 | Tiles drawn at once |
| `FIELDCLUB_TERRAIN_RENDER_QUEUE` | 64, from 0 to 1,000 | Tiles waiting for a worker |
| `FIELDCLUB_TERRAIN_LOCK_STALE_S` | 90 | Seconds before a bucket lock is taken for abandoned |
| `FIELDCLUB_TERRAIN_LOCK_WAIT_S` | 120 | Seconds a fetch waits for another server's |
| `DEFRA_SFTP_HOST`, `DEFRA_SFTP_USER`, `DEFRA_SFTP_PASSWORD` | Unset | The supply's login, read from the environment or a `.env` file, without the `FIELDCLUB_` prefix (`config.DefraSftpSettings`) |
| `DEFRA_SFTP_PORT` | 22 | |
| `DEFRA_SFTP_KNOWN_HOSTS` | `var/defra_known_hosts` | The pinned host key |

A relative terrain folder is resolved against the repository root, as `FIELDCLUB_VAR_DIR` is. The settings refuse to load when the mirror and overview folders are the same or one is inside the other, when a terrain folder is neither a local path nor `s3://`, and when a terrain folder is in a bucket without `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_ENDPOINT_URL_S3`. `backend/.env.example` documents them.

## Tests

The terrain's tests are in `backend/tests/terrain/`, over small synthetic mirrors built by `fakes.py`. `test_buckets.py` runs the mirror, the overview and the tile cache against a stand-in S3 store that GDAL reads through `/vsis3/`. `test_preparing.py` covers never waiting and the tile workers, and `test_versions.py` holds the pixel fingerprints. `test_live.py` reaches Defra's supply and carries the `live` marker, so it is off by default. How the suites run is in [Testing](testing.md).

## Constraints

- England alone: one catalogue, the 2022 composite, and nothing projected outside `ENGLAND_WGS84`.
- Terrain tiles are 512 pixels at zooms 7 to 16. Zooms 13 to 16 read the 1 m mirror, and 7 to 12 the overview.
- The North York Moors gap of 351 km² has no data in the 2022 composite. The DEM draws it at sea level.
- A read touches at most 9 tiles, and a profile is at most 5 km long, 200 points and 1,000 samples, on the British National Grid.
- Below zoom 13, more than 64 tiles mirrored since the overview was built aren't drawn until the next build.
- Rebuilding the overview changes the URL token of every terrain tile, so browsers fetch tiles whose pixels haven't changed.
- The mirror never replaces a file. A corrupt mirror file stays until someone removes it.
- On a server that adds nothing, a tile lost from the mirror stays blank until `fieldclub-terrain mirror` adds it.
- Old builds' cached tiles stay in the tile cache until something outside the code removes them.
- Background fetches belong to the process. A server that stops mid-fetch leaves the tile to the next request that wants it.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| The catalogue and the capture years | `backend/src/fieldclub/terrain/catalogue.py`, `years.py`, `data/` |
| The mirror, its conversion and the bulk supply | `backend/src/fieldclub/terrain/mirror.py`, `cog.py`, `sftp.py` |
| Folders and locks in a bucket | `backend/src/fieldclub/terrain/blobs.py` |
| The national overview | `backend/src/fieldclub/terrain/national.py`, `overview.py` |
| Reading elevation onto a map grid | `backend/src/fieldclub/terrain/sources.py`, `grid.py` |
| Visualisations, styles and rendering | `backend/src/fieldclub/terrain/visualise.py`, `styles.py`, `render.py` |
| Never waiting, and the tile workers | `backend/src/fieldclub/terrain/prefetch.py`, `workers.py`, `errors.py` |
| The terrain service | `backend/src/fieldclub/terrain/service.py` |
| Tile, profile, coverage and point routes | `backend/src/fieldclub/api/tiles.py`, `api/terrain.py`, `api/geo_point.py`, `terrain/coverage.py` |
| The terrain views in `/meta` | `backend/src/fieldclub/layers.py` |
| The commands and the release check | `backend/src/fieldclub/terrain/cli.py`, `release.py` |
| The LIDAR `sources` rows | `backend/src/fieldclub/terrain/attribution.py` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Elevation for Wales, Scotland and Northern Ireland | The catalogue, the mirror and the overview are England's 2022 composite alone, where Decision 0049 point 4 has one mosaic for each nation as the aim | [Plan: v1 England](../plans/v1-england.md), deferred to a successor plan |
| The North York Moors | 351 km² with no data, drawn at sea level by the DEM, until Defra's post-2022 tiles fill it | [Plan: v1 England](../plans/v1-england.md), WS2 |
| A profile's length limit | `MAX_PROFILE_M` isn't in `/meta`; the interface doesn't check a line's length, and the server's 400 says it is too long | [Interface leftovers](../plans/interface-leftovers.md) |
| A server that adds nothing | It answers a missing tile `elevation_preparing` once a minute before `elevation_unavailable`, where Decision 0027 point 2 has `elevation_unavailable` alone | [Interface leftovers](../plans/interface-leftovers.md) |
| Per-survey provenance | Each 5 km tile carries only the years its surveys were flown (`years.py`), not which survey each pixel came from, where Decision 0049 point 4 has per-survey provenance as the aim | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0006 — Terrain tiles are rendered from raw elevation](decisions/archive/0006-terrain-tiles-are-rendered-from-raw-elevation.md), superseded by Decision 0049
- [Decision 0012 — The national overview is built from our own mirror](decisions/0012-the-national-overview-is-built-from-our-own-mirror.md)
- [Decision 0016 — Terrain requests never wait for elevation and tiles draw on threads of their own](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md)
- [Decision 0027 — The web app never fetches elevation, and a deploy checks the mirror first](decisions/0027-the-web-app-never-fetches-elevation-and-a-deploy-checks-the-mirror-first.md)
- [Decision 0047 — The build contract's choices that no other record explains are kept as one record, a point for each](decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 3
- [Decision 0049 — Terrain tiles are rendered from raw elevation, and the map opens on Multi-direction shade](decisions/0049-terrain-tiles-are-rendered-from-raw-elevation-and-the-map-opens-on-multi-direction-shade.md)
