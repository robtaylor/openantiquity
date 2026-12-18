# Testing

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

OpenAntiquity has five suites. The backend's tests run with pytest against a real PostGIS, from `backend/tests/`. The interface's unit tests run with vitest, beside the code in `frontend/src/`. `pnpm e2e` runs the browser tests in `frontend/e2e/` in fixture mode, `pnpm e2e:full` runs those in `frontend/e2e-full/` against the real backend, and `pnpm shots` takes the design-review screenshots in `frontend/e2e/shots/`. CI runs all but the screenshots, from `.github/workflows/ci.yml`. Each area doc says where its own tests are. This doc says how each suite runs, what it needs, and what it creates and removes. The stack and the repository's layout are in [Layout and conventions](layout-and-conventions.md), and hosting in [`infra/README.md`](../../infra/README.md).

## The development database and the suites beside it

The development database is `fieldclub` on the PostGIS server at `localhost:54329`, started with `docker compose -f infra/docker-compose.yml up -d db`. It holds real records, and no suite reads or writes it. Each suite that needs a database creates one of its own on the same server, under a name no other code uses, and drops it at the end.

| Suite or tool | Database it creates | When it's dropped |
|---|---|---|
| `uv run pytest` | `fieldclub_test_<pid>_<8 hex digits>`, one for each session (`tests/conftest.py`, `TEST_DATABASE`) | When the session ends, by pass, failure, Ctrl-C or SIGTERM. A later session drops one left by a killed session |
| `tests/test_db.py`'s `scratch_database` fixture | A second `fieldclub_test_<pid>_<8 hex digits>`, empty | When the test ends |
| `pnpm e2e:full` | `fieldclub_e2e_<pid>`, or the name in `FIELDCLUB_E2E_DATABASE` (`e2e-full/support/env.ts`) | By the global teardown (`e2e-full/support/globalTeardown.ts`). A database of the same name is dropped before it is created |
| `uv run python -m tests.records.bench_record_tiles` | `fieldclub_bench_<pid>` | When the benchmark ends |
| `pnpm test`, `pnpm e2e`, `pnpm shots` | None | |

The server is `FIELDCLUB_TEST_SERVER_URL` for both the backend's tests and `pnpm e2e:full`. It defaults to `postgresql+psycopg://fieldclub:fieldclub@localhost:54329/fieldclub`, and its own database is only used to issue `CREATE DATABASE` and `DROP DATABASE`. The user needs the right to create databases. `e2e-full/support/database.py` and `e2e-full/support/records.py` refuse any name that doesn't match `fieldclub_e2e_[a-z0-9_]{1,40}`.

## Backend tests

The backend's tests run with pytest from `backend/`, against a real PostGIS, never a mock database. [`backend/tests/README.md`](../../backend/tests/README.md) is the contributor's guide to them: every fixture, the helpers, and the habits a test has to keep. This section says how the suite is set up.

| Command | What it runs |
|---|---|
| `uv run pytest` | Everything but the tests marked `live` |
| `uv run pytest tests/auth` | One folder |
| `uv run pytest tests/findings/test_shapes.py` | One file |
| `uv run pytest -k sensitivity` | Tests whose names match |
| `uv run pytest -m live` | Only the tests that reach a real third-party service |

### Settings

`backend/pyproject.toml` sets `addopts = "-ra --strict-markers --strict-config --import-mode=importlib -m 'not live'"`, `xfail_strict = true` and `filterwarnings = ["error"]`, so a warning fails the test. A warning from a dependency that the project can't fix gets a narrow `ignore` line there, with its reason. `pythonpath = ["."]` lets a test import a helper as `tests.<folder>.<module>`. Test folders have no `__init__.py`.

`tests/conftest.py` fixes the settings in the environment before anything imports `fieldclub`, because `fieldclub.db` builds its engine at import time. It sets `FIELDCLUB_ENV_FILE` empty, so a developer's `.env` is ignored, `FIELDCLUB_ENV=test`, the session's own `FIELDCLUB_DATABASE_URL`, a `FIELDCLUB_VAR_DIR` of its own in the system's temporary directory, local storage, rate limits off, `FIELDCLUB_AUTO_CREATE_SCHEMA=false` and `FIELDCLUB_DEV_LOGIN=true`. It removes the variables that would point the app at a real store or a real host: `FIELDCLUB_S3_BUCKET`, `DATABASE_URL`, the `AWS_*` endpoint variables, and those Cloud Run and Fly set. It also fixes a secret key, no trusted proxy and a frontend folder that doesn't exist, and removes the developer's `FIELDCLUB_COOKIE_SECURE`, `FIELDCLUB_USER_AGENT`, `FIELDCLUB_CONTACT`, `FIELDCLUB_CLIENT_IP_HEADER`, `FIELDCLUB_INGEST_MAX_SHRINK` and `PORT`. The `env` fixture changes a setting for one test and puts it back after.

### The session's database

The session-scoped `database` fixture creates the session's database, retrying up to ten times when another session is copying `template1` at the same instant, and builds the schema with `fieldclub.db.create_schema()`. When the server can't be reached, pytest exits with status 3 and says how to start PostGIS. At the end of the session it drops the database `WITH (FORCE)`.

`pytest_sessionstart` makes SIGTERM end the session as Ctrl-C does, so the fixtures are torn down and the database dropped. A session ended by SIGTERM exits with status 143. A session killed outright leaves its database and its runtime directory behind, and the next session removes them (`_reap_stale_databases`, `_reap_stale_var_dirs`). A database is removed only when the process named in it has gone and nothing is connected to it, and only on a server on the same machine, because a process id means nothing elsewhere.

