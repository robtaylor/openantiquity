# The interface

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

The interface is a single-page app in `frontend/`: React, React Router, TanStack Query for what the server sends and Zustand for state that stays in the browser. This doc covers the app as a whole: how it starts, the shell and its routes, the conventions for links, requests and state that every feature follows, the UI kit in `src/ui/`, the guide, the about page and its notices, and "Report a problem". The API client, its generated types and the parser for what `GET /meta` answers are in [API](api.md). The map itself, `src/map/`, is in [Map](map.md). The interface's rules and design tokens are fixed in [`docs/UI.md`](../UI.md), which this doc links and doesn't repeat.

## Start-up

`index.html` holds one `#root` element, a dark background and the title "OpenAntiquity", and loads `src/main.tsx`. Before React renders anything, `main.tsx`:

1. loads `ui/tokens.css` and `ui/base.css`, then the map's worker and tile protocol, so they are in place before a map is made;
2. calls `captureEmailLinkToken()`, which takes an emailed sign-in link's token out of the address bar before anything else can read it ([Accounts](accounts.md));
3. calls `watchUncaughtErrors(window)`, which keeps uncaught errors for a problem report (see [Report a problem](#report-a-problem));
4. in fixture mode (`VITE_USE_FIXTURES=1`, `pnpm dev:fixtures`) loads a stand-in draft saver for the end-to-end tests.

It then renders `<App />` in `StrictMode`. `App.tsx` makes one `QueryClient`, with `refetchOnWindowFocus: false` as its only default, and wraps the shell in `QueryClientProvider` and `BrowserRouter`.

The shell asks for `/meta` first (`useMeta`, [API](api.md)). While it loads, `BootScreen` shows the brand and a skeleton. When it fails, `BootScreen` shows "The map couldn't start" with the error's message, "Try again" and "Report a problem". Once `/meta` has come, the map store is initialised from it and from the permalink in the address's hash, and `ReadyShell` draws the app.

### Build and development

`vite.config.ts` serves the app on port 5173 in development and 4173 in preview, both with `strictPort`, and proxies `/api` and `/tiles` to `FIELDCLUB_API_URL`, or `http://localhost:8000` when it is unset. The build targets `es2022` and writes no source maps. MapLibre and React each get their own chunk. Unit tests run under Vitest in `jsdom` on `src/**/*.test.{ts,tsx}`, with `src/test/setup.ts`.

`package.json`'s scripts are `dev`, `dev:fixtures`, `build` (type check, then `vite build`), `preview`, `typecheck`, `lint` and `format` (Biome), `test` and `test:watch` (Vitest), `e2e`, `e2e:full` and `shots` (Playwright), and `gen:api`. How the suites run is in [Testing](testing.md).

## The shell

`features/shell/Shell.tsx` is the app's frame. The map is always mounted and every panel is drawn over it. `Shell` provides `ErrorReportContext` with `ReportProblemButton`, so every error state inside offers "Report a problem" (see [The UI kit](#the-ui-kit)).

`ReadyShell` always draws, whatever the route:

- on a preview of a pull request, when `/meta` gives `app.preview_pull_request`, `PreviewBanner` first: a strip fixed across the top of the window, a region named "Test copy". The shell carries `data-preview` and starts below the strip, `--preview-height` down, which is 28 px, or 40 px on a phone where the words take two lines. The live site draws no strip and the shell fills the window;
- a visually hidden `h1` with `/meta`'s `app.name`, and `NotificationAnnouncer`;
- the mode rail on a desktop (`ModeRail.tsx`) or the tab bar on a phone (`TabBar.tsx`);
- in `<main>`: `MapView` and the map layers of Explore, marking, second looks and scanning (`ExploreLayer`, `MarkLayer`, `ReviewLayer`, `ScanLayer`);
- the stage over the map: the search field or the drawing guide in its place (`SearchOrGuide`), the floating buttons (Layers, "Tilt into 3D", the camera controls), the map's notices, the drafts bar, the raking-light control and the primary action, `MarkButton`;
- the status bar;
- the panel for the route, inside `PanelEnvironmentProvider`;
- `AccountLayer`, `LiveEvents` and `ToastViewport`.

### Phone and desktop

The phone layout applies under 720 px wide (`PHONE_MAX_WIDTH` and `PHONE_QUERY` in `ui/tokens.ts`, read by `useIsPhone`). A window 480 px high or less (`SHORT_MAX_HEIGHT`) gets a compact rail that scrolls. The sizes the shell needs in script mirror the CSS tokens in `LAYOUT`: a 56 px rail, a 400 px panel, a 56 px tab bar and a 28 px status bar. `tokens.test.ts` fails when `tokens.ts` and `tokens.css` disagree.

On a phone the panel is a bottom sheet with three stops, `peek`, `half` and `full` (`ui/Sheet.tsx`). A sheet opens at `half`, except Explore and marking, which open at `peek`. The shell keeps the stop with the panel it belongs to, so a different panel starts at its own stop. The floating controls ride above the sheet. A full sheet hides the floating buttons and makes them, the map's notices and the drafts bar `inert`. A full sheet, or one that leaves less than 232 px of map (`MIN_STAGE_ROOM`), also hides the raking-light control, the primary action and the status bar and makes them `inert`, so the keyboard can't reach what is hidden. The shell tells map tools how much of each edge is covered (`useMapCover`), so "the middle of the map" means the middle of what shows.

The sheet's stops, the room left for the stage and every framing of the map take the window's size from `appViewport` (`ui/viewport.ts`), which is the browser's window less a preview's strip, and never read `window.innerHeight` themselves. `useWindowHeight` reads it again once the shell is on screen. The chooser is placed against the browser's window, so it keeps to `window.innerWidth` and `window.innerHeight`. The hover hint reads neither: it is placed at `hint.at`, the pointer's point in the browser window's coordinates. The strip's 40 px on a phone goes by the same media query as `PHONE_QUERY`, so a resize across the breakpoint reads its new height. The shell's `--top-inset` is what its top edge clears: the notch, `env(safe-area-inset-top)`, on the live site, and nothing on a preview, where the strip above takes the notch. The stage, the drawing tool's cross and the lists capped by `100dvh` read it.

### Panels and focus

Every route's page renders `PanelFrame` (`features/shell/PanelFrame.tsx`), which puts its content in the side panel on a desktop and the sheet on a phone. Its close button goes to the bare map, `/?panel=none` (`BARE_MAP_PATH`), unless the page gives its own `onClose`. `usePanelEnvironment` gives a page the layout, the sheet's height and stop, and the shell's focus rules. It throws when a panel is rendered outside the shell.

A route with an id in it, such as `/f/:id`, keeps its page component across a move to another id, and React would keep the state below it too. So each page draws what belongs to one thing under a `key` of that thing's id: `FindingPage` (`/f/:id`), `NotebookBody` (`/i/:id`), `RecordBody` (`/r/:id`), `ProfilePage` (`/u/:handle`) and the admin's `Removal` (`/mod/markings/:publicId`). A move to another one already in the cache, as Back and Forward make, then draws it afresh: an open dialog or form closes, and what was typed in it goes, rather than being saved to the other. Anything else a page holds in its own state goes too, such as the tab a person's page is on. What should outlive a page, such as a finding draft or a second look's answer, is kept in a store or in the browser's storage, not in a page's state. The member lookup keys `PersonCard` by the handle for the same reason. Marking, changing a shape and suggesting a change keep their work in `useMarkStore`, which names the finding or draft it belongs to.

A panel that opens takes keyboard focus on its title, and closing one hands focus back to the control that opened it, or to the map's canvas when that control has gone. Two cases leave focus alone: a panel already on screen when the page loads, and a page showing again only because the layer panel over it closed, where focus stays on the Layers button.

### The layer panel and arrivals

The layer panel is a query parameter, `?panel=layers`, so it opens over any route and the address still says what is on screen. While it is open it replaces the route's panel. Closing it goes back to the page it was opened over, with the rest of the query kept, or to the bare map when it was opened from there. `searchWithPanel` in `navigation.ts` sets or removes the parameter.

Closing the layer panel mounts the page under it again. What a page does once on arriving, such as moving the map to a record, is remembered by address in `features/shell/arrival.ts`: `firstArrival(pathname, what)` is true once per visit to an address, and the shell calls `leftFor` whenever the path changes and `beginVisits` as it starts.

### Modes and reference pages

`navigation.ts` lists the modes in rail order in `MODES`: Explore (`/`), Second look (`/review`), Scan a square (`/scan`), Help wanted (`/help`), Investigations (`/investigations`), Activity (`/activity`) and Account (`/account`). Each mode also owns some path prefixes, so the rail marks it active there: Explore owns `/f/`, `/r/`, `/records`, `/elsewhere` and `/profile`, Investigations owns `/i/`, Activity owns `/mentions`, and Account owns `/u/` and `/mod` (`isModeActive`).

`REFERENCE` holds the guide and the about page. On a desktop they sit at the foot of the rail, then the link to the source code, then Account, which carries the unread notification count. On a phone the tab bar shows the first four modes (`TAB_BAR_MODES`) and "More", whose menu holds the other modes, the guide, the about page and the source link. "More" carries the unread count while Account is inside it, and Escape closes the menu and gives focus back to its button.

The source link shows GitHub's mark (`ui/GitHubMark.tsx`), opens the address `sourceUrl` gives (`features/problem/repository.ts`) in another tab, and tells a screen reader so ("Source code on GitHub (opens in a new tab)"). `sourceUrl` reads `/meta`'s `app.source_url`, as given and not normalised, since a preview adds `/pull/N` to it, and falls back to `SOURCE_URL` when the server is older than the field or sends something `safeHref` refuses ([Decision 0026](decisions/0026-the-code-is-published-under-the-agpl-version-3.md)). The about page's link to the source and a preview's link to its pull request use the same address. The link to the issues stays on `SOURCE_URL`.

## Routes

Every route is a `<Route>` in `Shell.tsx`. A path held in a constant is named here by its value.

| Path | Page | Feature folder | Covered in |
|---|---|---|---|
| `/` | Explore, the findings in view (`ExplorePanel`) | `explore` | [Marking and Explore](marking-and-explore.md) |
| `/?panel=none` | The bare map, no panel | `shell` | This doc |
| `?panel=layers`, over any path | The layer panel (`map/LayerPanel`) | `map/` | [Map](map.md) |
| `/mark`, `/mark/:draftId` | Marking a finding, or a finding draft (`MarkPanel`, route `/mark/:draftId?`) | `mark` | [Marking and Explore](marking-and-explore.md) |
| `/mark/finding/:publicId` | Changing a finding's shape (`ChangeShapePanel`) | `mark` | [Findings](findings.md) |
| `/mark/suggest/:publicId` | Suggesting a change to it (`SuggestPanel`) | `mark` | [Findings](findings.md) |
| `/f/:id` | A finding (`FindingPanel`) | `finding` | [Evidence and discussion](evidence-and-discussion.md) |
| `/review` | Second looks (`ReviewPanel`) | `review` | [Confidence](confidence.md) |
| `/help` | Help wanted (`HelpPanel`) | `help` | [Confidence](confidence.md) |
| `/help/:kind` | One kind of help wanted (`HelpKindPanel`) | `help` | [Confidence](confidence.md) |
| `/scan` | Scan a square (`ScanPanel`) | `scan` | [Investigations](investigations.md) |
| `/activity` | The activity feed (`ActivityPanel`) | `activity` | [Activity](activity.md) |
| `/mentions` | The recent mentions across the map (`RecentMentionsPanel`) | `mentions` | [Evidence and discussion](evidence-and-discussion.md) |
| `/account` | The signed-in person's own details (`AccountPage`) | `account` | [Accounts](accounts.md) |
| `/signin/email` | Where an emailed sign-in link lands (`EmailLinkPage`) | `account` | [Accounts](accounts.md) |
| `/u/:handle` | A person's profile (`people/ProfilePanel`) | `people` | [Accounts](accounts.md) |
| `/mod/:section?` | Moderation (`ModerationPanel`) | `moderation` | [Moderation](moderation.md) |
| `/mod/markings/:publicId` | An admin's removal of an orphaned marking (`RemoveMarkingPanel`) | `moderation` | [Findings](findings.md) |
| `/r/:id` | A record (`RecordPage`) | `records` | [Records](records.md) |
| `/records` | Record search (`RecordSearchPanel`) | `records` | [Records](records.md) |
| `/elsewhere` | Opening the place in another service (`OpenElsewherePanel`) | `records` | [Records](records.md) |
| `/profile` | A height profile (`layers/profile/ProfilePanel`) | `layers` | [Map](map.md), with the heights in [Terrain](terrain.md) |
| `/investigations` | The list of investigations (`InvestigationsPanel`) | `investigations` | [Investigations](investigations.md) |
| `/i/:id` | An investigation (`InvestigationPage`) | `investigations` | [Investigations](investigations.md) |
| `/guide` | The guide (`GuidePanel`) | `guide` | This doc |
| `/about` | The about page (`AboutPanel`) | `about` | This doc |
| `/about/:notice` | A notice: `terms`, `privacy`, `reporting` or `takedown` (`NoticePanel`) | `about` | This doc |
| `/_ui` | The component gallery, in development builds only (`ui/Gallery.tsx`) | `ui/` | This doc |
| any other | "Page not found" (`NotFoundPanel`) | `features/placeholders.tsx` | This doc |

`features/placeholders.tsx` holds what every page shares: `APP_NAME` ("OpenAntiquity"), `useDocumentTitle`, which sets the window title to "*title* · OpenAntiquity" while a page shows, `BackToMap`, and `NotFoundPanel`, which says "There's nothing at this address" and offers "Back to the map". An unknown notice at `/about/:notice` is answered with the same panel.

`PAGE_PATTERNS` in `features/problem/report.ts` lists every route's pattern, and `report.test.ts` reads `Shell.tsx`'s source and fails when the two lists differ. A new route has to be added there too.

## Links drawn from data

Every link drawn from data goes through `safeHref` in `map/safeHref.ts`, which keeps an absolute `http` or `https` address and refuses anything else, or `safeLinkHref`, which also keeps a path on this site, or `mentionHref` for a mention ([Evidence and discussion](evidence-and-discussion.md)). A refused address is drawn as words: `OutLink` (`features/about/OutLink.tsx`) and `Attribution` show the text with no link. `src/test/linkSinks.test.ts` reads the app's source and fails on an `href` taken straight from a field named `url`, `homepage`, `licenceUrl`, `licence_url`, `canonical_url` or `href`. Its allow-list names the two parsers that check their links as they parse (`Markdown.tsx`, `attribution.tsx`) and the two report addresses built here from a fixed origin. `map/safeHref.ts` has no JSX, so the browser tests' configuration (`tsconfig.node.json`) can type-check a module that imports it, such as `features/problem/repository.ts`.

A link that leaves the site opens in another tab with `rel="noopener noreferrer"`, and says so to a screen reader in words. `OutLink` adds an icon as well.

People are shown by their name and initials on a colour of their own (`ui/Avatar.tsx`), never a picture ([Decision 0020](decisions/0020-sign-in-providers-pictures-are-not-shown.md)). Nothing the interface loads may come from a host the backend's `Content-Security-Policy` doesn't name ([API](api.md)). `pnpm e2e:full` serves the built interface with that policy and fails a test on any violation.

## Requests and state

### Query keys

Every request for server data goes through TanStack Query, with the client in [API](api.md). Each feature keeps its query keys in one object, `<feature>Keys`, in its `keys.ts`, or in its `api.ts` for records, search and the account. Most objects have an `all` key that every other key in it starts with, so invalidating `<feature>Keys.all` refreshes them all. `findingPageKeys`, `mentionKeys`, `searchKeys` and `accountKeys` have no `all`. A finding page's own keys and `mentionKeys.forFinding` sit under `findingKeys.detail(id)`, and `scanKeys.ownFindings` sits under `findingKeys.all`. The map keeps one key of its own in `src/map/`, `["geo", "point", …]`. The newer copy of `/meta` is under `["meta", "newer"]` (`newerMetaQuery` in `src/api/useMeta.ts`).

| Object | Head | File |
|---|---|---|
| `findingKeys` | `"findings"` | `features/findings/keys.ts` |
| `findingPageKeys` | under `findingKeys.detail(id)` | `features/finding/keys.ts` |
| `mentionKeys` | `"mentions"`, and under a finding's detail for its own | `features/mentions/keys.ts` |
| `investigationKeys` | `"investigations"` | `features/investigations/keys.ts` |
| `recordKeys` | `"records"` | `features/records/api.ts` |
| `terrainKeys` | `"terrain"` | `features/layers/keys.ts` |
| `activityKeys` | `"activity"` | `features/activity/keys.ts` |
| `notificationKeys` | `"notifications"` | `features/notifications/keys.ts` |
| `scanKeys` | `"squares"` | `features/scan/keys.ts` |
| `searchKeys` | `"search"` | `features/search/api.ts` |
| `peopleKeys` | `"people"` | `features/people/keys.ts` |
| `reviewKeys` | `"review"` | `features/review/keys.ts` |
| `helpKeys` | `"help"` | `features/help/keys.ts` |
| `moderationKeys` | `"moderation"` | `features/moderation/keys.ts` |
| `accountKeys` | `"auth"` | `features/account/api.ts` |
| `META_QUERY_KEY` | `"meta"` | `api/useMeta.ts` |

A finding page's keys sit under `["findings", "detail", id]`, so a save that invalidates `findingKeys.all` refreshes the map, the Explore list and any open page with all its parts.

What the server sends depends on who asks ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)). When the signed-in person changes, `features/account/session.ts` resets every query except those whose answer is the same for everyone: every key that starts with `"meta"`, and those that start with `["auth", "me"]` or `["auth", "handle-suggestion"]` (`viewerIndependent`). A feature that keeps something one viewer was allowed to see outside the query cache forgets it in a listener given to `onPersonChanged`. A new query key whose answer doesn't depend on the viewer is still reset unless it is added to `viewerIndependent`.

