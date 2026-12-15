# Investigations and scanning

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

An investigation is a shared notebook tied to the map: findings, records, saved map views, height profiles, references and notes, in an order its editors choose, with a title, a summary, Markdown notes and an area. "Scan a square" hands a member a 1 km grid square few people have looked over, takes their result for it, and counts how many people have scanned each square for the scan coverage overlay. The backend's code is `services/investigations.py`, `services/investigation_exports.py`, `services/notes_markdown.py` and `services/squares.py`, with their routers in `api/` and schemas in `schemas/`. The interface's is `frontend/src/features/investigations/` and `frontend/src/features/scan/`. The tables and their columns are in [Data model](data-model.md). What an investigation's text, areas, views and profiles show of a protected finding nearby is decided by the position guard in [Sensitivity](sensitivity.md). A finding's own downloads are in [Evidence and discussion](evidence-and-discussion.md), and the events and notifications these features record are in [Activity](activity.md).

## Investigations

### Visibility and roles

An investigation is `private`, `unlisted` or `public`. Its owner always holds an `owner` row in `investigation_members`, written by `create_investigation`. Other people are `editor` or `viewer`, which the interface calls "Reader".

| Visibility | Read | Edit and add items | Members, visibility, delete |
|---|---|---|---|
| `public` | anyone | owner, editor | owner |
| `unlisted` | anyone with the link | owner, editor | owner |
| `private` | the owner | the owner | the owner |

A private investigation has exactly one member, its owner ([Decision 0009](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md), point 5). Inviting someone needs it public or unlisted first, and one with other members or invitations waiting can't be made private: either is 409 `private_investigation_has_one_member`. The service checks the rule (`add_member`, `set_visibility`), and two triggers in `models/extras.sql`, `investigation_members_private_check` and `investigations_private_check`, refuse the same write for anything that skips the service, with a database `check_violation` whose message starts with that code. `check_members` asserts the rule for one investigation.

`load(db, public_id, viewer, need, lock=)` finds an investigation and the viewer's role. Anyone the rules don't let read it gets 404 `investigation_not_found`, so an id says nothing about a private one. A banned or deleted account counts as signed out. Needing to edit without being owner or editor is 403 `investigation_forbidden`, and needing to own it is 403 `investigation_owner_only`. Every change takes the investigation's row lock first, so membership, visibility and the order of items change one request at a time.

A moderator can hide an investigation ([Moderation](moderation.md)). A hidden one is read only by its members and moderators. The public list keeps it only for its owner and moderators (`findings.shown_clause`), and the `invited` list leaves it out for anyone but a moderator. Its `hidden` flag is `true` in what those readers are sent.

When an account is deleted, `forget_account` deletes the private investigations it owns, hands each shared one to its longest-standing accepted editor, leaves a shared one with no editor readable with nobody to manage it, and removes the account's memberships and invitations elsewhere ([Accounts](accounts.md)).

### Routes

Every investigation response is private to its reader (`Cache-Control` private and `Vary: Cookie`, from `api.deps.private`). Writes need a contributor: signed in and through the welcome step ([Accounts](accounts.md)). Leaving or declining, `DELETE .../members/{handle}`, needs only a session.

