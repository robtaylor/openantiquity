# Plan — v1 England: from LIDAR to corroborated findings

**Status:** Active. WS0 to WS7 and WS9 are shipped. WS8, the deployment, is in progress: the site has been live on Fly.io since 2026-11-12, and the Google project is still to be taken down.

## Goal

A deployed OpenAntiquity covering England. People explore 1 m LIDAR in archaeological visualisations, mark findings, check each other's findings up the confidence ladder, and link them to England's open heritage records. This plan implements Decisions 0001 to 0009.

## Prerequisites

- The research pass of 2026-11-10 is complete. Its evidence is in the spikes under `architecture/decisions/spikes/` and the source catalogue under `sources/`.
- Decisions 0001 to 0009 are written. Each stays Proposed until its code is built and checked.
- The build contract, `docs/ARCHITECTURE.md`, described the tables, API and confidence rules to build. The area docs under `architecture/` replaced it on 2026-11-30.

## Where things stand (2026-12-18)

- WS0 and WS1 are shipped in the first commits on `main`.
- The whole backend is on `main`: terrain, sign-in, findings with the confidence engine, the record index with its connectors, the collaboration and moderation routes, and the scheduled jobs. Its suite stood at 5,793 tests on 2026-11-12. Each track was built in its own worktree, reviewed adversarially, fixed, and rebased onto `main`, and the places where tracks meet were reviewed twice more.
- The whole interface is on `main`: joining, Explore, marking, a finding's page with its two-step second look, mentions and timeline, help wanted, records, search, layers and the terrain tools, investigations, scan a square, activity, notifications and live updates, profiles, reporting, moderation, the guide and the draft notices. Its suites stood at 1,277 unit tests, 268 browser tests against stand-in answers and 34 against a real backend on 2026-11-12.
- The development database holds about 1.45 million records from 31 sources, a gazetteer of 273,525 place names, and the nation and county boundaries.
- Decisions 0010 to 0024 were written during the build, each from a review finding, a seam between tracks or an owner's choice. WS9 checked every decision against the code on 2026-11-30: 36 are Accepted and seven are Accepted (partial), each with its gap in an area doc.
- The security and privacy review of the finished code ran on 2026-11-12, and its fixes are on `main` (WS9). The area docs were written from the code on 2026-11-30, one for each area, and replaced the build contract.
- The project was renamed from Field Club to OpenAntiquity on 2026-11-11, and `openantiquity.org` was registered (Decision 0017). The internal identifier is still `fieldclub`.
- The site has been live on Fly.io since 2026-11-12, at openantiquity.org and open to anyone (WS8). The web app answers there with its database. The elevation and the national overview are in their Tigris bucket: 5,877 converted tiles, 126.4 GB. Sign-in with Google and with OpenStreetMap is on, and the providers that aren't registered are in `owner-actions.md`, WS3. Left of WS8: taking down the Google Cloud project `fieldclub-uk`. The service first ran there on 2026-11-11, held back from the public. Nothing records the project being taken down, and an image built from `main` can no longer run there.
- Defra supplied England's 2022 composite DTM in bulk on the day it was asked, ticket DSP3-11967. See `owner-actions.md` and `../sources/lidar-england-bulk-supply.md`. Eleven tiles around Avebury and Stonehenge are in the local mirror folder for development.

## Workstreams

### WS0 — Foundation

**Status:** Shipped 2026-11-10 in the first commits on `main`.

The backend core and the frontend shell that every later workstream builds on.

**Deliverables:**

- Backend package with settings, database schema, models for every table, sessions, the activity service, the ingest runner and the test fixtures.
- Frontend shell with the design system, the map module, layer control, compare, 3D and permalinks.

**Exit criteria:**

- Backend and frontend check suites pass after two independent reviews and a fix pass each.

### WS1 — Rename and contract sync

**Status:** Shipped 2026-11-10 in the first commits on `main`.

One audited rename from the working name to `fieldclub` across directories, imports, settings, cookie and header names, database names, Docker volumes and docs. Then the foundation code is brought into line with the contract changes made after it was built: the age band and terms acceptance, three sensitivity levels with a stored public position, and photo approval.

