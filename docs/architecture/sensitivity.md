# Location sensitivity

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

Location sensitivity decides what each reader is sent about where a finding is: its point, its square, the text written about it, the links attached to it, and what people write and draw beside it in an investigation. The rules live in `backend/src/fieldclub/services/sensitivity.py`, with `services/text_positions.py` for positions written in words and `gridref.py` for the 1 km square. What a reader is sent of a finding's line or shape is in [Findings, "What each reader is sent"](findings.md#what-each-reader-is-sent). Investigations themselves are in [Investigations](investigations.md), the activity feed in [Activity](activity.md), and the map's drawing of squares in [Map](map.md). A finding is `open` or `protected` ([Decision 0032](decisions/0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.md)).

## The two levels

A finding's `sensitivity` is `open` or `protected` (`vocab.Sensitivity`, in that order, ranked by `sensitivity_rank`). The database's check on the column allows those two values.

- **The default comes from the feature class.** Round barrow, long barrow, ritual monument and settlement earthworks (`vocab.PROTECTED_CLASSES`) default to `protected`, and every other class to `open` (`default_sensitivity`, [Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)). The API's [`GET /meta`](api.md#the-meta-document) gives each class's default as `sensitivity`. The ORM sets the default on insert when no level is given.
- **A new finding** starts at the higher of its class default and the level requested. A request below the default is honoured only from a moderator (`starting_sensitivity`). The interface's marking form sends no level, so a finding starts at its class default, and the form says so for a protected class (`sensitivityNotice` in `features/mark/notices.ts`).
- **Raising.** The finder, a trusted member, an expert, a moderator or an admin may raise a level (`may_change_sensitivity`, `MAY_RAISE_ROLES`). `PUT /findings/{public_id}/sensitivity` does it, limited to 60 an hour. Anyone else is refused 403 `sensitivity_change_forbidden`. A moderator raising someone else's finding there is logged as `change_sensitivity` with no reason (`moderation.raise_sensitivity`). A finder raising their own isn't logged.
- **Lowering** is a moderator's or an admin's alone (`MAY_LOWER_ROLES`), through `PUT /mod/findings/{public_id}/sensitivity` with a reason for the log (`moderation.set_sensitivity`). A moderator who asks the plain route for a lower level gets 403 `lower_through_moderation`. A moderator can't set the level of their own finding through the moderation route: 403 `own_content`.
- **A change of class** to one with a higher default raises the level to that default. It never lowers a level, and a change between classes with the same default leaves the level alone (`level_after_class_change`, applied by the `before_update` listener in `models/findings.py`).
- **A level a version dropped.** A finding stored at a level this version has no name for is moved to `protected` by `create_schema` before it makes the column's check again (`db._DROPPED_VALUES`, which lists `restricted`). Moderation log entries that name such a level keep it as written.

The finding page's tools offer "Raise the level" and, to moderators, a dialog to lower it with a reason, wherever the finding's `actions.raise_level` and `actions.lower_level` allow (`features/finding/Tools.tsx`, `LevelChooser.tsx`).

### The public position

`findings.location_public` holds the position anyone may see: the exact point for an open finding, and the centre of its 1 km grid square for a protected one (`public_point`). The ORM writes it on every insert, and on every update that changes the location or the level (`refresh_location_public`, called from the listeners in `models/findings.py`). A Core `UPDATE` skips the listeners.

A trigger in `models/extras.sql`, `fieldclub_check_location_public`, refuses an open finding whose public position differs from its location, and a change from open to protected that leaves the public position exact. It can't check the square itself, because the grid is in Python: a protected finding moved within its square, or left with a stale square after a move, isn't caught there.

`location_public` has a geography GIST index of its own (`ix_findings_location_public_geography`), for distance queries on behalf of signed-out visitors.

## Who sees what

`sees_exact(finding, viewer)` is the viewer table, and everything else in `services/sensitivity.py` follows from it (Decision 0005, Decision 0032):

| Viewer | open | protected |
|--------|------|-----------|
| Signed out | exact | 1 km square |
| Any signed-in member | exact | exact |

A banned or deleted account counts as signed out (`active_viewer`, `User.is_active`). Trusted members, experts, moderators and admins see on the page exactly what any member sees.

Downloads are stricter (`downloads_exact`):

