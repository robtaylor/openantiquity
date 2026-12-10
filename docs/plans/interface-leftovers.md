# Plan — Interface leftovers: routes for what the interface still holds, the small faults wave f3 turned up, and what the check of the code found

**Status:** Proposed.

<!--
Status lifecycle:
  Proposed → Active → Implemented (YYYY-MM-DD)
  (also: Deferred; Withdrawn (YYYY-MM-DD) if dropped)
The first word must be one of these; doctool.py lint checks it.
Update in place; don't stack past states.
When Implemented or Withdrawn, move this file to docs/plans/archive/ with
  uv run docs/scripts/doctool.py archive docs/plans/<this-file>.md
so links to and from it are repointed.
-->

## Goal

Give the interface, from the API, the last rules, numbers and words it still keeps copies of, clear the small faults that wave f3 of the interface work turned up, and settle each place where the code was found to differ from a decision or from what a page says. Each item below is also a row under Implementation status in the area doc it belongs to.

## Prerequisites

- Wave f3 is on `main` and live. It landed on 2026-11-29 and changed no backend code.
- The area docs under [`architecture/`](../architecture/README.md) describe what the code does today for each item.

## Where things stand (2026-11-30)

- WS1 Routes for what the interface still holds: not started.
- WS2 Small faults in the interface: in progress. Every fault but one is fixed, the last three on 2026-12-10. Left: a phone shows no height.
- WS3 The LERC abort, reported upstream: not started.
- WS4 What the check of the code found: not started. The area docs were written from the code on 2026-11-30, and every decision was checked against it. Each item in WS4 was read in the code by an author and again by a reviewer.
- Three choices wait for the owner. They are listed under "Choices for the owner".

## Choices for the owner

Wave f3 changed three things the owner may want a say in. Each stays as it is until the owner says otherwise.

- **Where a ban is given.** A reported person's card in the report queue and each "Could be trusted" card used to carry a Ban button, offered by a rule of the interface's own. They now link to the member lookup, where the server says what may be done. That is one more press for a moderator handling a report. Putting the button back is the fourth item of WS1.
- **"Compare two layers" opens on the 2016 satellite view.** The second pane takes the first view of another group (`map/store.ts`). On the live site that has been the satellite view since the layer was added.
- **A refused tile's notice has no "Try again" of its own.** The notice says why terrain is blank. The layer's own toast offers "Try again" when the layer goes on failing, as for every layer. Both can be on screen at once.

## Workstreams

### WS1 — Routes for what the interface still holds

**Status:** Not started. About a day.

The interface decides or words each of these itself because no route gives it. They are in rough order of worth.

**Deliverables:**