The `db` fixture truncates every table, restarting identity columns, before each test that uses it. A test that doesn't ask for the database doesn't pay for the truncate. Several sessions can run at once without seeing each other, so a test must not assert anything about the server as a whole. A query on `pg_locks` or `pg_stat_activity` sees every database, so filter it to `current_database()`.

### Fixtures and helpers

`tests/conftest.py` gives `database`, `db`, `app`, `client`, `client_for`, `client_as`, `make_user`, `newcomer`, `make_finding`, `env` and `limits_on`. A client sends `X-OpenAntiquity-Client: web`, as the web app does, at `https://testserver`, so the `Secure` session cookie comes back. `make_user` makes an account that has finished the welcome step as an adult. `tests/helpers.py` holds the fixture types `MakeUser`, `MakeFinding`, `ClientAs` and `ClientFor`, the constants `BASE_URL`, `WEB` and `AVEBURY`, the small helpers `error_code`, `envelope`, `count`, `nested`, `lon_lat`, `settings` and `run_fresh`, the row builders `add_source`, `add_record` and `admin_area`, and `checks_lifted` and `assert_checks_are_made_with_their_tables` for tests of the stored checks. The README describes each.

Outbound HTTP is mocked with `respx`, which intercepts the shared client from `fieldclub.http`. `tests/fake_s3.py` has `FakeS3`, an in-memory S3 store that refuses conditional writes as Tigris does: 412 for `IfNoneMatch="*"` over an object and for `IfMatch` with another ETag ([Decision 0018](decisions/0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md)). Its `serve_for_gdal` answers GDAL's `/vsis3/` range reads from the same objects, so a test can follow an `s3://` path to a rendered tile. `tests/ingest/fakes.py` has `FakeConnector` for anything that drives the ingest runner.

### The route table and the leak record

`tests/test_routes.py` lists every route the app serves in `ROUTES`, and fails for any route without a row. Each row names the route's leak test when it returns a finding's position or anything drawn from one ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)), who may call it when it writes, how a read leaves out what a moderator has hidden, and an address to check its caching at. The same file checks that every write is rate-limited, that every write storing a contribution needs the welcome step ([Decision 0009](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)), that every read under `/mod` needs it too, that every route documents its response, and that nothing that depends on the viewer is sent as publicly cacheable. A new route needs its row, and its leak test when it carries a position.

`tests/leak_record.py` lets `test_routes.py` prove that each route's leak test really read a line through that route as someone who sees only its square ([Decision 0030](decisions/0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.md)). A route that answers only someone signed in and isn't a download is exempt. On a page or in a reply, only a signed-out visitor sees a line as its square, and in a download, only a signed-out visitor or a member who isn't trusted ([Decision 0032](decisions/0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.md)). `tests/findings/test_two_levels.py` pins that every signed-in member sees every level exactly. The check is skipped when the session runs no leak test, so `uv run pytest tests/test_routes.py` alone proves nothing about leaks. While a test runs, `tests/conftest.py` wraps `send` on both `httpx.Client` and Starlette's `httpx2.Client` and notes every request: the route, the reader found from the session cookie, and which lines the test built that the reader doesn't see exactly. `pytest_collection_modifyitems` moves `test_every_leak_test_includes_a_line_finding` to the end of the run, so every leak test has left its record first.

### Live tests

A test that reaches a real third-party service carries `@pytest.mark.live` and is deselected by default. The one there is today, `tests/terrain/test_live.py`, downloads the smallest tile of Defra's bulk supply over SFTP. It needs `DEFRA_SFTP_HOST`, `DEFRA_SFTP_USER` and `DEFRA_SFTP_PASSWORD` in the environment or the repository's `.env`, and the pinned host key in `var/defra_known_hosts`. Run it with `uv run pytest -m live tests/terrain`.

### Tests that read documents

A document is a `.md` file under `docs/` or directly at the top of the repository, such as `README.md` or `CHANGELOG.md`. Every other file is code, Markdown elsewhere included: `frontend/README.md`, `infra/README.md`, `backend/tests/README.md`, anything under `.github/`, and every file under `docs/` that isn't Markdown, such as `docs/nav.toml`, the JSON worklists and `docs/architecture/curve-vectors.json`. `is_document` in `infra/ci_changes.py` holds the rule.

A change to documents alone skips CI's Backend job (see [CI](#ci)), so a test that reads a document lives under `backend/tests/docs/`, which the Docs job runs on every change. These tests need no database. Today they are `test_build_book.py`, which checks the real docs tree, `test_ui_colours.py`, which reads the colour tokens in `docs/UI.md`, `test_stated_times.py`, which holds the layout document to the time the credential check's workflow runs, `test_frontend_names_no_document.py`, and `test_document_guard_is_live.py`. `test_publish_site.py` sits beside them though it reads no document: it runs `docs/scripts/publish-site.sh` against bare git repositories made in the test, with git cut off from the machine's own settings. Among its cases, a site holding a name git refuses fails the script and leaves the branch as it was, and a sparse checkout publishes the whole site.

`tests/document_guard.py` enforces it. `tests/conftest.py` installs an audit hook (`sys.addaudithook`) before anything else is imported, which notes every file opened in the process that names a document of this repository, by `ci_changes.py`'s own `is_document`, whether through a relative path, a whole one, or a link whose own name ends `.md`. `conftest.py` tells it which test is running, or which path pytest is collecting. A test outside `tests/docs/` that opens a document fails, in its setup, call or teardown, and the failure names the file and says to move the test under `tests/docs/`. A session fixture's read in its setup counts against the test that first asked for it, and a read in its teardown against the session's last test. A module that opens one as it is imported fails to collect, and a read outside any test or collection fails the run, named in the summary. The hook returns at once for every event but `open`. It doesn't see everything. A test escapes it when it runs a program that reads a document, since the hook can't see a file a subprocess opens. It also escapes through a link to a document whose own name doesn't end `.md`, such as `x.txt` pointing at `docs/UI.md`, since only a name ending `.md` is followed, so that every other `open` stays cheap. A path given to `os.open` with `dir_fd` is taken from the working directory as if it had none. And anything that lists or stats documents without opening one, such as `glob`, `exists` or `stat`, isn't seen at all. `tests/test_document_guard.py` tests its decision as plain functions, and `tests/docs/test_document_guard_is_live.py` shows it noting a real open.