| Who downloads | open | protected |
|---------------|------|-----------|
| Signed out | exact | 1 km square |
| A member who isn't the finder | exact | 1 km square |
| The finder | exact | exact |
| A trusted member, expert, moderator or admin (`vocab.TRUSTED_ROLES`) | exact | exact |

`sees_exact_clause` and `exact_clause(viewer, download=...)` are the same rules in SQL. For a signed-in viewer `sees_exact_clause` is a plain `True`, and `tests/services/test_sensitivity.py` holds each clause to its Python rule for every viewer against every level.

Answers, evidence, votes, verifying evidence and shape suggestions come only from someone who sees the finding exactly: anyone else is refused 403 `location_hidden` (`findings.require_exact`, called from `check_may_verify` and `suggestions.check_may_suggest` among others). Comments stay open to everyone signed in. A photo attached as evidence goes only to people who see its finding exactly, besides its uploader and moderators (`media.may_fetch_media`).

### The words in `/meta`

`/meta` serves each level as `vocab.sensitivity_levels`: an id, a label, `who_sees`, `square_sentence`, what someone shown only the square is told, `downloads`, who a download gives the exact place to when that is fewer people than the page shows it to, and `exact_for`, the kinds of viewer who see the exact place (`vocab.SENSITIVITY_LEVELS`). `tests/services/test_sensitivity_words.py` holds `exact_for` to `sees_exact`, checks that `who_sees` is one sentence with nothing about downloads in it, and that `downloads` is set exactly where `downloads_exact` is stricter than the page.

For `protected`, `who_sees` is "Only people who have signed in see its exact place, and everyone else its one-kilometre square." and `downloads` is "Downloads give its exact place only to its finder, trusted members, archaeologists and moderators." For `open`, `downloads` is null. The marking form puts `who_sees` alone after "Findings like this start protected." (`features/mark/notices.ts`). The level chooser shows `who_sees` and then `downloads` under the chosen level (`features/finding/LevelChooser.tsx`), and the finding's tools show both after the level it has now (`levelNow` and `levelDownloads` in `features/finding/describe.ts`). The interface reads `downloads` as optional: a server older than the field sends the rule inside `who_sees`, and the page then shows it there. `vocab.SENSITIVITY_NOTICE` is the general sentence `/meta` gives as `sensitivity`.

## A generalised finding

`visible_location(finding, viewer)` is the one place a response's position comes from, through `schemas.findings.location_out`. For a reader who sees the finding exactly it is the anchor, with `obscured: false`, its 10 m `grid_ref` such as `SU 1025 6996`, and `shape_kind`. For anyone else it is a `VisibleLocation` with:

- `lon` and `lat` at the centre of the finding's 1 km square (`SQUARE_DIGITS = 4`);
- `obscured: true`;
- `grid_ref` as the square's spaced reference, `SU 10 69`, and `square` as its compact one, `SU1069`;
- `shape_kind` null, and no outline.

A response rounds the point to 6 decimal places. A protected finding off both the British and Irish grids has no square, and `visible_location` raises `DataIntegrityError` rather than fall back to the exact point. An open finding off the grids is public as it is.

The rest of a generalised finding follows the same rule:

- **Nation.** `visible_nation` gives the square's nation, which is null when the square meets two, in place of the nation of the exact point.
- **The finder's saved view** loses its zoom (`visible_view_state`). Every hidden finding loses it alike, point or shape.
- **Evidence** gives such a reader no record id, source key, reference, photo or saved view, and its title, note and link as the sections on free text say (`schemas/findings.py`, `_evidence_out`).
- **Next steps.** `look_at_new_part` goes only to someone who sees the finding exactly.
- **The shape**, its changes and its suggestions are `visible_shape`'s to give ([Findings, "What each reader is sent"](findings.md#what-each-reader-is-sent)).

The grid is the British National Grid (EPSG:27700), or the Irish Grid (EPSG:29903) for a point on the island of Ireland (`gridref.grid_system`). Digits are truncated, never rounded, so a point on a square's edge lands in one square and stays there.

### Copies of a position