| Route | Who | Answer, and refusals |
|---|---|---|
| `GET /investigations` `scope`, `bbox`, `limit`, `cursor` | anyone for `public`; a session for `mine` and `invited`; a moderator for `unlisted` | A page of `InvestigationSummary`, most recently changed first. 401 `unauthorised` without a session for the others; 403 `investigation_moderator_only` |
| `POST /investigations` | a contributor | 201 `InvestigationDetail`. Private unless `visibility` says otherwise |
| `GET /investigations/{public_id}` | anyone who may read it | `InvestigationDetail` |
| `PATCH /investigations/{public_id}` | owner or editor; `visibility` the owner's alone | `InvestigationDetail`. 422 `invalid_investigation` for a null `title` or `visibility`; 403 `investigation_owner_only` for an editor's change of visibility; 409 `private_investigation_has_one_member` |
| `DELETE /investigations/{public_id}` | owner | 204. Items, members and the investigation's events go with it |
| `GET /investigations/{public_id}/items` | anyone who may read it | A page of `InvestigationItemOut` in order |
| `POST /investigations/{public_id}/items` | owner or editor | 201 with the item, added at the end. 422 `invalid_item`, 409 `too_many_items`, 404 `finding_not_found` for a finding the adder can't see, 409 `finding_withdrawn`, 404 `record_not_found` |
| `PATCH /investigations/{public_id}/items/{id}` | owner or editor | The item. 404 `item_not_found`, 422 `invalid_item`, 409 `item_unavailable` |
| `POST /investigations/{public_id}/items/{id}/move` `{after}` | owner or editor | The item, now straight after `after`, or first when it is null. 404 `item_not_found` |
| `DELETE /investigations/{public_id}/items/{id}` | owner or editor | 204 |
| `GET /investigations/{public_id}/members` | anyone who may read it | The owner first, then everyone else in the order they were invited, invitations included with `pending: true` |
| `PUT /investigations/{public_id}/members/{handle}` `{role}` | owner | 201 for a new invitation, 200 for a changed role. 404 `user_not_found`, 409 `owner_is_always_a_member`, 409 `too_many_members`, 409 `private_investigation_has_one_member` |
| `POST /investigations/{public_id}/invitation` | the person invited | `InvestigationDetail` with their new role. 404 `invitation_not_found` |
| `DELETE /investigations/{public_id}/members/{handle}` | owner for anyone else; anyone for themselves | 204. 404 `member_not_found` to the owner; 403 `investigation_owner_only` to anyone else for any handle not their own; 409 `owner_is_always_a_member` |
| `GET /investigations/{public_id}/export?format=geojson\|csv\|html` | anyone who may read it | The download, described under [Exports](#exports) |

The rate limits are per caller over an hour: `investigations_create` 30, `investigations_edit` 600, shared by every change above, and `investigations_export` 60.

`InvestigationSummary` holds `public_id`, `title`, `summary`, `visibility`, `owner`, `area`, `item_count`, `created_at`, `updated_at` and `hidden`. `InvestigationDetail` adds `notes`, `member_count`, `my_role` and `invited_as`. `member_count` counts accepted members, `my_role` is null for someone who isn't a member, and `invited_as` is the role an invitation waiting for the reader offers.

### The lists

`list_investigations` pages on `updated_at` and id, newest first.

- `public` lists public investigations, with hidden ones only for their owner and moderators.
- `mine` lists every one the reader has accepted, whatever its visibility.
- `invited` lists the ones whose invitation the reader hasn't answered.
- `unlisted` lists every unlisted one, for moderators (Decision 0009, point 5).

`bbox` matches the investigation's area as the reader is shown it. An area near a finding the reader sees only as a square is matched by `area_squares`, the whole 1 km squares its bounding box on the grid covers (`sensitivity.square_cover`, [Decision 0023](decisions/0023-what-is-drawn-near-a-protected-finding-is-judged-by-distance-and-shown-as-whole-squares.md), [Sensitivity](sensitivity.md)).

### The area

An area is a GeoJSON `Polygon` or `MultiPolygon` of at most 2,000 points counting every ring (`AREA_MAX_POINTS`), inside the British Isles. It is stored with `area_squares` beside it, and the two are always set and cleared together. Sending `area: null` takes it off.

### Members and invitations

Nobody becomes a member without saying yes. The owner invites a contributor by handle, which writes their row with `accepted_at` null and sends them an `investigation_invitation` notification naming only the owner and the investigation, with no free text ([Activity](activity.md), Decision 0009, point 4). Until they accept they have no role, the investigation isn't in their `mine` list, and they decline by leaving. A handle that is unknown, banned, deleted or not through the welcome step is 404 `user_not_found` (`find_user`). Inviting someone already in the list changes the role they have or were offered. An investigation holds at most 50 members, the owner and invitations counted (`MAX_MEMBERS`).

### Items

An investigation holds at most 500 items (`MAX_ITEMS`). Each has a kind, an optional title and note, the member who added it, and a place in the order.

| Kind | Holds | Required |
|---|---|---|
| `finding` | A finding, by public id | The finding, which the adder can see, or 404 `finding_not_found`, and which isn't withdrawn |
| `record` | A record of the index, by id | The record, or 404 `record_not_found` |
| `view` | A saved map view: `centre` and the finding view's fields (`layer`, `zoom`, `bearing`, `pitch`, `sun_azimuth`, `sun_altitude`, `exaggeration`), with `compare_layer` | The view |
| `profile` | A height profile's line, 2 to 200 points (`PROFILE_MAX_POINTS`), and `samples`, 2 to 1,000, default 200 | The line |
| `reference` | `url`, an http or https address of at most 2,000 characters, and `citation` | A title |
| `note` | The note alone | The note |

A view, profile or reference keeps its content in `investigation_items.data`. A change to an item takes only its own kind of content, or 422 `invalid_item`, and what it points at never changes. Adding a finding writes `investigation_held_findings` too, which keeps every finding an investigation has held after the item is taken out.

`move_item` puts an item straight after another, or first, and renumbers every place from 0. The places carry a deferred unique constraint on investigation and position.

`item_views` resolves each item for the reader. An item whose target can't be shown comes back with `unavailable` set and no `finding` or `record`. A finding item's own `title` and `note` still come, with every position in them removed (`investigations.item_text`). The printable report prints the title and not the note, and the notebook's page shows neither:

| `unavailable` | When |
|---|---|
| `hidden` | A moderator hid the finding and the reader may not see hidden findings |
| `withdrawn` | The finder withdrew the finding |
| `gone` | The record has left the index or its source is turned off (`records_by_id`). A deleted finding takes its items with it |
| `near_protected` | A saved view or a height profile near a finding the reader sees only as its square, held back by the position guard |

A finding item's title and note can't be changed while its finding isn't shown to the editor: 409 `item_unavailable`. Everything written and drawn in an investigation, from its title to each reference's link, goes through the reader's `sensitivity.PositionGuard` (`investigations.position_guards`), whose rules are in [Sensitivity](sensitivity.md).

### Text limits

| Field | Most characters | Constant in `schemas/investigations.py` |
|---|---|---|
| Title | 120 | `TITLE_MAX` |
| Summary | 1,000 | `SUMMARY_MAX` |
| Notes | 50,000 | `NOTES_MAX` |
| An item's title | 200 | `ITEM_TITLE_MAX` |
| An item's note | 10,000 | `ITEM_NOTE_MAX` |
| A reference's citation | 1,000 | `CITATION_MAX` |
| A reference's address | 2,000 | `URL_MAX` |

## Exports

`GET /investigations/{public_id}/export` serves the investigation in the notebook's order, built by `investigation_exports.gather` for the reader. Each file is named `openantiquity-investigation-<public_id>` and sent with `X-Content-Type-Options: nosniff`. GeoJSON is the default.

Positions follow the download rule: a protected finding is carried at its 1 km square unless the reader is its finder or trusted ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md), [Sensitivity](sensitivity.md)). Each finding's row is made by `services.exports`, as a finding's own download is ([Evidence and discussion](evidence-and-discussion.md)). The rest goes through the position guard built with `download=True`, so a view or profile near a finding carried at its square is left without its place, and a finding item's text is read as a reader who doesn't download that finding exactly would read it. Every record carries its source's licence and attribution, and everything members wrote is under the contribution licence ([Decision 0004](decisions/0004-field-club-is-non-commercial.md), points 4 and 5).