- **A finding's steps on the ladder, with the finding.** The timeline asks `GET /activity?finding=…&kind=tier_changed&limit=100` for every finding's page, and again whenever the finding is asked for again. Each entry repeats a summary of the finding. A list of steps on the finding's own answer, each with its cause, removes the request and lets a step with no item say why it happened. See [Evidence and discussion](../architecture/evidence-and-discussion.md).
- **Why an action isn't allowed, in the server's words.** `actions` on `GET /mod/users/{handle}` gives a code for each thing not allowed. The interface writes one general sentence for each code (`moderation/personActions.ts`), and the route's own message is more exact. See [Moderation](../architecture/moderation.md).
- **What a moderator may do to a finding.** `FindingModeration.tsx` decides by a rule of its own when to show itself, and offers levels from a list in the client. The finding's `actions` should say whether hiding and setting a level are allowed.
- **The report queue's people.** `actions` for each reported person, so a ban can be offered on the card again.
- **`who_sees` for the protected level as one sentence**, with the rule about downloads in a field of its own. It is three sentences today, which is long for the marking form on a phone. See [Location sensitivity](../architecture/sensitivity.md).
- **Ladder numbers as exact fractions.** `/meta` gives the disputed share as 0.33, so the guide writes "33%" beside "67%". One third would read better. The sentences around the numbers are the client's, and `/meta` has no field saying that moderators and admins weigh as trusted. See [Confidence and second looks](../architecture/confidence.md).
- **Elevation words.** A sentence for each `elevation_status` of `GET /geo/point`, a status that tells "this server isn't set up to fetch" from "failed", and a sentence for each terrain refusal code, tile and profile alike. See [Terrain](../architecture/terrain.md).
- **A notebook note that joins figures into a grid reference.** Markup such as `SU 123**456**` makes a reference the text as typed doesn't hold. The printable report shows such a note as plain text (`services/notes_markdown.py`), and the interface's renderer can't know to. Nothing checks a note for positions when it is saved: the guard hides positions when the note is read, and only in the text as typed. The server should refuse the note when it is saved, or tell the interface to show it plain.
- **Numbers and lists with no route:** the points needed for trusted (`TRUSTED_AT` in `moderation/access.ts`), which parts of moderation a role opens, the classes that invite a line (`LINEAR_CLASSES`), the zoom from which records are drawn one by one, a profile's caps, the scan limits, the repository's address, the 200-character limit on a search, the 1,000 m precision of a square and the zoom of 13 from which live sources are asked.
- **Words with no route:** the kinds of helper in Help wanted and each strand's name, the names of roles, of moderation actions and of what they act on, the words for a stance, an outcome and a kind of credit, the name of each kind of activity, and the reason given with each award of points.
- **The evidence forms' rules.** `finding/evidenceForms.ts` holds its own copy of what each kind of evidence needs, and asks for more than the server requires. The aerial-photo form demands a link and offers no upload, though the server takes either. See [Evidence and discussion](../architecture/evidence-and-discussion.md).
- **The age bands on the welcome sheet.** The sheet offers fixed bands and doesn't read `auth.age_bands` from `/meta`, and its hint says 16 or over whatever the minimum is. See [Accounts and drafts](../architecture/accounts.md).

**Exit criteria:**

- Each item is served by a route and read by the interface, or is struck from this list with the reason.
- The interface's copy of each served item is gone, and `pnpm gen:api` has been run.

### WS2 — Small faults in the interface

**Status:** Active. One fault is left, the height on a phone. Hours.

**Deliverables:**

- Dates are formatted in local time on a record's page and in investigations, and in UTC on a finding's page. West of Greenwich a date with no time can show a day early. One rule for all three. See [The interface](../architecture/interface.md). Done on 2026-12-05: every day shown is the day in Britain (`ui/dates.ts`).
- With every terrain tile in view refused and the street overlay off, the map is black apart from the notice. The default layers include the streets. See [The map](../architecture/map.md). Done on 2026-12-10: while the notice says the terrain is blank and staying so and the street map is off, it offers "Show the streets". A view with no one-metre LIDAR anywhere in it counts as blank. The owner chose that over turning the streets on without asking, and over always drawing a map under the terrain.
- A backend without the elevation supply's login answers each 1 m tile the mirror lacks `elevation_preparing` on the first request each minute and `elevation_credentials_missing` after it, so a contributor's clone draws no terrain. See [Terrain](../architecture/terrain.md). Done on 2026-12-05: such a tile is answered `elevation_credentials_missing` at once and nothing is started. What a clone fetches is unchanged.
- The terrain notice watches the main pane only. A refused tile in the comparison pane gets the layer's toast and no reason. Done on 2026-12-05: the notice watches both panes.
- The reason a height is approximate is a tooltip and hidden text for a screen reader. A sighted person using a keyboard or a tablet doesn't meet it. Done on 2026-12-05: an approximate height is a button that shows why. A phone still shows no height.
- The compact status bar a phone gets shows no height, so a phone has neither the height nor the reason it is approximate. See [The map](../architecture/map.md).
- The guide has no notes for the two hillshade layers other publishers serve, `ea_hillshade` and `nls_hillshade`. Done on 2026-12-05: each has two sentences from `docs/sources/`, and no picture.
- `finding/NextSteps.tsx` shows a step code `/meta` doesn't name by its prompt, with no button. It could use the step's label. Done on 2026-12-10 another way, which the owner chose. A step in an assessment carries no label to use, and a page meets such a step only when it was opened before the deploy that added it. The page asks for `/meta` once more, past the browser's cache, and the step's buttons come from that copy. A link from help wanted to the step waits for the answer, ten seconds at most. The copy the page started with is left as it is, because the map is built from it and a changed one would build the map again.
- A map notice takes the pointer. `.fc-stage__notice` sets `pointer-events: none` in `layers.css`, and `.fc-stage > *` in `shell.css`, loaded after it, sets it back to `auto`, so a drag that starts on a notice doesn't move the map. Found on 2026-12-10 while the button above was built. See [The map](../architecture/map.md). Done on 2026-12-10: a more specific rule lets the pointer through to the map, and the button takes its own presses.
- The shots spec for investigations, "the lists", failed once with two "Accept" buttons and passed in the runs either side. The cause isn't known. The in-memory stand-in isn't shared: each page gets a new one. The shots configuration runs a file's tests one at a time, on two workers. CI doesn't run shots. See [Testing](../architecture/testing.md). Done on 2026-12-05: the list kept the last tab's investigations as placeholder data while Invitations loaded, so the person's own two showed with Accept beside each. A list now keeps only its own.
- Form screenshots scroll 4 to 16 pixels differently from run to run, so they can't be compared exactly. Done on 2026-12-05: the page's own smooth scroll on opening a form raced the spec's. The shots now ask for reduced motion and scroll after the page has, and three runs differ by at most one level of grey in a pixel.