**Deliverables:**

- No trace of the working name left anywhere in the repo, with both check suites passing.
- The foundation's models, vocabularies and services match the build contract as it then stood, with tests.
- Every dependency the later workstreams need is installed, so parallel work doesn't contend for the lock file.

**Exit criteria:**

- Both check suites pass and a search for the old name finds nothing.
- The first commit is made.

### WS2 — Terrain

**Status:** Shipped 2026-11-11. The exit criteria are met: the synthetic-terrain and seam tests pass, Avebury's bank and ditch are clear with no seams in every view in the running app, and a cached tile is served from the cache alone. The whole-country copy into a bucket was made on 2026-11-12 (WS8). One thing remains and is deferred: the 351 km² gap over the North York Moors, which needs Defra's post-2022 tiles.

England's elevation behind one interface, the visualisations, and the tile endpoints. See Decision 0049 and `sources/lidar.md`.

**Deliverables:**

- An elevation reader over a mirror of cloud-optimised files, in a local folder or a bucket, that fetches a missing source tile from Defra's bulk supply on first use and converts it.
- numpy implementations of hillshade, multi-direction hillshade, slope, local relief, sky-view factor, openness and the combined blend, with the published presets.
- Rendered tiles, Terrarium elevation tiles, the height profile endpoint, and a coverage layer with capture year.
- A command that mirrors named 5 km tiles or all of England, reading in windows and resuming after a dropped connection.
- A national overview for zooms below 13, built from the 8 m copies inside our own mirrored tiles. Defra's national 10 m composite can't be downloaded: its server cuts every response at about 1.08 GB and ignores range requests.

**Exit criteria:**

- Tests on synthetic terrain show each visualisation responds to a known mound and ditch as expected, and adjacent tiles match at their shared edge to within one grey level.
- A screenshot of Avebury in the combined blend shows the henge bank and ditch clearly and has no visible tile seams.
- A cached tile is served without calling the publisher.

### WS3 — Accounts

**Status:** Shipped 2026-11-11. Each provider flow passes against a mocked provider, and `frontend/e2e-full/findings.spec.ts` marks a finding signed out, signs in through the development sign-in and finds the draft saved once. Provider credentials are an owner action (`owner-actions.md`, WS3). The owner signed in on the live site with OpenStreetMap on 2026-11-12 and with Google on 2026-11-27 (WS8), and no other provider is registered.

Provider sign-in, the emailed link, the welcome sheet and account deletion. See Decisions 0002 and 0009.

**Deliverables:**

- A server-side sign-in flow for Google, Apple, Microsoft, Facebook and OpenStreetMap, each enabled by its settings, plus the emailed one-time link.
- The welcome sheet: handle, age band and contributor terms.
- Browser drafts for signed-out work, the sign-in sheet, and saving the drafts after sign-in.

**Exit criteria:**

- Each provider flow passes tests against a mocked provider, including a forged state, a replayed code and an unverified email.
- An end-to-end test marks a finding signed out, signs in through the development login, and finds the draft saved.

### WS4 — Findings and confidence

**Status:** Shipped 2026-11-11. The engine has its boundary, invariant and adversarial tests, `frontend/e2e-full/finding.spec.ts` takes a finding from spotted to corroborated with three accounts, and `backend/tests/test_routes.py` fails for any route that carries a position without a leak test.

The core loop. See Decisions 0003, 0005 and 0008.

**Deliverables:**

- Findings, observations, evidence, votes, comments and follows, with the confidence engine recomputing on every change.
- The three sensitivity levels, enforced in one place and tested for every viewer type.
- The blind second-look queue, the help-wanted list, reputation events, and exports.

**Exit criteria:**

- The confidence function has a test for every tier and state boundary, and a set of cases built to break it.
- An end-to-end test takes a finding from spotted to corroborated with three accounts and shows each tier change to its finder.
- No route returns an exact location to a viewer who shouldn't have it. A test tries every route.