A table that keeps a finding's position to show beside something else, a cache or a tile stores `square_centre(finding)`, the same at every level, never the exact point, even while the finding is open. The position to show is resolved through `visible_location` when it is read. The tables of a finding's own shape changes and suggestions, and an evidence item's saved view, hold exact geometry, and go out only through `visible_shape`, `visible_suggestion` or to readers who see the finding exactly. `activity.location` works this way: it is the centre of the finding's square for every finding, and `activity.relocate` moves it when the finding moves ([Activity](activity.md)). An investigation's `area_squares` is stored with its area (`sensitivity.square_cover`). Scan a square's coverage keeps only how many findings someone marked in a public 1 km square, never which ([Investigations](investigations.md)).

## Queries for a reader who sees only the square

A query on behalf of a signed-out visitor filters and sorts on `location_public`, never on `location`, so narrowing a box or a distance can't find a protected finding's spot.

- **A box.** `visible_match_clause(viewer, area)` matches the position the viewer may see: `location_public` for a signed-out visitor, `location` for a signed-in one. A finding's line or shape matches the box too, only where the viewer sees it exactly, found first through the index on shaped findings (`idx_findings_outline_shaped`). `GET /findings` and the map use it.
- **A title search.** `GET /findings?q=` matches `title` for findings the reader sees exactly and `title_public` for the rest, so a search can't read a hidden position out a figure at a time. `title_public` is the title with its positions hidden, rewritten on every insert and update whatever changed (`refresh_title_public`). A finding nobody saves again keeps the title the rules of its day made, so a release that changes what counts as a position is followed by the backfill, which sets every stored public title again (`backfill_title_public`, run by `python -m fieldclub.services.shapes backfill`; see `infra/README.md`).
- **Suggested records** start from `visible_location` (`records.suggest_for_finding`). For someone who sees only the square, distances run to the square itself, so everything inside it is 0 m away, and ties are broken by distance from its centre. Distances, order and the set returned are the same wherever in the square the finding lies.
- **The search box.** `GET /geo/search` by public id gives the square's centre at zoom 14, `obscured`, and the square as its `bbox` (`search.as_finding`).
- **The review queue** offers only findings the reader sees exactly (`review._answerable`), and measures nearness on `location_public` for a signed-out reader.
- **A record's findings.** `GET /records/{record_id}/findings` lists only findings the reader sees exactly.
- **The activity feed's box** matches `activity.location`, the centre of the square for every finding ([Activity](activity.md)).

## Downloads

Every download of a finding goes through `services/exports.py`: `GET /findings/export`, `GET /findings/{public_id}/export` and `GET /investigations/{public_id}/export`. `export_location` asks `visible_location` as the downloader when `downloads_exact` allows, and as a signed-out visitor otherwise, so the position still comes from the one function that generalises. The same reader is passed to `visible_shape` (with `whole=True`) and `visible_text`, so a download hides in its text what its position hides.

A row carried at its square has the square's reference as `grid_reference`, the square's centre as `easting` and `northing` rounded to whole metres, `position_precision_m` 1000 instead of 10, and no `shape_kind`, `shape_length_m` or `outline`. A download holds at most 5,000 findings (`exports.MAX_EXPORT`), and is sent private.

An investigation's download builds its guard with `download=True` (`investigation_exports.gather`), so it holds back what is written and drawn beside every protected finding the downloader isn't the finder of, unless they are trusted, the downloader's own items included. A view or profile held back is written with no geometry and the words "Near a protected finding, so where it is isn't in this download." (`investigation_exports.WITHHELD`). A download carries no investigation area.

## Positions written in words

`services/text_positions.py` finds positions finer than a 1 km square in free text (`find_positions`, `holds_position`, `redact`). Its module docstring is the full list of forms. In short, a position is:

- **A grid reference** of six figures or more on the British or Irish grid, in any case, spaced or not, with the figure groups split by a hyphen, dot, comma or slash, and the letters naming a real square: `SU 123 456`, `su123456`, `SU 123-456`, `J 338 740`. The figures must split evenly. Four figures name a 1 km square and are left alone.
- **A latitude and longitude** in the British Isles (latitude 49 to 61.5, longitude −14 to 2.5), in either order: decimal degrees with at least two decimal places each, with a point or a decimal comma, perhaps labelled (`lat 51.4286 lon -1.8542`); or degrees and minutes with seconds or decimal minutes.
- **An easting and northing** in metres, labelled or as a pair of six figures and six or seven, unless both are whole kilometres.
- **A three-word address**, after `///`, in a what3words link, or as three dotted words of three letters or more that aren't parts of a web or file address.
- **A plus code**, in full or short.
- **A map link**: coordinates in the forms map sites write them (`mlat=`, Bing's `cp=lat~lon`, a query naming both axes, Google's `!3d…!4d…`, `x=&y=`), and any link into a map site at all, short links included (`maps.app.goo.gl/`, `osm.org/`, `what3words.com/`, `geohash.org/` and the rest of `_MAP_SITES`).