### Retries

The client's only default is `refetchOnWindowFocus: false`, so a query left alone keeps TanStack Query's own retries. About half the queries set `retry` to try once more only when `isTransient(error)` holds, that is no answer or a status of 500 or more (`api/client.ts`), and others set `retry: false`.

### State that stays in the browser

State the server doesn't hold lives in Zustand stores made with `create`, one or more in each feature that needs them, such as `useMarkStore` (`features/mark/markStore.ts`) and `useReviewStore`. The map's own state is `useMapStore` in `map/store.ts` ([Map](map.md)). The shell's own state is the address: the route, the `panel` parameter and the permalink in the hash.

### Dates

A date shown as a day is the day in Britain, whatever the reader's own time zone. `dayText` in `ui/dates.ts` formats it in `en-GB` in `Europe/London` (`BRITISH_TIME`), and every day on a page goes through it: `formatDate` in `features/finding/describe.ts` for a finding's page, its byline, evidence, comments, timeline, shape changes, suggestions and keeping, mention cards, a person's page, the photo queue, the moderation screens and `whenWords` in `features/activity/time.ts` for anything over a week old; `dateText` in `features/investigations/describe.ts` for an investigation's start, its items and the list's "changed"; and a record's "copied" and "changed" dates (`ingested_at`, `source_updated_at`) on its page. `JOINED` in `features/people/describe.ts` gives the month a person joined in the same zone.

