# Layout and conventions

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

This doc covers what every part of OpenAntiquity shares: the stack, where each module and folder lives, how settings are read, the conventions every module follows, the licence, and where hosting is described. Its code is the repository root, `backend/pyproject.toml`, the top-level modules of `backend/src/fieldclub/` (`__init__.py`, `config.py`, `errors.py`, `db.py`, `vocab.py`, `http.py`, `release.py`, `main.py`), and the frontend's `package.json`, `vite.config.ts` and `tsconfig` files. The rules every route follows are in [API](api.md), the tables and how the schema is made in [Data model](data-model.md), and how each suite runs in [Testing](testing.md).

## Names

The product is called OpenAntiquity wherever a person outside can see it, and the code calls it `fieldclub` ([Decision 0017](decisions/0017-the-public-name-is-open-antiquity-and-internal-identifiers-stay-fieldclub.md)).

| OpenAntiquity | `fieldclub` |
|---|---|
| The interface, the API's title and text, emails | The Python package `fieldclub` and the frontend package `fieldclub-frontend` |
| `APP_NAME` in `fieldclub/__init__.py` and in `frontend/src/features/placeholders.tsx` | The `FIELDCLUB_*` settings |
| The outbound `User-Agent`, `OpenAntiquity/<version>` with ` (+<contact>)` when `FIELDCLUB_CONTACT` is set (`Settings.outbound_user_agent`) | The commands `fieldclub-api`, `fieldclub-ingest`, `fieldclub-jobs`, `fieldclub-openapi`, `fieldclub-release` and `fieldclub-terrain` |
| The cookies `__Host-openantiquity_session` (`openantiquity_session` over plain http), `openantiquity_oauth`, `openantiquity_email_link` and `openantiquity_email_known` | The CSS class prefix `fc-` |
| The request header `X-OpenAntiquity-Client` (`CLIENT_HEADER` in `config.py`) | The browser storage keys, which start `fieldclub.`, such as `fieldclub.drafts` |
| Download names, such as `openantiquity-photo-<id>.<ext>`, and an export's id column `openantiquity_id` (`services/exports.py`) | The local database, its user and its Compose project, and the event channel `fieldclub_events` (`services/activity.py`) |
| The site's address, `https://openantiquity.org` (`FIELDCLUB_PUBLIC_URL` in `fly.toml`) | The image's user and its folders, such as `/tmp/fieldclub/var` (`infra/Dockerfile`), and the Google Cloud project `fieldclub-uk` |

On Fly the cloud resources carry the public name. The organisation is `openantiquity`, the two apps are `openantiquity` and `openantiquity-jobs` (`fly.toml`, `infra/fly/jobs.toml`), the buckets are `openantiquity-cache`, `openantiquity-photos` and `openantiquity-elevation`, and the database cluster is `openantiquity` ([Decision 0018](decisions/0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md)). The internal name `fieldclub` holds for the package, the settings prefix, the commands, the CSS prefix, the browser's storage keys, the local database and the event channel.

Both names are reserved as handles and as display names (`RESERVED` and `RESERVED_DISPLAY_NAMES` in `auth/handles.py`). The site's other names, `www.openantiquity.org` and the `.com` and `.co.uk` names with and without `www.`, are answered 308 to the same path on the site's address (`FIELDCLUB_REDIRECT_HOSTS` in `fly.toml`, `redirects.py`). The contact address sent with the `User-Agent` and shown on the about page is `help@openantiquity.org`, a role address that forwards to the owner (`FIELDCLUB_CONTACT` in `fly.toml`, and the same in the jobs' and the previews' files).

## Stack

| Part | What it uses |
|------|--------------|
| Backend | Python 3.12 (`requires-python = ">=3.12,<3.13"`), FastAPI, uvicorn, SQLAlchemy 2 with a synchronous engine on psycopg 3, GeoAlchemy2, Pydantic 2 and pydantic-settings, shapely, pyproj, httpx, boto3 for S3, paramiko for Defra's SFTP supply, joserfc for sign-in tokens, Pillow for photos, feedparser, pyogrio, email-validator and python-multipart |
| Database | PostgreSQL 17 with PostGIS, and the extensions `postgis`, `pg_trgm` and `citext` (`EXTENSIONS` in `db.py`). Locally and in CI the `imresamu/postgis:17-3.5` image, locally on port 54329 (`infra/docker-compose.yml`). The production cluster's PostGIS version is in [`infra/README.md`](../../infra/README.md) |
| Terrain | numpy, scipy, rasterio and rio-tiler. Tiles are drawn on demand and cached ([Terrain](terrain.md)) |
| Frontend | TypeScript 5.9 in strict mode, React 19, React Router 8, Vite 8, MapLibre GL JS 6.17.0, TanStack Query 5, Zustand 5, lucide-react icons |
| Checks | ruff and pyright for the backend, Biome and `tsc` for the frontend. pytest against a real PostGIS, Vitest with jsdom, Playwright for end-to-end ([Testing](testing.md)) |
| Packaging | uv for the backend (`uv_build`, the `dev` dependency group on by default), pnpm for the frontend. One container image for the service and every job (`infra/Dockerfile`) |

Endpoints are plain `def` functions that FastAPI runs in its thread pool. Only the event stream and the two terrain tile routes are `async`, and the photo upload's body is read by an `async` dependency while its endpoint stays `def`. The tiles are drawn on threads of their own (`terrain/workers.py`). [API](api.md) holds the rule, and the reasons are in [Decision 0048](decisions/0048-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md) and [Decision 0016](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md).

## Layout

The tables below list every top-level module and folder. A new top-level module, package or folder in any of these places gets a row here in the same change.

### The repository root