A word with `%` escapes is read decoded as well, up to three rounds, and when the decoded form holds a position the whole word counts. Text is read as a person sees it. NFKC compatibility forms such as full-width figures read as plain ones. A format character, such as a zero-width joiner, is skipped, and so is a code point Unicode sets aside to show as nothing. A mark drawn on a figure or a space is skipped too: an accent, a variation selector, or the keycap a telephone's keyboard draws round a figure. A mark on anything else stays: on a letter it makes another letter. A character that shows as a blank without being a space, a Hangul filler or the Braille pattern with no dots, reads as a space, and a run of spaces counts as one. A word with `%` escapes loses the same characters before it is decoded, so one can't sit inside an escape and stop it. A number beside a pair neither shields it nor takes half of it. In `99.12 51.4286, -1.8542` the first two numbers read as a pair that fails, and in `1.50 51.4286, -1.8542` as one that passes. Either way the search goes on inside the match (`_passing`), so the real pair is read from its own start and hidden whole, and a number that makes a position with each of its neighbours is hidden with both. Every pattern runs in time proportional to the text's length. Spans still point into the text as typed, so `redact` replaces each position with `[position hidden]` (`PLACEHOLDER`) and keeps everything around it.

Hiding one position can uncover another written hard against it: in `SU123456TQ123456` the second reference stands on its own only once the first is replaced. So `redact` reads its own result again, up to four times (`_REDACT_PASSES`), and what it returns never holds a position. A longer run of references jammed together is hidden from the next one to the end of the text. Postcodes, dates, telephone numbers and list entry numbers are left alone. Some ordinary text is caught as the cost of not missing a position, such as `no 123456` or `fish.and.chips`.

### Refused when it is saved

On a finding that isn't open, `findings.check_text_for_level` refuses text holding a position with 422 `position_in_text`, naming each field in `details`:

- creating a finding, for its `title` and `description` (`body.title`, `body.description`);
- editing one, for the fields sent, and for both fields as kept when a change of class raises the level;
- adding evidence whose `url` holds one (`body.url`);
- adding a mention whose address or canonical address holds one (`body.url`, `mentions._check_address_for_level`).

Raising the level through `PUT /findings/{public_id}/sensitivity` doesn't check the text kept: what is in it is hidden on the way out. A suggested title is `<class> in <square>`, which `text_positions` doesn't count as a position. The interface shows a refusal beside the field it names (`features/finding/positionInText.ts`) and leaves what counts to the server. In the edit dialog and the marking form, the first field refused takes focus and comes into view (`EditDialog` in `features/finding/Tools.tsx`, `features/mark/MarkForm.tsx`).

### Hidden when it is read

For anyone who doesn't see a finding exactly, `visible_text` hides the positions in these fields served about it: its title and description, answer notes, comments, evidence titles, notes and organisations, mention titles, author names and notes, and the title and note of an investigation item that holds it. Downloads hide the same fields for the download's reader. Text written while the finding was open and later raised is hidden the same way, and so is text other people wrote. When the finding isn't shown to the reader at all, because it is hidden, withdrawn or gone, `visible_text(None, ...)` hides positions from everyone.

No free-text field of an evidence item is checked for positions when it is saved, apart from its `url`: `add_evidence` checks only that. Its title, note and `organisation` are hidden when read (`_evidence_out` in `schemas/findings.py`).

### Web addresses

A web address someone attached to a finding goes as stored only to people who see the finding exactly (`visible_url`, [Decision 0021](decisions/0021-what-is-written-and-drawn-beside-a-protected-finding-is-generalised-for-each-reader.md)):

| Address | Someone who sees the finding only as its square gets |
|---------|-------------------------------------------------------|
| A mention's `url` and `canonical_url` | The address rebuilt from a video's or a DOI's identifier (`unfurl.IDENTIFIER_PROVIDERS`: YouTube, Vimeo, DOI), or null for anything else. `thumbnail_url` only beside a rebuilt address |
| An evidence link's `url` | Null |
| An investigation reference's `url`, through the position guard | The rebuilt address, or nothing |