A source that gives a date with no time is stored as midnight UTC: `he_turning_the_plough_2.record_date` does this for `source_updated_at`. Midnight UTC falls on the same day in Britain in summer and in winter, so the day shown is the day the source wrote. A time between midnight and one in the morning in British Summer Time shows as the British day, not the UTC one.

The printable report and the downloads of an investigation follow the same rule (`british_day` and `day_text` in `services/investigation_exports.py`, [Investigations](investigations.md)).

Exact times with the hour, `FULL` in `features/activity/time.ts` and `DUE` in `features/moderation/describe.ts`, are in the browser's own zone.

## The UI kit

`src/ui/` holds the shared components that [`docs/UI.md`](../UI.md) under "Components" requires, and the helpers they use. Features build on these and don't make their own.

- **Components.** `Button`, `IconButton`, `Chip` and `ChipGroup`, `Panel` and `Sheet`, `Tabs` and `TabPanel`, `Field`, `Slider`, `Switch`, `Meter`, `TierBadge`, `Avatar`, `Toast` with `ToastViewport`, `Dialog`, `Chooser`, `EmptyState`, `Skeleton`, `FeatureIcon` (`featureIcons.tsx`) and `GitHubMark`.
- **Tokens.** `tokens.css` is the source of truth for colours and sizes. `tokens.ts` copies what script needs, `COLOURS`, `TIER_COLOURS`, `STATE_COLOURS`, `LAYOUT` and the phone and short queries, chiefly for the MapLibre style. `tierColour` and `tierVar` fall back to the `spotted` colour for a tier the build doesn't know, and `stateVar` gives `null` for a state with no colour.
- **Helpers.** `toast()` in `toastStore.ts` shows a toast from anywhere. `copyText` and `copyWithToast` in `clipboard.ts`, `listWords`, `useDismiss`, `useFocusLater`, `useRovingFocus`, `useDebounced`, `prefersReducedMotion` and `scrollBehaviour` in `motion.ts`, and `clamp` and the angle helpers in `math.ts`.
- **Error states.** `EmptyState` with `tone="error"` is an alert, and after its own action it renders whatever component `ErrorReportContext` (`errorReport.ts`) holds. The shell sets it to `ReportProblemButton`. Outside the shell, in the gallery and in tests of `ui/` alone, nothing is offered.
- **Dialogs.** `Dialog` is the native `<dialog>`. It puts focus on its title, keeps Tab inside, closes on Escape, and gives focus back where it came from, also when it is taken out of the page while open.