### WS5 — Records

**Status:** Shipped 2026-11-11 for the sources that are records. Thirty-one sources hold records, with counts equal to the research's wherever a source is stored whole, and three more fill the gazetteer and the boundaries. Sources that turned out not to be records have no connector and are listed in [Ingest, the refresh and jobs](../architecture/ingest.md): access land, the landscape characterisation grid, the woodland opportunity map, Defra's survey indexes and the monument-type thesaurus. Wikidata is stored as a cross-walk and kept off the map (Decision 0011).

England's open records, stored, searchable and linked. See Decision 0007 and `sources/records-england.md`.

**Deliverables:**

- A connector for each England source cleared for storage, run against the live source, with a recorded fixture for tests.
- Record search, nearby records, record pages, vector tiles, and suggested records for a finding.
- Live queries from the browser for the sources that may not be stored, and deep links for the rest.
- The place-name gazetteer and the nation and county lookup.

**Exit criteria:**

- The development database holds every cleared England source, with counts within 2% of the counts the research recorded.
- A finding marked on Silbury Hill is offered its scheduled monument record as the first suggestion.

### WS6 — Collaboration

**Status:** Shipped 2026-11-11 on the server: investigations, mentions and the channel scan, field follow-ups as evidence, the activity feed, notifications, the event stream, scan a square, reports, moderation and photo approval. A mention notifies the finder and the helpers once, and hidden content is gone from every read route for everyone but its owner and moderators. The screens for these are part of WS7.

Investigations, mentions, follow-ups, activity and moderation. See Decision 0009.

**Deliverables:**

- Investigations with items, members and exports, with private ones limited to one member.
- Mentions with fetched titles and thumbnails, and the job that scans listed channels for links back to findings.
- Field follow-ups as dated evidence, the activity feed, notifications, the event stream, scan-a-square coverage, reports and the moderation queue, and photo uploads held for approval.

**Exit criteria:**

- A mention added to a finding notifies its finder and everyone who helped.
- A reported comment can be hidden by a moderator and disappears for other viewers at once.

### WS7 — Interface

**Status:** Shipped 2026-11-11. Every screen in the deliverables is on `main` with end-to-end tests at both widths, and the three exit journeys run against a real backend in `frontend/e2e-full/`. Wave f3 followed on 2026-11-29 and adopted what the API had gained after the screens were built. The interface takes the sensitivity levels' words, the link vocabulary, the next steps' labels, the licence address and the ladder's numbers from `/meta`. The moderators' member lookup asks the server what may be done to a person. Terrain refusals are read by their code, and help wanted uses the server's counts and filter for each strand. The wave also made one pass over the whole interface for duplicated code. What the interface still holds because no route gives it is listed, as a small backend track, in [the interface leftovers plan](interface-leftovers.md).

Findings track (`f1/findings`), as of 2026-11-11: built are marking a finding, Explore's list of the findings in view, a finding's page with its second look, evidence, discussion and the finder's controls, the blind second-look queue at `/review`, and help wanted at `/help`. Its full-stack tests take a finding from spotted to corroborated with three accounts (`e2e-full/finding.spec.ts`), and have a second account, starting signed out, answer a finding through the queue and see the reveal (`e2e-full/review.spec.ts`).

Every screen over the map. See `UI.md`.

**Deliverables:**

- The mark-a-finding flow, the finding panel with its meter and next steps, evidence and record linking.
- Second look, scan a square, help wanted, record pages, investigations, profiles, activity and notifications, mentions and follow-ups, moderation.
- The map layers from `sources/map-layers.md`, the guide with paired examples of real and false features, and the legal notices.

**Exit criteria:**

- Each flow has an end-to-end test at desktop and phone width.
- Screenshots of each screen have been looked at against `UI.md`.

### WS8 — Deployment

**Status:** In progress. The site has been live on Fly.io, at openantiquity.org and open to anyone, since 2026-11-12. Three of the four exit criteria are met. Left: taking the Google project down. The sign-in providers that aren't registered are the owner's to register (`owner-actions.md`, WS3).