`tests/docs/test_frontend_names_no_document.py` holds the interface to the same rule. No file of the interface's source, tests, scripts or settings may name, in a quoted path, a document outside `frontend/`, taken from its own folder or from `frontend/`. `curve.test.ts` imports `docs/architecture/curve-vectors.json`, which is code, and passes. The image needs no such check: `.dockerignore` leaves `docs/` out, a change to the Dockerfile is itself code, and the Deployment code job builds and starts the image on every change.

## Unit tests

The interface's unit tests run with vitest in jsdom. `pnpm test` runs them once (`vitest run`), `pnpm test:watch` keeps watching, and `pnpm test src/features/mark/curve.test.ts` runs one file. The set-up is the `test` block of `frontend/vite.config.ts`: it collects `src/**/*.test.{ts,tsx}`, loads `src/test/setup.ts`, processes CSS and restores mocks after each test. `setup.ts` adds the `jest-dom` matchers, cleans up after each test, and gives jsdom a `matchMedia` that answers the desktop layout. It also cancels every animation frame a test asked for that hasn't run when the test ends, so a frame that moves focus can't run in the next test. It does so after the page unmounts, so a frame asked for during the unmount is cancelled too, and `src/test/setup.test.tsx` checks both. In CI, `DEBUG_PRINT_LIMIT` is 200000, so a query that fails prints the whole page.

`frontend/src/test/` holds what the tests share:

| File | What it gives |
|---|---|
| `fixtures/` | Stand-in answers for the API: `meta.ts`, findings, a finding's page, investigations, records, people, squares, mentions and more. `pnpm e2e` and `pnpm dev:fixtures` use them too |
| `fixtures/investigations.ts` | `FakeInvestigations`, an in-memory stand-in for the investigation routes that keeps the rules the interface depends on. Vitest and Playwright both answer requests with it |
| `apiRoutes.ts`, `http.ts` | Answering `fetch` by method and path under `/api/v1`, and `json()` for a response |
| `fakeMapLibre.ts` | `FakeMap`, because jsdom has no WebGL. It keeps two habits of the real map: listeners stay after `remove()`, and `jumpTo` passes its event data to every event it fires |
| `fakeEventSource.ts` | A stand-in for `EventSource`, which jsdom lacks |
| `fakeUpload.ts` | A stand-in for `XMLHttpRequest`, which `apiUpload` uses for progress |
| `evidenceForm.ts` | `openEvidenceForm`, which presses a button that opens an evidence form on a finding's page and returns the form once its heading has focus. The page gives the heading focus a frame after the form opens, so a test that types sooner can send its keys to the heading |
| `shellHarness.tsx` | The whole app in a memory router with the API answered from fixtures and the fake map. A test file that uses it mocks `maplibre-gl` with `FakeMap` itself, because `vi.mock` works only from the file under test |
| `linkSinks.test.ts` | Reads the app's source and refuses any `href` set from data without `safeHref` or `mentionHref` |

## Browser tests in fixture mode: `pnpm e2e`

`pnpm e2e` runs Playwright over `frontend/e2e/` against the Vite dev server in fixture mode, with no backend and no network. `playwright.config.ts` starts `vite --port <port> --strictPort` with `VITE_USE_FIXTURES=1` on `FIELDCLUB_E2E_PORT` (default 5199), so it never collides with `pnpm dev` on 5173. Outside CI it reuses a server already on that port. Every spec runs twice, as the `desktop` project (1440 × 900) and the `phone` project (390 × 844, touch), in parallel, with a 60-second limit for each test and 15 seconds for each expectation. In CI a failing test is tried once more and `test.only` fails the run.

| Command | What it runs |
|---|---|
| `pnpm e2e` | Every spec in `e2e/`, both projects. `e2e/shots/` is left out |
| `pnpm e2e e2e/drafts.spec.ts` | One file |
| `pnpm e2e --project=phone` | One project |

In fixture mode the answer to the API's [`GET /meta`](api.md#the-meta-document) comes from `src/test/fixtures/meta.ts`, and `main.tsx` loads a stand-in kind of draft (`features/drafts/fixtureSaver.ts`) that saves by posting to `/_fixture/drafts`, which only the tests answer. Every spec takes `test` from `e2e/support/fixtures.ts`. Its automatic `network` fixture puts `stubNetwork` (`e2e/support/network.ts`) in front of the page: tiles get recorded stand-ins, such as flat colours for imagery and sea level for elevation, and the API gets stand-in answers, such as no findings and nobody signed in. A spec answers any of them differently with a route of its own, which Playwright tries first. When the test ends, it fails on any request that escaped the stubs, on any uncaught error, on any console error except the 401 that `GET /auth/me` gives someone signed out, and on any `[map]` warning. A test that makes things fail on purpose sets `pageProblems: "page-errors"`, and then only uncaught errors count.

`e2e/support/` holds the stand-ins and helpers the specs share: a finding's page (`findingPage.ts`), investigations, records, review, keeping, mentions, moderation, events for the live stream, marker tiles, shapes, squares and terrain. `app.ts` has the helpers for the shell and the map, such as `openMap`, `panelTitled`, `tapMap`, `sheetTo`, `drag` and `tabTo`.