The gallery, `ui/Gallery.tsx`, shows every component fed from the live `/meta` at `/_ui`, and is left out of production builds. `ui/ui.test.tsx` tests the kit.

## The guide

The guide, at `/guide`, is `features/guide/GuidePanel.tsx`. It has four sections, each reached from a list of jumps at the top that scrolls to the section and puts focus on its heading:

1. **The views.** A card for each view in `/meta`'s `layers.views` whose `group` is `lidar` (`viewNotesFor` in `places.ts`). A view with an entry in `VIEW_NOTES` gets its two sentences, and a picture when the entry has one. Every view OpenAntiquity draws has a picture. The two hillshades other publishers serve, `ea_hillshade` and `nls_hillshade`, have sentences taken from what `docs/sources/` records of each and no picture. A view with no entry gets `/meta`'s description and no picture. Every card has "Show *view* on the map". The view pictures show the same piece of Fyfield Down, and the raking-light one Silbury Hill.
2. **Real or not?** `PAIRS` in `places.ts`: a real earthwork beside the thing most often mistaken for it, with "Telling them apart". Each example names the heritage records that say what it is, with a link to the entry through `safeHref`. Examples no record names are marked `judgement`, and their cards say it is the guide's own judgement. Two of those, the pipeline and the stripes left where two LIDAR strips meet, have no picture, and their cards say why (`noPicture`). One pair is two kinds of earthwork: an example with a feature class in place of an explanation is tagged as an earthwork. A picture whose contrast was stretched says so on its card.
3. **How a finding climbs.** The ladder from `/meta`'s tiers and states, with the weight of each role's answer from `ladder.weights` and each step's rule in the numbers of `/meta`'s `ladder` (`features/guide/ladder.ts`). A share is written as a fraction only when it is one exactly, and otherwise as a percentage (`shareWords`). Two shares in one sentence are written alike (`shareRangeWords`). A count under ten is a word (`smallCountWords`), and a margin of two is "twice" (`timesWords`). A step or state `ladder.ts` has no words for gets its description alone. The ladder itself is in [Confidence](confidence.md).
4. **On the ground.** What to do and not do on a visit, then each nation's rules from `notices.field_visit`, with a link to its scheme from `notices.find_reporting`, and the extra line for members aged 16 or 17 when the minimum age allows them. Nation names are made from their ids (`nations.ts`).