On Google Cloud: the owner gave standing permission for the deployment on 2026-11-11, and steps 1 to 7 of the Google runbook (now `git show 28488dd:infra/README.md`) were carried out that day in the project `fieldclub-uk`. Billing is linked, the database login and the six required secrets have values, the schema job created the 28 tables, and the image built from the renamed code runs as the service and the jobs. The service is held back from the public with `service_public = false`: an anonymous request gets 403, and the owner's gets the API and the interface. The elevation copy (step 8) was started at 19:23 on 2026-11-11 and finished at 01:58 UTC the next morning, with all 5,877 tiles, 126.4 GB, under `gs://fieldclub-uk-elevation/england/mirror/`. The domains are registered and their DNS is managed from `infra/dns.toml`; nothing points at the service yet. The exit criterion of that deployment, `terraform plan` succeeding against the named project with nothing applied without the owner's go-ahead, was met for the first stage that day. A plan shows the volumes of two jobs changing order on every run, which changes nothing and goes with the Terraform.

The move: later on 2026-11-11 the owner chose Fly.io, with Managed Postgres and Tigris, and no Terraform (Decision 0018, after the spike `hosting-on-fly-io`). The application now speaks only S3 and reads Fly's database address and visitor header, so an image built from main can no longer run on the Google deployment, which keeps the image it has. The deployment for Fly is written and tested offline: `fly.toml` for the web app, `infra/fly/jobs.toml` and `infra/fly_jobs.py` for the jobs app, `infra/fly-secrets.sh`, the tile cache's expiry rule, the redirects from the other names, `deploy.yml` deploying with a token, and the runbook in `infra/README.md`. On 2026-11-12 the security fixes were joined to it: `fly.toml` carries the per-address stream limit the application now insists on, and the hourly machine deletes expired sessions and old sign-in links. What is in flight, and one choice that waits on the owner, are in [the hosting handoff](../handoffs/hosting-on-fly-handoff.md).

On Fly, on 2026-11-12: the apps `openantiquity` and `openantiquity-jobs` were made, with no machines yet, and the bucket `openantiquity-elevation`. The mirror was copied into it from Google's bucket by rclone on a Fly machine in 12.5 minutes, and checked against Google's by size and MD5: 5,877 tiles, 126.4 GB, no differences. The temporary Google key the copy used was deleted afterwards. The owner chose a weekly look at the bill and fixed limits in place of an automatic check of spend (Decision 0025). The spike's cluster, apps and bucket were deleted the same day.

The owner then weighed Managed Postgres against a Postgres on a machine of our own and kept Managed Postgres, as Decision 0018 has it. Steps 2 to 7 and step 9 of the runbook followed that day. The cluster `openantiquity`, PostgreSQL 17 with PostGIS 3.6.4, is attached to both apps. The bucket `openantiquity-cache` has its 180-day rule. The web app holds its session key and the jobs app Defra's login. The web app was deployed from commit `85ad12a`: three machines on a private address, the schema's 30 tables, health checks passing. The jobs app's image is of commit `2399ceb`, and its `sources` job wrote the two LIDAR rows. `fieldclub-terrain info` on a jobs machine counted 5,877 of 5,877 tiles in the mirror, and the national overview was built from them in 13 minutes, 3.08 GB. The owner then finished step 3 in Tigris's dashboard: the bucket `openantiquity-photos` and the keys' roles. A probe from each app's machines found the web app's key as intended, and the jobs app's key able to read the cache and the photos, which the owner then removed.

With the elevation readable, no terrain tile drew: GDAL had the Tigris endpoint on one thread only, and tiles are drawn on others. The fix went out the same day in commit `e7c0794`, with a check of the mirror that every deploy now runs first (Decision 0027). Tiles over Avebury then drew from the 1 m mirror, the overview and the height data. Step 10 followed: `he-nhle-scheduled-monuments` loaded 20,006 records in 19 seconds, and the hourly machine `due` exists with its 10 GB volume and ran once. Its first refresh of every bulk source is the 03:00 UTC run of 2026-11-13.