- **GeoJSON** is sent as `application/geo+json`, an attachment. It is a `FeatureCollection` with the investigation as the foreign member `investigation`: `public_id`, `title`, `summary`, `notes`, `url`, `owner`, `exported_at`, `licence` and `licence_note`. Each available item is a feature with `item_id`, `item_kind`, `item_position`, `item_title`, `item_note` and `item_added_by`. A finding is its download feature, a record its record feature, a view a point with the view's settings, and a profile a `LineString` with `samples`. A note and a reference have no geometry. A withheld view or profile has no geometry and says why in `withheld`. Hidden, withdrawn and gone items are left out. A record's `date`, in the GeoJSON and the spreadsheet, is the day in Britain of its source's last change or, failing that, of its copying here (`british_day`), the rule the interface follows ([Interface](interface.md)).
- **CSV** is sent as `text/csv`, an attachment. It has one row per available finding and record, with the findings export's columns and then `attribution`, `source`, `item_kind` and `item_note` (`CSV_COLUMNS`). A record's grid reference has 4 digits when its precision is 1,000 m or coarser (`records.SQUARE_PRECISION_M`), and 8 otherwise.
- **The printable report** is sent as `text/html`, inline. It is one page with no scripts and no outside requests, every piece of text escaped, served with `REPORT_CSP` and `sandbox`. It has the title, the summary, the owner and accepted members, the visibility, the date of export as the day in Britain with no leading zero (`day_text`), the notes, each item with its kind, its title or a default, its content, its note and who added it, and a table of the sources' licences. On a preview of a pull request, one with `FIELDCLUB_PREVIEW` set, it opens with a box saying it is a test copy of that pull request and that what is made there is thrown away, styled by a `<style>` block of its own. Off a preview nothing is added, and a test pins the report's bytes by their sha256. An unavailable item keeps its kind, its own title as the guard leaves it, and one line saying why.