### How the helpers find things

A helper finds an element by its role and accessible name where it can, and narrows any search by the region or panel it's in. A class alone isn't enough when the same component can be drawn in a second place on the page, because the test then finds two and fails only some of the time, depending on what has rendered. `tierBadge(panel)` finds a finding's own step badge inside the region "About this finding", which is the head of the page (`FindingHead.tsx`). The timeline further down draws a small badge for each step the finding took, so `.fc-tier-badge` alone would find several.

### Drafts taken over at sign-in

After a sign-in from the tab that made them, drafts wait to be sent ([Decision 0024](decisions/0024-drafts-taken-over-at-sign-in-wait-to-be-sent.md)). The browser tests send them as a person would: `sendDraftsFromBeforeSignIn(page, count)` in `e2e/support/app.ts` checks that the drafts bar says how many are waiting, presses "Check", then "Send it" or "Send all". Both `pnpm e2e` and `pnpm e2e:full` use it.

## Browser tests on the real backend: `pnpm e2e:full`

`pnpm e2e:full` runs Playwright over `frontend/e2e-full/` against the real backend, for the flows fixture mode can't prove: the interface and the API disagreeing, sign-in and the welcome step, the emailed link, drafts saved after sign-in, second looks and the reveal, the live stream, moderation, investigations, suggestions and keeping, mentions, scanning a square, lines and curves, records and search, terrain tiles the server is too busy to draw, and a protected line read by someone signed out (`leaks.spec.ts`). Add a spec here for any flow fixture mode can't prove.

`playwright.full.config.ts` starts one web server, from `backend/`, whose command runs three steps in order:

1. It builds the interface with `vite build` into a folder of its own in the system's temporary directory, `fieldclub-e2e-dist-<port>` (`E2E_DIST`), and writes the build's output to `fieldclub-e2e-build-<port>.log`.
2. It creates the database `fieldclub_e2e_<pid>` with `e2e-full/support/database.py create`, which drops any database of that name first and builds the schema.
3. It runs `uv run fieldclub-api`, with its output in `fieldclub-e2e-backend-<port>.log` (`BACKEND_LOG`).

Playwright waits up to 240 seconds for `/healthz`. The global teardown drops the database after the server stops. The backend's settings come from `backendEnv()` in `e2e-full/support/env.ts`:

| Setting | Value |
|---|---|
| `FIELDCLUB_ENV_FILE` | Empty, so no developer `.env` is read |
| `FIELDCLUB_ENV` | `test` |
| `FIELDCLUB_DEV_LOGIN` | `true` |
| `FIELDCLUB_DATABASE_URL` | The run's database on `FIELDCLUB_TEST_SERVER_URL`'s server |
| `FIELDCLUB_HOST`, `FIELDCLUB_PORT` | `127.0.0.1` and `FIELDCLUB_E2E_API_PORT` (default 6198) |
| `FIELDCLUB_PUBLIC_URL` | `http://localhost:<port>` |
| `FIELDCLUB_SECRET_KEY` | `e2e-full-secret-key` |
| `FIELDCLUB_RATELIMIT_ENABLED` | `false` |
| `FIELDCLUB_AUTO_CREATE_SCHEMA` | `false` |
| `FIELDCLUB_MAIL_BACKEND` | `log` |
| `FIELDCLUB_LOG_LEVEL` | `INFO`, so the log mailer's links reach the log |
| `FIELDCLUB_VAR_DIR` | `fieldclub-e2e-var-<database>` in the temporary directory |
| `FIELDCLUB_FRONTEND_DIST` | The build folder |

The browser goes to the backend itself, which serves the built interface as production does, with its security headers. The suite runs one worker with no retries and doesn't run in parallel, because every test shares one backend and one database. Each spec runs as `desktop` and as `phone`, and the two projects share the database, so a spec signs in with handles of its own for each project and marks its findings at places of its own.

### The security policy

Every test fails on a `Content-Security-Policy` violation in any page it opens. The automatic `csp` fixture in `e2e-full/support/fixtures.ts` calls `watchPolicy` (`e2e-full/support/policy.ts`), which collects each `securitypolicyviolation` event and each console line Chrome writes about the policy, in the test's page and in every other person's browser the test opens (`e2e-full/support/people.ts`). `policy.spec.ts` checks that the page is served with the policy, `X-Frame-Options: DENY` and `X-Content-Type-Options: nosniff`, and that the check sees a violation it causes on purpose.

`content_security_policy` in `backend/src/fieldclub/security.py` builds the policy. `img-src` lists the hosts of the layer catalogue (`map_hosts()`, from `backend/src/fieldclub/layers.py`) and the video thumbnail hosts in `VIDEO_IMAGE_HOSTS`. `connect-src` lists the layer hosts and the endpoints of the live sources that are shown (`live_source_hosts()`, from `data/live_sources.json`). A host the interface fetches from has to be in one of these before it is used, or the browser blocks it and the full suite fails. The headers themselves are described in [API](api.md).

### Stubs, people and the inbox

The automatic `stubs` fixture answers every request to an outside host with `stubUpstream` from `e2e/support/network.ts`, and answers the backend's own terrain tiles with 204, so no test reaches the internet or the elevation mirror. A test fails on any request that escaped the stubs and on any uncaught error. `/meta` is the backend's own, and it says `auth.dev_login: true` because this backend has the development sign-in on, so the sign-in sheet offers it.

