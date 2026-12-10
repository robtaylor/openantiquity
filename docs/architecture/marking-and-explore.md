# Marking and Explore

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

This doc covers three parts of the interface that work on findings: marking a finding, the findings data the interface's features share, and Explore, the list of findings in view. Marking runs from "Mark a finding" to sending the finding. The code is in `frontend/src/features/mark/`, `frontend/src/features/findings/` and `frontend/src/features/explore/`. What a finding is, the routes these call, a finding's path and its curve, changing a shape, suggestions, and drawing and picking findings on the map are in [Findings](findings.md). The gestures and controls of the drawing tool are in [UI.md, "The drawing tool"](../UI.md#the-drawing-tool). Drafts kept signed out and sign-in are in [Accounts](accounts.md), and the map itself is in [The map](map.md).

## Marking a finding in the interface

"Mark a finding" is the primary action at the foot of the map (`MarkButton.tsx`). It opens `/mark` with the drawing tool started and nothing placed, so the map takes taps at once. The marking panel has four addresses, all in `src/features/mark/`:

| Address | Panel | What it holds |
|---|---|---|
| `/mark` | `MarkPanel.tsx` | A new marking |
| `/mark/:draftId` | `MarkPanel.tsx` | A draft kept in this browser, which a sign-in comes back to |
| `/mark/finding/:publicId` | `ChangeShapePanel.tsx` | A change to a saved shape. See [Changing a shape](findings.md#changing-a-shape) |
| `/mark/suggest/:publicId` | `SuggestPanel.tsx` | A suggested change. See [Keeping and suggestions in the interface](findings.md#keeping-and-suggestions-in-the-interface) |

The gestures, the bars, the handles, the midpoint dots, the "How to draw" card and what happens on leaving are set out in [UI.md, "The drawing tool"](../UI.md#the-drawing-tool) ([Decision 0031](decisions/0031-a-point-s-kind-is-switched-by-a-control-or-a-long-press-on-its-handle-and-overlapping-findings-are-picked-by-their-edges.md), [Decision 0034](decisions/0034-the-drawing-guidance-is-a-list-on-the-map-and-a-line-is-bent-by-dots-on-it-not-by-curve-handles.md)). This section covers the code behind them and how a marking is sent.

### The files

- `DrawingTool.tsx` holds the drawing bar and the selected-point bar in the panel, and the status line's words.
- `DrawingGuide.tsx` draws the "How to draw" card on the map, and `guideRows.ts` works out which gestures it lists for the marking as it stands and the device in hand. `SearchOrGuide.tsx` puts the card in the search box's place while the tool is open.
- `PhoneBars.tsx` holds the compact bars that float above the sheet's peek stop on a phone while points are added: one row of icon buttons and one status line. `MarkButton.tsx` shows them in the primary action's place.
- `keepClear.ts` moves the map up by as little as keeps the points already placed clear of the phone's bar, and slides a marking into the part of the map on show (`slideIntoView`).
- `useLeaveOnEscape.ts` makes Escape and the panel's close button stop adding points first, and leave on the next press.
- `TakeOverNotice.tsx` is the notice every panel shows when taking the tool would replace something unsent, with its two choices.

### The mark store

`markStore.ts` holds the one drawing in hand, shared by the panel and the map layer: its path and undo history, the active end, the kind of the next point, the selected point, whether taps add points, and the form's class, period, title and note. `draftId` names a draft being edited and `editing` names a saved shape or a suggestion taken up (`editingKey.ts`). Undo goes back through 100 states (`HISTORY_LIMIT` in `path.ts`). Nothing in the store is kept in the browser's storage. It forgets a saved shape or a kept draft when the person changes, and keeps a marking never kept.

`unsavedInHand` names what would be lost: a new marking, a change to a saved shape, a suggestion that isn't sent, or a draft whose line has changed since it was kept. Every way into the tool asks before it replaces that ([Decision 0042](decisions/0042-nothing-drawn-and-not-sent-is-replaced-or-thrown-away-without-asking.md)). At `/mark` the panel carries on with a new marking in hand when any of it is in view. When the marking is elsewhere, `setAside` is set, the panel offers "Go to it" and "Discard it and start here", and a tap adds nothing until one is chosen. A discarded marking comes back from the toast's "Undo" while nothing new has been placed. `src/features/mark/InHand.test.tsx` sets each kind of drawing against each way into the tool.

`MarkLayer.tsx` draws everything marking puts on the map: the path, its handles (`PathHandles.tsx`) and its midpoint dots (`MidpointDots.tsx`) while the tool is open, an unfinished marking or suggestion dashed while it isn't, each draft as a dashed hollow ring with a "not saved" sign, and findings on their way to the server. It turns off double-click zoom and box zoom while the tool is open, and `ExploreLayer.tsx` stops taking clicks. A path of up to 200 points (`SVG_MAX_POINTS`) is drawn in SVG over the map. A longer one is drawn by the map from the `mark-path` GeoJSON source and its three layers. They are added the first time a long path is drawn, and then stay in the map's style, emptied rather than removed when no long path is drawn (`useSourceData`).

### The form

`MarkForm.tsx` shows the drawing bars, then, once a point is placed:

- **Where**, the 8-figure grid reference of a spot.
- **What does it look like?**, the classes from the API's [`GET /meta`](api.md#the-meta-document) with their pictograms, and the chosen class's hint. A class whose level in `/meta` is above the lowest gets a sentence saying it starts at that level and who will see its exact place, in `/meta`'s words (`sensitivityNotice` in `notices.ts`).
- **A line invited.** A spot whose class is in `LINEAR_CLASSES` (`linear`, `trackway`, `road`) is told the feature runs along the ground, with "Draw it as a line", which carries on from the point. `/meta` doesn't say which classes these are, so the list is the interface's own.
- **Period**, from `/meta`, "not known" (`unknown`) to start with.
- **Title**, up to 120 characters. Its placeholder is the interface's guess at the name the server will give (`suggestTitle` in `describe.ts`), such as "Enclosure in SU 10 69". For a line or shape the guess uses `anchorOf` in `path.ts`, the point half way along or a point inside, and can name another square than the server's anchor does. Until the server has named it, a marking without a title is called by its class (`unsavedName`).
- **Note**, up to 5,000 characters.
- **The finds notice**, which says the map is for earthworks and gives the reporting route of the nation under the first point from `/meta`'s `notices.find_reporting`, with a link to the scheme where it has one.

On a phone the sheet rests at its peek stop while points are added, and opens half-way once drawing stops, with the map moved if need be so the marking stays in sight above it (`useMarkInView`).

### Sending

`composeFinding` in `compose.ts` checks the form before anything is sent: a point placed, every point inside a 1 km square of either grid, a class chosen, and the path within the limits `/meta` serves (`pathProblem`). Each refusal is said beside the part it is about. The body (`createBody` in `findingDrafts.ts`) carries one point as `location`, and two or more as a `path` with no `location`, so the server places the anchor ([Decision 0028](decisions/0028-a-finding-s-shape-is-its-tapped-points-under-one-fixed-curve-within-size-caps-around-an-anchor-that-stays-put.md)). It carries `feature_class`, `period`, `view_state` from the map store (`viewStateFrom` in `describe.ts`), a `description` when there is a note, and a `title` only when one was typed. A title equal to `suggestTitle` for the same marking isn't sent either, so a draft that holds a suggested title as its own sends none.

`useSaveMark.ts` sends it one of two ways.

- **Signed in and through the welcome step**, with no draft open: the marking joins the map and the top of Explore at once (`pending.ts`), and `POST /findings` goes. On success the finding's page opens from the answer, every findings query is asked again, and the pending mark goes once they answer. On a refusal the pending mark goes, the form keeps everything typed, and a toast says why. A shape's or a place's refusal is said beside the drawing or the point too, and a title or note refused for giving a position is said beside that field (`saveProblem`). The toast offers "Try again" only after a failure of the network or the server.
- **Otherwise, and whenever a draft is open**, the finding is kept as a draft of kind `finding` (`findingDrafts`), the address becomes `/mark/:draftId`, and the sign-in sheet opens ([Decision 0002](decisions/0002-accounts-required-to-save.md)). Once the person is ready, the drafts machinery sends it ([Accounts](accounts.md)). A draft taken over at sign-in waits until its maker presses Save ([Decision 0024](decisions/0024-drafts-taken-over-at-sign-in-wait-to-be-sent.md)). When a draft open in the panel is saved, the panel opens the finding it became (`useSavedDrafts`).

Every save carries a `client_ref`: the draft's id, or for a save made at once one reference per marking, renewed after a success, which "Try again" sends again. So a save the server made but whose answer was lost isn't made twice.

A mode that opens marking over itself, such as a scan, sets `useMarkReturn` (`markReturn.ts`). Saving, keeping a draft or closing the panel then goes back to that mode, and the toast offers "Open it" for the finding.

## The findings data the interface shares

`src/features/findings/` holds what the map, Explore, the finding's page and marking share.

- **Requests** (`api.ts`): `fetchFindingsInBox` for the map's GeoJSON, sending the zoom as `shapeZoom` gives it, a whole number from 9 to 22; `fetchFindingsPage` for a page of 30 (`FINDINGS_PAGE_SIZE`); and `createFinding`.
- **The box** (`snapBbox`). The view's longitudes are wrapped onto the globe, the box is widened by 500 m on each side so a square whose centre is just out of view still comes, and it is snapped outwards to a step of a thousandth of a degree from zoom 12 in, doubling for each zoom further out. Small drags then ask for a box already in the cache.
- **Query keys** (`keys.ts`). `findingKeys` puts every key under `["findings"]`: the map's boxes, Explore's pages and each finding's page, whose own keys sit under its detail key (`features/finding/keys.ts`). Invalidating `findingKeys.all` asks again for all of them. When the person changes, the session resets every query whose answer depends on who asks, these among them.
- **Types** (`types.ts`), taken from the generated `api/schema.ts`. The map's GeoJSON is checked at run time (`parseFindingCollection`): a feature that can't be drawn is dropped, `obscured` counts only when it is `true`, and an obscured feature's shape is never kept.
- **Filters** (`filters.ts`). `useFindingFilters` holds the person's choice of steps, states and classes for the map and Explore alike. `effectiveFilters` leaves ruled-out findings out of what is asked for while the map hides them, and `withdrawn` is never offered. The map asks with ruled-out findings included and hides their layer itself (`useEffectiveFilters({forMap: true})`), so its switch acts at once.
- **The map's findings** (`useFindingsInBox.ts`): asked for once the box has held still for 300 ms (`FINDINGS_DEBOUNCE_MS`), used for 30 s, retried once after a failure that may pass, and never asked again of a server without the route.
- **The finding last chosen** (`selection.ts`): `useSelectedFinding` holds its id and the position the viewer may see, and its square when that is obscured, so the map can mark it while its page is open. It is cleared when the person changes. `findingPath` gives `/f/:id`.
- **Squares** (`square.ts`): `squareWords` writes "SU1069" as "SU 10 69".

## Explore

Explore is the panel at `/` (`src/features/explore/ExplorePanel.tsx`). It lists the findings in view, newest first, 30 at a time with "Show more", at every zoom ([Decision 0036](decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md)). `useFindingsList` asks `GET /findings?bbox=` for the same snapped box as the map's markers, after the same 300 ms, with the same filters, so the list and the map agree. The subtitle counts what is listed, "N or more findings in view" while more pages wait.

- **Rows.** Each row (`FindingLink`) shows the class's pictogram, the title, the step and the class. A finding the viewer doesn't see exactly adds "Somewhere in square" and its square. Focusing or hovering a row highlights the finding on the map. Choosing one marks it, as a ring or as its square, and opens `/f/:id`. Other lists of findings use the same row.
- **Your marks.** Findings being saved and the viewer's own finding drafts head the list, so the list shows what the map shows.
- **Filters.** "Filters" opens chips for Step, State and "What it looks like", and "Clear filters" clears them.
- **When there is nothing.** The list says when the filters ask only for ruled-out findings while they are hidden, with "Show them", when nothing matches the filters, when nothing is in view, with "Mark a finding", and when the server has no findings route. When the list fails it offers "Try again", which also asks the map's findings layer again, and the layer's own "Try again" asks the list again.

`ExploreLayer.tsx` makes the map act as the list does. A click opens what `map/findingHits.ts` picks, or opens the chooser. [Findings, "Picking one of overlapping findings"](findings.md#picking-one-of-overlapping-findings) sets out how. A click on an obscured square holding one finding opens it, and one holding several brings Explore there at zoom 14 or closer. The chooser's "Show all in Explore" does the same at zoom 15. A record under the pointer wins over an obscured square. While a finding's page is open, the finding is marked on the map with a ring, or its square drawn bright.

## Constraints

- The tool holds one drawing at a time. A drawing in hand lives only in the page's memory, so a reload or a closed browser loses it. The browser's own "leave this page?" warns of that for a line or shape.
- A path over 200 points is drawn by the map, not in SVG, and handles and midpoint dots are drawn only while 150 or fewer points are in view (UI.md).
- Explore lists 30 findings a page. The map's findings come in one answer of at most 500 for the box, with no next page asked for.
- The interface keeps its own list of the classes that invite a line. `/meta` doesn't send it.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Marking a finding: the panel, the store, the form and sending | `frontend/src/features/mark/MarkPanel.tsx`, `MarkForm.tsx`, `markStore.ts`, `compose.ts`, `useSaveMark.ts`, `findingDrafts.ts` |
| What marking draws on the map | `frontend/src/features/mark/MarkLayer.tsx`, `PathHandles.tsx`, `MidpointDots.tsx` |
| The drawing bars, the guide and the phone's bars | `frontend/src/features/mark/DrawingTool.tsx`, `DrawingGuide.tsx`, `guideRows.ts`, `SearchOrGuide.tsx`, `PhoneBars.tsx`, `keepClear.ts` |
| The findings data the features share | `frontend/src/features/findings/` |
| Explore | `frontend/src/features/explore/ExplorePanel.tsx`, `useFindingsList.ts`, `ExploreLayer.tsx`, `FindingChooser.tsx` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Classes that invite a line | `/meta` doesn't say which classes run along the ground, so the interface keeps its own list (`LINEAR_CLASSES` in `MarkForm.tsx`) | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0002 — Accounts are required to save](decisions/0002-accounts-required-to-save.md)
- [Decision 0024 — Drafts taken over at sign-in wait to be sent](decisions/0024-drafts-taken-over-at-sign-in-wait-to-be-sent.md)
- [Decision 0028 — A finding's shape is its tapped points under one fixed curve, within size caps, around an anchor that stays put](decisions/0028-a-finding-s-shape-is-its-tapped-points-under-one-fixed-curve-within-size-caps-around-an-anchor-that-stays-put.md)
- [Decision 0031 — A point's kind is switched by a control or a long press on its handle, and overlapping findings are picked by their edges](decisions/0031-a-point-s-kind-is-switched-by-a-control-or-a-long-press-on-its-handle-and-overlapping-findings-are-picked-by-their-edges.md)
- [Decision 0034 — The drawing guidance is a list on the map, and a line is bent by dots on it, not by curve handles](decisions/0034-the-drawing-guidance-is-a-list-on-the-map-and-a-line-is-bent-by-dots-on-it-not-by-curve-handles.md)
- [Decision 0036 — The map puts findings first, and record counts are a choice](decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md)
- [Decision 0042 — Nothing drawn and not sent is replaced or thrown away without asking](decisions/0042-nothing-drawn-and-not-sent-is-replaced-or-thrown-away-without-asking.md)