### Notes in the report

The report reads the investigation's notes and each item's note with `notes_markdown.render`, the same part of Markdown the notebook reads: headings, paragraphs, bulleted and numbered lists, strong, emphasis and links. HTML stays as the characters it is, there are no images, and a link is written only for an http or https address with a host (`safe_href`), with `rel="noopener noreferrer external nofollow"`. The investigation's first-level headings become `h3` and an item's become `h4`. The work is bounded: each run of text remembers its last search for each closing marker, each paragraph, heading or list item has one budget for its looks ahead of 40 characters per character of its text plus 1,000 (`BUDGET_PER_CHAR`), each stop of a search costs 20 more (`STOP_COST`), emphasis nests at most 8 deep (`MAX_DEPTH`), and an address is at most 2,048 characters (`MAX_ADDRESS`). Once the budget is spent, the rest is shown as written.

Markup can join figures into a grid reference the typed text doesn't hold, as `SU 123**456**` reads `SU 123456`. When the rendered words hold a position and the typed text doesn't, the report shows the note as plain escaped text. The notebook's page has no such check, which [Sensitivity](sensitivity.md) records as a gap.

## The notebook in the interface

`features/investigations/` keeps its requests in `api.ts` and its query keys in `keys.ts`, all under `["investigations"]`. Every key depends on who is asking, so the session drops them all when the person changes. While a list or a page is open, a live `investigation_published` event invalidates the lists and that investigation's page, which ask again with the reader's rights (`useLiveInvestigations.ts`).

### The list

`/investigations` (`InvestigationsPanel.tsx`) has a one-line explanation, a "Start an investigation" button that opens the title field, and three tabs: the person's own (`scope=mine`), the invitations waiting for them with Accept and Decline (`scope=invited`), and the public ones. The public tab has a switch for only those whose area meets the map's view, sent as `bbox` rounded outwards to about 100 m (`bboxParam` in `area.ts`). The tab and the switch are in the address, as `?list=` and `?inview=1`. While the public list is asked for again for a new box, it keeps showing the last one. A tab whose list hasn't come yet shows the loading state, never another tab's list, which under Invitations would offer Accept beside each of the person's own. With no tab named, it opens on the person's own when they are signed in and through the welcome step, and on the public ones otherwise. Signed out, the first two tabs say an account is needed and ask the server nothing. Starting an investigation takes a title alone, asks a signed-out person to sign in first, and opens the new one.

### The page

`/i/:id` (`InvestigationPage.tsx`) shows the visibility, the owner and the date it was started, a notice when a moderator has hidden it, the invitation waiting for the reader, the summary, the notes, the items in order, who works on it (`People.tsx`), its area, who can see it, the downloads and deleting it (`Settings.tsx`). When an item's finding is shown to the reader only as its square, a notice under the summary says that views and profiles near it are held back, its area is shown as whole 1 km squares, grid references in it are hidden, and that what is hidden is kept when the reader edits (`GENERALISED_NOTICE` in `describe.ts`).