The same evening the owner had the domains pointed at Fly (step 11). `openantiquity.org` answers over https, and `www`, the `.com`, the `.co.uk` and their `www` names answer 308 to it, each with its certificate. Anyone can now look at the map. OpenStreetMap and Google sign-in were switched on later that evening, once the owner had registered each application, so anyone with an account at either can join. The owner signed in with OpenStreetMap and saved a finding, which found a fault in saving a draft made before signing in, fixed the same day. The name is now written OpenAntiquity everywhere. Apple, Microsoft, Facebook and the emailed link are not configured. The repository is public on GitHub under the AGPL version 3 (Decision 0026).

The first nightly refresh, on 2026-11-13, loaded every bulk source but two, whose runs of over an hour lost the connection holding their lock, fixed in `7175a31`. From 2026-11-21 to 2026-11-24 the refresh failed: the largest source's weekly file, 4.73 GB, was written beside its old copy on the hourly machine's 10 GB volume, the disk filled, and the partial file left no room for any other source. The owner chose a fix in code on 2026-11-24 (Decision 0043). A download now removes the copy it replaces before it fetches, and the hourly machine runs that since the same evening. The refresh of 2026-11-25 completed on it, 13 sources refreshed and none failed, and the volume went from 9,437 MB used to 5,237 with nothing deleted by hand. The same day the deploy workflow gained a last step that asks `/healthz`, so a deploy no longer leaves the first visitor waiting for a machine to start.

On 2026-11-27 the owner signed in with Google the whole way, and had the deploy workflow given its token (step 12). The workflow deployed the web app twice that day, and every step passed. The same day, at the owner's asking, the refresh began to write down each of its runs, the site to report how it is going, and a scheduled workflow to raise a GitHub issue when it is behind (Decision 0044). Tried that evening, the workflow opened an issue while no refresh had been written down and closed it once one had. The hourly machine was moved to that release a day late, on 2026-11-28, so the first scheduled check raised a false alarm, issue 23.

The refresh of 2026-11-29 was the first to be written down, and that morning's scheduled check closed the issue. The owner had asked for the sources to be refreshed less often once the check was seen working, and chose a week for all of them, where thirteen had been fetched every night. That went out the same morning in `a3f5eed`, to the web app and the hourly machine, together with wave f3 of the interface (WS7). The refresh job still runs every night and is written down whether or not a source is due.

Left, as of 2026-12-18: taking the Google project down with `infra/terraform`, which is still in the repository. That is WS8's one open exit criterion. Apple, Microsoft, Facebook and the emailed link aren't registered, with Google and OpenStreetMap on. Registering them is the owner's (`owner-actions.md`, WS3), and no exit criterion of WS8 waits for it. The site was opened on 2026-11-12, when the domains were pointed at it.

**Deliverables:**

- A container image, run as Fly Machines in London: the web app, and a jobs app that alone holds Defra's login and runs only images its owner built, or since Decision 0052 images built by a deploy the owner started.
- Fly's configuration files and small tested scripts for the apps, the jobs, the secrets and the bucket rules, and a CI workflow that deploys by hand from main.
- England's converted elevation in a Tigris bucket, copied from Google Cloud Storage once.
- The runbook, with sizing, cost and the manual spend check Fly's missing billing alert needs.

**Exit criteria:**

- The web app answers `/healthz` on openantiquity.org, and the other names redirect to it. Met on 2026-11-12, and checked again on 2026-12-18.
- The mirror in Tigris holds all 5,877 tiles and the national overview is built from it. Met on 2026-11-12.
- CI runs both check suites and the docs lint on every push. Met: CI runs them on every push to `main`, and on a pull request unless it changes documents alone ([Decision 0053](../architecture/decisions/0053-a-change-to-documents-alone-skips-the-slow-suites-and-the-tests-that-read-documents-run-with-the-docs.md)).
- The Google project is taken down, with nothing of the application left running there. Open: nothing records it being taken down, and `infra/terraform` is still in the repository.

### WS9 — Verification