A rebuilt address that itself looks like a position, such as a video id `SU123456abc`, isn't given either. Moderators see every position exactly, so their views of reported content carry titles and addresses as stored (`schemas/moderation.py`).

### Notebook notes and markup

An investigation's notes and its items' notes are a small part of Markdown, which the interface renders (`features/investigations/Markdown.tsx`, `notesSyntax.ts`) and the printable report renders on the server (`services/notes_markdown.py`). Markup can join figures into a position the text as typed doesn't hold: `SU 123**456**` reads `SU 123456` once the stars are gone.

- Nothing checks a note's text for positions when it is saved. Notes are judged only when they are read, by the investigation's position guard, and `PositionGuard.text` reads the text as typed, so it finds nothing in `SU 123**456**`.
- The printable report renders each note, and when the rendered words hold a position that the typed text doesn't, it shows the note as typed, as plain escaped text (`notes_markdown.render`).
- The interface's renderer has no such check, and the API doesn't say which notes need it, so the notebook page shows the joined reference to a reader the guard holds findings for.

## The position guard

What is written and drawn in an investigation goes through a `sensitivity.PositionGuard` for the reader, built by `investigations.position_guards` ([Decision 0023](decisions/0023-what-is-drawn-near-a-protected-finding-is-judged-by-distance-and-shown-as-whole-squares.md), Decision 0021). The guard holds the findings the reader doesn't see exactly, or for a download doesn't download exactly, of two kinds:

- **Held.** Every finding the investigation holds or has ever held (`investigation_held_findings`, read with the current items), hidden and withdrawn ones included.
- **Near.** Every such finding within 1.5 km (`NEAR_HIDDEN_M`) of something drawn in the investigation, whichever investigation holds it or none, withdrawn ones included. What is drawn is the area, each saved view's centre and each height profile's line. `hidden_near` finds candidates in SQL with a generous first test of 0.05° (`NEAR_HIDDEN_DEGREES`) against each finding's anchor or its line or area, and `PositionGuard.near` decides in metres, measured to the anchor or anywhere along the shape ([Decision 0030](decisions/0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.md)). A finding a moderator has hidden takes no part in this rule: `hidden_near`, and `near_hidden_clause` for the `bbox` match, leave out any finding with `hidden_at` set (Decision 0032).

While the guard holds one finding or more:

| What | What the reader gets |
|------|----------------------|
| The investigation's title, wherever it is shown, the activity feed included | Its positions hidden (`PositionGuard.text`) |
| Its summary and notes, and every item's title and note | Their positions hidden |
| A reference's citation | Its positions hidden |
| A reference's link | Only a DOI's or a video's address rebuilt from its identifier (`PositionGuard.url`) |
| A saved view whose centre, or a height profile whose line, comes within 1.5 km of a finding the guard holds | The item with `unavailable: near_protected` and no view or profile (`investigations.item_content`) |
| An area within 1.5 km of one | `area_squares`: the whole 1 km squares of the grid under it that its bounding box covers (`square_cover`), so it never cuts a finding's public square. None when the area and a held finding lie on different grids (`PositionGuard.area`) |

`GET /investigations?bbox=` matches an area near such a finding by its `area_squares`, as it is shown (`list_investigations`). An area covering more than 2,000 squares round is shown as the bounding box of its squares' corners (`_COVER_EDGE_MAX`). An open finding's own line or area is shown by its own level, whatever protected findings it passes near (Decision 0030).

Everyone signed in sees every finding exactly on the page, so there the guard holds findings only for a signed-out reader, who can't edit. In a download it holds the protected findings of anyone but their finder and trusted people, the reader's own items included. The guard is worked out when the investigation is read, so items saved earlier, and items saved while a finding was open, are covered.

Apart from the guard, the title and note of a finding item lose their positions for a reader who isn't shown its finding, because a moderator hid it, its finder withdrew it or it is gone (`investigations.item_text`). That reader may be an editor, so `PATCH /investigations/{public_id}/items/{item_id}` refuses a change to either with 409 `item_unavailable`, and the interface offers no edit for an item with `unavailable` set (`features/investigations/Items.tsx`).

## Findings on the map

