# Plan — Interface leftovers: routes for what the interface still holds, the small faults wave f3 turned up, and what the check of the code found

**Status:** Active. WS3 is done, WS1 and WS2 are under way, and WS4 hasn't started.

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

## Where things stand (2026-12-18)

- WS1 Routes for what the interface still holds: in progress. The first three items are done. The fourth is struck: its route is served, and the owner answered on 2026-12-15 that the card stays as built. The fifth, sixth and seventh are done, the sixth on the owner's answer that 0.33 stays. The ninth is part done, with its two numbers served and their copies in the interface to go one deploy later, and the tenth and the twelfth are done. Not done: the eighth, the notebook note, which was built, failed its review and waits on a choice of direction, and the eleventh, the evidence forms' rules, which waits on a choice.
- WS2 Small faults in the interface: in progress. Every fault found by 2026-12-10 but one is fixed and on `main`: pull request 39 landed the last three on 2026-12-15 as `776e765`. Reviews of that work found five more, fixed on 2026-12-15. Left: a phone shows no height, and a view with no one-metre LIDAR stays black for some seconds with no notice, which needs a choice first.
- WS3 The LERC abort, reported upstream: done on 2026-12-06. It was already reported and fixed upstream, so nothing was filed.
- WS4 What the check of the code found: not started. The area docs were written from the code on 2026-11-30, and every decision was checked against it. Each item in WS4 was read in the code by an author and again by a reviewer.
- Three choices wait for the owner: the notebook note's direction, whether the hourly jobs run the backfill of public titles, and uploads on more evidence forms. They are under "Choices for the owner".

## Choices for the owner

Wave f3 changed three things the owner may want a say in. Each stays as it is until the owner says otherwise.

- **Where a ban is given.** A reported person's card in the report queue and each "Could be trusted" card used to carry a Ban button, offered by a rule of the interface's own. They now link to the member lookup, where the server says what may be done. That is one more press for a moderator handling a report. Putting the button back is the fourth item of WS1.
- **"Compare two layers" opens on the 2016 satellite view.** The second pane takes the first view of another group (`map/store.ts`). On the live site that has been the satellite view since the layer was added.
- **A refused tile's notice has no "Try again" of its own.** The notice says why terrain is blank. The layer's own toast offers "Try again" when the layer goes on failing, as for every layer. Both can be on screen at once.

WS1's routes, and the reviews of the guard that followed, left nine more. Each was built the cautious way. The owner answered seven of them on 2026-12-15, on pull requests 44 and 45 and to the session, and each answer is at the end of its item. One of the seven, the notebook note, is open again since its review. Two have no answer yet: the stored public title, and uploads on more evidence forms.