**Exit criteria:**

- Each fault is fixed with a test that fails without the fix, or is struck from this list with the reason.

### WS3 — The LERC abort, reported upstream

**Status:** Not started. The owner wants faults in dependencies reported.

A process aborts in LERC when `pyogrio`'s GDAL loads before `rasterio`'s. `ingest/adapters/ogr.py` works round it, and `tests/ingest/adapters/test_ogr.py` reproduces it. See [Ingest, the refresh and jobs](../architecture/ingest.md).

**Deliverables:**

- The fault reduced to a few lines that use none of this project's code.
- A report to the project at fault, with those lines, after a search for an existing report.

**Exit criteria:**

- The report is filed and linked from the comment beside the workaround.

### WS4 — What the check of the code found

**Status:** Not started. Each item needs a ruling first: change the code, or change the decision or the words.

The area docs were written from the code on 2026-11-30, and every decision record was checked against it point by point. These are the places where the code differs from a decision, or does something a reader of the page wouldn't expect. Each area doc states what the code does today.

**Where the code differs from a decision:**

- **Decision 0018, points 6 and 10.** The Terraform, `bootstrap.sh` and `add-defra-secrets.sh` are still in the repository, and the Google project `fieldclub-uk` still runs, held back. WS8 of [`v1-england.md`](v1-england.md) takes it down. See [Layout and conventions](../architecture/layout-and-conventions.md).
- **Decision 0001, point 3.** `safe_fetch` keeps a guarded HTTP client of its own, and one connector builds a client for its certificate. Both are deliberate, and no record holds why: [the plan of decisions to write](decisions-to-write.md) asks for a successor record. See [The API](../architecture/api.md).
- **Decision 0003, point 5.** An archaeologist finder's own "same as" link to a record makes their finding `known` with nobody else's input, and pays them the point. See [Confidence and second looks](../architecture/confidence.md).
- **Decision 0006, points 1 and 4.** The default view is `multi_shade`, not the combined blend, and no layer says which survey a height came from. See [Terrain](../architecture/terrain.md).
- **Decision 0007.** Some live sources are withheld from the interface, the Archaeology Data Service catalogue and Know Your Place among them. No route fills in the context links built from a record's own id, Heritage Gateway's and the Portable Antiquities Scheme's among them. See [Records and search](../architecture/records.md).
- **Decision 0027, point 2.** With `FIELDCLUB_TERRAIN_API_FETCH` off, the API still runs its background fetcher. The first request each minute for a tile the mirror lacks is answered `elevation_preparing`, and only the later ones `elevation_unavailable`. The live mirror is complete, so no visitor meets this today. The setting's description in `config.py` and `infra/README.md` says what the decision intended. See [Terrain](../architecture/terrain.md).
- **Decision 0039, point 5.** Followers hear of an accepted suggestion only when it extends the line, as for a keeper's own change. See [Findings](../architecture/findings.md).