The pictures are 480 × 300 WebP files in `features/guide/pictures/`, made from OpenAntiquity's own terrain tiles. Their `README.md` says where each place is, which view and zoom it uses, and which record names it.

"Show … on the map" calls `showPlace` (`features/guide/showPlace.ts`). On a phone it first drops the sheet to `peek`. Once the stage has settled, it turns off every overlay of type `records`, `findings` or `coverage`, which would sit on the feature the card describes, says in a toast which were hidden and how to turn them back on, and moves the map to the place in that view, flat and facing north, with `seeViewAt`. The button's words name the example, so its accessible name is what it shows.

## The about page and the notices

The about page, at `/about`, is `features/about/AboutPanel.tsx`. It says what OpenAntiquity is and what its name means, links to the guide, and has these sections:

- **Who runs it.** Volunteers, how to reach them (`ReachUs`), and that it is free and non-commercial.
- **How sites are protected.** `/meta`'s `notices.sensitivity`.
- **Who can join.** The minimum age, from `auth.age_bands` (`minimumAge` in `facts.ts`), and why there are no private messages.
- **The rules.** Links to the four notices.
- **Where the data comes from.** The contribution licence, then the credits.
- **The code.** The AGPL, with links to the source and the list of known problems on GitHub, each in another tab.
- **When something goes wrong.** "Report a problem".