| Path | What it holds |
|---|---|
| `backend/` | The API, the terrain renderer, ingest and the jobs |
| `frontend/` | The interface |
| `infra/` | The deployment, its scripts and the local database |
| `docs/` | Design, architecture, decisions, plans, handoffs and the source catalogue |
| `.github/workflows/` | `ci.yml` on pushes to `main` and on pull requests, skipping its three slow jobs on a pull request into `main` that changes documents alone; `deploy.yml`, run by hand, deploys the web app to Fly, then builds the jobs app's image and moves its hourly machine; `preview.yml` on `pull_request_target`, and on CI's run for a review through `workflow_run`, runs `main`'s `infra/preview_pr.py` and `infra/fly_previews.py` in four jobs to deploy a pull request's preview; `refresh-check.yml` runs `infra/refresh_issue.py` every morning at 10:23 UTC; `credential-check.yml` runs `infra/credential_issue.py` every morning at 08:41 UTC; `template-check.yml` asks `infra/fly_snapshot.py` the previews' template's age every morning at 07:47 UTC; `agent-look.yml` has the issue agent answer an issue a maintainer labels `agent:look`; `agent-lockdown-check.yml`, run by hand, checks on GitHub's runner that the issue agent can't read outside the checkout or under `.git`; `agent-fix.yml` has the issue agent, run in sandboxes systemd makes, write a failing test and the change for an issue a maintainer labels `agent:fix`, and a second job check the work and push it to `claude/issue-N` ([Issue agent](issue-agent.md)); `agent-landed.yml`, on each push to `main`, dispatches the build of each plan the push landed and rebases each agent pull request that conflicts with `main` ([Issue agent](issue-agent.md#after-a-push-to-main)); `docs-site.yml`, on pushes to `main` and by hand, builds `main`'s docs and runs `docs/scripts/publish-site.sh` to put them on the `gh-pages` branch, and when CI's run for a pull request or a review ends, runs `main`'s `infra/docs_preview.py` to publish the site that run built as the pull request's docs preview ([Publishing](#publishing)) |
| `.github/ISSUE_TEMPLATE/` | The issue forms for a bug and an idea, and `config.yml`, which keeps blank issues open for "Report a problem" |
| `fly.toml` | The web app on Fly.io. `fly deploy` runs from the root and reads it there |
| `book.toml` | mdBook's settings for the docs site ([The docs as a site](#the-docs-as-a-site)) |
| `LICENSE` | The GNU AGPL version 3, which the project's own code is under |
| `README.md` | What the project is, how to run it, and which licence covers what |
| `CLAUDE.md` | The rules and commands for contributors and agents |
| `CHANGELOG.md` | What each dated release changed |
| `SECURITY.md` | How to report a security problem privately |
| `.gitignore`, `.dockerignore`, `.tldrignore` | What git, the image build and the `tldr` tool leave out. `var/`, the runtime data, and `.book/`, the docs site's build, are ignored by git |

### `backend/`

| Path | What it holds |
|---|---|
| `pyproject.toml` | The uv project: dependencies, the six commands, and the pytest, coverage, ruff and pyright settings |
| `uv.lock`, `.python-version` | The locked dependencies and the Python version |
| `.env.example` | Every setting with its default and what it does. Never a real `.env` |
| `src/fieldclub/` | The package, below |
| `tests/` | The tests, grouped by area. `conftest.py` owns the database fixtures, `test_routes.py` lists every route, `tests/infra/` covers the scripts in `infra/`, `tests/docs/` holds every test that reads a document, the docs site's build among them, `document_guard.py` fails any other test that opens one, and `README.md` says how to run them |

The top-level modules of `backend/src/fieldclub/`:

| Module | What it holds |
|---|---|
| `__init__.py` | `APP_NAME` and `__version__`, read from the installed package |
| `config.py` | `Settings`, read from `FIELDCLUB_*` variables, and the Defra SFTP credentials (`DefraSftpSettings`) |
| `db.py` | The engine, `SessionLocal`, the `get_db` dependency, `Base`, and `create_schema()`, which `python -m fieldclub.db` runs. [Data model](data-model.md) describes each |
| `errors.py` | The `AppError` hierarchy shared by more than one module, and the JSON error handlers |
| `main.py` | `create_app()`, with routers found in `fieldclub.api` and the middleware, and the `fieldclub-api` and `fieldclub-openapi` commands |
| `release.py` | `fieldclub-release`, what a deploy runs first: the mirror check, then the schema |
| `vocab.py` | Every stored enumeration with the words shown for it, `stored_class`, and the contribution licence |
| `http.py` | The one shared outbound `httpx.Client` |
| `safe_fetch.py` | Fetching an address someone else chose, guarded against request forgery, on a client of its own |
| `security.py` | The security headers and Content-Security-Policy on every answer, and the request body limit |
| `request_ids.py` | Each request's id: the `X-Request-ID` header, the error body's `request_id`, and the id on log lines |
| `redirects.py` | The site's other names, answered 308 to `FIELDCLUB_PUBLIC_URL` |
| `ratelimit.py` | In-memory token buckets as FastAPI dependencies |
| `storage.py` | The `Storage` protocol, local disk and S3, and the process's one S3 client |
| `layers.py` | The map layer catalogue the API serves in [`GET /meta`](api.md#the-meta-document) |
| `credits.py` | Each source's short licence name and the credit line shown beside the map |
| `gridref.py` | British and Irish grid references, to and from WGS84 |

The packages of `backend/src/fieldclub/`:

| Package | What it holds |
|---|---|
| `api/` | One router module per domain, each exposing `router`, plus `deps.py` for shared dependencies. A module that sets `MOUNT_AT_ROOT = True` is mounted at the root, and one with a `dev_router` has it mounted only for the development sign-in |
| `schemas/` | Pydantic request and response models, one file per domain, with the bases `ApiModel` and `RequestModel` in `common.py` |
| `services/` | Business logic, with no FastAPI imports |
| `models/` | The tables, one file per domain, all imported by `models/__init__.py`, and `extras.sql` for what the models can't declare |
| `auth/` | Accounts, sessions, cookies, the welcome step, handles, provider sign-in and the emailed link ([Accounts](accounts.md)) |
| `terrain/` | Elevation sources, the mirror, visualisations, tile rendering and its caches, the national overview, and `fieldclub-terrain` ([Terrain](terrain.md)) |
| `ingest/` | The connector base, registry, runner and `fieldclub-ingest`, with `adapters/`, `connectors/` and `reference/`, the gazetteer and boundary loaders ([Ingest](ingest.md)) |
| `jobs/` | `fieldclub-jobs`: the channel scan, the source refresh, `due`, which the hourly machine runs, `purge-sign-ins` and `add-channel` |
| `data/` | `live_sources.json` and `deep_links.json`, generated from `docs/sources/worklists/` by `tests/records/context_data.py` and never edited by hand |

### `frontend/`

| Path | What it holds |
|---|---|
| `package.json`, `pnpm-lock.yaml` | Dependencies and the scripts: `dev`, `dev:fixtures`, `build`, `preview`, `typecheck`, `lint`, `format`, `test`, `test:watch`, `e2e`, `e2e:full`, `shots`, `gen:api` |
| `.env.example` | The dev server's one switch, `VITE_USE_FIXTURES`, copied to `.env.local`. Nothing in it is secret |
| `vite.config.ts` | The dev server on 5173 and the preview on 4173, both proxying `/api` and `/tiles` to the API, the build, and Vitest's settings |
| `tsconfig.json`, `tsconfig.node.json`, `tsconfig.schema.json` | Type checking for `src`, for the configuration files and browser tests, and for `scripts/schema-compat.ts` |
| `biome.json` | Lint and format rules |
| `index.html`, `public/` | The page shell and `favicon.svg` |
| `scripts/` | `gen-api.mjs`, which writes `src/api/schema.d.ts` and `src/api/paths.ts` from the backend's OpenAPI document, and `schema-compat.ts`, which fails when `/meta` no longer fits the interface's types |
| `e2e/`, `e2e-full/`, `playwright*.config.ts` | Browser tests against fixtures, browser tests against a real backend, and design screenshots ([Testing](testing.md)) |

`frontend/src/`:

| Path | What it holds |
|---|---|
| `main.tsx`, `App.tsx` | The entry point, which loads the tokens and base styles, and the app with its query client and router |
| `vite-env.d.ts` | The types of Vite's environment variables |
| `api/` | The API client, the generated `schema.d.ts` and `paths.ts`, the `/meta` reader and how failures are kept ([API](api.md)) |
| `map/` | MapLibre setup, the layer panel, compare, terrain controls, markers and tile notices ([Map](map.md)) |
| `ui/` | Shared components, hooks and the design tokens (`tokens.css`, `tokens.ts`) |
| `test/` | Test helpers, fakes and fixtures |
| `features/` | One folder per feature, below |

`frontend/src/features/` holds one folder per feature. The table names the area doc that covers each.

| Folder | What it holds | Area doc |
|---|---|---|
| `shell/` | The frame, the mode rail, the tab bar and navigation | [Interface](interface.md) |
| `placeholders.tsx` | `APP_NAME`, the window title, and the panel for an address that leads nowhere | [Interface](interface.md) |
| `explore/` | The list of findings in view | [Marking and Explore](marking-and-explore.md) |
| `findings/` | The findings data the map and the lists share | [Marking and Explore](marking-and-explore.md) |
| `mark/` | Marking a finding and changing its shape | [Marking and Explore](marking-and-explore.md), with shapes, keeping and suggestions in [Findings](findings.md) |
| `finding/` | A finding's page | [Evidence and discussion](evidence-and-discussion.md), and [Confidence](confidence.md) for the second look on a finding's page |
| `drafts/` | Drafts kept in the browser, signed in or out | [Accounts](accounts.md) |
| `review/` | Second looks | [Confidence](confidence.md) |
| `help/` | Help wanted | [Confidence](confidence.md) |
| `mentions/` | Mentions and their cards | [Evidence and discussion](evidence-and-discussion.md) |
| `photos/` | Photo upload and display | [Evidence and discussion](evidence-and-discussion.md) |
| `records/` | Records, their page, search, live sources and each source's credit line | [Records](records.md) |
| `search/` | The search box | [Records](records.md) |
| `layers/` | Terrain tools, coverage and the height profile | [Map](map.md) |
| `scan/` | Scanning a square | [Investigations](investigations.md) |
| `investigations/` | Investigations and their notes | [Investigations](investigations.md) |
| `account/` | Sign-in, the welcome step and the account page | [Accounts](accounts.md) |
| `people/` | People's pages | [Accounts](accounts.md) |
| `activity/` | The activity feed and the live stream | [Activity](activity.md) |
| `notifications/` | Notifications | [Activity](activity.md) |
| `reports/` | Reporting a post | [Moderation](moderation.md) |
| `moderation/` | The moderation queues, the log and members | [Moderation](moderation.md) |
| `guide/` | The guide | [Interface](interface.md) |
| `about/` | The about page and credits | [Interface](interface.md) |
| `problem/` | "Report a problem" | [Interface](interface.md) |

### `infra/`

[`infra/README.md`](../../infra/README.md) describes each file in this folder in its own table, and is the runbook for what they do.

| Path | What it holds |
|---|---|
| `README.md` | The deployment runbook, with sizing and cost |
| `Dockerfile` | One image for the service and every job: the frontend built, then the backend serving it |
| `docker-compose.yml` | The local PostGIS on port 54329 |
| `fly/jobs.toml` | The jobs app's settings, read by `fly_jobs.py`. It isn't a `fly.toml` |
| `fly_jobs.py` | Builds the jobs app's image, starts each job as a Fly machine, and keeps the hourly one on the current image |
| `fly/preview.toml` | The web app's configuration for a pull request's preview, deployed by `fly_previews.py` |
| `fly/preview-slots.toml` | The ten preview slots and their database machines, read by `fly_previews.py`. It isn't a `fly.toml` |
| `fly_previews.py` | Gives a pull request one of ten preview slots, deploys it there and gives the slot up, for `.github/workflows/preview.yml` and by hand. The workflow runs `main`'s copy and hands it the pull request's checkout as a folder to build |
| `preview_pr.py` | Decides, for `.github/workflows/preview.yml`, whether a run deploys, releases, waits for a maintainer's go-ahead or does nothing, and writes the preview's comment |
| `docs_preview.py` | Decides, for the `preview` job of `.github/workflows/docs-site.yml`, whether the site a CI run built becomes its pull request's docs preview, checks the built site, and writes the docs preview's comment. It imports `preview_pr.py` from beside itself for the rules the two share ([Docs previews](#docs-previews)) |
| `ci_changes.py` | Says whether a CI run's change touches documents alone, for the gate in `.github/workflows/ci.yml`, which runs `main`'s copy for a pull request into `main` ([Testing](testing.md#a-change-to-documents-alone)) |
| `fly/snapshot.sh`, `fly/snapshot.toml`, `fly_snapshot.py` | The nightly copy of the live database into the previews' template: the copy, run in the PostGIS image, its settings, and the script that keeps its daily machine and reads the template's age |
| `fly-secrets.sh` | Sets an app's secrets on Fly without showing them |
| `refresh_issue.py` | Keeps one GitHub issue open while the nightly refresh is behind |
| `credentials.toml` | When each credential the workflows use expires, with its environment, its secret names and where the runbook says how to renew it |
| `credential_issue.py` | Keeps one GitHub issue open while a credential in `credentials.toml` expires within 21 days or has expired |
| `kept_issue.py` | Keeps one issue open under a label while something is wrong. `refresh_issue.py` and `credential_issue.py` import it from beside themselves |
| `agent_issue.py` | Gates the issue agent's look, writes the issue's text for it to read, checks its answer and posts it, for `.github/workflows/agent-look.yml`, and plants and judges the lockdown self-test for `.github/workflows/agent-lockdown-check.yml` |
| `agent_fix.py` | Decides whether a run of the issue agent's fix writes a plan, builds a landed plan or fixes, chooses its branch, writes its brief, checks the bundle of the agent's commits as a stranger's and pushes it to the run's branch, opens the pull request and posts the comment, for `.github/workflows/agent-fix.yml`. It imports `agent_issue.py`, `agent_rules.py`, `agent_runner.py`, `agent_sandbox.py`, `agent_time.py`, `agent_words.py` and `ci_changes.py` from beside itself |
| `agent_landed.py` | After each push to `main`, for `.github/workflows/agent-landed.yml`: dispatches `agent-fix.yml` once for each plan the push landed, and rebases each open agent pull request that conflicts with `main` or adds a decision number `main` holds, renumbering by `docs/scripts/doctool.py renumber`, running `main`'s two docs checks, pushing with `--force-with-lease` and commenting once for each head. It imports `agent_fix.py`, for `landed_plan`, `agent_issue.py`, `agent_rules.py`, `agent_runner.py` and `agent_words.py` from beside itself |
| `agent_words.py` | The words of the fix run's comment on the issue, of its pull request's description and of the brief's sections for a plan run and a build run, with the escaping and cutting of the agent's own words in them, and the names `agent_fix.py` shares with them: the label and the states `open` writes. It says what the run fetched from the hosts and the count `push` worked out, each host held to a host's name. It imports `agent_fetch.py`, `agent_issue.py`, `agent_rules.py` and `agent_runner.py`, and never `agent_fix.py` |
| `agent_time.py` | Where a fix run's session spent its time: writing and reading the times `agent_runner.py session` notes for each line of the log, the summary `pack` records and prints, held to a tool's name in a fixed pattern and a command's word from a fixed list, and the shape `agent_fix.py push` holds that summary to. `agent_runner.py`, `agent_sandbox.py` and `agent_fix.py` import it, and it imports none of the other scripts |
| `agent_sandbox.py` | The fix run's units and its fetcher's services, imported by `agent_runner.py`, `agent_check.py` and `agent_fix.py` and never run as a program: the paths, `start`, through which every process of the runner's and the check's is started, and `boxed`, which runs one command as the user `agent` in a transient systemd unit and stops it by name when it outlives its limit. Its `Fetcher` starts Smokescreen and `agent_fetch.py`'s front as two services of their own and reads the front's records, and `fetched_fits` is the shape those records are held to once they are written beside the session's log. It imports neither `agent_runner.py` nor `agent_check.py` |
| `agent_runner.py` | The fix run's job commands, each run through `agent_sandbox.py`'s units: installs the agent's tools, the fetcher's among them, clones and installs, runs Claude Code with the key held in `agent_api.py`'s proxy and the fetcher beside it, and packs the work, with the record of what the session fetched. It never imports `agent_check.py` |
| `agent_check.py` | The fix run's check of its sandbox, before the key is loaded: it stops the services found listening on the runner, makes the agent's user, runs `agent_probe.py` in the sandbox directly and through Claude Code against `agent_api.py`'s `ScriptedApi`, and tries the fetcher from the sandbox. It imports `agent_sandbox.py` for the units and the fetcher, and `agent_runner.py` for the session's flags |
| `agent_rules.py` | What the fix run's agent is told and what its work is held to: the prompt, the report's schema, the paths and the messages a commit may hold, the issue's branch, plan branch and handoff, the kinds of run, the name its commits carry, and the files that decide what the installs bring. `agent_runner.py`, `agent_check.py`, `agent_fix.py` and `agent_words.py` import it, and it imports none of them |
| `agent_api.py` | The fix run's `KeyProxy`, which holds the API key on the runner's side and passes on requests for a message alone, with only the fields, tools, headers and beta values Claude Code sends, and `ScriptedApi`, a stand-in for the API that plays scripts of tool calls, one for each conversation it is told of, with the check's own two. Imported by `agent_runner.py` and `agent_check.py` |
| `agent_fetch.py` | The front of the fix run's web fetcher, `Front`: it takes `GET /fetch?url=` on `127.0.0.1`, sends the one request on through an HTTP proxy, follows redirects through it, and holds a run to its counts, sizes, pace and deadline, with a record of each request, the shape a record is held to, and the hosts and the count of fetches a list of records gives. Its command `serve` is what `agent_sandbox.py` starts as a service, and `get` is what the agent's `web-fetch` runs. It imports none of the other scripts |
| `agent_probe.py` | What a command in the fix run's sandbox can see, write and reach, printed as JSON. `agent_check.py check` runs it as the agent's user, and it refuses to run anywhere else |
| `dns.py`, `dns.toml` | The DNS record sets managed at Gandi, and the tool that applies them |
| `jobs/` | `mirror_shard.py`, shares of the elevation copy, and `cache_lifecycle.py`, the tile cache's expiry rule, both run inside the image |
| `terraform/`, `bootstrap.sh`, `add-defra-secrets.sh` | The Google Cloud deployment, held back from the public. Its removal is under [Implementation status](#implementation-status) |

### `docs/`

| Path | What it holds |
|---|---|
| `DESIGN.md` | What the product does and why |
| `UI.md` | The interface rules and design tokens |
| `prose-style.md` | How the docs are written |
| `handoff-discipline.md` | Where a handoff's contents go when it is resolved |
| `architecture/` | The area docs, mapped by `architecture/README.md`, and the decision records and spikes in `architecture/decisions/` |
| `architecture/diagrams/` | The docs' diagrams, as D2 sources the docs site's build renders. A name that starts with `_` is a shared piece |
| `sources/` | The source catalogue, and the work-lists in `sources/worklists/` that `backend/src/fieldclub/data/` is generated from |
| `plans/` | Plans, with finished ones in `plans/archive/` |
| `handoffs/` | One handoff for each thread of work in flight |
| `nav.toml` | The docs site's sidebar, in reading order |
| `scripts/doctool.py` | The docs linter and the tool that makes and archives records |
| `scripts/build-book.py` | Builds the docs as a site with mdBook, and with `--check` checks the sidebar |
| `scripts/publish-site.sh` | Puts a built site on the `gh-pages` branch, for `.github/workflows/docs-site.yml`. Run with `bash` |
| `scripts/site.css` | The docs site's few rules on top of mdBook's stylesheet |

## How the backend is put together

`create_app()` in `main.py` builds the FastAPI app. It imports every module in `fieldclub.api` (`discover_routers`) and mounts each `router` under `/api/v1`, or at the root when the module sets `MOUNT_AT_ROOT`. It adds the middleware, the error handlers and `/healthz`, and serves the built frontend from `FIELDCLUB_FRONTEND_DIST` when it has an `index.html`. [API](api.md) describes the middleware and the routes.

The commands are the `[project.scripts]` of `backend/pyproject.toml`:

| Command | What it runs |
|---|---|
| `fieldclub-api` | `main.run`: uvicorn serving `create_app` |
| `fieldclub-openapi` | `main.print_openapi`: the OpenAPI document on stdout, with the development routes always in it, for `pnpm gen:api` |
| `fieldclub-release` | `release.main`: `fieldclub-terrain check`, then the schema |
| `fieldclub-ingest` | `ingest.cli.main` ([Ingest](ingest.md)) |
| `fieldclub-jobs` | `jobs.cli.main` ([Ingest](ingest.md)) |
| `fieldclub-terrain` | `terrain.cli.main` ([Terrain](terrain.md)) |
| `python -m fieldclub.db` | `db.main`: `create_schema()` in the configured database |

## Settings

### How settings are read

`config.py` reads every setting into one `Settings` object, a pydantic-settings model with `env_prefix="FIELDCLUB_"`. `get_settings()` builds it once and caches it, and `reset_settings()` forgets it so the next call reads the environment again. Variables override a `.env` file in the working directory. `FIELDCLUB_ENV_FILE` names another file, or, set to an empty string, no file at all. It works only as a real environment variable. The tests and the image set it empty. `backend/.env.example` documents each setting.

A relative `FIELDCLUB_VAR_DIR` is resolved against the repository root, and so is a relative local terrain folder (`Settings.terrain_path`). Each terrain folder left unset sits under `var_dir` (`_TERRAIN_UNDER_VAR`). `database_url` is turned into the address to connect with by `database_address`: `postgres://` and `postgresql://` become `postgresql+psycopg://`, and Fly's pooled host `pgbouncer.<cluster>.flympg.net` becomes `direct.<cluster>.flympg.net`. Any other scheme or driver raises `ConfigError`.

### `FIELDCLUB_*` settings

Running the server:

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_ENV` | `dev` | `dev`, `test` or `prod`. Outside `dev` the session cookie is Secure and the schema isn't built at start-up. `prod` turns on the checks below |
| `FIELDCLUB_LOG_LEVEL` | `INFO` | The logging level for the API and the commands |
| `FIELDCLUB_HOST` | `127.0.0.1` | The address `fieldclub-api` listens on. The image sets `0.0.0.0` |
| `FIELDCLUB_PORT` | 8000 | The port `fieldclub-api` listens on. When it's unset, `PORT` is read, which the image sets to 8080 |
| `FIELDCLUB_PUBLIC_URL` | `http://localhost:5173` | Where people reach the site. Links in emails, sign-in redirects and the canonical-name redirect are built from it |
| `FIELDCLUB_REDIRECT_HOSTS` | `[]` | A JSON list of the site's other host names, each answered 308 to the same path on `FIELDCLUB_PUBLIC_URL` |
| `FIELDCLUB_FRONTEND_DIST` | `frontend/dist` in the checkout | The built frontend, served when it has an `index.html` |
| `FIELDCLUB_TRUSTED_PROXY_HOPS` | 0 | How many reverse proxies sit in front of the API, for reading the caller's address from `X-Forwarded-For` |
| `FIELDCLUB_CLIENT_IP_HEADER` | unset | A header the proxy sets to the caller's address, such as `Fly-Client-IP`. When set, it's read in place of `X-Forwarded-For` |
| `FIELDCLUB_SHUTDOWN_GRACE_S` | 5 | Whole seconds `fieldclub-api` waits for open requests after it's told to stop |

The live event stream ([Activity](activity.md)):

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_EVENTS_QUEUE_SIZE` | 64 | Events a client may fall behind by before it's dropped, 1 to 10,000 |
| `FIELDCLUB_EVENTS_MAX_PER_ADDRESS` | 8 | Streams one address may hold open in one process. At most a quarter of `FIELDCLUB_EVENTS_MAX_STREAMS` |
| `FIELDCLUB_EVENTS_MAX_STREAMS` | 1000 | Streams one process serves at once |
| `FIELDCLUB_EVENTS_HEARTBEAT_S` | 15 | Seconds between keep-alive comments |
| `FIELDCLUB_EVENTS_MAX_STREAM_S` | 1800 | The longest one stream lasts, in seconds |

The database:

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_DATABASE_URL` | `postgresql+psycopg://fieldclub:fieldclub@localhost:54329/fieldclub` | The PostGIS database. On a Fly machine, when it's unset, Fly's `DATABASE_URL` is read instead (`_fly_database_url`). Anywhere else `DATABASE_URL` is ignored |
| `FIELDCLUB_DB_POOL_SIZE` | 5 | Connections each process keeps open |
| `FIELDCLUB_DB_MAX_OVERFLOW` | 5 | How many more it may open in a burst |
| `FIELDCLUB_AUTO_CREATE_SCHEMA` | unset | Whether the API builds the schema at start-up. Unset means only in `dev` (`Settings.should_create_schema`) |

Sessions, abuse limits and the welcome step ([Accounts](accounts.md)):

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_SECRET_KEY` | unset | Signs the sign-in flow and keys the hashes of addresses kept with sessions. Outside production a placeholder stands in. The API refuses to start in production without one |
| `FIELDCLUB_SESSION_DAYS` | 90 | Days a session lasts without being used |
| `FIELDCLUB_SESSION_MAX_DAYS` | 365 | Days a session lasts from sign-in however much it's used |
| `FIELDCLUB_COOKIE_SECURE` | unset | Forces the Secure flag on the session cookie on or off. Unset means Secure everywhere but `dev` |
| `FIELDCLUB_RATELIMIT_ENABLED` | true | Whether the rate limits apply |
| `FIELDCLUB_DEV_LOGIN` | false | Mounts `POST /api/v1/auth/dev-login`, which signs anyone in by name, in `dev` and `test` only |
| `FIELDCLUB_MIN_AGE` | 16 | The youngest a contributor may be, 16 to 18 |
| `FIELDCLUB_TERMS_SUMMARY` | a short summary | The terms summary `/meta` gives the welcome step, up to 1,000 characters |
| `FIELDCLUB_TERMS_URL` | `/about#terms` | Where the full contributor terms are: a path on the site or an `https://` address |

Sign-in providers and the emailed link. A provider is offered only when all of its settings are present.

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_GOOGLE_CLIENT_ID`, `FIELDCLUB_GOOGLE_CLIENT_SECRET` | unset | Google sign-in |
| `FIELDCLUB_MICROSOFT_CLIENT_ID`, `FIELDCLUB_MICROSOFT_CLIENT_SECRET` | unset | Microsoft sign-in |
| `FIELDCLUB_MICROSOFT_TENANT` | `common` | `common`, `organizations`, `consumers` or one directory's tenant id |
| `FIELDCLUB_APPLE_CLIENT_ID`, `FIELDCLUB_APPLE_TEAM_ID`, `FIELDCLUB_APPLE_KEY_ID`, `FIELDCLUB_APPLE_PRIVATE_KEY` | unset | Apple sign-in |
| `FIELDCLUB_FACEBOOK_APP_ID`, `FIELDCLUB_FACEBOOK_APP_SECRET` | unset | Facebook sign-in |
| `FIELDCLUB_FACEBOOK_GRAPH_VERSION` | `v23.0` | The Graph API version called |
| `FIELDCLUB_OSM_CLIENT_ID`, `FIELDCLUB_OSM_CLIENT_SECRET` | unset | OpenStreetMap sign-in |
| `FIELDCLUB_OSM_URL` | `https://www.openstreetmap.org` | The OpenStreetMap server signed in to |
| `FIELDCLUB_MAIL_BACKEND` | unset | Unset turns the emailed link off. `log` writes links to the log. `smtp` sends through the server below |
| `FIELDCLUB_MAIL_FROM` | unset | The sender of the emailed link |
| `FIELDCLUB_SMTP_HOST`, `FIELDCLUB_SMTP_PORT`, `FIELDCLUB_SMTP_USERNAME`, `FIELDCLUB_SMTP_PASSWORD` | port 587, the rest unset | The mail relay |
| `FIELDCLUB_SMTP_SECURITY` | `starttls` | `starttls`, `ssl` or `none` |

Runtime data and storage:

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_VAR_DIR` | `var` | Where runtime data goes: the local store, ingest caches and, unless set, the terrain folders |
| `FIELDCLUB_STORAGE_BACKEND` | `local` | `local` keeps blobs under `FIELDCLUB_VAR_DIR`. `s3` keeps them in a bucket with the S3 interface |
| `FIELDCLUB_S3_BUCKET` | unset | The bucket, required with `s3` |
| `FIELDCLUB_S3_PREFIX` | empty | A folder inside the bucket |
| `FIELDCLUB_S3_NAMESPACE_BUCKETS` | `{}` | JSON mapping a namespace to a bucket of its own, such as `{"media": "<photos bucket>"}`. Only with `s3` |
| `FIELDCLUB_REPORT_EMAIL` | unset | The address the "Report a problem" form's email link writes to. Unset, the form offers GitHub and copying the text |
| `FIELDCLUB_PREVIEW` | unset | The number of the pull request this deployment is a preview of, as digits, such as `123`. Set, every page shows the preview banner, every answer carries `X-Robots-Tag: noindex`, no mail is sent whatever `FIELDCLUB_MAIL_BACKEND` says, so the emailed link isn't offered, and `/meta` gives the number as `app.preview_pull_request`. Unset or empty on the live site |

Outbound HTTP and ingest:

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_CONTACT` | empty | A URL or email address added to the outbound `User-Agent` |
| `FIELDCLUB_USER_AGENT` | unset | Replaces the whole outbound `User-Agent` |
| `FIELDCLUB_HTTP_TIMEOUT_S` | 20 | Seconds to wait for an upstream service. Connecting waits at most 10 |
| `FIELDCLUB_INGEST_BATCH_SIZE` | 500 | Records written per database round trip, 1 to 4,000 |
| `FIELDCLUB_INGEST_MAX_SHRINK` | 0.25 | The share of a source's stored records a full run may find missing before it refuses to delete them |

Terrain ([Terrain](terrain.md)):

| Setting | Default | What it does |
|---|---|---|
| `FIELDCLUB_TERRAIN_MIRROR` | `<FIELDCLUB_VAR_DIR>/lidar/england/mirror` | The mirror of cloud-optimised elevation tiles: a local folder or `s3://bucket/prefix` |
| `FIELDCLUB_TERRAIN_SOURCE_DIR` | `<FIELDCLUB_VAR_DIR>/lidar/england/dtm-2022` | Defra's source tiles already on disk. Empty fetches everything |
| `FIELDCLUB_TERRAIN_NATIONAL` | `<FIELDCLUB_VAR_DIR>/lidar/england/national` | The national overview for zoom 12 and below: a local folder or `s3://bucket/prefix` |
| `FIELDCLUB_TERRAIN_WORK_DIR` | `<FIELDCLUB_VAR_DIR>/lidar/england/work` | Where downloads and conversions are staged |
| `FIELDCLUB_TERRAIN_FETCH_CONCURRENCY` | 2 | Downloads from the bulk supply one process runs at once, 1 to 8 |
| `FIELDCLUB_TERRAIN_API_FETCH` | true | Whether the API adds missing tiles to the mirror. The commands always fetch |
| `FIELDCLUB_TERRAIN_CHECK_ALLOW_MISSING` | 0 | Catalogue tiles that may be missing before `fieldclub-terrain check` fails |
| `FIELDCLUB_TERRAIN_RENDER_WORKERS` | 4 | Terrain map tiles drawn at once in one process, 1 to 32 |
| `FIELDCLUB_TERRAIN_RENDER_QUEUE` | 64 | Tiles that may wait for a turn before one is answered 503 `tiles_busy`, 0 to 1,000 |
| `FIELDCLUB_TERRAIN_LOCK_STALE_S` | 90 | Seconds after which a tile's lock in a bucket mirror is taken to be left by a dead process |
| `FIELDCLUB_TERRAIN_LOCK_WAIT_S` | 120 | The longest a request waits for another server's fetch of a tile |

### Variables read without the prefix

| Variable | Read by | What it does |
|---|---|---|
| `PORT` | `Settings.port` | The port, when `FIELDCLUB_PORT` is unset |
| `DATABASE_URL` | `Settings._fly_database_url` | The database Fly attaches, read only on a Fly machine and only when `FIELDCLUB_DATABASE_URL` is unset |
| `FLY_IMAGE_REF` | `Settings.commit` | The image a Fly machine started from. The commit `/meta` gives problem reports is read from its tag |
| `FLY_APP_NAME`, `FLY_MACHINE_ID` | `config.on_fly` | Both set means the process runs on Fly |
| `K_SERVICE`, `CLOUD_RUN_JOB` | `Settings._check_consistency` | Either set means the process runs on Cloud Run |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL_S3`, `AWS_REGION` | `storage.py`, `terrain/blobs.py` | The S3 store's credentials and endpoint. `AWS_REGION` is `auto` when unset |
| `DEFRA_SFTP_HOST`, `DEFRA_SFTP_USER`, `DEFRA_SFTP_PASSWORD`, `DEFRA_SFTP_PORT`, `DEFRA_SFTP_KNOWN_HOSTS` | `config.DefraSftpSettings` | Defra's bulk supply login, its port (22) and the pinned host key (`var/defra_known_hosts`). Read from the environment, then from `.env` in the working directory, then from `.env` at the repository root. When `FIELDCLUB_ENV_FILE` is set, from that file alone, or from no file when it's empty |

The frontend's dev server reads `FIELDCLUB_API_URL`, the API it proxies to, `http://localhost:8000` when unset (`vite.config.ts`). `VITE_USE_FIXTURES=1`, set by `pnpm dev:fixtures` or in `frontend/.env.local`, serves the `/meta` fixture from `src/test/fixtures/meta.ts` so the dev server runs with no backend (`api/useMeta.ts`), and loads a stand-in kind of draft the end-to-end tests use (`features/drafts/fixtureSaver.ts`). The Playwright configurations read their own ports and folders, which [Testing](testing.md) lists.

### What the settings refuse

Settings refuse to load a bad combination, so a process with one never starts. `Settings._check_consistency` raises `ConfigError` for these:

| Refused | When |
|---|---|
| A `FIELDCLUB_SECRET_KEY` shorter than 32 characters, with fewer than 10 different characters, or equal to the placeholder | In `prod` |
| `FIELDCLUB_COOKIE_SECURE=false` | In `prod` |
| `FIELDCLUB_DEV_LOGIN=true` | In `prod` |
| Neither `FIELDCLUB_TRUSTED_PROXY_HOPS` nor `FIELDCLUB_CLIENT_IP_HEADER` set | In `prod` |
| `FIELDCLUB_MAIL_BACKEND=log` | In `prod` |
| `FIELDCLUB_TERMS_URL` left at its default | In `prod` |
| `FIELDCLUB_ENV` other than `prod`, or no `FIELDCLUB_CLIENT_IP_HEADER` | On Fly |
| `FIELDCLUB_ENV` other than `prod`, or `FIELDCLUB_TRUSTED_PROXY_HOPS` below 1 for a service | On Cloud Run |
| `FIELDCLUB_EVENTS_MAX_PER_ADDRESS` more than a quarter of `FIELDCLUB_EVENTS_MAX_STREAMS`, rounded down and at least 1 | Always |
| `FIELDCLUB_SESSION_DAYS` longer than `FIELDCLUB_SESSION_MAX_DAYS` | Always |
| The site's own host in `FIELDCLUB_REDIRECT_HOSTS` | Always |
| `s3` storage without `FIELDCLUB_S3_BUCKET`, or namespace buckets without `s3` | Always |
| A terrain mirror or overview that isn't a local path or `s3://`, or the two folders the same or one inside the other | Always |
| Anything kept in S3 without `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_ENDPOINT_URL_S3` | Always |
| `smtp` mail without `FIELDCLUB_SMTP_HOST` and `FIELDCLUB_MAIL_FROM` | Always |

A value outside its field's range or pattern fails pydantic's validation instead. That covers a `FIELDCLUB_REPORT_EMAIL` that isn't one plain address, a `FIELDCLUB_PREVIEW` that isn't digits with no leading zero, and the patterns on `FIELDCLUB_REDIRECT_HOSTS`, `FIELDCLUB_TERMS_URL`, `FIELDCLUB_MICROSOFT_TENANT`, `FIELDCLUB_FACEBOOK_GRAPH_VERSION` and `FIELDCLUB_CLIENT_IP_HEADER`. `database_address` raises `ConfigError` for a database URL that isn't PostgreSQL on psycopg.

`create_app()` also calls `Settings.require_signing_key()`, so the API won't serve in production without a key, while a job that signs nothing starts without one.

## Conventions

### Layers

- Routers stay thin: they read the request, call a service, commit, and shape the reply. A router defines no error class.
- Services take a `Session` and plain values, and return models or dataclasses. They never import FastAPI or Starlette. They flush and don't commit: the caller that owns the unit of work commits, whether a router, a command or a job. The backfills that `python -m fieldclub.services.shapes backfill` runs, in `services/shapes.py`, `services/looked_at.py` and `services/sensitivity.py`, commit their own batches.
- Database access goes through sessions from `SessionLocal`, or `get_db` inside a request, which rolls back when the request fails. Queries are explicit `select()` statements. The models declare no `relationship()`, so nothing is lazy-loaded.
- Imports are absolute. Ruff bans relative imports (`ban-relative-imports = "all"`), and `pyogrio` is imported only through `fieldclub.ingest.adapters.ogr`.

### Errors

Every error raised on purpose is a subclass of `AppError` with a stable `code`, a `status_code` and a default `message`. The handlers in `errors.py` turn it into `{"error": {"code", "message", "details"?, "request_id"?}}`, and [API](api.md) lists the codes.

An error raised by one module is defined in that module. One raised by more than one lives in `errors.py`, or in its package's own errors module: `terrain/errors.py`, `ingest/errors.py` or `auth/failures.py`. A module an error has moved out of imports it back under its own name, as `ingest/runner.py` does with `ConnectorNotConfiguredError`, so imports from the old place still work.

### Response models

A response model takes an `Out` suffix only when it would otherwise share a name with a type the code already uses: a model, a service or vocabulary type, another schema, or a library type. So `RecordOut` and `SourceOut` sit beside the `Record` and `Source` models, while `LiveSource` and `Location` have no suffix. Renaming a model renames the generated client's type, so `pnpm gen:api` follows the change.

### Stored vocabularies

Every stored enumeration is a `StrEnum` in `vocab.py`, stored as `TEXT` and kept in range by a `CHECK` from `models.common.enum_check`. There are no native PostgreSQL enums. A `StrEnum` defined elsewhere, such as `config.Environment`, is never a column's type.

A version reads values a later version added without failing, for these vocabularies:

- **Activity kinds and next steps** it has no name for are passed over. The shared filter `feed._listed` keeps only known kinds for the feed, notifications, the unread count and the event stream's check, and `confidence._known_steps` drops unknown steps from a stored assessment before any field is read ([Decision 0033](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)). The moderation log leaves out, in its query, a row whose action or kind of target it has no name for, so its pages stay full (`moderation.list_actions`).
- **A feature class** it has no name for reads as `unknown`, "Not sure" ([Decision 0035](decisions/0035-a-version-reads-a-stored-class-it-has-no-name-for-as-not-sure.md)). Every reader of a stored class goes through `vocab.stored_class`, and every response field that carries a class is typed `ShownClass` (`schemas/common.py`), which reads through the same function. Only `stored_class` and the two places that take a class a person sent, `create_finding` and `update_finding` in `services/findings.py`, call `FeatureClass(...)`. A stored assessment drops support given to an unknown class (`confidence._known_support`). An edit or a second look's answer is compared with the class this version shows, so "Not sure" sent back for an unknown class leaves the stored class alone. The interface shows a class id its `/meta` doesn't list as "Not sure" (`shownClass` and `classLabel` in `features/finding/describe.ts`), with the "Not sure" icon (`FeatureIcon` in `ui/featureIcons.tsx`).
- **Any other stored vocabulary** is read strictly: tiers, states, strands, checks and evidence kinds among them. A new value in one of them, or a new field on a stored next step, needs a new `ASSESSMENT_VERSION` (`services/confidence.py`) or a deploy of its own first.

The schema step widens a vocabulary's check and never narrows one, except for a value named in `_DROPPED_VALUES` in `db.py`, whose rows it first moves to the value that replaced it (`_move_dropped_values`, `_sync_enum_checks`). A check that admits a value this version has no name for keeps it. [Data model](data-model.md) describes the step.

### Keys, places and times

- A table with a row id of its own uses `IdPk`, a `BIGINT` identity primary key (`models/common.py`). Link tables use composite keys of their foreign keys. `sources` is keyed by its text `key`, `released_handles` by its `citext` `handle`, and `record_cell_counts` by `(level, cx, cy, category, source_key)`.
- Public URLs use `findings.public_id`, `investigations.public_id` and `users.handle`, never a row id.
- All geometry is stored in EPSG:4326 (`SRID` in `models/common.py`). Distance queries cast to `geography`, and [Data model](data-model.md) lists the indexes that make those casts indexable.
- Timestamps are `timestamptz` and UTC. Ruff's `DTZ` rules refuse a datetime without a time zone. A plain date, such as evidence's `occurred_on`, is a `date` column.

### The schema and deploys

There's no migration history. Every deploy runs `fieldclub-release` once, before any machine is replaced (`release_command` in `fly.toml`). It runs `fieldclub-terrain check` first and stops, with the schema untouched, when that fails. Then it runs `python -m fieldclub.db`, whose `create_schema()` creates what the database lacks, on the live database while the old version still serves. Each wait for a table lock is limited to `SCHEMA_LOCK_TIMEOUT_MS`, 5 seconds. [Data model](data-model.md) describes the steps.

### Logging

Code logs through `logging`, never `print`. Ruff's `T20` rule enforces it, with `print` allowed only in the command modules (`ingest/cli.py`, `terrain/cli.py`, `main.py`, `db.py` and `release.py`). `fieldclub-api` writes every line, uvicorn's included, through one handler whose `request_ids.RequestIdFilter` puts the request's id in each, in the format `%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s` (`request_ids.LOG_FORMAT`), with `-` outside a request.

### Outbound HTTP

Every request to an upstream service uses the shared client from `fieldclub.http.get_client()`, which sets a timeout from `FIELDCLUB_HTTP_TIMEOUT_S` and the project's `User-Agent`. An address that a person or a feed chose goes through `safe_fetch.fetch()`, which has its own client and refuses private and internal addresses ([Evidence and discussion](evidence-and-discussion.md)). Caching, delays and caps on loops are each caller's to add.

### Assertions

Code asserts what it assumes. A wrong assumption about an upstream payload fails the ingest run rather than writing bad rows, and the source checks in `ingest/base.py` assert a known reuse class.

### Code style

- **Backend.** Ruff with a line length of 110 and the rule sets listed in `pyproject.toml`, ruff's formatter, and pyright in `standard` mode over `src` and `tests`. pytest treats a warning as a failure (`filterwarnings = ["error"]`) and deselects the `live` marker by default.
- **Frontend.** `tsconfig.json` targets ES2022 with Node16 modules and resolution, so relative imports name their `.js` file. It turns on `strict`, `noUncheckedIndexedAccess`, `noUnusedLocals`, `noUnusedParameters` and `verbatimModuleSyntax`. Biome lints and formats. The build has no source maps, and MapLibre and React get chunks of their own (`vite.config.ts`).
- Copy and docs are in British English. Docs follow [the prose style](../prose-style.md).

## Licence

The project's own code and documents are under the GNU Affero General Public License, version 3 only ([Decision 0026](decisions/0026-the-code-is-published-under-the-agpl-version-3.md)). The text is in `LICENSE`, both `backend/pyproject.toml` and `frontend/package.json` declare `AGPL-3.0-only`, and the about page says so. [`README.md`](../../README.md#licence) carries the copyright line, "the OpenAntiquity contributors", and the three things outside the licence:

- What people add on the site is published under CC BY 4.0 (`CONTRIBUTION_LICENCE` in `vocab.py`). `/meta` serves it, and the finding and investigation exports state it.
- Data from other publishers keeps its publisher's licence, the test fixtures included. The lost villages fixture is CC BY-NC-SA 4.0.
- The terrain views reimplement the Relief Visualization Toolbox, under Apache-2.0, which `terrain/visualise.py` credits.

OpenAntiquity is a non-commercial service ([Decision 0004](decisions/0004-field-club-is-non-commercial.md)). Every source records a reuse class, `open`, `share_alike`, `non_commercial` or `link_only` (`SourceReuse` in `vocab.py`, the `sources.reuse` column), which a connector must give up front (`ingest/base.py`). A record is served with its source's licence, attribution and reuse class (`SourceRef` in `schemas/records.py`), and an investigation's exports give each record's source licence and attribution (`services/investigation_exports.py`). [Records](records.md) describes the credits shown beside the map.

## Hosting

The deployed system is described in [`infra/README.md`](../../infra/README.md), the deployment runbook: the Fly apps and machines, the database, the buckets, the secrets, how a deploy and a rollback run, and what the service costs. The reasons are in [Decision 0018](decisions/0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md) and [Decision 0025](decisions/0025-spend-on-fly-is-watched-by-hand-each-week-and-bounded-by-limits.md).

The deploys and the issue agent run on tokens kept as secrets in GitHub's environments. `infra/credentials.toml` records when each expires, or why it has no date. `.github/workflows/credential-check.yml` runs `infra/credential_issue.py` every morning, with the workflow's own token and no secret, and keeps one issue open, labelled `credential-expiring`, while a dated credential expires within 21 days or has expired. `tests/infra/test_credential_issue.py` fails when a workflow names a secret the file doesn't list. [`infra/README.md`](../../infra/README.md), "Credentials that expire", says what to do when the issue appears.

## The docs as a site

`uv run docs/scripts/build-book.py` builds the docs as a site with [mdBook](https://rust-lang.github.io/mdBook/). It copies `docs/` and the root documents into `.book/src`, laid out as they are in the repository, writes the sidebar there as `SUMMARY.md`, renders each diagram there with d2, and has mdBook write the site to `.book/html`. The root documents are those `doctool.py` names in `ROOT_DOCS`, and `SECURITY.md`, which that list lacks (`SITE_ROOT_DOCS`). Git ignores `.book/`. A build needs `mdbook` on the `PATH`. It has been run with mdBook 0.5.2 on a laptop, and CI's Docs job installs mdBook 0.5.4 for the tests that build a site ([Testing](testing.md#ci)). Once the docs hold a diagram, a build needs [d2](https://d2lang.com) on the `PATH` too. It has been run with d2 0.9.0, which CI's Docs job installs. The linter and `--check` need neither. `mdbook serve` works once a build has run. A Rust code block gets no Run button.

- **`docs/nav.toml` is the sidebar: a reading order, not the directory tree.** A directory named there brings every page in it, so a new decision, spike, plan, handoff or source page needs no entry. A new page anywhere else does. A title in the sidebar is cut to 72 characters, at a space, with an ellipsis.
- **A link out of the site still leads somewhere.** A link to a folder goes to that folder's `README.md` when the site has one. A link to anything else the site doesn't hold goes to GitHub at `--ref`: code, `LICENSE`, `infra/README.md`, `curve-vectors.json` and the JSON work-lists in `docs/sources/worklists/`. The site holds the markdown pages and raster images under `docs/`, and the SVG the build renders for each diagram. Templates, hidden files such as `.gitkeep`, and `docs/scripts/` are left out.
- **A diagram is a D2 file the build renders** ([Decision 0058](decisions/0058-the-build-renders-d2-diagrams-itself-and-a-rendered-svg-is-the-only-svg-the-site-carries.md)). It is a `.d2` file under `docs/` whose name doesn't start with `_`, kept by convention in `docs/architecture/diagrams/` as the owner's tortok repository keeps them. A file there whose name starts with `_` is a shared piece that diagrams import with `...@_name`. To add one, write `docs/architecture/diagrams/<name>.d2` and show it in a page as an image whose target is `<name>.svg` from where the page is, such as `diagrams/<name>.svg` from an area doc, with text that says what it shows, since GitHub shows a broken image there. The prose has to stand without it. A diagram is one board: one with `layers`, `scenarios` or `steps` fails the build, since d2 writes a folder of SVGs for it in place of `<name>.svg`. `doctool.py lint` lets the link to a diagram stand when the `.d2` is beside it, and no SVG is committed. To see one while writing it, render it outside the repository, as `d2 --layout=elk x.d2 /tmp/x.svg`. The build copies every `.d2` and image under `docs/` into a temporary folder, each read as a page is, and runs d2 on the copies once for each diagram, by its full path, with `--layout=elk`, tortok's three ELK flags and `--bundle=false`, an environment of `PATH` and `HOME` alone, and 60 seconds for each. An icon or a picture in a diagram is a file under `docs/`, named by a path relative to the diagram, which d2 embeds. A link in a diagram is kept as written, and isn't followed from a page, which shows the diagram as an image. d2 writes into a second temporary folder, and each SVG reaches `.book/src` beside where its source is only once every diagram has rendered and passed the check below. A diagram that doesn't compile, an icon whose file isn't among the copies, a missing d2 and a render over 60 seconds each fail the build and name the diagram. A `.d2` file outside `docs/` isn't rendered, so a link to its SVG passes the linter and fails a full build. No `.d2` file and no SVG from the source reaches the site.
- **`--title` gives one build another title.** It takes one line of at most 72 printable characters, and mdBook is given it as a JSON string, so it is never read as anything but text. CI's Docs job uses it to name the pull request in a preview. Without it the title is `book.toml`'s.
- **`--source` builds another tree's documents with this checkout's script and settings, and `--out` moves `.book/`.** The script's docstring is the one statement of the contract for both: what is read from the source, what mdBook is given, and which folders a build may clear. [Decision 0051](decisions/archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md), since superseded, gives the reasons for both.

### What the check refuses

`uv run docs/scripts/build-book.py --check` runs every check below and needs no mdBook. CI runs it beside the linter ([Testing](testing.md)). A build runs the same checks before mdBook does. It fails, naming each offender, on:

- a page that has no place in `docs/nav.toml`, or has two, and a title there or a page's own title that isn't a line of printable text;
- a symbolic link anywhere among what the build would copy, or anything that is neither a regular file nor a folder;
- a page with another hard link, which git can't store and so can only have been planted;
- a name under `docs/` that isn't letters and digits of any script, `-`, `_` and `.`, or that starts with `-`. A name that starts with `.` is skipped;
- a file the site carries over 1 MB, more than 5,000 files and folders under `docs/`, hidden ones included, or a folder more than 32 deep, at the first one over;
- a link or image whose address isn't a fragment, a relative path, or an `http`, `https` or `mailto` address, read with its entities decoded, or that holds a space, a control character or a backslash. This reads links with `doctool.py`'s regular expressions, and is an early warning for authors: mdBook's parser reads links these miss, such as one whose text holds nested brackets or a reference defined inside a quote or a list;
- raw HTML outside code: a `<` followed by a letter, `/`, `!` or `?`. An autolink to an `http`, `https` or `mailto` address and a closed HTML comment are allowed;
- a `--ref` with a character outside letters, digits, `.`, `_`, `-` and `/`, or an empty, `.` or `..` segment.

A full build also checks each SVG d2 wrote before the site carries it, and fails, naming the diagram, on one over 1 MB or not UTF-8, one with a `script` element, one with an attribute whose name begins `on`, one with an `href` or `xlink:href` that begins `javascript:` once its entities are decoded, its white space and control characters removed and its letters lowercased, and one with an `image` whose `href` or `xlink:href` isn't a `data:` address, such as an icon named by a web address. It reads the SVG with Python's parser of HTML, as it reads the built pages, so it is a guard on what d2 0.9.0 was seen to write and not a parser of SVG. Opened at its own address an SVG is a document, and a browser runs what it holds.

Every ASCII punctuation character in a sidebar title is escaped. A file the site carries is read only if it has one name, so an image with another hard link fails the build when it is read.

After mdBook has run, a build also fails, and removes the site it wrote, on a page that wasn't rendered, on a relative link that leads to no file in the site, and on any `href`, `src`, `srcset`, `action`, `formaction`, `xlink:href` or `poster` in a built page that a browser would read as anything but a relative path, a fragment or an `http`, `https` or `mailto` address. That check of the built pages is the guarantee for links. Only a full build makes it, and `--check` doesn't. CI's Docs job runs the tests that build small sites with mdBook, but doesn't build the docs themselves, so it doesn't make that check of the real pages yet.

`infra/preview_pr.py`'s `is_document` answers a different question: whether a changed file can change the app's image. It isn't this list.

### What the build doesn't guard against

The raw HTML check is for authors. It reads a page through `doctool.py`'s mask of code, which isn't mdBook's parser, so a page can be written that passes it and still puts HTML and script in the site, in a `<script>` element or an event attribute that no address check sees. mdBook passes raw HTML through. Links are checked in the built pages, but only by a full build, and CI doesn't build the docs themselves. The build is safe to run over a stranger's documents, but its output isn't yet safe to publish from one. d2 opens any file a diagram's import or icon names by an absolute path, or by enough `..` to leave the temporary folder, so the copies bound what the builder reads and not what d2 does. [Publish the docs site and a preview for each pull request](../plans/publish-the-docs-site-and-a-preview-for-each-pull-request.md) holds that boundary and the other open points.

The comments in `book.toml` and `docs/nav.toml` and the script's docstring say how each step works. `backend/tests/docs/test_build_book.py` tests the script, and `test_build_book_diagrams.py` beside it its diagrams. Its tests that build a site skip where mdBook isn't installed, and those that render a diagram where d2 isn't. CI's Docs job installs both and sets `DOCS_REQUIRE_MDBOOK=1` and `DOCS_REQUIRE_D2=1`, so there they run, and fail if either is missing.

### Publishing

`.github/workflows/docs-site.yml` publishes `main`'s site on GitHub Pages, served from the root of the `gh-pages` branch at `https://robtaylor.github.io/openantiquity/` ([Decision 0056](decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md)). Its job `publish` runs on every push to `main` and by hand, with no `paths` filter. It holds `contents: write` and `pull-requests: read` and nothing more, runs only when the ref is `main` and the event isn't `workflow_run`, and checks out `main` by name. It installs mdBook and d2 with copies of the Docs job's steps, builds with `build-book.py --ref main`, which renders `main`'s diagrams, asks GitHub for the hundred closed pull requests most recently updated, and runs `bash docs/scripts/publish-site.sh site .book/html` as `github-actions[bot]`. That build is a full one, so it makes the check of links in the built pages that CI doesn't, and a build that fails publishes nothing. A newer run of `publish` on the same ref cancels an older one. That rule is the job's and not the workflow's, so the end of a CI run cancels no publish. The workflow's second job, `preview`, publishes a pull request's docs ([Docs previews](#docs-previews)).

`publish-site.sh` is the script of the owner's tortok repository, with the comment that names its tests and one change to how it stages a site. Staging is two commands, each of which stops the script when it fails, and it ignores the checkout's sparse settings. In tortok's, both commands share one command substitution, so when git refuses a file the script goes on and publishes what was staged, and from a sparse checkout it leaves out every path outside the cone. `site <dir>` puts a built site at the branch's root and keeps whatever is under `pr-preview/`. It refuses a site with no `index.html` or with a `pr-preview` of its own, writes `.nojekyll`, and pushes nothing when the branch already holds the same tree. The branch is one commit with no history. Each attempt builds its commit in a temporary index on the branch as just fetched, and pushes it with `--force-with-lease` on that commit. When the branch has moved, it tries again, up to ten times. It makes the branch when there is none. `preview <number> <dir>` and `remove <number>` write and take away `pr-preview/pr-<number>/`, for the `preview` job. Whatever it is run to do, it also takes away the preview of each pull request named in `PREVIEW_CLOSED`, in the same push. Both jobs fill that with the closed pull requests GitHub listed, and when GitHub lists none the step says so and the publish goes on without it.

`backend/tests/docs/test_publish_site.py` runs the script against bare repositories made in the test, and `backend/tests/infra/test_docs_site_workflow.py` reads the workflow. Publishing rests on two settings on GitHub, made by hand on 2026-12-15: `gh-pages` left out of the branch ruleset, and Pages turned on for the branch's root. [`infra/README.md`](../../infra/README.md), "The docs site", says how, and how to check the site and turn it off.

### Docs previews

A pull request from a branch of this repository that changes the docs gets a preview of the whole docs site at `https://robtaylor.github.io/openantiquity/pr-preview/pr-<number>/` ([Decision 0057](decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md)). The pull request's own builder builds it, and a job from `main` decides whether to publish it and publishes it. A preview waits for the whole of CI's run: about a minute for a change to documents alone, and twenty minutes or more when the suites run, which a change to the builder or to `book.toml` makes them do.

![How a pull request's docs preview is built, published and taken away: CI's Docs job builds the site with the pull request's own build-book.py and saves it as the artifact docs-site; when CI's run ends, the preview job of docs-site.yml, taken from main, decides from GitHub's record to publish, to remove or to do nothing; to publish, it fetches the artifact, checks it and writes it under pr-preview/pr-N/ on the gh-pages branch; to remove, which it does when the pull request no longer changes the docs, it takes that preview away; either way one comment on the pull request gives the preview's address or says it was taken away](diagrams/docs-preview.svg)

- **CI builds the site.** On a pull request's run and on a review's run, the Docs job's last two steps build the docs from the checkout the job has, with `build-book.py --ref <head commit> --title "OpenAntiquity (pull request <number>)"`, and save `.book/html` as the artifact `docs-site`, kept for a day. They run whether or not the docs changed, and the build renders the pull request's diagrams with the pull request's own builder, in a job whose token only reads. CI's gate runs the Docs job for a review only when the owner's go-ahead names the head of a pull request whose head or base branch is under `claude/` ([Testing](testing.md#ci)), so that is the one review whose run has a site to publish.
- **`preview` starts when CI's run ends**, whatever its conclusion, on `workflow_run`. GitHub runs `main`'s copy of the workflow for that event. The job acts only for a run a pull request or a review started from a branch of this repository whose record names a pull request, and for a review's run only when the repository's owner sent the review and started that attempt. It holds `contents: write`, `actions: read`, `pull-requests: write` and `pages: read`, with no environment and no secret, and checks out `main`.
- **`main`'s `infra/docs_preview.py plan` decides**, from GitHub's record and from nothing the pull request wrote. It counts the pull request only when GitHub lists it as the one open pull request into `main` from this repository with the run's head commit. A file builds the site when it is under `docs/` or `theme/`, is `book.toml`, or is a Markdown file at the top of the repository, and a list of changed files that GitHub may have cut short counts as a change. When no changed file builds the site, a preview the pull request has is taken away, and a pull request with none is left alone. Otherwise, for a pull request's run the site is published only when the pull request's author, whoever started the run and whoever started that attempt are all maintainers, and for a review's run only on a maintainer's go-ahead that names the head. Those two rules and who is a maintainer are `preview_pr.py`'s, as the app's previews use them. Last, CI's run must hold an unexpired artifact `docs-site`. Any doubt publishes nothing.
- **The built site is data.** It is fetched only once `plan` has said to publish, into the runner's temporary space and never the checkout. `docs_preview.py check` refuses it unless it holds regular files and folders alone, no name that begins `.git`, at most 5,000 files and 100 MB in all, and an `index.html` at its top. Nothing in it is run, put on the `PATH` or read as settings.
- **`publish-site.sh preview <number> <dir>` publishes it**, and `docs_preview.py comment` writes one comment on the pull request as `github-actions[bot]`, giving the preview's address and the head commit it was built for. Later runs edit that comment. The address is the Pages site's own, read from GitHub.
- **A preview goes** at the first publish, of `main`'s site or of any preview, that finds its pull request among the closed ones GitHub lists. For a merge that is the publish the push to `main` starts, provided GitHub lists the pull request as closed by then. It also goes when a later run finds that the pull request no longer changes the docs, and the comment then says so. Nothing runs on the close itself.
- **A preview stays as it was when the head moves on and the new head publishes none**, such as a further push to an agent's branch that waits for a go-ahead. Its comment names the commit it was built for.
- **A fork's pull request gets no preview and no comment.**

`backend/tests/infra/test_docs_preview.py` runs `docs_preview.py` against a stand-in `gh` and folders made in the test. `test_docs_site_workflow.py` and `test_ci_workflow.py` read the two workflows ([Testing](testing.md#ci)). [`infra/README.md`](../../infra/README.md), "The docs site", says how to read a run that published nothing and how to take a preview away by hand.

## Tests

The settings are tested in `backend/tests/test_config.py`, the errors in `test_errors.py`, the schema step in `test_db.py`, the release in `test_release.py`, the app factory in `test_main.py`, the shared client in `test_http.py`, the vocabularies in `test_vocab.py`, and request ids in `test_request_ids.py`. `test_stored_class_is_never_read_strictly.py` fails on any strict read of a stored class and gives every response model's class field a class from a later version. `tests/infra/test_fly_config.py` loads the settings from `fly.toml`, `infra/fly/jobs.toml` and `infra/fly/preview.toml` as a Fly machine would see them.

## Constraints

- Python 3.12 only (`>=3.12,<3.13`).
- The settings load once per process. A change to the environment needs `reset_settings()` or a restart.
- `FIELDCLUB_ENV_FILE` works only as a real environment variable, never inside a `.env` file.
- The rate limits and the event stream's limits are counted in each process, not across machines.
- Only activity kinds, next steps, moderation log rows and feature classes tolerate a value from a later version. A new value in any other stored vocabulary needs a deploy of its own first.
- A vocabulary check is never narrowed except by a value named in `_DROPPED_VALUES`.
- A renamed response model changes the generated client, so `pnpm gen:api` has to run in the same change.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Settings and their checks | `backend/src/fieldclub/config.py` |
| The error hierarchy and handlers | `backend/src/fieldclub/errors.py` |
| Engine, sessions and the schema step | `backend/src/fieldclub/db.py` |
| The app factory and commands | `backend/src/fieldclub/main.py`, `release.py`, `backend/pyproject.toml` |
| Stored vocabularies and `stored_class` | `backend/src/fieldclub/vocab.py`, `schemas/common.py` |
| Passing over later activity kinds, next steps and log rows | `services/feed.py`, `services/confidence.py`, `services/moderation.py` |
| The shared outbound client | `backend/src/fieldclub/http.py` |
| The public name and its reserved handles | `fieldclub/__init__.py`, `config.py`, `auth/cookies.py`, `auth/handles.py`, `fly.toml` |
| The licence | `LICENSE`, `README.md`, `backend/pyproject.toml`, `frontend/package.json` |
| Credential expiry: the record of dates and the daily check | `infra/credentials.toml`, `infra/credential_issue.py`, `infra/kept_issue.py`, `.github/workflows/credential-check.yml` |
| The docs as a site: its build, its sidebar, the sidebar's check in CI, and the workflow and scripts that publish `main`'s site and a pull request's preview | `book.toml`, `docs/nav.toml`, `docs/scripts/build-book.py`, `docs/scripts/site.css`, `docs/scripts/publish-site.sh`, `infra/docs_preview.py`, `.github/workflows/ci.yml`, `.github/workflows/docs-site.yml` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Removing Terraform ([Decision 0018](decisions/0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md), point 6) | `infra/terraform/`, `bootstrap.sh` and `add-defra-secrets.sh` are still in the repository, CI still checks the Terraform, and `config.py` still checks for Cloud Run | [Plan: v1 England](../plans/v1-england.md), WS8. The checklist is in [`infra/README.md`](../../infra/README.md), "Taking the Google project down" |
| Taking down the Google Cloud project (Decision 0018, point 10) | The project `fieldclub-uk` still runs the service and its jobs, held back from the public | [Plan: v1 England](../plans/v1-england.md), WS8; the steps are in [`infra/README.md`](../../infra/README.md), "Taking the Google project down" |
| The copyright holder | The copyright line names the contributors until an operating entity is chosen | [Owner actions](../plans/owner-actions.md), WS14 |
| The docs site on GitHub, and previews ([Decision 0056](decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md)) | `main`'s site has been live since 2026-12-15 (points 1 to 4). A pull request's preview is built as [Decision 0057](decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md) says, which is proposed, and has been on `main` since 2026-12-18. Seen on GitHub that day: that GitHub starts the workflow when CI's run ends, with neither job acting for a push to `main`, a maintainer's preview published with its comment, on pull request 68, and a merged pull request's preview taken away by the publish its landing push started, on pull request 106. Not seen there: a preview taken away because its pull request stopped changing the docs, a go-ahead's preview, a fork's run, and a run with no artifact. Diagrams (point 10) are rendered and checked by the build, and d2 is installed in CI's Docs job and in `publish`, as [Decision 0058](decisions/0058-the-build-renders-d2-diagrams-itself-and-a-rendered-svg-is-the-only-svg-the-site-carries.md) says, which is proposed, and have been on `main` since 2026-12-18. Seen on GitHub that day: the step taking `d2-v0.9.0/bin/d2` from the archive it had checked, and d2 printing `v0.9.0`, in under a second in both jobs, a diagram in a preview, on pull request 107, and the same diagram in `main`'s site, whose `publish` took 18 seconds, within the 9 to 20 of the three before it. Not seen there: a diagram that fails a build. Not seen on GitHub for `main`'s site: a failed build, a run started again, a run started by hand, and a push that leaves the docs as they were | [Publish the docs site](../plans/publish-the-docs-site-and-a-preview-for-each-pull-request.md), WS1's exit criteria, and WS2's and WS3's for previews |

## Decisions behind this

- [Decision 0001 — Plain synchronous endpoints](decisions/archive/0001-synchronous-endpoints.md), superseded by Decision 0048
- [Decision 0004 — Field Club is non-commercial](decisions/0004-field-club-is-non-commercial.md)
- [Decision 0016 — Terrain requests never wait for elevation and tiles draw on threads of their own](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md)
- [Decision 0017 — The public name is OpenAntiquity and internal identifiers stay fieldclub](decisions/0017-the-public-name-is-open-antiquity-and-internal-identifiers-stay-fieldclub.md)
- [Decision 0018 — Hosting moves to Fly.io with Managed Postgres and Tigris](decisions/0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md)
- [Decision 0025 — Spend on Fly is watched by hand each week and bounded by limits](decisions/0025-spend-on-fly-is-watched-by-hand-each-week-and-bounded-by-limits.md)
- [Decision 0045 — A maintainer's pull request gets a preview at one of ten fixed addresses, with a database forked from a nightly copy of the live one](decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md)
- [Decision 0055 — A maintainer's go-ahead review naming the head starts a preview and CI, and the preview label is retired](decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md), which `infra/preview_pr.py` follows for a push and for a review.
- [Decision 0052 — GitHub deploys the jobs app with a deploy token of its own, after the site](decisions/0052-github-deploys-the-jobs-app-with-a-deploy-token-of-its-own-after-the-site.md)
- [Decision 0054 — A push that changes only documents since the commit a preview serves keeps that preview](decisions/0054-a-push-that-changes-only-documents-since-the-commit-a-preview-serves-keeps-that-preview.md), which `.github/workflows/preview.yml` follows in its `slots` job.
- [Decision 0026 — The code is published under the AGPL version 3](decisions/0026-the-code-is-published-under-the-agpl-version-3.md)
- [Decision 0033 — A version passes over stored values a later one added](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)
- [Decision 0035 — A version reads a stored class it has no name for as not sure](decisions/0035-a-version-reads-a-stored-class-it-has-no-name-for-as-not-sure.md)
- [Decision 0047 — The build contract's choices that no other record explains are kept as one record, a point for each](decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), points 26 to 28
- [Decision 0048 — Endpoints stay synchronous, with the terrain tiles async and two outbound clients beside the shared one](decisions/0048-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md)
- [Decision 0051 — The docs site is built by main's script and settings, and a pull request's documents are data](decisions/archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md), superseded by Decision 0056
- [Decision 0056 — The docs site is served from a gh-pages branch, and a pull request's own builder builds its preview for a job from main to publish](decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md)
- [Decision 0057 — A pull request's docs preview is built in CI's Docs job and published by the docs site's workflow when CI's run ends](decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md), proposed and not built
- [Decision 0058 — The build renders D2 diagrams itself, and a rendered SVG is the only SVG the site carries](decisions/0058-the-build-renders-d2-diagrams-itself-and-a-rendered-svg-is-the-only-svg-the-site-carries.md)