**Where the privacy guard has a gap:**

- **A notebook note's markup can join a grid reference**, the eighth item of WS1.
- **The notebook's notice to a reader who sees only the square.** `GENERALISED_NOTICE` tells every reader who sees it to leave each `[position hidden]` in place when editing, a merge that isn't built, even one who can't edit. It shows only when an item's own finding is obscured, and not when the guard holds something back because it lies near one. See [Location sensitivity](../architecture/sensitivity.md).
- **Some routes name no leak test.** The route table in `backend/tests/test_routes.py` holds each route that returns a place to a test that tries to leak a protected line through it. The `GET`, `POST` and `PATCH` routes on investigations, `/mod/reports` and `/mod/actions` name none, though other tests cover the investigation guard.

**Where the code does something a reader wouldn't expect:**

- **A withdrawn finding can still be changed.** `PATCH /findings/{id}` doesn't check the state, so its keeper can edit and reshape it. Evidence on it can be removed, and its keeping can be offered though never taken. Answers, votes, new evidence, mentions and suggestions are all refused with `finding_withdrawn`.
- **The withdraw dialog says the finding "stays on the map".** A withdrawn finding keeps its page and is left off the map and every list but an investigation's. The withdraw route's description in `api/findings.py` says the finding stays visible, and the edit route's says the finder corrects it, where the keeper does. Both reach the OpenAPI document.
- **A withdrawal's notification is never seen.** Followers are written a `state_changed` notification that is never listed, counted or sent live. See [Activity, notifications and live events](../architecture/activity.md).
- **A banned person's step leaves the timeline.** A ladder step whose actor is later banned drops out of the feed, and so out of the finding's timeline, while the vote that caused it still counts.
- **A browser with no `EventSource` is told the feed is checked every minute.** Nothing checks it.
- **A report on the reporter's own work is accepted.** Only the button hides itself. See [Moderation](../architecture/moderation.md).
- **An investigation's item for a finding that is hidden, withdrawn or gone.** The API sends the item's own title and note with positions removed, and the printable report prints the title. The page shows neither. See [Investigations and scanning](../architecture/investigations.md).
- **A GeoJSON download of records gives a GB1900 record no `url`.** The download uses the stored address, which those records don't have, where a record's page builds one. See [Records and search](../architecture/records.md).
- **Lifting a ban clears an offer the keeper made before the ban**, along with any made meanwhile.
- **`notifications.kind` has no database check**, though `activity.kind` has one. See [Data model](../architecture/data-model.md).
- **Going over the rate limit on a provider sign-in answers a raw JSON 429**, where every other failure of a sign-in sends the browser back with a message. On the callback it also leaves the flow's cookie in place. See [Accounts and drafts](../architecture/accounts.md).

**Deliverables:**

- A ruling on each item, recorded where it belongs: a new decision record that supersedes the old point, or a fix with a test that fails without it.

**Exit criteria:**

- No decision is Accepted (partial) for a reason listed here.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] Every item of WS1 and WS2 is done or struck with its reason.
- [ ] The owner has answered each of the three choices, and the answer is in the area doc it changes.
- [ ] The LERC abort is reported upstream.
- [ ] Each area doc's Implementation status no longer lists an item this plan closed.

## References

- [`v1-england.md`](v1-england.md): WS7, the interface work this plan follows.
- [`architecture/README.md`](../architecture/README.md): the area docs.
- [`decisions-to-write.md`](decisions-to-write.md): the reasons the build contract held that no decision record holds yet.
- [libgeos/geos#1604](https://github.com/libgeos/geos/issues/1604): the earlier upstream report, fixed by pull request 1607. The project's guards against it stay.