The page ends with the version and the first seven characters of `app.commit` (`shortCommit`).

### The credits

`Credits.tsx` lists every source the API names, grouped and searchable, from `creditGroups` in `creditList.ts`:

- **Map layers.** The views, the elevation model and the overlays, one credit per attribution and licence. Layers that share one are named together. Two credits that would carry the same name say which is the map and which is drawn over the terrain.
- **The record sources** in `/meta`'s `sources`, one group per category in the order of `/meta`'s `record_categories`.
- **Looked up from your browser.** The services from `GET /context/live-sources`, asked for separately so the rest shows at once, with its own loading line and its own "Try again".

The search matches every word typed against a credit's name, publisher, licence and credit line, or against a group's title. Groups start closed, and are open while a search is typed. Live sources are described in [Records](records.md).

### The notices

The notices are pages at `/about/:notice`, written in `features/about/notices.tsx` from what the code stores and does: `terms` (contributor terms), `privacy`, `reporting` and `takedown`. Each opens with `DraftBanner`, which says the words haven't been settled yet, and ends with links to the others and to the about page. The terms and the privacy notice open with five lines "In short", with the detail in closed sections below. The minimum age and the age bands come from `auth.age_bands`, the sign-in providers named are the enabled ones in `auth.providers`, and the licence is `app.contribution_licence`, linked to `app.contribution_licence_url` by `Licence`. The privacy notice says where an emailed problem report goes when `app.report_email` is set, and nothing about email when it isn't. `Licence` is also used by the welcome sheet and the account page ([Accounts](accounts.md)).