**Status:** Shipped 2026-11-30. What the check turned up is in [the interface leftovers plan](interface-leftovers.md).

The security and privacy review ran on 2026-11-12 over the whole of `main`: sign-in and sessions, what each viewer may see, hostile input, the browser, and the platform. Its findings were fixed in one worktree, the fixes were reviewed twice by agents told to break them, and a last pass closed what those found. It produced Decisions 0019 to 0024. Each decision records the limits it accepts. One finding was a fault in GEOS that let a single request end the API process, reported upstream as [libgeos/geos#1604](https://github.com/libgeos/geos/issues/1604) and guarded against here whatever GEOS is installed. The review's hosting findings went to WS8.

The area docs were written on 2026-11-30: seventeen new ones under [`architecture/`](../architecture/README.md), and `findings.md` extended. Each was written from the code by one author, who took the build contract's sentences as claims to check and not as text. A second reader then checked each doc's tables, numbers and names against the code, and the build contract's lines for anything lost, and the author applied what held. `docs/ARCHITECTURE.md` was removed in the same change, and every comment, area doc and live plan that cited it now cites the area doc that holds the rule. Decision records keep their wording.

Every decision record was checked against the code point by point on the same day. Thirty-six were Accepted. Seven were Accepted (partial): 0001, 0003, 0006, 0007, 0018, 0027 and 0039. Each one's gap was a row under Implementation status in its area doc, and [the interface leftovers plan](interface-leftovers.md) listed them with the other places where the code was found to differ from a decision or from what a page says. Decisions 0048 and 0049 superseded 0001 and 0006 on 2026-12-17.

The whole loop ran on a clean database on 2026-11-30. One real source was ingested into a new database, 47 registered battlefields from Historic England. The API served the record, its tile and the refresh report, and three accounts took a finding marked beside the record from Spotted to Seen by others to Corroborated, with both steps in the feed. A server with no elevation supply refused the terrain tile and said why, as [Terrain](../architecture/terrain.md) describes. The browser journeys in `frontend/e2e-full/` make the same loop through the interface on a clean database in CI on every push to `main` and every pull request, and passed on the commit that landed this.

**Deliverables:**

- An end-to-end run of the whole loop on a clean database.
- A security review of the finished code.
- Area docs under `architecture/` for every area, each written from the code and checked against it, with anything unbuilt under Implementation status. They replace the build contract.
- Every decision carries its forward-link, and each status is set from what the code does.

**Exit criteria:**

- Every decision is Accepted, or Accepted (partial) with its gaps listed in an area doc.
- `doctool.py lint` reports no errors and no forward-link warnings.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] Someone can open the deployed site, explore England's LIDAR, sign in, save a finding and see it climb the ladder with help from two other accounts.
- [ ] Every England source cleared for storage is indexed, with its licence and attribution shown.
- [x] Both check suites and the docs lint pass in CI. Seen again on 2026-12-18, on `main` at `153ad5f`.
- [ ] All workstreams are shipped or explicitly deferred to a successor plan.

Deferred to a successor plan: LIDAR and records for Wales, Scotland and Northern Ireland, the surface-model comparison layer, calibration against known monuments, and automatic feature suggestions.

Also deferred, at the owner's word on 2026-11-29, until another nation's elevation is being copied into the mirror: two terrain screens that the live site can't show today. One draws coverage squares that aren't in the mirror yet differently from those that are (`GET /terrain/coverage` gives `mirrored` for each tile). The other is a notice that the far-out view is older than the copy (`/meta` gives `terrain.mirrored_tiles` and `terrain.overview.covers_mirror`). On the live site every tile is mirrored and the web app never fetches elevation (Decision 0027), so neither would appear.

## References

- `../architecture/decisions/README.md` for Decisions 0001 to 0009.
- [`../architecture/README.md`](../architecture/README.md) for the area docs, which replaced the build contract on 2026-11-30.
- `../DESIGN.md` and `../UI.md` for what the product does and how it looks.
- `owner-actions.md` for the letters and accounts only the owner can provide.