Notes, and every item's own note, are read by `notesSyntax.ts` into plain data that `Markdown.tsx` renders as React elements, so HTML in a note stays as the characters it is, and a link becomes one only for an address `safeHref` allows. The parse follows the backend's: each search for a closing marker or a link's `](` is remembered for the rest of the run, each paragraph, heading or list item has one budget for its looks ahead of 40 characters per character of its text plus 1,000, emphasis nests at most 8 deep, and an address is at most 2,048 characters. Every block pattern is anchored with a fixed prefix, and a heading's closing hashes are stripped with string operations, so a line takes linear time whatever it holds. A note's first-level headings are drawn as `h4`.

Each kind of item is drawn for what it is (`ItemBody.tsx`): a finding with Explore's `FindingLink`, as the reader may see it; a record with its category and compact credit; a saved view with its grid reference, layers and zoom, and "Show this view", which restores the layer, the comparison layer, the light, the tilt and the place (`showSavedView` in `savedView.ts`); a height profile with the profile panel's chart and a link that opens it on the map; a reference, whose link is named by its site; a note. An unavailable item shows its kind and one line saying why, with none of its title, note or who added it, and can be moved or taken out but not edited. A view or profile held back as `near_protected` keeps its title, which the server has cleared of positions.

### Changing the order and the contents

Editors change the order by dragging an item's handle, by the arrow keys, Home and End on the handle, which keeps focus, and by the up and down buttons (`Items.tsx`). Dragging uses pointer events, so touch works, and the panel or the sheet scrolls while the pointer is within 40 px of its edge (`dragScroll.ts`). On a touch screen the handle and the buttons are 44 px. Each move is said in a live region, shows at once, and is sent as "after this item", one request at a time per investigation in the order made, naming the nearest item before it that the server has, never one still being added (`useNotebook` in `useInvestigation.ts`, `moveTo` in `order.ts`). A refused move says why in a toast, and once no move for that investigation is waiting, the server's order is asked for and shown.