A link to `/about#terms`, which is `/meta`'s default `terms.url` (`FIELDCLUB_TERMS_URL`), or to any notice by its id in the hash, is replaced by that notice's own page (`useNoticeFromHash`).

The about page and the notices tell people to write to `app.contact`. An address starting `https://` opens in another tab through `OutLink`, and anything else is a `mailto:` link. While `app.contact` is empty they say to use "Report a problem" or to open an issue on GitHub, and add that an issue is public. The about page points to its own button below, and the notices link to the about page. They promise no address.

## Report a problem

"Report a problem" builds the text of a report in the browser and lets the person send it as a GitHub issue, by email, or by copying it. Nothing is stored or sent by OpenAntiquity. The dialog's look and words are fixed in [`docs/UI.md`](../UI.md) under "Reporting a problem". A report never carries a place finer than a one-kilometre square ([Decision 0037](decisions/0037-a-problem-report-is-public-so-it-carries-no-place-finer-than-a-one-kilometre-square.md)).

### Kept failures

`api/failures.ts` keeps the last ten failures of the page in memory (`MAX_KEPT`), the oldest dropped first, and sends nothing.

- **A failed request.** `apiFetch` and `apiUpload` keep every failure except an aborted request and, for `apiFetch`, a status the caller names in `expected`. Each is `{kind: "request", at, method, path, status, code, requestId}`. `at` is an ISO time in UTC. `path` is the backend's template for the path, such as `/findings/{public_id}/comments`, from `api/paths.ts`, which `pnpm gen:api` writes from the OpenAPI schema, with no query string (`pathPattern`). A path no template fits keeps only the API's own words and writes every other segment as `{…}`. `status` is 0 when no answer came. `requestId` is the server's `X-Request-ID`, from the error body or the header.
- **What isn't kept.** `fetchMe` passes `expected: [401]`, so a signed-out visit doesn't fill the slots. A 404, 405 or 501 that `isEndpointMissing` lets a page pass over quietly is kept.
- **An uncaught error.** `watchUncaughtErrors` keeps each uncaught error and unhandled rejection as `{kind: "error", at, message}`. A rejection with an `ApiError` is left to the client. The message has anything between double quotes, every word holding a figure or a slash, and anything shaped like a public id written as `#`. Every `@` is removed, its white space is run into single spaces, and it is cut to 200 characters (`MESSAGE_MAX`).

No body, header or stack trace is kept.

### The form

`features/problem/ReportProblem.tsx` is the button and the dialog. `EmptyState` offers the button after an error's own action, the boot screen's error included, and the about page has it under "When something goes wrong". The button reads the page from the router, or from the address bar outside one, `/meta` from the map store and the session from the query cache, so it works before the map has started.

Everything is gathered once, when the form opens, so moving the map or going to another page under the open form changes nothing. `report.ts` builds the text (`reportText`):

- the version and commit;
- the page as its route pattern, never its address (`pagePattern`, from `PAGE_PATTERNS`), or "another page";
- phone or desktop, the browser's name and major version (`browserName`), and the window's size;
- the main and comparison views, the overlays switched on and 3D, or "not started";
- signed in, not, or not known;
- where the map was, only when the person ticks for it;
- the kept failures. An error's message is written as a code span with its backticks taken out.

The title is the first line of what the person wrote, cut to 70 characters, or "A problem on *page*".

### Where the map was

A report never holds coordinates. When the person ticks "Add where the map is looking", it adds the one-kilometre grid square the map was centred on and the zoom as a whole number, such as `SK 23 88 at zoom 16` (`positionOf`). The option is offered only on the pages `offersPosition` lists: `/`, `/help`, `/help/:kind`, `/activity`, `/account`, `/u/:handle`, `/signin/email`, `/r/:id`, `/records`, `/elsewhere`, `/profile`, `/mentions`, `/investigations`, `/guide`, `/about` and `/about/:notice`. None shows a finding, a draft or an investigation of its own. Every other page, a page added later and "another page" included, never offers it, to anyone. Nor is it offered before the map has started, or where the centre is on neither national grid.

### Sending it

- **"Open a GitHub issue"** links in another tab to the repository's new-issue form (`NEW_ISSUE_URL`) with `title` and `body`. The address is kept under 6,000 characters (`ADDRESS_MAX`) by cutting the body by characters and ending it with `CUT_NOTE` (`githubIssueUrl`). Pressing a cut one also copies the whole text, and a note in the form says to paste it over what the issue holds.
- **"Email it"** is a `mailto:` link to `app.report_email`, shown only when that is set. The address is encoded but for its `@`, so it can't add a recipient or a header, and the body is cut and copied the same way (`emailUrl`). The setting is `FIELDCLUB_REPORT_EMAIL`. The backend refuses one that isn't a single address with a dot in its domain, or that holds white space, `?`, `&`, `%`, `,`, `;`, `<` or `>` (`_EMAIL` in `config.py`).
- **"Copy the details"** copies the text and says so in a status line, or says how to copy it by hand when the browser refuses.