`e2e-full/support/people.ts` gives each extra person a browser of their own with the same stubs and policy watch. `join` signs a browser in with `POST /api/v1/auth/dev-login` and finishes the welcome step with `POST /api/v1/auth/welcome`. `e2e-full/support/inbox.ts` reads the emailed sign-in links the log mailer writes to `BACKEND_LOG`, waiting up to 15 seconds for one, so `email-link.spec.ts` opens a link in the browser that asked for it and in another. The backend also lists the same messages at `GET /auth/dev-outbox`, which is mounted only when `FIELDCLUB_DEV_LOGIN` is on and the environment is `dev` or `test` ([Accounts](accounts.md)). No browser test reads it. `backend/tests/auth/test_email_link.py` does. `e2e-full/support/records.py` seeds three sources, three records near Avebury that share the word "barrow", and one place for `records.spec.ts`, and leaves rows already there as they are.

| Command | What it runs |
|---|---|
| `pnpm e2e:full` | Every spec in `e2e-full/`, both projects |
| `pnpm e2e:full e2e-full/lines.spec.ts` | One file |

## Design-review screenshots: `pnpm shots`

`pnpm shots` runs `frontend/e2e/shots/` with `playwright.shots.config.ts`, which takes the fixture-mode config and changes the folder, a 120-second limit for each test, two workers, no parallelism within a file and no retries. It asks for reduced motion, so a part the page scrolls into view arrives at once instead of gliding, and `scrollTo` in `e2e/support/app.ts` waits two frames before it scrolls, so the page's own scroll on opening a form (`useReveal` in `FindingPanel.tsx`) has landed first. Taken twice, the evidence forms' shots differ by at most one level of grey in a pixel, at the anti-aliased edge of a box. The screenshots go to `FIELDCLUB_SHOTS_DIR` (default `test-results/shots`), named by the shot and the viewport's size. They assert almost nothing and are for looking at the design. `shots.spec.ts` uses the live tile services the fixture `/meta` names, so its pictures show real terrain, and retries a page whose tiles haven't all arrived. Specs such as `investigations.spec.ts` stub the network as the tests do. `pnpm shots e2e/shots/investigations.spec.ts` takes one file, and `FIELDCLUB_E2E_PORT` moves the dev server when another run has 5199.

## CI

`.github/workflows/ci.yml` starts on every push to `main`, every pull request, and every review submitted on one. Third-party actions are pinned by commit.