Adding and editing items, and every change to the investigation, show at once and are taken back with a toast when the server refuses (`optimistic`). The dialogs that save typed words, the investigation's own (title, summary and notes), a new note or reference, and an item's edit, wait for the server (`useDialogSave` in `dialogSave.ts`): the button says "Saving…" or "Adding…" and a second press sends nothing, the dialog closes when the save succeeds, and on a refusal it stays open with what was typed and the server's reason under the form. A fault on the way, such as a request that never left, is said the same way, and the button works again. The toast still says the save failed, as the evidence form's does. Cancel, Escape or the backdrop closes the dialog while the save goes on. Each dialog is mounted only while it is open, and the page under them is drawn afresh for each notebook (`NotebookBody` has the notebook's id as its `key`), so a dialog still on screen is always the one that sent its save, and an answer that comes after its dialog closed sets nothing and closes nothing, whichever dialog is open by then. A move to another notebook already in the cache, as Back and Forward make, closes every dialog, and what was typed in it goes. It also sends what is waiting to be taken out of the notebook left, as closing the notebook does. Taking an item out hides it at once through the items query's `select`, so a refetch can't bring it back, and offers "Undo" in a toast for six seconds (`UNDO_MS`). The request goes when the toast does, or when the page closes or is left (`pagehide`). Focus moves to the next item's handle, or to the list's heading. Each dialog gives focus back as `ui/Dialog.tsx` does for every dialog ([Interface](interface.md)).

The page adds a note, a reference or the map's current view (`AddItems.tsx`). "Add to an investigation" (`AddToInvestigation.tsx`) is on a finding's page unless the finding is withdrawn, a record's page, the height profile and the layer panel, which adds the map's view as `captureView` keeps it. It asks a signed-out person to sign in first, then offers the investigations they own and those where they are an editor, and a new one by title, with an optional note. The list doesn't say a member's role, so the page of each one they don't own is asked for it. A new one started whose item couldn't be added stays chosen, so trying again adds to it.

### What each person is offered

`describe.ts` follows the server's rules, and `powersOf` reads them from `my_role` and `invited_as`. The owner and editors change the title, summary, notes, area and items. Only the owner changes the visibility, invites, removes and deletes. Editors and readers can leave. A private investigation says that inviting needs it public or unlisted first and offers no invitation form. Private is offered back only while the owner is the one member, invitations counted, so not while the members are loading or couldn't be loaded (`visibilityChoices`, Decision 0009). Publishing, making it unlisted or private, removing someone, taking back an invitation, leaving and deleting each ask first. Publishing says what it means, and for one with no area adds that it won't be listed by place, with "Use the map's view as its area". Someone is invited by handle as an editor or a reader with a `ChipGroup`. The downloads are the three formats, and the report opens in a new tab.

### The area on the map

The open investigation's area is drawn on both panes as a dashed outline in `--accent`, 2 px, over a 6% fill, under the findings' markers (`useAreaOnMap.ts`, called from `MapView`). The page frames the area once, after the panel settles, unless some of it is already in view. Editors set the area to the part of the map's view no panel covers, or take it off.

## Scan a square

### Squares

A square is a 1 km square of the British National Grid, named by its compact reference such as `SU1069` (`squares.name`). A square can be scanned when its 5 km tile is in the terrain catalogue and its centre lies inside England's boundary in `admin_areas` (`scannable`). Until `admin_areas` holds England, the tile alone decides and a warning is logged. The catalogue and the elevation behind it are in [Terrain](terrain.md).

### The next square

`next_square` chooses a square few people have had:

1. It starts from the point given, or from the middle of a random tile with elevation.
2. It walks outwards a ring of 5 km tiles at a time, collecting scannable squares the person has no result for, of any kind, and that the request didn't name in `exclude`, until it has 40 (`POOL`) or has gone 10 tiles out (`MAX_RING`), 50 km.
3. It ranks them by how many people have had them, skips included, then by distance.
4. It picks at random among the best 8 (`CHOICES`).

A banned account's results don't count in the ranking or in coverage while the ban lasts (`counted_clause`).

### Results

A result is `nothing`, `marked` or `skipped`, with `findings_count` and `seconds`. `marked` needs at least one finding and the others none, or 422 `invalid_survey`. The count is at most 100 (`MAX_FINDINGS`) and the time at most 86,400 seconds (`MAX_SECONDS`). `SurveyIn` refuses more with 422 `validation_error`. A person has one result for a square, and a second replaces the first (`record_survey`). A result counts as kept from then on, whatever happens later to the findings marked there.

### Routes

| Route | Who | Answer, and refusals | Limit an hour |
|---|---|---|---|
| `GET /squares/next?lon=&lat=&exclude=` | anyone | `SquareOut`: `square`, `grid_ref` as people write it (`SU 10 69`), `centre`, `bbox`, `geometry` and `scans`, the people who scanned it without skips. 400 `invalid_point` for one of `lon` and `lat` alone; 400 `invalid_square`; 404 `no_square_available`. `exclude` is repeated, at most 100 (`MAX_EXCLUDE`). Private to its reader | 600, `squares_next` |
| `PUT /squares/{ref}` | a contributor | 201 `SurveyOut` for a first result, 200 for a replaced one. 400 `invalid_square`; 422 `invalid_survey`; 422 `square_has_no_elevation` | 300, `squares_record` |
| `GET /squares/coverage?bbox=` | anyone | GeoJSON of the squares touching the box that someone has scanned, each with `square`, `scans` and `marked`. 400 `bbox_too_large` over 2,500 km² (`MAX_COVERAGE_KM2`). `Cache-Control: public, max-age=300`, the same for everyone | 1,200 by address alone, `squares_coverage` |

### The scan in the interface

`features/scan/` keeps its requests in `api.ts` and its query keys in `keys.ts` under `["squares"]`, except the person's own findings in a square, which sit under `["findings"]` so a saved finding asks for them again.

- **Asking for a square.** `/scan` (`ScanPanel.tsx`) asks `GET /squares/next` once, near the middle of the uncovered map rounded to about 100 m (`nearFrom` from the second-look queue), with `exclude` naming every square passed in this visit and every square waiting as a draft. The newest 100 are sent, and the drafts go last so they are kept first (`squaresToLeaveOut`). A square offered that this browser has already done is passed over and asked again, up to three times (`nextSquareNotDone`, `MAX_REPEATS`).
- **The store.** The square lives in `scanStore.ts`, outside the panel, so the layer panel or marking a finding over it doesn't end the scan. The store is kept in `sessionStorage` under `fieldclub.scan`, so a provider's sign-in comes back to the same square and the visit's count.
- **Framing.** `ScanLayer`, mounted by the shell, frames each new square once, after the panel or the sheet has settled, so it fills 80% of the uncovered map's narrower side (`SQUARE_FILL`, `frameSquare` in `square.ts`), north up and flat, no closer than zoom 17, with 64 px left below for "Mark a finding" and, while there are drafts, 52 px above for the drafts bar. A square still framed as it was when the first draft appeared is framed again. "Back to the whole square" frames it on demand.
- **Marking from the scan.** Marking opened from the scan sets `features/mark/markReturn.ts`, so saving the finding, keeping it as a draft or closing the marking panel goes back to the scan, and the marking panel offers "Back to the square". A finding saved this way says so in a toast with "Open it". Going to marking and back keeps the ground in the middle of the map where it was (`keepMiddle`). On a phone the sheet drops from half-way to peek for marking, and keeping the middle keeps the cross that "Add a point at the cross" uses inside the square. That ground is taken in the render that changes the stage, before the shell publishes its new cover, and every change of cover brings it back to the middle at once, until the person moves the map, places the first point or leaves. "Add a point at the cross" pressed before the map has caught up puts the first point on that ground. Coming back frames the square again only when less than half of it is in sight.
- **On the map.** While `/scan`, or marking opened from it, is on screen, `useScanOnMap` draws the square on both panes as a 2 px outline in `--accent-strong`, with the ground outside it shaded in `--bg` at 38% (`SHADE_OPACITY`), under the findings' markers.
- **Ending a square.** The panel names the square and how many people have looked it over, and ends it with one of three presses (`useFinishSquare.ts`). "Nothing obvious" and "I marked something" count at once. Both wait, with a line saying so, while the terrain is still being prepared (`useTerrainLoading`). A skip doesn't wait. Once something is marked in the square, "I marked something" comes first as the primary button. Signed in and through the welcome step, the result goes to `PUT /squares/{ref}` with the whole seconds spent, and a refusal takes it back with a toast. Otherwise it is a `square` draft (`squareDrafts.ts`), which replaces an earlier draft for the same square and is saved after sign-in ([Decision 0002](decisions/0002-accounts-required-to-save.md)). A skip asks for the next square at once. Signed in, it is sent too, for the ranking. Signed out, it is only left out of the visit and never becomes a draft.
- **What counts as marked.** "I marked something" is offered once a finding counts towards the square: a finding draft placed in it since it came up (`inSquare`, from `kmSquareAt`), or one of the person's own findings that `GET /findings?bbox=&author=` lists in it, dated no more than five minutes before it came up, for clocks that disagree (`useMarkedInSquare.ts`, `CLOCK_SLACK_MS`).
- **After a result.** The panel shows "Next square", which takes focus. The visit's count of squares looked over is the only reward.
- **When there's no square.** The panel says when there is no square left within 50 km (`no_square_available`), with "Look again from here" and a link to give a second look; when the server is busy (429 or 503), with "Try again"; and, for any other failure, what happened, with "Try again". When `GET /terrain/coverage` has no tile under the square's centre, it says so, offers another square and records nothing (`useSquareElevation.ts`).

## Scan coverage

The scan coverage overlay is the `coverage` overlay that the API's [`GET /meta`](api.md#the-meta-document) lists, "Scan coverage" (`layers.py`), filled from `GET /squares/coverage`. How the map asks for it and draws it, and what a failed request does, is in [Map](map.md). The scan panel offers the overlay's switch with its status line (`ScanCoverageStatus.tsx`), and a result saved, at once or from a draft after sign-in, asks for coverage again.

Coverage counts each person's result as given, without skips. A square someone marked stays marked after the finding marked there is hidden, withdrawn or deleted, and the answer shows no more than that somebody marked something in a 1 km square.

## Tests

The backend's tests are in `backend/tests/investigations/`, which covers the service, the routes, access, invitations, concurrency, exports, leaks and the text written beside a finding, and in `backend/tests/squares/`, whose `test_performance.py` checks the coverage query reads through the spatial index. The interface's unit tests sit beside the code in both feature folders. The browser tests are `frontend/e2e/investigations.spec.ts`, `frontend/e2e/scan.spec.ts`, and against a real backend `frontend/e2e-full/investigations.spec.ts` and `scan.spec.ts`. Fixture-mode tests answer every investigation route from one in-memory stand-in that keeps the server's rules (`frontend/src/test/fixtures/investigations.ts`), shared by Vitest and Playwright. How the suites run is in [Testing](testing.md).

## Constraints

- An investigation holds at most 500 items and 50 members, invitations counted.
- A private investigation has one member, its owner, and the database enforces it.
- An area is a `Polygon` or `MultiPolygon` of at most 2,000 points in the British Isles.
- Only squares with a catalogued tile and a centre in England are offered or recorded. A coastal square whose centre is just offshore is never offered, and one whose centre is just inland may be mostly sea.
- A coverage request covers at most 2,500 km² (`MAX_COVERAGE_KM2`). `/meta`'s `limits.scan` gives this and the other scan limits, `MAX_EXCLUDE`, `MAX_SECONDS` and `MAX_FINDINGS`, and the interface holds no copy of them (`scanLimits()` in `features/scan/api.ts`). Without them, a result and an `exclude` are sent as they are, and no coverage is asked for.
- The server takes at most 100 squares in `exclude`, so a browser that has done more relies on passing over repeats, up to three times.
- Dates in the notebook are formatted in the browser's own time zone (`dateText` in `describe.ts`). [Interface](interface.md) holds the gap across the interface.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Investigations, members, items, access and lists | `backend/src/fieldclub/services/investigations.py`, `api/investigations.py`, `schemas/investigations.py` |
| The one-member rule in the database | `backend/src/fieldclub/models/extras.sql` |
| Exports and the printable report | `backend/src/fieldclub/services/investigation_exports.py`, `services/notes_markdown.py` |
| Squares, results and coverage | `backend/src/fieldclub/services/squares.py`, `api/squares.py`, `schemas/squares.py` |
| The notebook's list and page | `frontend/src/features/investigations/` |
| Scan a square | `frontend/src/features/scan/` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Notes on the notebook's page | Markup that joins figures into a grid reference is drawn joined on the page. Held by [Sensitivity](sensitivity.md) | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| An unavailable finding item's text | For a hidden, withdrawn or gone finding item, the API sends the item's own title and note with positions removed, and the printable report prints the title, while the notebook's page shows neither | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| Dates | The notebook formats dates in the browser's time zone, not one fixed zone. [Interface](interface.md) holds the gap across the interface | [Plan: interface leftovers](../plans/interface-leftovers.md) |
| The notebook's text limits | `LIMITS` in `features/investigations/api.ts` holds copies of the notebook's text limits, which no route serves | [Plan: interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0002 — Accounts are required to save](decisions/0002-accounts-required-to-save.md)
- [Decision 0004 — Field Club is non-commercial](decisions/0004-field-club-is-non-commercial.md)
- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0009 — Contributors are 16 or over and there is no private messaging](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)
- [Decision 0023 — What is drawn near a protected finding is judged by distance and shown as whole squares](decisions/0023-what-is-drawn-near-a-protected-finding-is-judged-by-distance-and-shown-as-whole-squares.md)
- [Decision 0058 — A finding seen only as its square isn't placed more closely through its records, its title or a distance](decisions/0058-a-finding-seen-only-as-its-square-isn-t-placed-more-closely-through-its-records-its-title-or-a-distance.md) (Proposed)
- [Decision 0063 — Notes are read by a Markdown parser of our own that takes time in proportion to their length](decisions/0063-notes-are-read-by-a-markdown-parser-of-our-own-that-takes-time-in-proportion-to-their-length.md) (Proposed)
- [Decision 0068 — The next square to scan is drawn at random from the eight best near the person, inside England](decisions/0068-the-next-square-to-scan-is-drawn-at-random-from-the-eight-best-near-the-person-inside-england.md) (Proposed)