Findings reach the map through `GET /findings?bbox=&format=geojson&zoom=`, never through tiles, since the answer depends on the reader (Decision 0005). The response is sent `Cache-Control: private, no-cache` with `Vary: Cookie` (`api.deps.private`). Record tiles carry no findings ([Records](records.md)).

The `bbox` matches the position the reader may see, so an obscured finding matches by the centre of its square, and for a reader who sees a finding exactly it matches the finding's shape as well (`visible_match_clause`). A GeoJSON answer holds 500 findings by default and at most 1,000, with `next_cursor` when more matched. Each feature carries the anchor or the square's centre with `obscured`, `square` and `grid_ref`, and `properties.shape` only for a reader who sees the finding exactly ([Findings, "What each reader is sent"](findings.md#what-each-reader-is-sent)).

The frontend widens the box it asks for by 500 m on each side (`HALF_SQUARE_M`), so a square that covers the view is returned even when its centre is off screen. It snaps the box outwards to a thousandth of a degree from zoom 12 in, and to a step twice as coarse for each zoom further out, after wrapping the view's longitudes onto the globe (`snapBbox` in `features/findings/api.ts`). How the map asks, and what it says when an answer is cut short, is in [Map](map.md).

## In the interface

The interface never works out a level's rule for itself. It shows what the API sends, and `obscured` alone decides how a finding is drawn and described:

- **On the map** an obscured finding is the outline of its 1 km square, dashed in the tier colour over a casing, never a marker or a line (`map/findingsData.ts`, `map/overlayLayers.ts`). Obscured findings that share a square and a state are drawn as one square with a count. A tap inside a square opens its finding, or Explore for a square holding several (`features/explore/ExploreLayer.tsx`).
- **On the finding page** the grid reference row reads "Square" with the square spaced as `SU 10 69` (`whereRef` in `features/findings/square.ts`), "Near" gives the place's name without a distance, and the page says "You're seeing the one-kilometre square it is in, not the place itself." followed by the level's `square_sentence`, with "Sign in" where the level's `exact_for` includes members (`features/finding/FindingHead.tsx`). Opening such a finding frames its square at zoom 13.5 (`SQUARE_ZOOM` in `features/finding/mapView.ts`).
- **Elsewhere** the activity feed, the search box, which says "shown as its one-kilometre square", and recent mentions name the square in place of a grid reference.
- **In a notebook** a page shows `GENERALISED_NOTICE` only when an item's own finding is obscured (`features/investigations/describe.ts`), and an item held back reads "It is near a protected finding, so only people who see that finding's exact place can open it."
- **Text** with `[position hidden]` in it is shown as it comes.

## Every route that returns a place

Each route that returns a finding, or anything derived from a finding's position, gets the position through `visible_location` and the rest through the functions below. Paths are under `/api/v1`.

| Route | What it carries | Guarded by |
|-------|-----------------|------------|
| `GET /findings` | Summaries with `location` | `location_out`; the box `visible_match_clause`; `q` against `title_public`; titles `visible_text` |
| `GET /findings?format=geojson` | The map's features | `location_out`, `shape_edits.map_shapes` (exact readers only), `visible_match_clause` |
| `GET /findings/{public_id}` | The page | `visible_location`, `visible_shape`, `visible_text`, `visible_url`, `visible_view_state`, `visible_nation`, `may_see_suggestions` |
| `POST /findings`, `PATCH`, `.../withdraw`, `.../sensitivity`, `.../observation`, `.../observation/reveal`, `.../evidence`, `.../comments`, `POST /evidence/{id}/verify`, the suggestion and keeping writes | The finding or what was written, as the writer may see it | The same as the page; `visible_suggestion` |
| `GET /findings/export`, `GET /findings/{public_id}/export` | Downloads | `downloads_exact` through `exports.export_location`, `visible_shape(whole=True)`, `visible_text` |
| `GET /findings/{public_id}/observations`, `.../comments` | Notes and comments, no position | `visible_text` |
| `GET /findings/{public_id}/mentions`, `GET /mentions/recent` | Mentions, and the recent list's findings | `visible_text`, `visible_url`, `location_out` |
| `GET /findings/{public_id}/suggested-records` | Records near the finding | `visible_location` as the origin |
| `GET /review/next`, `GET /review/tasks` | Cards and tasks with a place | `sees_exact_clause` in `review._answerable`; `location_out`, `visible_view_state` |
| `GET /records/{record_id}/findings` | A record's findings, no position | `sees_exact_clause` |
| `GET /geo/search` | A finding found by public id | `visible_location`, `visible_shape` extent, `visible_text` |
| `GET /investigations`, `GET /investigations/{public_id}`, `PATCH /investigations/{public_id}` | Title, summary, notes, area | `PositionGuard`; the box `near_hidden_clause` |
| `GET /investigations/{public_id}/items` and the item writes | Items, their findings and contents | `PositionGuard`, `item_text`, `item_content`, `location_out` |
| `GET /investigations/{public_id}/export` | Download | `PositionGuard(download=True)`, `exports.export_rows` |
| `GET /users/{handle}`, `.../findings`, `.../contributions`, `.../points` | People's findings and contributions | `ActivityFinding.build`: `location_out`, `visible_text` |
| `GET /activity` | Events and their findings | `location_out`, `visible_text`; an investigation's title through its `PositionGuard`; `shape_extended` only where `sees_exact_clause` holds |
| `GET /notifications` | Notifications and their findings | `location_out`, `visible_text`; an investigation by its public id alone, with no title |
| `GET /events/stream` | Ids and kinds only | `feed.public_event` |
| `GET /media/{media_id}` | A photo | `sees_exact` in `media.may_fetch_media` |
| `GET /mod/reports`, `GET /mod/actions`, `PUT /mod/findings/{public_id}/sensitivity`, the admins' marking routes | Moderation views | Moderators and admins only, who see every place exactly |

`backend/tests/test_routes.py` lists every route the app serves, and fails when one has no row. A row that returns a place names its leak test, which reads it as every kind of reader against every level. A row with no leak test names nothing, and the table doesn't check that its route returns no place. `test_every_leak_test_includes_a_line_finding` checks, through `tests/leak_record.py`, that each named test read a protected line through its route as someone who sees only its square and checked the response. A route that answers only someone signed in, and isn't a download, has no such reader and may prove nothing. `GET /investigations`, `GET /investigations/{public_id}`, `POST /investigations`, `PATCH /investigations/{public_id}`, `GET /mod/reports` and `GET /mod/actions` name no leak test. Of these only the two investigation reads answer someone signed out, and `tests/investigations/test_what_is_written_beside_a_finding.py` reads them as one, outside the table.

## Tests

The rules are tested in `backend/tests/services/test_sensitivity.py` (the viewer table, the square, `location_public` and the trigger, defaults and changes of level), `test_sensitivity_words.py`, `test_text_positions.py` and `test_notes_markdown.py`; routes in `backend/tests/findings/test_leaks.py`, `test_positions_in_text.py`, `test_two_levels.py` and `test_stored_levels.py`. `test_positions_in_text.py` writes a position into every guarded text field and walks every route that returns text about the finding. It also lists every text field of the answers that carry what members type, with how a position in each is kept back, and fails when a field is added without a line. Each area keeps leak tests beside its own tests, such as `tests/investigations/test_what_is_written_beside_a_finding.py`. `frontend/e2e-full/leaks.spec.ts` reads a protected line signed out through the real backend, the map, Explore, downloads, the feed and the search box among them, and searches every response for a place within 200 m of it. How the suites run is in [Testing](testing.md).

## Constraints

- A protected finding's place is one free sign-up away: every signed-in member sees it exactly (Decision 0032). A site that mustn't be shown at all is hidden by a moderator ([Moderation](moderation.md)).
- The square is the only place a signed-out reader is given. A protected finding off both grids can't be generalised and fails closed with `DataIntegrityError`.
- `location_public` is kept right only by the ORM. A Core `UPDATE` of `sensitivity` or `location` leaves it stale, and the trigger catches only part of that.
- `text_positions` reads patterns. A position written in a form it doesn't list, such as words describing a place, isn't hidden, and some ordinary text is hidden as a position. It reads the text as typed, so two things get past it. A line break isn't read as a space: `SU 123` and `456` on two lines aren't hidden. Where a page keeps line breaks, as a description does, they show on two lines. A title is shown on one line, so there a line break shows as a space and the reference reads whole. The interface's title field can't hold a line break, and the API accepts one. Marks a page reads as formatting aren't read either, such as the stars of Markdown in a notebook note (`SU 123**456**`). The printable report prints such a note as plain text (`services/notes_markdown.py`), and the notebook's page shows it joined. What to do about both is a choice in [Interface leftovers](../plans/interface-leftovers.md).
- A view saved in an investigation that holds no protected finding and draws nothing within 1.5 km of one isn't guarded, and an open line drawn to point at someone else's protected finding says where it is (Decision 0030, point 3). Investigation areas drawn along a protected line show a signed-out reader roughly where it runs, to within about 2 km (Decision 0030, point 4).
- Every investigation read, list page and feed page runs one more spatial query, on findings near what was drawn.
- A Core `INSERT` with no level stores `open`, whatever the class: the column's `server_default` is `open`, and only the ORM's `before_insert` listener sets the class default.
- A geometry a client sends, an outline or an investigation's area, is held to limits on its positions and parts, and its structure is checked before shapely sees it, because GEOS can crash the process on a polygon with an empty hole. The limits and the check are in [The API](api.md).

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Levels, the viewer and download rules, the square, the guard | `backend/src/fieldclub/services/sensitivity.py` |
| Positions in free text | `backend/src/fieldclub/services/text_positions.py` |
| The grids and the 1 km square | `backend/src/fieldclub/gridref.py` |
| `location_public`, `title_public` and the class rule on save | `backend/src/fieldclub/models/findings.py`, `models/extras.sql` |
| Refusing positions in text | `backend/src/fieldclub/services/findings.py` (`check_text_for_level`), `services/mentions.py` |
| Downloads | `backend/src/fieldclub/services/exports.py`, `services/investigation_exports.py` |
| The guard's use in investigations | `backend/src/fieldclub/services/investigations.py`, `schemas/investigations.py` |
| Notes rendered for the printable report | `backend/src/fieldclub/services/notes_markdown.py` |
| The level words | `backend/src/fieldclub/vocab.py` (`SENSITIVITY_LEVELS`) |
| Squares, levels and notices in the interface | `frontend/src/map/findingsData.ts`, `map/overlayLayers.ts`, `features/findings/square.ts`, `features/finding/FindingHead.tsx`, `Tools.tsx`, `LevelChooser.tsx`, `features/mark/notices.ts`, `features/investigations/describe.ts` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| A notebook note that joins figures into a grid reference | Markup such as `SU 123**456**` makes a reference the typed text doesn't hold. Nothing checks a note when it is saved, the guard reads the typed text, and the interface's renderer shows the joined reference. Only the printable report falls back to plain text. No test covers the route | [Interface leftovers](../plans/interface-leftovers.md) |
| Routes that name no leak test | `GET`, `POST` and `PATCH` on `/investigations` and `/investigations/{public_id}`, `GET /mod/reports` and `GET /mod/actions` have no `leak_test` in `backend/tests/test_routes.py` | [Interface leftovers](../plans/interface-leftovers.md) |
| The notebook's notice to a square-only reader | `GENERALISED_NOTICE` tells the reader to leave each `[position hidden]` in place when editing, a merge that isn't built, to a reader who can't edit. It shows only when an item's own finding is obscured, not when the guard holds a finding by nearness or past holding | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0021 — What is written and drawn beside a protected finding is generalised for each reader](decisions/0021-what-is-written-and-drawn-beside-a-protected-finding-is-generalised-for-each-reader.md)
- [Decision 0023 — What is drawn near a protected finding is judged by distance and shown as whole squares](decisions/0023-what-is-drawn-near-a-protected-finding-is-judged-by-distance-and-shown-as-whole-squares.md)
- [Decision 0030 — The privacy guard measures to a protected finding's whole shape, and open shapes near one aren't generalised](decisions/0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.md)
- [Decision 0032 — Findings are open or protected, and the restricted level is dropped](decisions/0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.md)
- [Decision 0057 — A finding seen only as its square isn't placed more closely through its records, its title or a distance](decisions/0057-a-finding-seen-only-as-its-square-isn-t-placed-more-closely-through-its-records-its-title-or-a-distance.md) (Proposed)
- [Decision 0060 — A shape from a client is checked for empty and short parts before GEOS sees it](decisions/0060-a-shape-from-a-client-is-checked-for-empty-and-short-parts-before-geos-sees-it.md) (Proposed)