Its first job, `gate`, holds `contents: read` and sets two outputs. `run` comes from expressions on the event alone. `only_documents` comes from `infra/ci_changes.py`, as [A change to documents alone](#a-change-to-documents-alone) describes. Every other job needs `gate` and runs only when `run` is `yes`. Backend, Frontend and End to end on the real backend also need `only_documents` not to be `yes`. The gate waits for the owner on a pull request whose head or base branch starts `claude/`, in any case: a branch the agent can push to, such as the fix run's, whose pull request the run opens as the machine account ([Issue agent](issue-agent.md)). The base counts so that a stranger's pull request into `claude/issue-7` isn't tested merged with code nobody read. The jobs run ([Decision 0055](decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)):

- on a push to `main`, always;
- on a pull request whose head and base are both outside `claude/`, always;
- on a pull request with a branch under `claude/`, only when the repository's owner opened it and sent the event. So the agent's push to the owner's own pull request waits, as its preview does;
- on a review of a pull request with a branch under `claude/`, whoever opened it, when the reviewer is the repository's owner, the review's `commit_id` is the pull request's head, and the review's state is `approved`, or its state is `commented` and its body starts `/preview`. That review is a go-ahead, which starts the pull request's preview too.

So CI on such a pull request runs once the owner has sent a go-ahead naming its head, and again for each later go-ahead naming a new head. GitHub compares strings without case, so a login in another case, `Claude/` and `/PREVIEW` all count. `infra/preview_pr.py` holds the same go-ahead for previews, with the same `/preview`, which `test_ci_workflow.py` ties to the gate, and the gate's `claude/` is tied to the fix run's branch in `infra/agent_fix.py`. The script asks GitHub for the admin role where the gate compares with the owner, reads every review on the pull request where the gate reads the one review that started its run, takes any maintainer's go-ahead naming the head whatever was sent after it, passes over a `/preview` that GraphQL says was edited, and wants the whole first line to be `/preview`, where an expression can only test `startsWith`. So a body that starts `/previews` runs CI and gives no preview.

The rule has these limits:

- GitHub records a review against the pull request's head at the moment it is sent, not the commit the page showed ([Decision 0046](decisions/archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md), from a test on 2026-12-13). So a go-ahead sent from a page opened before a push names the pushed commit, and CI runs it. The owner reloads the page before sending one, as for previews. A push by anyone but the owner after the go-ahead runs nothing until another go-ahead of the owner's names its head.
- A job the gate skips reports as passed, and GitHub's documentation says a skipped job counts as a success even for a required status check. So such a pull request shows green before CI has run, and CI's jobs must never be made required status checks. Every review on any pull request, a comment-only one included, starts a run whose jobs are all skipped unless it is a go-ahead, and that run starts the previews' workflow on `workflow_run`, which runs no job unless the repository's owner sent the review.
- A pull request the owner opened from a `claude/` branch runs CI at once, and on every later push the owner makes to it. A push by anyone else, a fix run's included, waits for a go-ahead. Previews treat that case the same way.
- On a review every checkout takes the commit the review names, `github.event.review.commit_id`, alone and not merged with `main`, so `main`'s newer commits aren't in what is tested. On a push or a pull request that value is empty and the checkout takes the event's own commit.
- Anyone with write access can re-run a review's run for as long as GitHub keeps it. It replays the commit the owner's go-ahead named, with no secrets. `gate` reads nothing a re-run could change, so its jobs may be run again, unlike the issue agent's jobs after their gates. `run` reads the event. `only_documents` comes from `main`'s script at a commit the event names, comparing two commits the event names, and a comparison of two fixed commits gives a re-run the same answer.
- The rule is in the pull request's own copy of `ci.yml`, which GitHub runs for both pull request events. It holds for the agent, whose work the fix run refuses when it touches `.github/`. It doesn't hold for a collaborator who changes the workflow on their own branch, whose pull request runs their copy at once, nor for a fork's author who changes their pull request's copy, who is held only by GitHub's approval of an outside contributor's runs, with a read-only token and no secrets. The base clause protects against a stranger who leaves `ci.yml` alone.

A newer run for the same pull request cancels the older one, and so does a newer push to the same ref. The group is `ci-pr-N` for pull request N and `ci-REF` for a push. A pull request's run is named by its number, never its ref, so a pull request's run never shares a group with a push to `main`, whatever ref GitHub gives it. A review's run has a group of its own, `ci-pr-N-review-ID`, so no review cancels a run a push or an earlier approval started, and no later review cancels a review's run.

| Job | Needs | Runs |
|---|---|---|
| Gate | `contents: read`, `main`'s `infra/ci_changes.py` for a pull request into `main` | Sets `run` to `yes` or `no` by the rule above, and `only_documents` to `yes` when the change touches documents alone |
| Backend | A PostGIS service, the same image as `infra/docker-compose.yml` pinned by digest, on port 54329 | `uv sync --locked`, `ruff check`, `ruff format --check`, `pyright`, `pytest` |
| Frontend | Node 24, pnpm, Playwright's Chromium | `pnpm test`, `pnpm typecheck`, `pnpm lint`, `pnpm build`, `pnpm e2e`. On failure it uploads `frontend/test-results` |
| End to end on the real backend | The same PostGIS service, the backend's Python, Node, pnpm, Chromium | `pnpm e2e:full`. On failure it uploads `frontend/test-results` and the build's and the backend's logs from `/tmp/fieldclub-e2e-*.log` |
| Docs | uv and the backend's environment, no database, mdBook 0.5.4 and d2 0.9.0, each of which a step of its own downloads from its release on GitHub, checks against a pinned SHA-256 before unpacking, and puts on the path from a folder of its own under `$RUNNER_TEMP` | `uv run docs/scripts/doctool.py lint`, which checks the docs' links, the decision index, statuses, archive placement, forward-links and the handoff count, `uv run docs/scripts/build-book.py --check`, which checks that `docs/nav.toml` places every page of the docs site once, and the pages' names, links and raw HTML ([Layout and conventions](layout-and-conventions.md#what-the-check-refuses)), and `uv run pytest tests/docs` from `backend/`, the tests that read documents, with `DOCS_REQUIRE_MDBOOK=1` and `DOCS_REQUIRE_D2=1`, so a test that builds a site fails there if mdBook is missing and a test that renders a diagram fails if d2 is. On a pull request's run and a review's, it then builds the docs site with `build-book.py` and saves it as the artifact `docs-site` for a day, for the pull request's docs preview ([Layout and conventions](layout-and-conventions.md#docs-previews)). It runs on a change to documents alone too |
| Deployment code | Terraform, shellcheck, Docker | Terraform format, validate and offline tests in `infra/terraform`, shellcheck on `infra/*.sh`, and a build of `infra/Dockerfile` that is started, must answer `/healthz` and `/`, and must stop within 8 seconds of SIGTERM |

The backend's tests in CI include `tests/infra/`, which test the Python tools in `infra/`, such as `dns.py`, `fly_jobs.py`, `fly_previews.py`, `preview_pr.py`, `docs_preview.py`, `ci_changes.py`, `refresh_issue.py`, `credential_issue.py`, `kept_issue.py`, `agent_issue.py`, `agent_fix.py`, `agent_runner.py`, `agent_rules.py`, `agent_api.py` and `agent_probe.py`. `test_workflows.py` there reads the workflows themselves: wherever one installs flyctl, the next step makes it answer to `fly` as well, the name those tools run and GitHub's runners may lack. It also checks that every workflow pins each action by a whole commit with its version beside it, and that no `run:` holds a `${{ }}` expression. `test_preview_workflow.py` reads `preview.yml` as allow-lists: its two triggers, its four jobs, each job's condition, permissions and environment, the keys a step may have, each step's `env:` names, every expression that names a secret, and that only the `deploy` job names the pull request's checkout. It evaluates the first job's condition, the concurrency group and the values `plan` is given on each event with the same reader. `test_preview_pr.py` and `test_preview_pr_go_ahead.py` run `preview_pr.py` against a stand-in `gh`, from `preview_pr_support.py`. The previews' tests share stand-ins and workflow readers in `tests/infra/support.py`. `test_agent_look_workflow.py` reads `agent-look.yml` with PyYAML and pins what keeps the issue agent's credential from strangers' text ([Issue agent](issue-agent.md)). It runs `actionlint` only where it is installed, so CI skips that one test. `test_ci_workflow.py` reads `ci.yml`: the triggers, that every job but `gate` needs it and runs only on its yes, and which skip on a change to documents alone, that `gate` decides from the event alone, by `event_only_gate` in `support.py`, which `test_workflows.py`'s re-run rule uses too and which allows the documents step only as `DOCUMENTS_GATE_STEPS` there, the gate's checkout and the values its step is given on each event, that the Docs job runs `tests/docs` and first installs a pinned mdBook and then a pinned d2, in steps whose lines it holds exactly and runs against a stand-in for `curl`, d2's with an archive that holds the program at `d2-v<version>/bin/d2`, that no other step names either, that its last two steps build the site and save it on a pull request's run and a review's alone, with a title `build-book.py` accepts for the longest pull request number, the checkouts, the concurrency group, the prefix it shares with the fix run's branch and the `/preview` it shares with `preview_pr.py`, and the rule itself, as a table of events. It evaluates the file's own expressions with `evaluate` from `support.py`, a small reader of GitHub's expression language written from GitHub's documentation, which compares strings without case, turns both sides into numbers when their types differ, gives null for a property that isn't there, and binds `!` tighter than a comparison, as GitHub's runner does, so the table tests the text in the file and not a copy. `test_agent_fix_workflow.py` reads `agent-fix.yml` as allow-lists in the same way, `test_agent_fix.py` runs the fix run's checks before a push against real git repositories made in a temporary folder, `test_agent_runner.py` runs `agent_runner.py`'s units through a stand-in for `sudo`, systemd, Docker and `iptables`, `local_machine` in `support.py`, so no test runs a real `sudo` or changes a firewall, and `test_agent_api.py` and `test_agent_probe.py` cover the key proxy and the sandbox's probe. `test_workflow_caches.py` reads every workflow and fails for a job that holds a secret, an environment or a write permission and restores a cache. `test_docs_site_workflow.py` reads `docs-site.yml`: its triggers, each job's permissions and condition, that the concurrency group is `publish`'s alone, the order of each job's steps, that both checkouts name `main`, that `publish`'s mdBook and d2 steps are the Docs job's in `ci.yml` word for word, that uv's cache is off, the identity both jobs commit as, that the folder `publish` publishes is the one `book.toml` has the build write, and which scripts each job runs. For `preview` it evaluates the job's condition over a table of CI runs, holds the review's half of it to `preview.yml`'s `decide`, checks that each plan runs its own steps and no other, that the artifact is fetched into the runner's temporary space with the action `agent-fix.yml` pins, and that the pull request's number passed on is the one `plan` printed. It runs the step that lists the closed pull requests, which both jobs hold word for word, against a stand-in `gh`. `test_docs_preview.py` runs `infra/docs_preview.py` against the stand-in `gh` from `preview_pr_support.py` and folders made in the test: each answer `plan` gives and the requests it makes, `check` on links, other kinds of file, names that begin `.git` and both caps, and the comment. It also holds the list of files that build the site to what `build-book.py` copies from this repository. `test_agent_issue.py` reads two renders recorded from GitHub on 2026-12-06 in `tests/infra/fixtures/markdown/`, and its one `live` test sends both to the real `gh api markdown`. `tests/docs/test_build_book.py` tests the docs site's build ([Layout and conventions](layout-and-conventions.md#the-docs-as-a-site)), and `tests/docs/test_build_book_diagrams.py` beside it how the build renders and checks diagrams. Its tests that build a site need mdBook, and those that render a diagram need d2, marked `needs_mdbook` and `needs_d2` from `tests/docs/tools.py`, one gate for each program the Docs job installs. The Docs job installs both, so they run there, and with `DOCS_REQUIRE_MDBOOK=1` and `DOCS_REQUIRE_D2=1` they fail there if one is missing. The Backend job has neither and skips them. Each refusal of the check of a rendered SVG is also tested on an SVG written in the test, which needs no d2. `tests/docs/test_publish_site.py` tests the script that publishes the site. CI doesn't run `pnpm shots` or the `live` tests. The deploy, the daily refresh check and the daily credential check are other workflows, described in [`infra/README.md`](../../infra/README.md).

### A change to documents alone

A pull request into `main`, or an owner's review of one, that changes only documents skips Backend, Frontend and End to end on the real backend, and still runs Docs and Deployment code. A push never skips, and nor does a pull request into any other branch. What a document is, and where a test that reads one lives, is in [Tests that read documents](#tests-that-read-documents). The skipped jobs report as passed, as the gate's other skips do ([Decision 0053](decisions/0053-a-change-to-documents-alone-skips-the-slow-suites-and-the-tests-that-read-documents-run-with-the-docs.md)).

Both of `gate`'s steps run only when `github.event.pull_request.base.ref` is `main`. GitHub compares that without case, and only the owner can make a branch outside `claude/` and `gh-pages`. On a push they are skipped, so a push checks nothing out and answers `no`: a push compared with the one before it could pass over a code commit whose run was cancelled or failed. A `claude/` base is a branch the agent can push the script to, so its copy is never run. The first step checks out one file, `infra/ci_changes.py`, sparse and without credentials, from `main` at `github.event.pull_request.base.sha`, with a limit of one minute and `continue-on-error`. So a pull request into `main` can't change how it is itself classified, and a change to the script takes effect once it is on `main`. That protects only the script: anyone who can edit `.github/` on their branch could always change `ci.yml` itself. The second step runs the script under `timeout 90`. It is given `BASE`, the pull request's base, and `HEAD`, the review's commit or the pull request's head, and asks GitHub once with `gh api repos/{repo}/compare/{BASE}...{HEAD}`. It writes `only_documents=yes` only when every changed file is a document, counting a renamed file under its old name and its new one, so a file moved out of `docs/` is code. It answers `no` on any doubt and always exits 0: a variable missing or of the wrong shape, `gh` failing, an answer that isn't the JSON expected, an empty list, or 300 files or more, since the comparison lists 300 at most. A checkout that failed, was slow or brought no script, and a failed or slow script, all answer `no`, and the output is `no` when the steps were skipped or wrote nothing. The three jobs skip only on `yes`, so an empty or odd answer runs them too. The gate's limit is four minutes. File names come from the pull request and are never printed, since a line starting `::` is a command to the runner. The script prints counts and fixed sentences. `tests/infra/test_ci_changes.py` runs it against a stand-in `gh`.

## Trying a pull request on a preview

A pull request from a branch of this repository gets a preview of the whole site, built from its head commit, at one of ten addresses `https://openantiquity-preview-NN.fly.dev`. `.github/workflows/preview.yml` deploys it on its own when the pull request's author, and whoever opened, reopened or pushed to it, are maintainers, on any branch, and writes the address in one comment on the pull request. A maintainer has the admin role, which write access alone doesn't give ([the issue agent](issue-agent.md)). Otherwise the comment names the commit in full and says a preview of it waits for a maintainer's go-ahead: once they have read that commit, they reload the page and send a review whose first line is `/preview`, or one that approves it. That review starts CI and the preview of the commit it names. Any maintainer's go-ahead naming the head counts, whatever review was sent after it, and a `/preview` that was edited doesn't. A review by anyone but the repository's owner starts nothing in the previews' workflow. A later review of a head the preview already serves keeps it, and the owner builds the same commit again by re-running a go-ahead's run for it. Opening or reopening a pull request is itself a maintainer's go-ahead for whatever its head is then, an agent's commits included: read the head before reopening one. A pull request from a fork, or one that changes only documents, gets none. The workflow runs from `main`, so a change to `infra/fly/preview.toml`, the previews' scripts or the workflow isn't tried by its own pull request's preview. The preview's database is a fork of a nightly copy of the live one, so it has the live site's findings and accounts up to a day old. What is made on a preview stays there across pushes. Its database is thrown away when the pull request closes, and its photos and tiles when the previews bucket's expiry rule reaches them. A pull request opened during the nightly copy waits for it to finish, about twenty minutes and twenty-five at most, before its preview is made. When all ten are taken, the comment says so, and once another pull request closes the next push by a maintainer, or a maintainer's go-ahead, gets one. `uv run infra/fly_previews.py status` says which pull request holds each, and [`infra/README.md`](../../infra/README.md), "Previews", is the runbook. Sign-in on a preview is by Google or OpenStreetMap alone, through clients made for previews, and opens the account the same sign-in opens on the live site, as it stood at the last nightly copy. The runbook's "The sign-in clients" says how to check the clients and what to read when a sign-in fails.

## Constraints

- The backend's tests and `pnpm e2e:full` need PostGIS on `localhost:54329`, or on the server `FIELDCLUB_TEST_SERVER_URL` names, with a user that may create databases.
- Tests must not depend on live third-party services. The backend's tests mock outbound HTTP with `respx`, and both browser suites fail on any request that escapes their stubs. Only tests marked `live` reach a real service.
- The backend's test sessions find leftovers by process id, so a database left by a killed session on another machine's server is never removed automatically. `pnpm e2e:full` doesn't look for leftovers at all: a run that is killed leaves `fieldclub_e2e_<pid>` until someone drops it.
- Every test in `pnpm e2e:full` shares one backend and one database, so the suite runs one test at a time, and specs keep apart by handle and by place, not by database.
- A new outside host for tiles or live records has to be in `layers.py` or `data/live_sources.json`, and a new image host in `VIDEO_IMAGE_HOSTS` in `security.py`, before the interface uses it, or `pnpm e2e:full` fails on the policy violation.
- Outside CI, `pnpm e2e` reuses whatever server already answers on `FIELDCLUB_E2E_PORT`. A server there that isn't Vite in fixture mode gives wrong results.
- On one developer's Mac, the Vite server under `pnpm e2e` has died with Node's "Lazy deopt" abort, and every test after it failed with `ERR_CONNECTION_REFUSED`. Running the suite again passed. This hasn't been seen in CI.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Backend tests, their database and fixtures | `backend/tests/conftest.py`, `backend/tests/helpers.py`, `backend/tests/README.md` |
| The route table and the leak record | `backend/tests/test_routes.py`, `backend/tests/leak_record.py` |
| The S3 stand-in | `backend/tests/fake_s3.py` |
| Unit test set-up and shared stand-ins | `frontend/vite.config.ts`, `frontend/src/test/` |
| Fixture-mode browser tests | `frontend/playwright.config.ts`, `frontend/e2e/`, `frontend/e2e/support/` |
| Browser tests on the real backend | `frontend/playwright.full.config.ts`, `frontend/e2e-full/`, `frontend/e2e-full/support/` |
| Design-review screenshots | `frontend/playwright.shots.config.ts`, `frontend/e2e/shots/` |
| CI | `.github/workflows/ci.yml` |
| A change to documents alone, and the guard on tests that read documents | `infra/ci_changes.py`, `backend/tests/document_guard.py`, `backend/tests/docs/` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Shots in CI | CI doesn't run `pnpm shots` | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0009 — Contributors are 16 or over and there is no private messaging](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)
- [Decision 0018 — Hosting moves to Fly.io with Managed Postgres and Tigris](decisions/0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md)
- [Decision 0022 — Signed-out drafts belong to the tab that made them](decisions/0022-signed-out-drafts-belong-to-the-tab-that-made-them.md)
- [Decision 0024 — Drafts taken over at sign-in wait to be sent](decisions/0024-drafts-taken-over-at-sign-in-wait-to-be-sent.md)
- [Decision 0030 — The privacy guard measures to a protected finding's whole shape, and open shapes near one aren't generalised](decisions/0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.md)
- [Decision 0032 — Findings are open or protected, and the restricted level is dropped](decisions/0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.md)
- [Decision 0053 — A change to documents alone skips the slow suites, and the tests that read documents run with the docs](decisions/0053-a-change-to-documents-alone-skips-the-slow-suites-and-the-tests-that-read-documents-run-with-the-docs.md)
- [Decision 0055 — A maintainer's go-ahead review naming the head starts a preview and CI, and the preview label is retired](decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)