- **How much a step's cause may say.** A step on a finding's ladder caused by a moderator's hide or show, a ban or its lifting, a change of role, or a second look taken back is served with the one cause `counts_changed`, "What counts towards it changed.", to every reader. The row stores whether it was a look taken back or an act of moderation. Serving more would tell a reader that a moderator acted, or that someone changed their mind. Answered on 2026-12-15: it stays as built.
- **A banned person's steps.** A finding's page leaves out a step whose actor is banned, as the feed does and as the page did when it read the feed. The step after it then starts from a tier the one before didn't reach, which marks a step left out, as the feed always has. Showing a banned actor's rows as nobody's, on the page and in the feed alike, would close that. The author of the routes recommends it. Answered on 2026-12-15: it stays as built. The owner left the choice to the session, and the gap it marks is one the feed has always had.
- **The Ban button on a reported person's card.** Each report on a person now carries `person_actions`, so the card could offer Ban by the server's rule. The card doesn't read them yet. The author recommends putting the button back. Answered on 2026-12-15: the card stays as built, with its link to the member lookup. The owner left the choice to the session, and the link costs a moderator one more press. `person_actions` is still served, and nothing reads it.
- **The disputed share: 0.33 or a third.** The guide writes "33%" beside "67%". A third would read better, and would change the engine: `services/confidence.py`, note 9, keeps an exact one-to-two split disputed because 0.33 lies below a third. The author recommends keeping 0.33. Answered on 2026-12-15: 0.33 stays.
- **Numbers the server doesn't hold.** The owner took the recommendations on 2026-12-15, and they are built as of that day. `/meta` gives `app.source_url` from the setting `FIELDCLUB_SOURCE_URL`, and `draws_as_line` on each feature class from `vocab.py`, and the interface reads both as optional, its own `SOURCE_URL` and `LINEAR_CLASSES` left as the fallback for an older server. Every live source asked for an area already names its `min_zoom` in the catalogue, so nothing needed serving: the interface's default of 13 is gone, and a source that names none isn't asked. `limits.records` serves the zoom of single records (12) and the 1,000 m precision of a square. Left: removing the interface's copies of those two numbers, and `SOURCE_URL` as a fallback and `LINEAR_CLASSES`, in the deploy after the one that serves them.
- **A notebook note whose markup joins a grid reference.** Not on `main`. On 2026-12-15 the owner left the choice to the session, which chose that the server refuse such a note when it is saved. It was built that way that day, with the server's reading of a note made a port of the interface's, and is kept on the branch `notes-joins`. A review then showed the rule doesn't hold. The two readings agreed on some 600,000 generated notes, but the interface puts more on the page than the words the check reads: a link's address as the browser tidies it, the hidden words after a link, and an item's name cut at 60 characters. Each can form a position the check never saw, and closing each means two programs agreeing on more, for good. So the direction is open, and it goes to the owner before anything more is built, because the first way changes what the guard hides in every text, not only in notes. The guard itself (`services/text_positions.py`) could recognise a position written with emphasis marks, escapes, brackets or a line break between its parts, and hide it like any other, with no second reading of a note: the session recommends this. The server could send a note already read, and check everything it sends. Or markup could be left to moderation, as a position spelt out in words is. The review also found a fault in the guard older than this work: hiding one position could uncover another written against it. That is fixed on its own, and the fix's own reviews found two more that are fixed with it: characters that show as nothing or as a blank, and a number written beside a pair of coordinates. They also add a fact to this choice. A title may hold a line break when it is sent through the API, and a title is shown on one line, so `SU 123` and `456` split that way read whole to someone who is signed out. A lone carriage return and Unicode's line and paragraph separators aren't read through either. See [Sensitivity](../architecture/sensitivity.md#constraints).
- **A stored public title after the rules change.** A finding's `title_public` is set when the finding is saved, so a release that changes what counts as a position is followed by a backfill run by hand, as the runbook says. Two things would make that sturdier, and neither is built. The hourly jobs could run the backfill, which bounds a stale title to an hour whatever anyone forgets, for the cost of reading every title each hour: the session recommends this. And the command, `python -m fieldclub.services.shapes backfill`, now runs three services' backfills from one service's module, where a `fieldclub-jobs backfill` would be the usual home.
- **A tile that waited too long on another process has no words.** A server answers `elevation_busy` when it gave up waiting for the lock another process holds while it adds that area to the mirror (`terrain/blobs.py`). The owner took the recommendation on 2026-12-15, and it is built as of that day: a tile and a profile refused `elevation_busy` carry the sentence `elevation_unavailable` has, from the same constant. See [Terrain](../architecture/terrain.md#refusals).
- **Uploads on more evidence forms.** Not built, and it holds up the eleventh item of WS1. The server takes an uploaded image with an aerial photo, a historic map and a site visit, and only the ground-photo form offers one. A ground photo is nearly always the person's own. An aerial photo or a historic map is nearly always someone else's: a view saved from a satellite service, a scan of a published map. Offering those uploads invites images the site may have no right to show, and the approval queue would be where each is judged. Whether to offer them, and with what words about rights, is the owner's choice: the reading of the risk here is the session's own, not advice. The rest of the item needs no ruling and isn't started: `/meta` describing what each kind needs, the forms asking no more than the server does, and an HER entry or designation that links a stored record.

Two costs were accepted without asking. Each lasts the minutes of a rolling deploy, while an older server answers the new interface. A finding's page doesn't draw its Moderation section, because the older answer doesn't say whether the moderator may hide or show. A role is named by the server's id for it, so an archaeologist shows as "expert", because the older answer carries no names for roles.

## Workstreams

### WS1 — Routes for what the interface still holds

**Status:** Active. About a day.

The interface decides or words each of these itself because no route gives it. They are in rough order of worth.

**Deliverables:**

- **Done.** **A finding's steps on the ladder, with the finding.** A finding's page now lists its `steps`, each with its cause and no name, and `/meta`'s `step_causes` gives the words, so the timeline no longer asks `GET /activity` and a step with no item says why it happened. See [Evidence and discussion](../architecture/evidence-and-discussion.md).
- **Done.** **Why an action isn't allowed, in the server's words.** Each of a person's `actions` on `GET /mod/users/{handle}` now carries the route's `message`, and the interface shows it in place of its own sentences. `not_eligible`'s message gives the points the person has. See [Moderation](../architecture/moderation.md).
- **Done.** **What a moderator may do to a finding.** A finding's `actions` now carry `hide` and `show`, and `FindingModeration.tsx` shows itself and offers levels by them and by `raise_level` and `lower_level`. `HideButton.tsx` on comments and evidence still decides by a rule of its own: their `actions` say nothing about hiding. See [Moderation](../architecture/moderation.md).
- **Struck, on the owner's answer.** **The report queue's people.** Each report on a person carries `person_actions`, as `GET /mod/users/{handle}` gives `actions`. The card doesn't read them, and the owner answered on 2026-12-15 that it stays as built, with its link to the member lookup. The answer is under "Choices for the owner".
- **Done.** **`who_sees` for the protected level as one sentence**, with the rule about downloads in `downloads`, a field of its own that the interface reads as optional. The marking form shows `who_sees` alone. See [Location sensitivity](../architecture/sensitivity.md).
- **Done.** **Ladder numbers as exact fractions.** `ladder.weights` now gives every role's weight, and the guide names moderators and admins beside trusted members. The disputed share stays 0.33, so the guide writes "33%" beside "67%": the owner answered on 2026-12-15 that it stays. Making it a third would change the engine: the comparisons that keep an exact one-to-two split disputed rather than ruled out (`services/confidence.py`, note 9) rest on 0.33 lying below a third. See [Confidence and second looks](../architecture/confidence.md).
- **Done.** **Elevation words.** `GET /geo/point` gives `elevation_note`, a sentence for each `elevation_status`, and a new status, `not_fetched`, tells a server that adds nothing to its mirror from one whose fetch failed. The status bar shows the note, and its own copy has gone. Each terrain refusal, tile and profile alike, carries `error.note`, the route's own sentence, and the map's notice and the profile panel show it with no copy of their own. See [Terrain](../architecture/terrain.md).
- **Built, and not landed.** **A notebook note that joins figures into a grid reference.** Markup such as `SU 123**456**` makes a reference the text as typed doesn't hold. The printable report shows such a note as plain text (`services/notes_markdown.py`), and the interface's renderer can't know to. Nothing checks a note for positions when it is saved: the guard hides positions when the note is read, and only in the text as typed. A refusal at save was built on 2026-12-15 and failed its review, so it is kept on the branch `notes-joins` and waits on a choice of direction: see the choices above.
- **Part done.** **Numbers and lists with no route.** `/meta`'s new `limits` serves a profile's caps (`limits.profile`), the scan limits (`limits.scan`), the longest search (`limits.records`) and the points for trusted (`limits.moderation`). Each is optional to the interface, which says in its own code what it does without it. Since 2026-12-15 `/meta` also gives the repository's address (`app.source_url`), the classes that invite a line (`draws_as_line`), and in `limits.records` the zoom from which records are drawn one by one and the 1,000 m precision of a square (`records.SQUARE_PRECISION_M`). The interface reads the first two. A live source's lowest zoom needed no route: the catalogue names it for every source asked for an area, and the interface's default is gone. Still held by the interface, each to be removed in the deploy after the one that serves it: `SOURCE_URL` as a fallback, `LINEAR_CLASSES`, and `RECORD_FEATURES_FROM_ZOOM` and `SQUARE_PRECISION_M`, which the style needs at build time. Also still held: which parts of moderation a role opens (the server holds sets of roles, and the shape to serve is a choice); and the word "fifty" in the note above a member's own points (`people/ProfilePanel.tsx` doesn't read `limits.moderation` yet).
- **Done.** **Words with no route.** The names of roles, with each one's sentence, are `/meta`'s `vocab.roles`, from `vocab.ROLES`, in the words the interface showed (the server's own descriptions were different and unused, and now say the same). The kinds of activity are `vocab.activity_groups`: the feed's filter reads the groups and their names, and the interface's own table of them is gone. The names of moderation actions, of what they act on (three forms, for a heading, a sentence and a button) and of how a resolved report ended are `vocab.moderation_actions`, `moderation_targets` and `report_outcomes`, read by the moderation log, the queue, the report and hide buttons. The server held no words for them, so nobody was sent different ones. The words for a stance, an outcome and a kind of credit are `vocab.stances`, `outcomes` and `credit_kinds`; the server held none. The reason given with each award of points is `vocab.point_reasons`, in the words the interface showed; `point_reasons` gives each reason twice, to the member and about them to a moderator, and a moderator's list of members still joins the steps a member's finding reached in a sentence of its own ("Their finding reached …"), which is the interface's. The kinds of helper in Help wanted, with each one's name and line, are `vocab.help_kinds`; the interface keeps the icons and which step codes are a kind of their own. What each said before is now only a fallback for an older server, which is `/meta`'s other words for the work. One vocabulary this item didn't list is still the interface's: the name and hint of each way a record relates to a finding (`RELATION_WORDS`).
- **The evidence forms' rules.** `finding/evidenceForms.ts` holds its own copy of what each kind of evidence needs, and asks for more than the server requires. The aerial-photo form demands a link and offers no upload, though the server takes either. See [Evidence and discussion](../architecture/evidence-and-discussion.md).
- **Done.** **The age bands on the welcome sheet.** The sheet offers the bands `auth.age_bands` gives, after "Under" the minimum age, and its hint says that minimum. See [Accounts and drafts](../architecture/accounts.md).

**Exit criteria:**

- Each item is served by a route and read by the interface, or is struck from this list with the reason.
- The interface's copy of each served item is gone, and `pnpm gen:api` has been run.

### WS2 — Small faults in the interface

**Status:** Active. Two faults are left: the height on a phone, and a black view with no notice while coverage is asked for, which needs a choice first. A profile on a server without the supply's login waits on the route's note. Hours.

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
- `FindingPanel.test.tsx`, "opens the form again as it was, with the server's reason, when evidence is refused", failed in CI on 2026-11-14 and 2026-12-15 with no toast, and passed in the runs either side. Opening an evidence form gives its heading focus a frame later, and jsdom's frames come from a timer whose phase an earlier frame set. When the frame came after `user.type`'s click on the field and before its first key, every key went to the heading and the empty form was refused before it was sent. See [Testing](../architecture/testing.md). Done on 2026-12-15: the tests wait for the heading to have focus before they type (`test/evidenceForm.ts`), and the test set-up cancels any frame a test leaves pending, which could take focus in the next test.
- With two panes compared, a refusal with no note in the main pane hid one with a note in the comparison pane, so the terrain notice said nothing. See [The map](../architecture/map.md). Done on 2026-12-15: `shownRefusal` takes a refusal with a note before one without.
- A height profile refused with `elevation_credentials_missing` shows the error's message, which is written for a developer and names the `DEFRA_SFTP_*` settings, and offers "Try again", which can't help. See [The map](../architecture/map.md). Done in the interface on 2026-12-15: the panel shows a refusal's `note` when it has one and offers no "Try again" for a supply that isn't set up. The profile route has no note for this code (`PROFILE_NOTES` in `terrain/refusals.py`), so until it has one the panel still shows the message.
- Words that fell behind the code: what `onTileRefused` listeners are told, the terrain notice's comments on what it speaks by, the activity doc's claim that the event stream is the one `async` endpoint, and the stream limits production sets. Done on 2026-12-15: `map.md`, `activity.md`, `MapNotices.tsx` and `terrainLoading.ts` say what the code does.
- `pnpm lint` gave one note, `noUselessFragments`, in `map/StatusBar.tsx`. Done on 2026-12-15: the fragment is gone.
- With the street map off, a view with no one-metre LIDAR stayed black with no notice for about six seconds, until the answer about coverage arrived. Seen on a preview on 2026-12-15. The notice says a view has no data only once the coverage summary is ready, and "Show the streets" comes with those words. See [The map](../architecture/map.md). Not started: what to show before the server has said whether there is data is a choice, such as a notice that coverage is being checked or the streets drawn under the terrain until it is known.

**Exit criteria:**

- Each fault is fixed with a test that fails without the fix, or is struck from this list with the reason.

### WS3 — The LERC abort, reported upstream

**Status:** Done on 2026-12-06. Nothing was filed, because the search found the fault already reported and fixed: [geopandas/pyogrio#705](https://github.com/geopandas/pyogrio/issues/705), fixed by [#706](https://github.com/geopandas/pyogrio/pull/706). No release carries the fix yet, so the workaround stays, and the comment beside it links both.

The fault was reduced to a few lines that use only `pyogrio`, `rasterio` and `numpy`: with pyogrio 0.13.0 imported before rasterio 1.5.2, writing a LERC-compressed file aborts on macOS on Apple Silicon. It didn't abort on Linux on arm64. [Ingest, the refresh and jobs](../architecture/ingest.md) says what was found of the cause.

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
- **Decision 0003, point 5.** An archaeologist finder's own "same as" link to a record makes their finding `known` with nobody else's input, and pays them the point. See [Confidence and second looks](../architecture/confidence.md).
- **Decision 0007.** Some live sources are withheld from the interface, the Archaeology Data Service catalogue and Know Your Place among them. No route fills in the context links built from a record's own id, Heritage Gateway's and the Portable Antiquities Scheme's among them. See [Records and search](../architecture/records.md).
- **Decision 0027, point 2.** With `FIELDCLUB_TERRAIN_API_FETCH` off, the API still runs its background fetcher. The first request each minute for a tile the mirror lacks is answered `elevation_preparing`, and only the later ones `elevation_unavailable`. The live mirror is complete, so no visitor meets this today. The setting's description in `config.py` and `infra/README.md` says what the decision intended. See [Terrain](../architecture/terrain.md).
- **Decision 0039, point 5.** Followers hear of an accepted suggestion only when it extends the line, as for a keeper's own change. See [Findings](../architecture/findings.md).
- **Decision 0049, point 4.** Per-survey provenance is the decision's aim and isn't built: a tile carries only the years its surveys were flown, and no layer says which survey a height came from. See [Terrain](../architecture/terrain.md).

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
- [ ] The owner has answered each choice that waits for an answer under "Choices for the owner", and the answer is in the area doc it changes. Three wait as of 2026-12-18. The first three there, from wave f3, stay as they are unless the owner says otherwise.
- [x] The LERC abort is reported upstream.
- [ ] Each area doc's Implementation status no longer lists an item this plan closed.

## References

- [`v1-england.md`](v1-england.md): WS7, the interface work this plan follows.
- [`architecture/README.md`](../architecture/README.md): the area docs.
- [`archive/decisions-to-write.md`](archive/decisions-to-write.md): the finished plan that listed the reasons the build contract held. Decision 0047 holds them now.
- [libgeos/geos#1604](https://github.com/libgeos/geos/issues/1604): the earlier upstream report, fixed by pull request 1607. The project's guards against it stay.