### Tests

`features/problem/privacy.test.tsx` builds the report through the real form beside a protected finding, with failures kept that name its id and place and the map pointed at it. It does this as a member who sees it exactly, on its page, a second look, a change of its shape, a suggested change to it, an admin's removal of its marking and an investigation holding it, and as a signed-out visitor on its page and on that investigation. It searches every route out, the text shown, copied, and in the issue's and the email's addresses, for the ids, the finding's grid references at six, eight and ten figures, its coordinates to two places and any number with three decimal places. On `/` with the map centred on it and the box ticked, the text holds its four-figure square and nothing finer. `report.test.ts` tests the text, the cutting and the list of pages, and `ReportProblem.test.tsx` the dialog.

## Feature folders

The table of every folder under `frontend/src/features/`, with the area doc that covers each, is in [Layout and conventions](layout-and-conventions.md). This doc covers `about`, `guide`, `problem` and `shell`. `features/placeholders.tsx` sits beside them and is covered here, under [Routes](#routes).

## Tests

Unit tests sit beside the code: `features/shell/Shell.test.tsx`, `panelFocus.test.tsx`, `phoneLayout.test.tsx`, `arrival.test.ts` and `sourceLink.test.tsx` for the shell, the tests in `features/about/`, `features/guide/` and `features/problem/`, `ui/ui.test.tsx` and `ui/tokens.test.ts`, `api/failures.test.ts`, and `src/test/linkSinks.test.ts`. The browser tests for this area are `e2e/smoke.spec.ts` (the shell, every mode's panel, the phone's tab bar, sheet and "More"), `e2e/reference.spec.ts` and `e2e/about.spec.ts` (the guide, the about page and the notices), `e2e/report.spec.ts` (copying a report too long for the address) and `e2e/accessibility.spec.ts` (focus, landmarks and keyboard reach, the report form's included). How they run is in [Testing](testing.md).

## Constraints

- The phone layout starts under 720 px wide. The compact rail starts at 480 px high or less.
- A new route has to be added to `PAGE_PATTERNS` in `features/problem/report.ts`, or `report.test.ts` fails. It offers a report the map's square only once it is added to `offersPosition`'s list too.
- A query whose answer doesn't depend on the viewer is still reset when the person changes, unless it is named in `viewerIndependent` in `features/account/session.ts`.
- An `href` taken from data must go through `safeHref`, `safeLinkHref` or `mentionHref`, or `linkSinks.test.ts` fails.
- A page that shows one thing by an id in its route draws it under a `key` of that id, so nothing begun on one is kept for another.
- At most ten failures are kept for a report, each error message at most 200 characters. A report's address is under 6,000 characters, and its description under 2,000.
- A fork that runs its own copy sets `FIELDCLUB_SOURCE_URL`. The issues link and the source link's words ("on GitHub") are still the interface's own.
- The notices are drafts, and each says so at its top (`DraftBanner`).

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Start-up and the query client | `frontend/src/main.tsx`, `App.tsx` |
| The shell, routes, panels, focus, modes and the layer parameter | `frontend/src/features/shell/` |
| The page title and "Page not found" | `frontend/src/features/placeholders.tsx` |
| The UI kit and tokens | `frontend/src/ui/` |
| Safe links | `frontend/src/map/safeHref.ts`, `src/test/linkSinks.test.ts` |
| The guide | `frontend/src/features/guide/` |
| The about page, credits and notices | `frontend/src/features/about/` |
| Kept failures | `frontend/src/api/failures.ts` |
| "Report a problem" | `frontend/src/features/problem/` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| The notices | Their words are drafts, not yet settled with legal advice | [Owner actions](../plans/owner-actions.md), WS16 |

## Decisions behind this

- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0020 — Sign-in providers' pictures are not shown](decisions/0020-sign-in-providers-pictures-are-not-shown.md)
- [Decision 0026 — The code is published under the AGPL version 3](decisions/0026-the-code-is-published-under-the-agpl-version-3.md)
- [Decision 0037 — A problem report is public, so it carries no place finer than a one-kilometre square](decisions/0037-a-problem-report-is-public-so-it-carries-no-place-finer-than-a-one-kilometre-square.md)
- [Decision 0047 — The build contract's choices that no other record explains are kept as one record, a point for each](decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 38
