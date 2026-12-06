# The API

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

The API is the FastAPI app the interface talks to. This doc covers what every route has in common: how the app is put together, the middleware and the headers it adds, errors, paging, boxes, rate limits, caching, the full list of routes, the tile and health paths, and `GET /meta`. It also covers the interface's side of the same contract: the API client in `frontend/src/api/client.ts`, the types `pnpm gen:api` generates, and the `/meta` parser in `frontend/src/api/meta.ts`. The backend's code is `backend/src/fieldclub/main.py`, `security.py`, `ratelimit.py`, `request_ids.py`, `redirects.py`, `errors.py`, `http.py`, `api/` and `schemas/common.py`, with `/meta` in `api/meta.py`, `services/meta.py` and `schemas/meta.py`. What each route does belongs to the area doc the [route table](#the-routes) names. Settings and the repository's conventions are in [Layout and conventions](layout-and-conventions.md), and how the suites run is in [Testing](testing.md).

## How the app is built

`main.create_app` builds the app. `discover_routers` imports every module in `fieldclub.api` and mounts its `router` under `/api/v1`, or at the root when the module sets `MOUNT_AT_ROOT = True`, as `tiles.py` and `record_tiles.py` do. A module's `dev_router` holds routes that exist only in development and test: it is mounted when `FIELDCLUB_DEV_LOGIN` is on and `FIELDCLUB_ENV` is `dev` or `test` (`Settings.dev_login_enabled`). Today it holds `POST /auth/dev-login` and `GET /auth/dev-outbox`. A module without a router, such as `api/deps.py`, is left alone. Routers stay thin: they read the request, call a service, commit and shape the reply.

Endpoints are plain `def` functions, run on FastAPI's thread pool, with synchronous SQLAlchemy sessions on psycopg 3 ([Decision 0001](decisions/0001-synchronous-endpoints.md)). Three are `async`: `GET /events/stream`, and the two terrain tile routes, which hand their drawing to threads of their own (`terrain/workers.py`, [Decision 0016](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md), [Terrain](terrain.md)). The photo upload's body is read by an `async` dependency, `api/media.upload_body`, while the endpoint stays a plain `def`. The error handlers and `ratelimit.rate_limit_by_address` are `async` too.

Outbound HTTP goes through one shared client, `http.get_client()`, which carries a timeout (`FIELDCLUB_HTTP_TIMEOUT_S`, 20 s by default, connecting within 10 s at most) and the project's `User-Agent`. An address someone else chose, such as a link a member typed, is fetched through `safe_fetch.fetch`, which has a client of its own with guards against reaching inside the network. One connector builds a client of its own with an extra certificate (`ingest/connectors/portsmouth_gb1900_gazetteer.py`). How callers use the client is in [Layout and conventions](layout-and-conventions.md).

`fieldclub-api` (`main.run`) serves the app with uvicorn on `FIELDCLUB_HOST` and `FIELDCLUB_PORT`, with uvicorn's own proxy-header handling off, and one log handler that writes the request's id into each line. After SIGTERM it ends open event streams first and waits at most `FIELDCLUB_SHUTDOWN_GRACE_S` (5 s) for other connections.

When the frontend has been built, `mount_frontend` serves `frontend/dist`. Files under `/assets` are sent as immutable. A GET or HEAD for another file in `frontend/dist` gets that file. Any other GET or HEAD for a path no route claims gets `index.html` with `no-cache`, so a deep link such as `/f/7K3QXM` loads the app. A path under `api`, `tiles`, `healthz` or `assets` (`RESERVED_ROOTS`), or one whose last segment looks like a file name, gets the JSON 404 instead.

## Rules every route follows

- **Paths.** Every route but the tiles and `/healthz` is under `/api/v1`. Bodies are JSON, apart from a photo upload.
- **Request bodies.** Every request body model is a `schemas.common.RequestModel`. An unknown field is 422 `validation_error`, strings are stripped of surrounding white space, and a string the database can't store, or free-form JSON nested more than 32 deep, is refused (`schemas/text.py`, `MAX_JSON_DEPTH`).
- **Geometry.** A geometry a client sends, a finding's `outline` or an investigation's area, has at most 2,000 positions and 200 parts (`schemas/shapes.py`, `GEOMETRY_MAX_POINTS` and `GEOMETRY_MAX_PARTS`), or the request is 422 `geometry_too_complex`. `check_shape` checks the structure before shapely sees it: every list is the right depth and none is empty, a line has two positions or more, a ring has four or more and ends where it starts, and a position is two or three finite numbers. Counting stops at the limit, so a huge shape costs no more than that. `schemas.common.from_geojson` then refuses an empty shape, one that crosses itself, and coordinates outside longitude and latitude with 422 `validation_error`. A finding's `path` has its own limits ([Findings](findings.md#limits)).
- **Size.** A body is at most 1 MB (`security.BODY_MAX_BYTES`). `BodyLimitMiddleware` refuses a longer one with 413 `request_too_large` before anything reads it, whether it states its length or is sent chunked. Only `POST /media` is exempt, and it holds its body to `media.MAX_UPLOAD_BYTES` as it reads.
- **The client header.** Every POST, PUT, PATCH and DELETE must carry `X-OpenAntiquity-Client: web`, or `auth.csrf.ClientHeaderMiddleware` answers 403 `client_header_required`. The exempt paths are the exact callback paths of the providers that post back cross-site (`auth.oauth.FORM_POST_CALLBACK_PATHS`), today `POST /auth/oauth/apple/callback`, and only for POST. The session cookie itself is [Accounts](accounts.md)'s.
- **Writes.** Every write is rate-limited. One that stores a contribution takes `Contributor` (`auth/deps.py`, re-exported by `api/deps.py`), which needs a signed-in account that has finished the welcome step and otherwise answers 403 `onboarding_required`, or 403 `below_minimum_age` for an account whose band the minimum age no longer admits ([Decision 0002](decisions/0002-accounts-required-to-save.md), [Decision 0009](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)). Everything under `/mod` needs the welcome step too, reads included ([Decision 0013](decisions/0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.md)).
- **Responses.** Every route has a response model, or for a body that isn't JSON its media types, or a 204, or is a redirect, so the generated client covers it. The two terrain tile routes and `/healthz` are left out of the OpenAPI schema, and every other route is in it.
- **A finding.** Every route that names a finding finds it through `services.findings.get_finding`: a hidden finding is found only by its finder and moderators, and anyone else gets 404 `finding_not_found`. Lists leave hidden findings out, and withdrawn ones unless `state=withdrawn` is asked for. A route about one finding finds a withdrawn one too, so its reads answer for it, suggested records included. Most writes then refuse it with 409 `finding_withdrawn` (`findings.check_open`). What each reader is then sent of it is [Findings](findings.md)' and [Sensitivity](sensitivity.md)'s.
- **`actions`.** A finding's page carries `actions`, one `{allowed, reason}` for each thing the viewer might do there, worked out by running the checks the route itself runs (`services/actions.py`). The interface offers only what `actions` allows. The flags and their reasons are described in [Evidence and discussion](evidence-and-discussion.md).

### The caller's address

Rate limits, bans and the hashed address kept with a session use the caller's address, from `auth.deps.client_ip`.

- When `FIELDCLUB_CLIENT_IP_HEADER` is set, that header alone is read, and a request without exactly one valid address in it gets the socket's. On Fly it is `Fly-Client-IP` (`fly.toml`), which Fly's proxy overwrites.
- Otherwise the address is the `FIELDCLUB_TRUSTED_PROXY_HOPS`th entry of `X-Forwarded-For` counted from the right, every `X-Forwarded-For` line joined in order, or the socket's when the setting is 0 or the list is too short.
- Production refuses to start with neither setting given. A Fly machine refuses to start without the header, or with `FIELDCLUB_ENV` other than `prod`.

The header is believed from any sender, so it is safe only while every request reaches the service through Fly's proxy. The image binds `0.0.0.0` (`FIELDCLUB_HOST` in `infra/Dockerfile`). The hosting on Fly is described in [the hosting guide](../../infra/README.md).

### The site's other names

When `FIELDCLUB_REDIRECT_HOSTS` is set, a request whose `Host` is one of those names is answered 308 with the same path and query on `FIELDCLUB_PUBLIC_URL` (`redirects.CanonicalHostMiddleware`). 308 keeps the method. A raw path that doesn't start with `/` is sent to the front page. Any other name is served, so the platform's own address and its health checks still answer. The settings refuse a list that names the public address's own host.

### Middleware order

From the outside in: `RequestIdMiddleware`, `SecurityHeadersMiddleware`, `CanonicalHostMiddleware` when there are names to redirect, `PrivateByDefaultMiddleware`, `ClientHeaderMiddleware`, `BodyLimitMiddleware`, then the routes and the error handlers. So every answer, a redirect and a refusal by middleware included, carries the request id and the security headers. Being middleware, they cover every route, including one added later.

### Errors

Every error leaves the app as one envelope (`errors.py`):

```json
{"error": {"code": "finding_not_found", "message": "There's no finding with that id.", "request_id": "3f2a9c01b7de4410"}}
```

`details` is present only when the error has some, and `request_id` whenever the error is raised while a request is handled. `note` is present only where the route that refused knows better than `message` what to tell the person who met it: the terrain routes give one ([Terrain](terrain.md#refusals)). A client reads it as optional.

- Every error raised on purpose is a subclass of `AppError` with a stable `code`, a status and a default `message`. The interface may show `message` and decides what to do by `code`.
- A request that fails validation is 422 `validation_error`, with `details` a list of `{field, message}`, `field` being the path to it, such as `body.title`.
- An HTTP error from the framework takes its code from its status: `not_found`, `method_not_allowed`, `payload_too_large` and so on, `http_error` for another 4xx, `internal_error` for a 5xx.
- Anything unexpected is 500 `internal_error`, logged with its traceback.
- A 5xx `AppError` marked `expected`, such as `elevation_preparing`, is logged at INFO without a traceback. Every other 5xx is logged at ERROR with one.

Errors every route may answer:

| Status | Code | When |
|---|---|---|
| 400 | `invalid_bbox` | A `bbox` that isn't a box |
| 400 | `invalid_cursor` | A page cursor that is wrong in any way |
| 401 | `unauthorised` | Signed out where a session is needed |
| 403 | `client_header_required` | A write without `X-OpenAntiquity-Client: web` |
| 403 | `forbidden` | A role the route needs is missing (`require_role`) |
| 403 | `onboarding_required` | A contribution before the welcome step |
| 403 | `below_minimum_age` | An account whose age band the minimum age no longer admits |
| 403 | `banned` | A banned account |
| 413 | `request_too_large` | A body over 1 MB |
| 422 | `validation_error` | A value, parameter or `limit` that isn't allowed |
| 429 | `rate_limited` | A limit is spent. `Retry-After` says how many seconds to wait, rounded up and at least 1 |
| 500 | `internal_error` | Anything unexpected |

### Request ids

Every response carries `X-Request-ID`, 16 hex digits the server makes for the request and never takes from the client (`request_ids.py`). Redirects, refusals by other middleware, 404s, tiles and event streams carry it. An error body repeats it as `error.request_id`.

Each log line written while the request is handled carries it: on the event loop, in the thread pool, and on the tile threads, which run in a copy of the request's context (`terrain/workers.py`). The last-resort 500 handler, which Starlette runs outside the middleware, takes the id back from the request's scope (`request_ids.from_scope`). When an exception escapes, the middleware leaves the id bound, so the 500's access line and uvicorn's traceback carry it. Work that outlives the request logs without it: the event listener's task is made in a context of its own (`services/events.py`), and a thread such as a background fetch of a missing elevation tile starts with none.

### Paging

Every list comes as `Page`: `{"items": [...], "next_cursor": "..."}`, with `next_cursor` null on the last page. A list takes `limit` and `cursor` (`schemas.common.PageParams`): `limit` is 50 by default and at most 200 unless the list sets its own, and a `limit` above a list's maximum is 422 `validation_error`.

- The cursor is opaque, base64 of a JSON list, at most 512 characters. A cursor that is wrong in any way is 400 `invalid_cursor`.
- A list whose order is fixed pages by key (`paginate`). A list whose order moves as people answer pages by offset (`offset_page`), and no offset goes past 2,000 (`MAX_OFFSET`).
- A number held in a cursor or named in a path must fit PostgreSQL's BIGINT (`MAX_ID`).

### Boxes and filters

A `bbox` is `west,south,east,north` in degrees: four finite numbers with west < east and south < north, inside ±180 and ±90. Anything else is 400 `invalid_bbox` (`schemas.common.parse_bbox`, `check_bbox`), and `fieldclub-ingest --bbox` takes the same boxes. A filter with several values is a repeated parameter, `category=a&category=b`, and an unknown value is 422 `validation_error`. The record tile address is the exception: its `category` is comma-separated.

### Rate limits

Limits are token buckets kept in the process (`ratelimit.py`). Each named limiter gives each caller `capacity` requests over `per_seconds`, refilling steadily, and routes that share a name share a budget. Each instance keeps its own count, so the limits are a brake on abuse and not exact quotas.

- `rate_limit(name, capacity, per_seconds)` keys a signed-in caller by account and anyone else by a hash of their address. An IPv6 address counts by its /64, and an IPv4 address written as IPv6 as the IPv4 address. With `contributor=True` the caller is checked first, so a refused 401 or 403 spends nothing.
- `rate_limit_by_address` keys by address alone and never looks up a session, so a publicly cacheable answer never carries a refreshed session cookie. The tiles and `GET /squares/coverage` use it.
- `enforce` and `enforce_key` spend a token from inside a route, for a limit that depends on what is asked. A key built with `caller_key(..., ipv6_prefix=IPV6_SITE_PREFIX)` counts an IPv6 caller by its /48, as the per-mailbox budget of `POST /auth/email/start` does ([Accounts](accounts.md)).
- A limiter holds at most 50,000 keys. When it is full, buckets that have refilled go first, then the one used longest ago.
- `FIELDCLUB_RATELIMIT_ENABLED=false` switches every limit off.

Each route's own numbers are in its area doc.

### Caching

`PrivateByDefaultMiddleware` (`main.py`) sends a response that sets no cache policy of its own as `private, no-cache`, with `Vary: Cookie`. A response that sets a cookie is sent `private, no-store` whatever the route said. A route marks itself with `deps.private` or `deps.shared`.

Only answers that are the same for everyone are publicly cacheable:

| Answer | Cache-Control |
|---|---|
| `/meta`, `GET /sources`, `GET /sources/refresh-state`, record search, nearby records, a record's page (`deps.shared`) | `public, max-age=300` |
| `GET /squares/coverage` | `public, max-age=300` |
| `GET /terrain/coverage` | `public, max-age=60`, with an ETag |
| `GET /context/live-sources` | `public, max-age=86400` |
| `GET /context/links` | `public, max-age=3600` |
| A terrain tile asked for with the token of the build it was drawn from, or a record tile with the current token while no ingest run is going | `public, max-age=31536000, immutable` |
| Any other tile, except the terrain tiles in the next row | `public, max-age=3600`, and for a record tile `stale-while-revalidate=86400` as well |
| A terrain tile drawn as not cacheable (`RenderedTile.cacheable`, [Terrain](terrain.md)) | `no-cache` |

`tests/test_routes.py` marks each public route with `public` and fails when a route's policy and its row disagree, or when a public answer differs between a signed-in member and a signed-out visitor.

### Security headers

`security.SecurityHeadersMiddleware` adds to every response that hasn't set its own: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Cross-Origin-Opener-Policy: same-origin`, `Permissions-Policy: camera=(), microphone=(), payment=(), usb=(), geolocation=(self)`, and, when `FIELDCLUB_PUBLIC_URL` is https, `Strict-Transport-Security: max-age=31536000; includeSubDomains`. The app can't tell https from the request itself, since the proxy speaks plain http to it.

The headers and the policy below are one `security.ResponseHeaders`, built in `create_app` and kept on `app.state.response_headers`. Starlette builds the 500 for an unhandled exception outside every middleware, so `errors.unexpected_error` adds them to that answer itself.

A preview of a pull request, one with `FIELDCLUB_PREVIEW` set, also sends `X-Robots-Tag: noindex` on every response, including errors, an unhandled exception's 500 and responses that set their own headers (`security.NOINDEX`). The live site sends no `X-Robots-Tag`.

Every response also carries a `Content-Security-Policy`, from `security.content_security_policy`:

| Directive | Allows |
|---|---|
| `default-src`, `script-src`, `font-src`, `manifest-src` | `'self'` alone. No inline script and no `eval` |
| `style-src` | `'self'` and the hash of each inline `<style>` block in the built `index.html` (`inline_style_hashes`). An inline `<script>` in the shell fails an assertion |
| `img-src` | `'self'`, `data:`, `blob:`, the map hosts and the video thumbnail hosts (`VIDEO_IMAGE_HOSTS`: `i.ytimg.com`, `i0` to `i9.ytimg.com`, `i.vimeocdn.com`) |
| `connect-src` | `'self'`, the map hosts and the live-source hosts |
| `worker-src`, `child-src` | `'self'` and `blob:`, for MapLibre's workers |
| `frame-src`, `object-src`, `base-uri`, `frame-ancestors` | `'none'` |
| `form-action` | `'self'` |

Over https the policy ends with `upgrade-insecure-requests`. The map hosts (`map_hosts`) are the origins of every tile, TileJSON and glyph address in `layers.py`'s `VIEWS`, `DEM` and `OVERLAYS`. The live-source hosts (`live_source_hosts`) are the origins of every shown source's `endpoint` in `data/live_sources.json` (`services.context.shown_live_sources`). An address in either catalogue must be https or a path on this site. The policy is worked out once, when the app is built. A photo (`api/media.py`, `default-src 'none'; sandbox`) and the printable investigation report send stricter policies of their own, which win. The development docs pages go without the policy.

Production serves no API docs and no `/api/openapi.json`. Elsewhere they are at `/api/docs` and `/api/openapi.json`. `fieldclub-openapi` writes the schema to stdout, development-only routes included, so the generated client is the same on every machine.

## The routes

This is every route the app serves, as `tests/test_routes.py` lists them in `ROUTES`. That test fails when the app has a route the table doesn't list, so a new route arrives with its row, and its leak test when it returns a position. All paths below are under `/api/v1` unless they start with `/tiles` or `/healthz`.

### Accounts and people

| Route | What | Described in |
|---|---|---|
| `GET /auth/me` | The signed-in person, 401 signed out | [Accounts](accounts.md) |
| `GET /auth/session` | The person or null, never an error | [Accounts](accounts.md) |
| `PATCH /auth/me` | Change name, handle, bio or settings | [Accounts](accounts.md) |
| `DELETE /auth/me` | Delete the account | [Accounts](accounts.md) |
| `POST /auth/welcome` | The welcome step | [Accounts](accounts.md) |
| `POST /auth/logout`, `POST /auth/logout-everywhere` | End this session, or all of them | [Accounts](accounts.md) |
| `GET /auth/handle-suggestion` | A free handle | [Accounts](accounts.md) |
| `GET /auth/oauth/{provider}/start` | Start a provider sign-in | [Accounts](accounts.md) |
| `GET` and `POST /auth/oauth/{provider}/callback` | A provider's return | [Accounts](accounts.md) |
| `POST /auth/email/start`, `POST /auth/email/verify` | The emailed link | [Accounts](accounts.md) |
| `POST /auth/dev-login`, `GET /auth/dev-outbox` | Development and test only | [Accounts](accounts.md) |
| `GET /users/{handle}` | A person's page | [Accounts](accounts.md) |
| `GET /users/{handle}/findings` | Their findings | [Accounts](accounts.md) |
| `GET /users/{handle}/contributions` | Their evidence, comments, mentions, or their own second looks | [Accounts](accounts.md) |
| `GET /users/{handle}/points` | A person's own itemised points | [Confidence](confidence.md) |

### Findings and markings

| Route | What | Described in |
|---|---|---|
| `GET /findings` | List, filter, or GeoJSON for the map | [Findings](findings.md) |
| `POST /findings` | Mark a finding | [Findings](findings.md) |
| `GET /findings/{public_id}` | A finding's page | [Findings](findings.md) |
| `PATCH /findings/{public_id}` | Change it, its shape included | [Findings](findings.md) |
| `POST /findings/{public_id}/withdraw` | Withdraw it | [Findings](findings.md) |
| `PUT /findings/{public_id}/sensitivity` | Raise its level | [Sensitivity](sensitivity.md) |
| `GET /findings/export`, `GET /findings/{public_id}/export` | Download a filtered set, or one | [Evidence and discussion](evidence-and-discussion.md) |
| `POST /findings/{public_id}/suggestions` | Suggest a change to the shape | [Findings](findings.md) |
| `DELETE /findings/{public_id}/suggestions/{suggestion_id}` | Withdraw a suggestion | [Findings](findings.md) |
| `POST /findings/{public_id}/suggestions/{suggestion_id}/accept`, `/decline` | The keeper decides | [Findings](findings.md) |
| `PUT` and `DELETE /findings/{public_id}/keeping/offer` | Offer the keeping, or take the offer back | [Findings](findings.md) |
| `POST /findings/{public_id}/keeping/accept` | Take the keeping on | [Findings](findings.md) |

### Second looks and help wanted

| Route | What | Described in |
|---|---|---|
| `PUT /findings/{public_id}/observation` | Give a second look | [Confidence](confidence.md) |
| `POST /findings/{public_id}/observation/reveal` | The detail of a second look, and the reveal | [Confidence](confidence.md) |
| `DELETE /findings/{public_id}/observation` | Withdraw one's answer | [Confidence](confidence.md) |
| `GET /findings/{public_id}/observations` | The answers given | [Confidence](confidence.md) |
| `GET /review/next` | Blind review cards | [Confidence](confidence.md) |
| `GET /review/tasks` | Help wanted, grouped by next step | [Confidence](confidence.md) |

### Evidence, discussion, mentions and photos

| Route | What | Described in |
|---|---|---|
| `POST /findings/{public_id}/evidence` | Add evidence | [Evidence and discussion](evidence-and-discussion.md) |
| `DELETE /evidence/{evidence_id}` | Remove one's own | [Evidence and discussion](evidence-and-discussion.md) |
| `PUT /evidence/{evidence_id}/vote` | Vote on it | [Evidence and discussion](evidence-and-discussion.md) |
| `POST /evidence/{evidence_id}/verify` | Verify an official item | [Evidence and discussion](evidence-and-discussion.md) |
| `GET` and `POST /findings/{public_id}/comments` | Comments | [Evidence and discussion](evidence-and-discussion.md) |
| `DELETE /comments/{comment_id}` | Remove one's own comment | [Evidence and discussion](evidence-and-discussion.md) |
| `PUT` and `DELETE /findings/{public_id}/follow` | Follow or stop following | [Evidence and discussion](evidence-and-discussion.md) |
| `GET` and `POST /findings/{public_id}/mentions` | Mentions | [Evidence and discussion](evidence-and-discussion.md) |
| `DELETE /mentions/{mention_id}` | Remove one's own mention | [Evidence and discussion](evidence-and-discussion.md) |
| `POST /mentions/preview` | A link's preview | [Evidence and discussion](evidence-and-discussion.md) |
| `GET /mentions/recent` | The newest mentions | [Evidence and discussion](evidence-and-discussion.md) |
| `POST /media` | Upload a photo, as the request body | [Evidence and discussion](evidence-and-discussion.md) |
| `GET /media/{media_id}` | A photo | [Evidence and discussion](evidence-and-discussion.md) |
| `GET /mod/media`, `POST /mod/media/{media_id}/approve`, `/reject` | The photo approval queue | [Evidence and discussion](evidence-and-discussion.md) |

### Investigations and scanning

| Route | What | Described in |
|---|---|---|
| `GET` and `POST /investigations` | List or start one | [Investigations](investigations.md) |
| `GET`, `PATCH` and `DELETE /investigations/{public_id}` | One investigation | [Investigations](investigations.md) |
| `GET` and `POST /investigations/{public_id}/items` | Its items | [Investigations](investigations.md) |
| `PATCH` and `DELETE /investigations/{public_id}/items/{item_id}` | One item | [Investigations](investigations.md) |
| `POST /investigations/{public_id}/items/{item_id}/move` | Reorder an item | [Investigations](investigations.md) |
| `GET /investigations/{public_id}/members` | Its members | [Investigations](investigations.md) |
| `PUT` and `DELETE /investigations/{public_id}/members/{handle}` | Invite, remove, leave or decline | [Investigations](investigations.md) |
| `POST /investigations/{public_id}/invitation` | Accept an invitation | [Investigations](investigations.md) |
| `GET /investigations/{public_id}/export` | GeoJSON, CSV or the printable report | [Investigations](investigations.md) |
| `GET /squares/next` | A square to scan | [Investigations](investigations.md) |
| `PUT /squares/{ref}` | One's result for a square | [Investigations](investigations.md) |
| `GET /squares/coverage` | Scans per square | [Investigations](investigations.md) |

### Records, places and terrain

| Route | What | Described in |
|---|---|---|
| `GET /records/search`, `GET /records/nearby` | Find records | [Records](records.md) |
| `GET /records/{record_id}` | A record's page | [Records](records.md) |
| `GET /records/{record_id}/findings` | The findings linked to it that the viewer sees exactly | [Records](records.md) |
| `GET /sources` | Every enabled source | [Records](records.md) |
| `GET /sources/refresh-state` | How the refresh is going | [Ingest](ingest.md) |
| `GET /findings/{public_id}/suggested-records` | Records that may describe a finding | [Records](records.md) |
| `GET /context/live-sources` | The sources the browser queries itself | [Records](records.md) |
| `GET /context/links` | Links to outside viewers for a point | [Records](records.md) |
| `GET /geo/search` | The search box | [Records](records.md) |
| `GET /geo/point` | Grid reference, nation, county, height and nearest place of a point | [Terrain](terrain.md) |
| `POST /terrain/profile` | Heights along a line | [Terrain](terrain.md) |
| `GET /terrain/coverage` | The 5 km tiles with 1 m elevation | [Terrain](terrain.md) |
| `GET /tiles/lidar/{style}/{z}/{x}/{y}.png` | A terrain view, 512 px | [Terrain](terrain.md) |
| `GET /tiles/dem/{z}/{x}/{y}.png` | Elevation in Terrarium encoding, 512 px | [Terrain](terrain.md) |
| `GET /tiles/records/{z}/{x}/{y}.mvt` | Records as vector tiles | [Records](records.md) |

### Activity

| Route | What | Described in |
|---|---|---|
| `GET /activity` | The activity feed | [Activity](activity.md) |
| `GET /events/stream` | Server-sent events | [Activity](activity.md) |
| `GET /notifications` | One's notifications, with `unread_count` | [Activity](activity.md) |
| `POST /notifications/read` | Mark them read | [Activity](activity.md) |

### Reports and moderation

| Route | What | Described in |
|---|---|---|
| `POST /reports` | Report something | [Moderation](moderation.md) |
| `GET /mod/reports`, `POST /mod/reports/{report_id}/resolve` | The report queue | [Moderation](moderation.md) |
| `POST /mod/{findings,comments,evidence,mentions,media,investigations}/{target_id}/hide` and `/unhide` | Hide or show again, twelve routes from `moderation._HIDE_PATHS` | [Moderation](moderation.md) |
| `PUT /mod/findings/{public_id}/sensitivity` | A moderator sets the level | [Sensitivity](sensitivity.md) |
| `GET /mod/users/eligible` | Members with points enough for trusted | [Moderation](moderation.md) |
| `GET /mod/users/{handle}` | One account, as moderators see it | [Moderation](moderation.md) |
| `PUT /mod/users/{handle}/role` | Change a role | [Moderation](moderation.md) |
| `POST /mod/users/{handle}/ban`, `/unban` | Ban or lift a ban | [Moderation](moderation.md) |
| `GET /mod/actions` | The moderation log | [Moderation](moderation.md) |
| `GET /mod/markings/orphaned` | Markings without a keeper, admins only | [Findings](findings.md) |
| `GET /mod/findings/{public_id}/shapes` | A marking's earlier shapes, admins only | [Findings](findings.md) |
| `PUT /mod/findings/{public_id}/marking` | Take back an orphaned marking's shape, admins only | [Findings](findings.md) |

### The app itself

| Route | What | Described in |
|---|---|---|
| `GET /meta` | The meta document | [The meta document](#the-meta-document) |
| `GET /healthz` | `{"status": "ok", "version": ...}` for the platform's probes | This doc |

## Tiles and health

The tile routes sit outside `/api/v1`. Each address may ask for 2,400 terrain tiles and, from a separate budget, 2,400 record tiles a minute (`TILES_PER_MINUTE` in `api/tiles.py` and `api/record_tiles.py`), counted by address alone with `rate_limit_by_address`.

Every tile carries an ETag and answers `If-None-Match` with 304 through one helper, `api.deps.not_modified`, which `GET /terrain/coverage` uses too. A 304 repeats the ETag and the cache policy. The addresses in `/meta` carry `?v=`, a token of everything that could change the tile, and a tile asked for with the current token is sent as immutable, on the conditions in [Caching](#caching). What goes into each token, the zoom ranges and the refusals are [Terrain](terrain.md)'s and [Records](records.md)'.

`GET /healthz` sits outside `/api/v1` and the schema and needs no session. Its `version` is the package version.

## The meta document

`GET /meta` is the one place the interface learns vocabularies, layers, sign-in providers, sources, notices, the terrain's state, the ladder's numbers and the limits on shapes (`api/meta.py`, `services/meta.build_meta`, `schemas/meta.py`). It needs no session and no client header. It is the same for everyone and is sent `public, max-age=300`. Its top-level keys come in this order: `app`, `auth`, `vocab`, `layers`, `sources`, `notices`, `terrain`, `ladder`, `shapes`, `limits`.

```json
{
  "app": {"name": "OpenAntiquity", "version": "0.1.0", "contribution_licence": "CC BY 4.0", "contribution_licence_url": "https://creativecommons.org/licenses/by/4.0/", "contact": null, "commit": "0123456789abcdef0123456789abcdef01234567", "report_email": null},
  "auth": {
    "providers": [{"id": "google", "label": "Google", "enabled": true}, {"id": "email", "label": "Email link", "enabled": true}],
    "dev_login": false, "age_bands": ["16_17", "18_plus"], "terms": {"summary": "...", "url": "/about#terms"}
  },
  "vocab": {
    "feature_classes": [{"id": "enclosure", "label": "Enclosure", "hint": "...", "fish_term": "ENCLOSURE", "sensitivity": "open"}],
    "periods": [{"id": "iron_age", "label": "Iron Age", "hint": "800 BC to AD 43"}],
    "evidence_kinds": [{"id": "aerial", "label": "Aerial photo", "strand": "aerial", "group": "desk", "hint": "...", "follow_up": "none"}],
    "tiers": [{"id": "seen", "label": "Seen by others", "description": "...", "base_score": 30}],
    "states": [{"id": "known", "label": "Matches a known record", "description": "..."}],
    "checks": [{"id": "not_modern", "question": "Could it be modern?", "hint": "..."}],
    "explanations": [{"id": "modern", "label": "Modern feature", "hint": "..."}],
    "mention_kinds": [{"id": "video", "label": "Video"}],
    "record_categories": [{"id": "designation", "label": "Designations", "colour": "#ff2f99"}],
    "report_reasons": [{"id": "spam", "label": "Spam", "hint": "...", "due_hours": null}],
    "next_steps": [{"id": "need_strand", "label": "Another kind of evidence", "description": "...", "met_by": "evidence", "evidence_kinds": ["lidar_view", "aerial", "historic_map", "record_link", "document"], "record_relations": ["part_of", "related"], "outcome": null, "stance": "supports", "endorsement": "if_added_by_finder", "needs_verification": false}],
    "link_shows": [{"id": "historic_maps", "label": "Old maps", "description": "..."}],
    "link_coverages": [{"id": "gb", "label": "Great Britain"}],
    "link_verified": [{"id": "redirect_only", "label": "Redirects", "description": "..."}],
    "sensitivity_levels": [{"id": "protected", "label": "Protected", "who_sees": "...", "square_sentence": "... Sign in to see it.", "downloads": "Downloads give its exact place only to ...", "exact_for": ["member", "finder", "trusted", "expert", "moderator"]}],
    "step_causes": [{"id": "second_look", "label": "Someone took a second look."}]
  },
  "layers": {
    "views": [
      {"id": "multi_shade", "title": "Multi-direction shade", "description": "...", "group": "lidar", "type": "raster", "tiles": ["/tiles/lidar/multi_shade/{z}/{x}/{y}.png?v=3f2a9c01b7de"], "tile_size": 512, "minzoom": 7, "maxzoom": 16, "attribution": "...", "licence": "Open Government Licence v3.0", "licence_url": "...", "reuse": "open", "bounds": null, "default": true},
      {"id": "raking", "title": "Raking light", "group": "lidar", "type": "raking", "description": "...", "attribution": "...", "licence": "...", "licence_url": "...", "reuse": "open"}
    ],
    "dem": {"tiles": ["/tiles/dem/{z}/{x}/{y}.png?v=8c41d07e5a26"], "tile_size": 512, "encoding": "terrarium", "minzoom": 7, "maxzoom": 16, "attribution": "...", "licence": "...", "licence_url": "...", "reuse": "open"},
    "overlays": [
      {"id": "osm", "title": "OpenStreetMap", "type": "openmaptiles", "tilejson": "...", "glyphs": "...", "default_opacity": 0.8, "attribution": "...", "licence": "Open Database License 1.0", "licence_url": "...", "reuse": "share_alike"},
      {"id": "records", "title": "Heritage records", "type": "records", "tiles": ["/tiles/records/{z}/{x}/{y}.mvt?v=5be0c2d19a47"]},
      {"id": "findings", "title": "Findings", "type": "findings"},
      {"id": "coverage", "title": "Scan coverage", "type": "coverage"}
    ],
    "initial_view": {"center": [-1.8542, 51.4286], "zoom": 14}
  },
  "sources": [{"key": "nhle-scheduled", "name": "...", "publisher": "...", "licence": "...", "licence_url": "...", "attribution": "...", "reuse": "open", "licence_label": "OGL v3", "credit": "...", "homepage": "...", "coverage": "...", "category": "designation", "access": "bulk", "record_count": 0, "last_ingest_at": null}],
  "notices": {"field_visit": {"england": ["..."], "scotland": ["..."], "wales": ["..."], "northern_ireland": ["..."]}, "field_visit_16_17": "...", "sensitivity": "...", "find_reporting": {"england": {"scheme": "Portable Antiquities Scheme", "url": "https://finds.org.uk/", "text": "..."}}},
  "terrain": {"fine_minzoom": 13, "catalogue_tiles": 5877, "mirrored_tiles": 430, "overview": {"built": true, "built_at": "2026-11-10T09:00:00Z", "tiles": 412, "covers_mirror": false}},
  "ladder": {
    "weights": {"member": 1.0, "trusted": 1.5, "expert": 3.0, "moderator": 1.5, "admin": 1.5},
    "seen": {"weight": 2.0, "observers": 2, "ratio": 0.6666666666666666},
    "corroborated": {"strands": 2, "class_agreement": 0.6666666666666666, "class_people": 2, "class_support": 2.0},
    "probable": {"check_weight": 2.0, "check_margin": 2.0, "seen_without_reviewer": 7.0},
    "evidence": {"endorsement_weight": 1.0, "known_weight": 2.0},
    "disputed": {"weight": 2.0, "ratio_low": 0.33, "ratio_high": 0.6666666666666666},
    "ruled_out": {"unseen": 3.0, "ratio": 0.33, "explanation": 3.0}
  },
  "shapes": {"path_max_points": 5000, "shape_max_vertices": 50000, "shape_max_across_m": 25000, "line_max_length_m": 600000, "shape_max_gap_m": 1000, "curve": "catmull-rom-centripetal-1", "looked_at_max_move_m": 250, "looked_at_min_kept": 0.75}
}
```

### `app`

| Field | Holds |
|---|---|
| `name`, `version` | `fieldclub.APP_NAME` and the package version |
| `contribution_licence`, `contribution_licence_url` | The licence contributions are published under, and its page (`vocab.CONTRIBUTION_LICENCE`, `CONTRIBUTION_LICENCE_URL`) |
| `contact` | `FIELDCLUB_CONTACT`, an email or web address, or null when it is unset or blank |
| `commit` | The commit the running image was built from, 40 hex digits, read from `FLY_IMAGE_REF` by `config.commit_from_image`, which takes `registry.fly.io/<app>:<commit>` with or without `@sha256:<digest>` after it. Null off Fly or for any other form |
| `report_email` | `FIELDCLUB_REPORT_EMAIL`, where the problem report's email link writes, or null. The report form is [The interface](interface.md)'s |
| `source_url` | `FIELDCLUB_SOURCE_URL`, where the source of the running site is published, `https://github.com/robtaylor/openantiquity` when unset or empty (`config.DEFAULT_SOURCE_URL`). It must be a plain http or https address, with no user name, query, fragment, backslash, space or control character, and a port, if it names one, that is a port, or the app doesn't start. Every closing `/` is dropped, since a preview adds `/pull/N` to it. The project is AGPL, so the interface offers it as the site's source ([The interface](interface.md)) |
| `preview_pull_request` | `FIELDCLUB_PREVIEW`, the number of the pull request this deployment is a preview of. Present only on a preview: the live site leaves the key out, and it is never null. The schema marks it optional |

### `auth`

| Field | Holds |
|---|---|
| `providers` | Every sign-in provider in the order the sign-in sheet shows them, each `{id, label, enabled}`. `enabled` is true only when its flow is built and its credentials are configured (`auth.providers.provider_statuses`) |
| `dev_login` | True where `POST /auth/dev-login` exists |
| `age_bands` | The bands `POST /auth/welcome` accepts, youngest first, from `FIELDCLUB_MIN_AGE` (`auth.onboarding.allowed_age_bands`) |
| `terms` | `{summary, url}` from `FIELDCLUB_TERMS_SUMMARY` and `FIELDCLUB_TERMS_URL`. `url` is a path on this site or a full https address |

What these mean for signing in is [Accounts](accounts.md)'.

### `vocab`

Each list is built from a table in `vocab.py`, in the table's order. `vocab._check_complete` asserts at import that each descriptive table matches its enum.

| Field | Each item | Meaning in |
|---|---|---|
| `feature_classes` | `id`, `label`, `hint`, `fish_term`, `sensitivity`, the level a new finding of the class starts at (`sensitivity.default_sensitivity`), and `draws_as_line`, whether a finding of one point is invited to carry on into a line (`vocab.FeatureClassInfo.draws_as_line`, true for `linear`, `trackway` and `road`) | [Findings](findings.md), [Sensitivity](sensitivity.md) |
| `periods` | `id`, `label`, `hint` | [Findings](findings.md) |
| `evidence_kinds` | `id`, `label`, `strand`, `group`, `hint`, and `follow_up`: `field` or `official` for the kinds whose adding is logged as `followup_logged`, and `none` for the rest. The sets are `services.findings.FIELD_KINDS` and `OFFICIAL_KINDS`, read by `services.meta.follow_up` | [Evidence and discussion](evidence-and-discussion.md) |
| `tiers` | `id`, `label`, `description`, `base_score` | [Confidence](confidence.md) |
| `states` | `id`, `label`, `description` | [Confidence](confidence.md) |
| `checks` | `id`, `question`, `hint` | [Confidence](confidence.md) |
| `explanations` | `id`, `label`, `hint` | [Confidence](confidence.md) |
| `mention_kinds` | `id`, `label` | [Evidence and discussion](evidence-and-discussion.md) |
| `record_categories` | `id`, `label`, `colour` | [Records](records.md) |
| `report_reasons` | `id`, `label`, `hint`, `due_hours` (null where no deadline applies) | [Moderation](moderation.md) |
| `next_steps` | `confidence.STEP_RULES`: `id` (the step code), `label` and `description` naming its work for the help-wanted lists, `met_by` (`second_look` or `evidence`), `evidence_kinds`, `record_relations`, `outcome`, `stance`, `endorsement` (`not_needed`, `if_added_by_finder` or `unless_added_by_trusted_other`) and `needs_verification` | [Confidence](confidence.md) |
| `link_shows`, `link_coverages`, `link_verified` | The words for the `shows`, `coverage` and `verified` values of `GET /context/links` | [Records](records.md) |
| `sensitivity_levels` | `id`, `label`, `who_sees`, `square_sentence`, which is null for open, `downloads`, which is null where a download gives the same as the page, and `exact_for`, the viewers who see the exact place, in `vocab.SensitivityViewer` order | [Sensitivity](sensitivity.md) |
| `step_causes` | `id`, `label`: what may move a finding a step on the ladder, as a finding's `steps` name it (`vocab.ShownStepCause`), with the sentence the timeline shows (`vocab.STEP_CAUSES`) | [Evidence and discussion](evidence-and-discussion.md#the-follow-up-timeline) |
| `roles` | `id`, `label`, `hint`: what each role is called and means, weakest first (`vocab.ROLES`) | [Accounts and drafts](accounts.md) |
| `moderation_targets` | `id`, `label`, `phrase`, `this_phrase`: what a report or a moderator's action can be about, as a heading ("Comment"), in a sentence ("a comment") and on a button ("this comment"), in `vocab.ReportTarget` order (`vocab.REPORT_TARGETS`) | [Moderation](moderation.md) |
| `moderation_actions` | `id`, `label`: what the moderation log says each kind of action did, to be followed by what it was done to ("hid", "lifted the ban on"), in `vocab.ModerationActionKind` order (`vocab.MODERATION_ACTIONS`) | [Moderation](moderation.md) |
| `report_outcomes` | `id`, `label`: what the log says of a `resolve_report` action that ended as `upheld` or `dismissed` ("upheld a report on", `vocab.REPORT_OUTCOMES`) | [Moderation](moderation.md) |
| `stances`, `outcomes` | `id`, `label`: how evidence bears on the claim ("Supports it") and what a site visit, survey or dig found ("Found it"), most helpful first, in `vocab.Stance` and `vocab.Outcome` order (`vocab.STANCES`, `vocab.OUTCOMES`) | [Evidence and discussion](evidence-and-discussion.md) |
| `credit_kinds` | `id`, `label`: what a finding's credits say each person did, to follow their name ("spotted it"), in `CreditKind` order (`confidence.CREDIT_WORDS`) | [Evidence and discussion](evidence-and-discussion.md) |
| `point_reasons` | `id`, `label`: where a member's points came from, `label` said to the person who got them and `about` to a moderator reading about them, by the reason each award is written with (`reputation.POINT_REASONS`). A tier reason is `tier_<tier>`, with the tier's label in the sentence, and `evidence_endorsed` stands for each `evidence_endorsed_<id>`. `second_looks` is the one source a moderator's list of members sums | [Accounts and drafts](accounts.md) |
| `help_kinds` | `id`, `name`, `line`: each kind of help in Help wanted, by `second_look`, a desk strand's id or a step code (`need_ground`, `need_official`), with what the people who do it are called ("Map detectives") and what the work is, in the order Help wanted offers them (`vocab.HELP_KINDS`) | [Confidence and second looks](confidence.md) |
| `activity_groups` | `id`, `label`, `kinds`: the groups of activity kinds the feed's "What" filter offers, in its order (`vocab.ACTIVITY_GROUPS`). Every kind the feed lists is in exactly one group, and the five kinds that are only notifications (`vocab.NOTIFICATION_ONLY_KINDS`) are in none | [Activity](activity.md#the-activity-feed-in-the-interface) |

### `layers`

The layer catalogue, from `layers.build_layers` with the record tiles' address given the current token (`services.meta.build_layers_for`).

| Field | Holds |
|---|---|
| `views` | The main and comparison layers, grouped `lidar`, `imagery`, `historic`, `map`, `geology` in that order. A `raster` view has `tiles`, `tile_size`, `minzoom`, `maxzoom`, `bounds` and `default`. The one `raking` view is drawn in the browser from `dem`. Every view carries `attribution`, `licence`, `licence_url` and `reuse` |
| `dem` | The elevation tiles: `tiles`, `tile_size`, `encoding` (`terrarium`), the zooms and the terms |
| `overlays` | `openmaptiles` (`tilejson`, `glyphs`, `default_opacity` and terms), `records` (`tiles`), `findings` and `coverage`. The findings overlay is fetched from `GET /findings?format=geojson` and never tiled |
| `initial_view` | `center` as longitude then latitude, and `zoom` |

Every layer someone else publishes carries its attribution, licence and reuse class ([Decision 0004](decisions/0004-field-club-is-non-commercial.md)). What each layer is, and which are offered or held back, is [Map](map.md)'s, and the terrain views and their tokens [Terrain](terrain.md)'s.

### `sources`

The same list, in the same order and shape, as `GET /sources`: every enabled source (`schemas.records.SourceOut`, `services.meta.list_sources`). What each field means is [Records](records.md)'.

### `notices`

| Field | Holds |
|---|---|
| `field_visit` | Lines for a visit to the ground, by nation: `england`, `scotland`, `wales`, `northern_ireland` (`vocab.FIELD_VISIT_NOTICES`) |
| `field_visit_16_17` | Shown with them to an account in the 16 to 17 band |
| `sensitivity` | The general sentence about protected places (`vocab.SENSITIVITY_NOTICE`) |
| `find_reporting` | Where to report an object found, by nation, each `{scheme, url, text}`, `url` null where there is no one address (`vocab.FIND_REPORTING`, [Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md), item 9) |

### `terrain`

| Field | Holds |
|---|---|
| `fine_minzoom` | The zoom from which terrain is drawn from the 1 m data |
| `catalogue_tiles` | How many 5 km tiles of 1 m elevation exist |
| `mirrored_tiles` | How many the mirror holds, or null when it couldn't be listed |
| `overview` | `built` (null when its state couldn't be read), `built_at`, `tiles`, and `covers_mirror`, whether the build holds every tile the mirror holds |

What these mean is [Terrain](terrain.md)'s.

### `ladder`

The confidence engine's `Thresholds`, every field once, and the role weights, read from the engine at each request and never copied (`services.meta.build_ladder`, `services.confidence.THRESHOLDS`, `vocab.role_weight`).

| Field | Holds |
|---|---|
| `weights` | Every role's weight: `member`, `trusted`, `expert`, `moderator`, `admin`. `parseMeta` checks the first three, and the interface reads `moderator` and `admin` as optional |
| `seen` | `weight`, `observers`, `ratio` |
| `corroborated` | `strands`, `class_agreement`, `class_people`, `class_support` |
| `probable` | `check_weight`, `check_margin`, `seen_without_reviewer` |
| `evidence` | `endorsement_weight`, `known_weight` |
| `disputed` | `weight`, `ratio_low`, `ratio_high` |
| `ruled_out` | `unseen`, `ratio`, `explanation` |

What each number decides is [Confidence](confidence.md)'s. The ratios are sent as floats: `disputed.ratio_low` and `ruled_out.ratio` are 0.33 in the engine itself, and the others are `2 / 3` as a float.

### `limits`

Numbers the interface used to copy from the server, each read from the constant the server checks, in groups. A client reads the key and each group as optional, because a server older than it sends none, and says in its own code what it does without one.

| Group | Fields | Read from |
|---|---|---|
| `profile` | `max_points`, `max_samples` | `terrain.service.MAX_PROFILE_VERTICES` and `MAX_PROFILE_SAMPLES` |
| `moderation` | `trusted_at_points` | `services.reputation.TRUSTED_AT` |
| `records` | `query_max_chars`, `features_from_zoom`, `square_precision_m` | `services.records.MAX_QUERY_CHARS`, `services.record_tiles.FEATURES_FROM_ZOOM` and `services.records.SQUARE_PRECISION_M`. The interface doesn't read the last two yet: the map's style needs the zoom when it is built, and an older server would leave it nothing to use, so its copies go one deploy after these are served |
| `scan` | `max_exclude`, `max_seconds`, `max_findings`, `max_coverage_km2` | `services.squares.MAX_EXCLUDE`, `MAX_SECONDS`, `MAX_FINDINGS` and `MAX_COVERAGE_KM2` |

### `shapes`

The limits on a finding's line or shape and the curve's name, from `services.shapes` and `services.looked_at`. They are described in [Findings](findings.md#limits).

## The interface's client

`frontend/src/api/client.ts` is the one place the interface talks to the API.

- `apiFetch(path, request)` asks `/api/v1` + `path`, with the session cookie (`credentials: "include"`) and `Accept: application/json`. Every method but GET and HEAD carries `X-OpenAntiquity-Client: web`. A list in `query` is sent as a repeated parameter. A body is sent as JSON, or a `file` as itself with its own type. `cache` passes through to `fetch`.
- A failed answer becomes an `ApiError` with `status`, `code` and `message` from the envelope, `details` when it is an object, `fields` when `details` is a list of `{field, message}`, `requestId` from the envelope or `X-Request-ID`, `retryAfterMs` from `Retry-After`, and `note` from the envelope (null when it has none). An answer without the envelope gets the code `http_<status>`, and a 502, 503 or 504 a message saying the server may be restarting. A dropped connection is status 0, `network_error`, and a reply that isn't JSON is `bad_response`.
- Every 401 is told to `onUnauthorised` listeners and every 403 to `onForbidden` listeners, which is how the session learns someone was signed out or still owes the welcome step.
- `isTransient` is true for status 0 or a 5xx. `isEndpointMissing` is true for 404, 405 or 501, and `useOptionalEndpointQuery` stops asking an endpoint the server answered that way.
- `apiUpload` posts a file through `XMLHttpRequest` so it can report progress, with the same errors and listeners.
- A failure is kept for a problem report unless the caller aborted it or listed its status in `expected` (`api/failures.ts`, described in [The interface](interface.md)).
- `api/geo.ts` reads `GET /geo/point` and checks the answer (`fetchGeoPoint`, `parseGeoPoint`, `GeoPointError`, `isFromFineData`). What the route answers is [Terrain](terrain.md)'s. `api/guards.ts` holds the shape checks the parsers share, such as `isRecord` and `isFiniteNumber`.

### Generated types

`pnpm gen:api` (`frontend/scripts/gen-api.mjs`) runs `uv run fieldclub-openapi` in `backend/` and writes two files: `src/api/schema.d.ts`, the types `openapi-typescript` makes from the schema, and `src/api/paths.ts`, every path below `/api/v1` with its parameters as `{name}`. Nothing is written unless both steps succeed. It then type-checks `scripts/schema-compat.ts` with `tsconfig.schema.json`, which fails when the generated `Meta` no longer fits the hand-written one in `src/api/meta.ts`. Both generated files are committed. Feature folders take their request and response types from `schema.d.ts`.

### Reading `/meta`

`useMeta` (`src/api/useMeta.ts`) fetches `/meta` once and keeps it for the life of the page, retrying a transient failure once after 600 ms. `fetchMeta` hands the answer to `parseMeta`. When `parseMeta` refuses it, `fetchMeta` asks once more with `cache: "reload"`, past the browser's cache. A second refusal fails the query. The shell then shows nothing but "The map couldn't start", the parser's message and "Try again" (`BootScreen` in `features/shell/Shell.tsx`).

The page keeps a second copy beside that one, `useNewerMeta`. It starts as the first, and is asked for again every 30 minutes (`NEWER_META_CHECK_MS`) and when the window regains focus after that long, with one request however many components read it. Every request for it goes past the browser's cache (`fetchFreshMeta`). The first copy is never replaced, because the map is built from it and a changed copy would build the map again. Two things read the newer copy as it arrives: the tile addresses ([Map](map.md#keeping-tile-addresses-current)) and the rules of a finding's next steps ([Evidence and discussion](evidence-and-discussion.md#what-would-move-it-up)). `useAskingMetaAgain` asks for it at once when a component meets something neither copy names, and not again while that stays the thing missing. It says it is asking until the answer comes or the ask fails, and for no longer than ten seconds (`META_ASK_WAIT_MS`), since a request can hang. An answer that can't be read, or none, leaves both copies as they were.

`parseMeta` (`src/api/meta.ts`) checks what the interface can't work without and throws `MetaError` for anything else:

- `app.name`, `app.contribution_licence` and `app.contribution_licence_url` as text, and `app.contact`, `app.commit` and `app.report_email` each text or null, so each must be present, `app.preview_pull_request` a whole number above 0 when present, and `app.source_url` text when present;
- `auth.providers`, each with `id`, `label` and `enabled`, and `auth.age_bands`, a list of text when present;
- every `vocab` list but `step_causes`, `roles`, `activity_groups`, `moderation_targets`, `moderation_actions`, `report_outcomes`, `stances`, `outcomes`, `credit_kinds`, `point_reasons` and `help_kinds`, each `sensitivity_levels` item's words and `exact_for`, and its `downloads` as text or null when present, each evidence kind's `follow_up`, each link term's `id` and `label`, each next step's `id`, words, `met_by` and `evidence_kinds`, and each record category's `id`, and its `colour` as something MapLibre reads (`isColour`);
- `vocab.step_causes`, `vocab.roles`, `vocab.activity_groups`, `vocab.moderation_targets`, `vocab.moderation_actions`, `vocab.report_outcomes`, `vocab.stances`, `vocab.outcomes`, `vocab.credit_kinds` and `vocab.point_reasons`, when present, lists whose items each have an `id` and a `label`, and `vocab.help_kinds`, when present, a list whose items each have an `id`, a `name` and a `line`, each role a `hint`, each point reason an `about`, each group a list of `kinds` and each moderation target a `phrase` and a `this_phrase`. A server older than the field leaves it out;
- `sources` a list, and `notices.field_visit_16_17` and `notices.find_reporting`;
- every number in `shapes` and its `curve`, and every number in each part of `ladder` (`LADDER_FIELDS`);
- `terrain.fine_minzoom` and `terrain.overview.built`;
- the layer catalogue: views with unique ids, a title, a known group and type, tiles, tile size, a zoom range that runs forwards and bounds of four numbers, at most one raking view; `dem` with tiles, tile size, zooms and a `terrarium` or `mapbox` encoding; overlays with unique ids, a title, at most one of each type and what each type needs; and `initial_view`.

It checks nothing else. In particular it doesn't check `app.version`, `auth.dev_login`, `auth.terms`, the layers' terms, `notices.field_visit` and `notices.sensitivity`, `terrain.catalogue_tiles`, `terrain.overview.built_at` and `tiles`, the items of the other vocabularies, or the `sources` items. `terrain.mirrored_tiles` and `terrain.overview.covers_mirror` aren't in the interface's `Meta` type.

## Tests

`backend/tests/api/test_meta.py` holds `/meta`'s keys, each vocabulary's shape, the providers, the notices, the caching, the next-step rules and the ladder to the code that makes them. `tests/test_routes.py` lists every route, and `tests/test_security.py` checks the headers, the policy, the body limit, the tile limits and that production serves no docs. The middleware and helpers have their own: `test_errors.py`, `test_ratelimit.py`, `test_request_ids.py`, `test_redirects.py`, `test_http.py`, `test_main.py`, `test_frontend_paths.py` and `tests/auth/test_csrf.py`. The interface's are beside the code in `frontend/src/api/`: `client.test.ts`, `meta.test.ts`, `useMeta.test.ts`, `failures.test.ts`, `expectedFailures.test.ts` and `geo.test.ts`.

## Constraints

- **A required field of `/meta` ships first.** A field `parseMeta` requires has to be in the API's answer in the same release as the interface that requires it, or an earlier one. Otherwise the new interface, reading the old server's `/meta` after asking past the cache, refuses it and shows only "The map couldn't start". An earlier version serving beside a new one during a deploy is the case to plan for.
- **A new host goes in a catalogue first.** The policy's `img-src` and `connect-src` list only the hosts in `layers.py` and `data/live_sources.json`, so the browser refuses tiles, images or live records from any other. A host the interface uses has to be added there, as an https address, before it is used. The policy is worked out once when the app is built, so a host added to a list at run time isn't in it.
- **A new route needs its row.** `tests/test_routes.py` fails for a route `ROUTES` doesn't list: it must say whether it is a write and who may make it, how it leaves hidden things out, whether it is public, and name its leak test when it returns a position.
- **The client header can't be skipped.** Only an exact path in `FORM_POST_CALLBACK_PATHS`, for POST, is exempt. A pattern can't be.
- **Rate limits are per process.** With several machines each keeps its own buckets.
- **No inline script.** The app shell must not hold an inline `<script>`, and editing its inline `<style>` changes the hash the policy allows, worked out from the built `index.html`.
- **The service stays bound to `0.0.0.0`.** The address it listens on is `FIELDCLUB_HOST`, set to `0.0.0.0` in `infra/Dockerfile`, and the header named by `FIELDCLUB_CLIENT_IP_HEADER` is believed from any sender ([The caller's address](#the-callers-address)). Only requests through Fly's proxy reach that address, so don't change the bind address. The reasoning is in [Decision 0048](decisions/0048-the-service-binds-0-0-0-0-so-only-requests-through-fly-s-proxy-reach-it.md), proposed and awaiting the owner.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| The app, its middleware and the frontend fallback | `backend/src/fieldclub/main.py` |
| Security headers, the policy and the body limit | `backend/src/fieldclub/security.py` |
| The client header | `backend/src/fieldclub/auth/csrf.py` |
| Redirects from the site's other names | `backend/src/fieldclub/redirects.py` |
| Request ids | `backend/src/fieldclub/request_ids.py` |
| Errors | `backend/src/fieldclub/errors.py` |
| Rate limits | `backend/src/fieldclub/ratelimit.py` |
| Paging, boxes and request bodies | `backend/src/fieldclub/schemas/common.py` |
| Router helpers and caching | `backend/src/fieldclub/api/deps.py` |
| The meta document | `backend/src/fieldclub/api/meta.py`, `services/meta.py`, `schemas/meta.py` |
| The outbound client | `backend/src/fieldclub/http.py` |
| The interface's client, generated types and `/meta` parser | `frontend/src/api/client.ts`, `schema.d.ts`, `paths.ts`, `meta.ts`, `useMeta.ts`, `geo.ts`, `guards.ts`, `frontend/scripts/gen-api.mjs`, `schema-compat.ts` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Why outbound HTTP has more than one client | Decision 0001, point 3, says one shared client. `safe_fetch` keeps a guarded client of its own for addresses others chose, and the GB1900 gazetteer connector builds one for its certificate. Both are deliberate, and no decision record holds why | [Decisions to write](../plans/decisions-to-write.md), WS2 |
| The disputed share | `ladder.disputed.ratio_low` and `ladder.ruled_out.ratio` are 0.33, not an exact fraction | [Interface leftovers](../plans/interface-leftovers.md) |
| Which parts of moderation a role opens | Copied from the server's checks into `isModerator`, `isAdmin` and `mayApprovePhotos` (`features/moderation/access.ts`) | [Interface leftovers](../plans/interface-leftovers.md) |
| The zoom from which records are drawn one by one, and the precision of a square | Served in `limits.records`, and still held by the interface as `RECORD_FEATURES_FROM_ZOOM = 12` and `SQUARE_PRECISION_M = 1000` in `map/overlayLayers.ts`, to be removed one deploy after the fields went live | [Interface leftovers](../plans/interface-leftovers.md) |
| A profile's caps | `MAX_DISPLAY_NAME`, `MAX_BIO` (`features/account/AccountPage.tsx`) and `HANDLE_MAX_LENGTH` (`features/account/handles.ts`) | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0001 — Plain synchronous endpoints](decisions/0001-synchronous-endpoints.md)
- [Decision 0002 — Accounts are required to save](decisions/0002-accounts-required-to-save.md)
- [Decision 0004 — Field Club is non-commercial](decisions/0004-field-club-is-non-commercial.md)
- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0009 — Contributors are 16 or over and there is no private messaging](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)
- [Decision 0013 — Moderators hide what others posted and every moderation route needs the welcome step](decisions/0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.md)
- [Decision 0016 — Terrain requests never wait for elevation and tiles draw on threads of their own](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md)
- [Decision 0048 — The service binds 0.0.0.0, so only requests through Fly's proxy reach it](decisions/0048-the-service-binds-0-0-0-0-so-only-requests-through-fly-s-proxy-reach-it.md) (Proposed)
- [Decision 0049 — Answers are private unless they are the same for everyone, and findings never come as tiles](decisions/0049-answers-are-private-unless-they-are-the-same-for-everyone-and-findings-never-come-as-tiles.md) (Proposed)
- [Decision 0050 — Each address may ask for 2,400 tiles a minute, and the render queue keeps drawing within the server's means](decisions/0050-each-address-may-ask-for-2-400-tiles-a-minute-and-the-render-queue-keeps-drawing-within-the-server-s-means.md) (Proposed)
- [Decision 0068 — The interface refuses a /meta it can't read, asks once more past the cache, and then doesn't start](decisions/0068-the-interface-refuses-a-meta-it-can-t-read-asks-once-more-past-the-cache-and-then-doesn-t-start.md) (Proposed)
- [Decision 0069 — Endpoints stay synchronous, with the terrain tiles async and two outbound clients beside the shared one](decisions/0069-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md) (Proposed)
- [Decision 0060 — A shape from a client is checked for empty and short parts before GEOS sees it](decisions/0060-a-shape-from-a-client-is-checked-for-empty-and-short-parts-before-geos-sees-it.md) (Proposed)
