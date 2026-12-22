# The map

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

The map is the interface's ground floor: one MapLibre map that is always mounted, a second one laid over it while two layers are compared, and everything the person uses to choose what it shows. Its code is `frontend/src/map/` and `frontend/src/features/layers/`. The first holds the store, the style built from the API's [`GET /meta`](api.md#the-meta-document), the panes, compare, 3D, the address, tile health and notices, the status bar and credits, and also the findings overlay's data and hit-testing, which [Findings](findings.md#drawing-findings-on-the-map) describes. The second holds the terrain tools, the terrain notice and the view previews. Neighbours hold the rest: the routes and the shell around the map are [Interface](interface.md); the shape of `layers` in `/meta` is [API](api.md); what the tile, height and coverage routes answer is [Terrain](terrain.md); how findings are drawn and picked is [Findings](findings.md#drawing-findings-on-the-map); the records overlay is [Records](records.md); scan a square is [Investigations](investigations.md). Marker shapes and colours are fixed in [`docs/UI.md`, "Markers"](../UI.md#markers).

## The map is always mounted

The shell renders `MapView` (`map/MapView.tsx`) inside its `<main>` on every route, and panels and modes sit over it as routes. The layer panel is a query parameter, `?panel=layers`, so it opens over any route, and `/?panel=none` is the map with no panel. The route list is in [Interface](interface.md).

`main.tsx` imports `map/maplibreWorker.ts` before any map is made, which tells MapLibre 6 where its bundled worker is with `setWorkerUrl`, and `map/tileProtocol.ts`, which registers the patient tile protocol. Without the first, every map fails with "Worker failed to load".

`MapView` is memoised and wrapped in `MapErrorBoundary`. A render or effect that throws inside the map replaces it with "The map has stopped" and a "Start the map again" button, and the shell stays up. Inside, `MapPanes` renders the main `MapPane` and, while a comparison is on, a second `MapPane` and the `SwipeHandle`.

`MapPane` (`map/MapPane.tsx`) owns one MapLibre instance and its style. It builds the style from `/meta` with `buildStyle`, keeps it in step with the map store through `applyMapState`, records the camera and the area in view, and watches its sources' tiles. Two failures stand in for the map with `MapFailure`:

| Failure | Title | Action |
|---|---|---|
| The browser gives no WebGL context | "The map can't be drawn here" | "Try again", which makes a new map |
| The catalogue can't be turned into a style, or MapLibre refuses it | "The map's layers couldn't be set up" | "Reload the page" |

Once a pane's style has loaded, `MapView` publishes the main map in `useMainMapStore` (`map/mainMap.ts`), and withdraws it before the map is removed. Features that listen to the map or draw on it read it with `useMainMap()`, and check `isMapLive(map)` before touching a map they held across renders, since MapLibre throws from a removed map. A feature adds GeoJSON sources and layers of its own with `addSource` and `addLayer`, and takes its listeners away again. Those that do are the coverage, the height profile, the scan square, investigation areas, a finding's dashed shape, changing a shape, and marking, which adds a `mark-path` source and layers to the main map once a path has more than 200 points (`SVG_MAX_POINTS` in `features/mark/MarkLayer.tsx`). The layers built from the catalogue are `MapPane`'s alone.

`MapPanes` mounts the hooks that draw on both panes: the records (`useRecordsOnMap`), where there's one-metre LIDAR (`useCoverageOnMap`), the height profile (`useProfileOnMap`), investigation areas (`useAreaOnMap`), the scan square and scan coverage (`useScanOnMap`), and the tile address refresh (`useTileRefresh`). The terrain notice's watcher, `useTerrainLoadingOnMap`, is given each pane. Findings are fetched once by `useFindingsOverlay` and handed to both panes.

### What covers the map

The map fills the window, so its middle is under the side panel or the sheet. The shell publishes how much of each edge its chrome covers in `useMapCover` (`map/visibleArea.ts`): the rail and the side panel on a computer, and the search field, the sheet, the status bar and the tab bar on a phone. Anything that means "the middle of what shows" uses it:

- `visibleOffset(cover)` is how far that middle lies from the window's middle, in pixels.
- `visibleCentre(camera, cover)` is the ground there, for the status bar and the profile's cross.
- `uncoveredBounds` is the part of a north-up view that isn't covered.
- `framePoints` and `centreForVisible` point the camera so that places sit in the uncovered part.

The shell's floating controls, the map notices, the drafts bar, the raking light control and the primary action sit in its stage over the map. [Interface](interface.md) says when they are covered.

## The map store and the address

`useMapStore` (`map/store.ts`) holds what the map shows. `initialise(meta, permalink)` runs once `/meta` has arrived, lays the decoded address over the defaults, and throws `MapStateError` if the store is used before it. The fields the address carries are `PermalinkState` (`map/permalink.ts`). The rest are `meta`; `swipe`, the divide's place from 0 to 1, starting at 0.5; `failing` and `retries` by trouble key; `cameraRequest`; and `held`.

| Setting | Default | Limits (`LIMITS`) |
|---|---|---|
| Camera | `/meta`'s `initial_view`, bearing 0, pitch 60 (`TERRAIN_PITCH`) | zoom 0 to 22, pitch 0 to 75 |
| Main view | the view marked `default` in `/meta` | a view the catalogue has |
| Comparison view | none | any other view |
| Sun (`DEFAULT_SUN`) | azimuth 315°, altitude 20° | altitude 15° to 70° |
| Raking relief (`DEFAULT_HILLSHADE_EXAGGERATION`) | 2 | 0.5 to 10 |
| 3D (`DEFAULT_TERRAIN`) | on, exaggeration 1.5 | 0.5 to 5 |
| Overlays (`DEFAULT_VISIBLE`) | street map, records and findings on; scan coverage off; opacity from `default_opacity` or 1 | opacity 0 to 1 |
| Ruled-out findings | off | |
| Record counts when zoomed out | off | |

A first visit with no address opens in 3D, tilted to 60°, which is how the opening view looks after "Tilt into 3D". The opening pitch follows `DEFAULT_TERRAIN`, and is 0 when 3D starts off. A phone opens the same way.

The map itself is created with the zoom and pitch limits, so a link can't ask for a view the map can't show.

### The permalink

`usePermalink` (`map/usePermalink.ts`), mounted by the shell, keeps the URL hash and the store together. A change to the store is written to the hash 250 ms later (`WRITE_DELAY_MS`) with `history.replaceState`, so no history entry is added. A hash edited by hand, or pasted, moves the map. A link inside the app that carries a hash, such as a saved view in an investigation, moves the map to it. Back and forward don't: the hash on an older entry is where the map was when that page was left.

The hash, from `encodePermalink`:

```
#m=14/51.4286/-1.8542/0/0&v=multi_shade&c=eox_sentinel_2016&s=315/20&x=2&t=0/1.5&o=osm:80,records:100,findings:100,coverage:100:h&rc=1&r=1
```

| Key | Holds |
|---|---|
| `m` | zoom/latitude/longitude/bearing/pitch; position to six places, about 10 cm |
| `v` | main view id |
| `c` | comparison view id, absent when not comparing |
| `s` | sun azimuth/altitude in degrees |
| `x` | raking relief, as a vertical exaggeration |
| `t` | 3D on (1) or off (0), then its exaggeration |
| `o` | overlays as `id:opacity-per-cent`, with `:h` when switched off |
| `rc` | present when record counts are drawn zoomed out |
| `r` | present when ruled-out findings are shown |

`decodePermalink` leaves out anything missing or malformed, so a damaged link restores what it can. A link that names a place or a view also fixes the comparison, `r` and `rc`, so one made before a switch existed opens with it off. `mergePermalink` treats 3D the same way: a link that names a place or a view and has no `t` opens flat. `encodePermalink` has always written `t`, so such a link was made by hand, and it opens as it did when 3D started off. When a link turns 3D off and has no `m`, `mergePermalink` levels the map as "Tilt into 3D" does, and `applyPermalink` asks the map to move. `mergePermalink` also drops view and overlay ids the catalogue lacks, and a comparison view equal to the main one. The "Where there's one-metre LIDAR" switch isn't in the hash.

### Other map state

- `usePointerStore` holds the pointer's place for the status bar. A finger isn't a pointer: touch events clear it, and the mouse events a browser makes up within 1 s of a touch (`GHOST_MOUSE_MS`) are ignored.
- `useViewAreaStore` holds the main pane's bounds and zoom, written when it comes to rest and on a resize. Every request for what is in view starts from it.
- `useMapTool` (`map/tool.ts`) names the tool that has taken the map's clicks. While one has, `mapToolActive()` is true and the records and Explore click handlers do nothing.
- `holdOverlay` and `useHoldOverlayWhile` (`map/heldOverlays.ts`) keep an overlay off the map whatever its switch says, and leave the switch and the address alone. The review queue holds the records overlay from the moment it opens until the card is answered ([Decision 0015](decisions/0015-records-are-hidden-during-a-blind-second-look.md)).
- `useHideFindingsWhile` (`map/hiddenFindings.ts`) holds the findings overlay back for a named reason, so nothing about findings is fetched or drawn ([Decision 0008](decisions/0008-second-looks-are-blind.md)).

Three helpers serve features that draw over the map:

- `useMapFrame` (`map/useMapFrame.ts`) is a number that changes at most once an animation frame whenever the map is drawn somewhere new. A component placed over the map with `map.project` reads it, with `lngLatAtClient` and `screenPoint`.
- `map/ground.ts` measures distances along the ground on a sphere of `EARTH_RADIUS_M` (6,371,008.8 m). The server measures a path on the WGS84 ellipsoid (`services/shapes.py`), so the two can differ by a few parts in a thousand.
- `compassPoint` (`map/compass.ts`) names the nearest of eight compass points, for "Light from the north-west".

## The style from the catalogue

Nothing in the frontend builds a tile address. Every one is a `/meta` template, made absolute with the page's origin by `absoluteUrl` and passed through `patientUrl` for this site's own terrain tiles. `buildStyle` (`map/style.ts`) turns the catalogue into a style once for each `/meta` document and origin, and copies it for each pane:

- Each raster view is a source and a layer. Only the pane's own view is visible, and a hidden layer loads no tiles.
- Each of this site's own terrain views has a coarse stand-in under it, a second source and layer ([The coarse stand-in](#the-coarse-stand-in)).
- The elevation is two sources over the same tiles. `dem` declares them as a custom encoding whose heights come out multiplied by `HILLSHADE_DEM_SCALE` (8), for the raking light. `dem-terrain` reads true metres, for 3D.
- Each overlay adds sources and layers by its type, drawn in a fixed order whatever order the catalogue lists them in (`STACKING`): scan coverage, then the street map, then records, then findings. A layer marked `onTop`, such as a place name, goes above them all.
- The street map's glyphs, from the `openmaptiles` overlay, are the style's glyphs.

| Overlay type | Source | Drawn by |
|---|---|---|
| `openmaptiles` | the TileJSON in `/meta` | `map/osmLayers.ts`: thin light lines on a dark casing and haloed names, in OpenMapTiles' schema |
| `records` | the record tiles, as two sources; three GeoJSON sources the records feature fills | `recordsLayers` in `map/overlayLayers.ts`; see [Records](records.md) and [Record counts](#record-counts) |
| `findings` | GeoJSON the pane fills from `GET /findings` | `findingsLayers`; see [Findings](findings.md#drawing-findings-on-the-map) |
| `coverage` | GeoJSON filled from `GET /squares/coverage` | `coverageLayers`; see [Scan coverage](#scan-coverage) |

`dynamicProperties` lists every layout and paint property that follows the store: which view is visible, the sun, the relief, each overlay layer's visibility and its opacity scaled by the overlay's. `buildStyle` bakes them in and `applyMapState` sets them on a live map, so the two can't disagree. An overlay is drawn while `overlayShown` holds: its switch is on, its trouble key isn't marked failing, and it isn't held. A layer with `onlyWith` also waits for that switch, `showRuledOut` or `showRecordCounts`.

Each pane is made with `attributionControl: false`, `crossSourceCollisions: false`, `hash: false` and a 150 ms fade. Credits are drawn from `/meta` instead, as [Credits](#credits) describes. Each source's symbols, such as record counts and the street map's names, are placed among themselves. The style's transition is 0, so sliders and the sun dial take effect at once.

### The coarse stand-in

A terrain tile from the zoom where the one-metre data starts is drawn on the server when first asked for, which takes seconds, and the map was blank until it came. So each of this site's own terrain views has a stand-in under it: the view's own tiles of the zooms below that one, enlarged, which the sharp tiles draw over as they arrive ([Decision 0063](decisions/0063-the-coarse-zooms-of-the-terrain-are-made-ahead-of-time-and-shown-under-the-sharp-tiles.md), point 2).

`coarseZooms` in `map/style.ts` says which views have one. A view has one when it is a raster view whose every tile address starts `/tiles/lidar/`, which is where this site serves the views it draws, and whose zooms lie on both sides of `terrain.fine_minzoom` in `/meta`. Another publisher's view has none, since a stand-in would only ask it for more tiles. Nor has a view that stops below that zoom, which is coarse already, or one that starts at it.

The stand-in's source, `coarse-<view>`, has the view's tile addresses, tile size and bounds, the view's lowest zoom, and `fine_minzoom - 1` as its highest, so past that zoom MapLibre enlarges its tiles. Its layer, of the same name, sits directly under the view's and has no fade, so a coarse tile shows the moment it arrives. The layer is shown from half a zoom below `fine_minzoom` (`CoarseZooms.from`): MapLibre rounds a raster source's zoom, so from there the view already asks for its first slow tiles. Below that the stand-in loads nothing, since it would only ask for the tiles the view is asking for. The view's layer keeps MapLibre's fade, which makes the change to sharp a cross-fade. `dynamicProperties` shows and hides the stand-in with its view. A view has no opacity of its own, so there is none to follow.

The stand-in's source is declared before its view's. MapLibre asks for image tiles source by source in that order and has at most sixteen on their way at once, and a large screen wants more sharp tiles than that. Declared second, the coarse tiles would wait behind them.

Each of the stand-in's addresses ends `#coarse` (`COARSE_MARK`, `coarseTiles`). A fragment is sent to no server and is no part of the browser's cache key, so the tiles are the view's own at those zooms and the server draws nothing more. The mark lets a refusal of a stand-in's tile be told from a refusal of the view's (`isCoarseTile`).

A stand-in that doesn't arrive leaves nothing blank, so it is never marked as failing: `MapPane` doesn't watch its source, and the terrain notice leaves its refusals out ([The terrain notice](#the-terrain-notice)). It is fetched patiently, as the view's tiles are, and "Try again" on the view reloads it with the view.

### Record counts

Records are on by default and drawn from zoom 12 (`RECORD_FEATURES_FROM_ZOOM`, a copy of `FEATURES_FROM_ZOOM` in the backend's `record_tiles.py`, which `/meta` serves as `limits.records.features_from_zoom`). The overlay's own source asks only for tiles from zoom 12 to 14 and overzooms past 14. A second source, `recordsCountsSourceId`, asks for the same tiles only up to zoom 11, and its counts layer is drawn only while "Counts when zoomed out" is on. That switch starts off and the address carries it as `rc=1`. Counts that a busy tile from zoom 12 carries in place of its records come in the overlay's own source, and are drawn whenever records are. While the map is further out than zoom 12 and the switch is off, the records row says "Records are shown from closer in. Zoom in to see them, or turn on counts." ([Decision 0036](decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md)). What the record tiles hold, how counts are made, and what a count or a record looks like are in [Records](records.md).

## Views

The views come from `/meta` in five groups, headed in the layer panel as "Terrain from LIDAR", "Aerial imagery", "Historic maps", "Modern maps" and "Geology" (`VIEW_GROUPS`, `GROUP_LABELS`). A view is a raster of tiles, or `raking`, which the browser draws.

### Raking light

The raking view is a MapLibre `hillshade` layer on the `dem` source with the `basic` method, the one that models the sun's altitude, over a grey background. `rakingBaseGrey(altitude)` picks that grey so level ground comes out mid-grey whatever the sun's height, between about 14.5° and 48.6°. No grey keeps level ground mid-grey below about 14.5°, and the sun's altitude stops at 15° (`LIMITS.sunAltitude`). The relief a person sets is turned into the layer's own setting by `hillshadeExaggerationParam`, which undoes `HILLSHADE_DEM_SCALE` and MapLibre's doubling. It is a true vertical exaggeration where the elevation tiles on screen are zoom 15 or deeper; MapLibre steepens shallower tiles by 2^(0.3 × (15 − tile zoom)).

`RakingControl` (`map/RakingControl.tsx`) floats on the map while either pane shows the raking view: `SunDial`, a title such as "Light from the north-west", "Sun height" (1° steps) and "Relief" (0.5 steps). The dial turns with the map's bearing, so the sun is drawn on the side of the screen the light comes from. Dragging anywhere on it sets the azimuth, and its arrow keys turn it 5°, or 15° with Shift. On a phone the control starts as the dial alone with a button that shows the sliders.

## 3D

"Tilt into 3D", in the layer panel and as a floating button, sets terrain on the `dem-terrain` source. The map opens with it on, as [the map store](#the-map-store-and-the-address) says. `setTerrainEnabled(true)` tilts a map flatter than 20° to 60° (`TERRAIN_PITCH`), and switching off levels it to 0. "Height exaggeration" runs from 0.5 to 5 in 0.25 steps. A pane switches terrain on or off at once, and waits 250 ms (`TERRAIN_SETTLE_MS`) after the slider stops before rebuilding it for a new exaggeration. `applyTerrain` always clears terrain before setting a new one, which releases MapLibre's render-to-texture pool at once.

`CameraControls` (`map/CameraControls.tsx`) adds zoom buttons, a compass that shows while the map is turned and turns it north-up without changing the tilt, and "Back to plan view" while the pitch is 1° or more, which looks straight down, north-up.

## Compare

"Compare two layers" opens a second pane on the right of a divide. `toggleCompare` picks its view with `pickCompareView`: the first view in the catalogue from a group other than the main view's, or any other view. With today's catalogue the main view is a terrain view, and the first view outside that group is the Sentinel-2 picture, "Satellite, 2016" (`eox_sentinel_2016`), since the 1944 to 1950 air photos ahead of it are held back. The divide starts in the middle.

The second pane is the same `MapPane`, clipped with `clip-path: inset(0 0 0 <x>px)`. `syncMaps` (`map/syncMaps.ts`) keeps the two cameras together: moving either moves the other, the follower is given the leader's centre height so the two sit alike over 3D terrain, and the camera is copied once more when the leader comes to rest. A move copied from the other pane isn't recorded in the store.

`SwipeHandle` (`map/SwipeHandle.tsx`) is the divide. It moves within the part of the map the rail and the panel don't cover, and stops 32 px from each edge of it (`SWIPE_MARGIN`). It is a `role="slider"` named "Comparison divide": the arrow keys move it 2% of the width, Shift 10%, and Home and End to its limits. Each side carries its view's title beside the divide, and a label with less than 56 px of room is left out.

In the layer panel, the "Left" and "Right" tabs choose which side the view list changes, and "Swap sides" swaps them. Choosing the other side's view for one side swaps the two.

## The layer panel

`LayerPanel` (`map/LayerPanel.tsx`) is, from the top:

1. The street map overlay's row.
2. "Compare two layers", and while comparing the side tabs and "Swap sides".
3. The views by group, each group in the catalogue's order but with the default view first. The terrain group has a line explaining LIDAR.
4. 3D, with its exaggeration slider.
5. The terrain tools: "Draw a height profile" and "Where there's one-metre LIDAR".
6. "Keep this view", which adds the current view to an investigation ([Investigations](investigations.md)).
7. "Overlays": every other overlay, in the catalogue's order.
8. "Credits for what's showing".

Each view is a card that is one label for its radio, with a preview, the title and the description. Its preview (`features/layers/ViewPreview.tsx`) is one tile of the view's own template at the catalogue's opening spot, at zoom 14 clamped to the view's range (`PREVIEW_ZOOM`), shown at twice its size. `fillTileTemplate` (`features/layers/tiles.ts`) fills the placeholders MapLibre does, and a template it can't fill, or a tile that fails, gives a plain preview. The raking view's preview is a hillshade the browser draws from 128 px of the elevation tile there, with the current sun and relief (`features/layers/hillshade.ts`).

An overlay's row is its switch, with a line saying what it shows where its name doesn't, and while it's on an opacity slider in 5% steps and its credit. The findings row adds the ruled-out switch, the scan coverage row adds its status line, and the records row adds the counts switch and the filters and live sources described in [Records](records.md).

The view that is on, and an overlay that is on, show their `attribution` and their `licence` as a link to `licence_url`, unless the attribution already links the licence by name (`LayerCredit`). Only views and the street map overlay carry a licence.

## Credits

`visibleAttributions` (`map/style.ts`) lists the credits for what is drawn, each once: the views in both panes, the elevation while raking light or 3D uses it, each overlay shown, and while records show the `credit` of each source behind the records on screen. `useAttributions` (`map/attribution.tsx`) adds the credits of live sources whose records are on the map. The status bar shows them joined with " · " as a button that opens the full list, and the layer panel lists them.

Attribution strings may hold HTML. `parseAttribution` keeps only text and links, and `safeHref` lets through only absolute http and https addresses.

## Keeping tile addresses current

Terrain and record tile addresses carry a `?v=` token that changes when the rendering or the data does. `useTileRefresh` (`map/tileRefresh.ts`) reads the page's newer copy of `/meta` (`useNewerMeta`, [API](api.md#reading-meta)), which is asked for again every 30 minutes, and when the window regains focus if the last answer is older than that. `changedTiles` compares each tiled source's addresses with those the panes were built from, and `applyTileChanges` gives a changed source its new ones with `setTiles`, which reloads it without rebuilding the map. A view's coarse stand-in is listed with the view's addresses, marked, so it takes a new token when the view does. A source the fresh catalogue lacks is left alone.

## When a layer doesn't load

Each pane watches its tiled sources with `createTileHealth` (`map/tileErrors.ts`). Each source has a trouble key (`map/trouble.ts`): `overlay:<id>`, `view:<id>`, or `dem` for both elevation sources. The record counts source shares the records overlay's key.

1. Tiles are counted as they arrive and fail. 1.5 s after a failure (`SETTLE_MS`), a source is in trouble when at least half the tiles that answered in the last 10 s failed (`WINDOW_MS`, `FAILED_SHARE`).
2. A source in trouble is loaded again once, 3 s later, unprompted (`RETRY_DELAY_MS`).
3. In trouble again within a minute of that (`RETRY_MEMORY_MS`), it is marked failing in the store.
4. A marked source that loads again is unmarked.

A failing overlay is switched off until someone tries it again. A failing view or elevation stays on. `useTileNotices` (`map/tileNotices.ts`) raises one error toast per problem on screen, with "Try again", which stays until it is dismissed, tried again, or no longer true:

| Trouble | Toast |
|---|---|
| An overlay that is switched on | "The \<title\> layer isn't loading, so it's switched off for now." |
| A view in either pane | "The \<title\> layer isn't loading." |
| The elevation, while raking light or 3D uses it | "The height data isn't loading, so raking light and 3D may be blank." |

The overlay row in the layer panel says "This layer isn't loading right now." with its own "Try again". A failing view or elevation that goes off screen loses its mark. When it went because the views, the overlays or 3D changed, it is also asked for again, so it starts afresh when it comes back. An overlay keeps its mark until someone tries it again. "Try again" calls `retrySource(key)`, which bumps the key's count. The pane then calls `reloadSource` (`map/reloadSource.ts`) for each of its sources: raster and elevation sources with `refreshTiles`; vector sources by dropping their tiles through two members MapLibre doesn't document, `style.tileManagers[id].clearTiles` and `map._update`, falling back to the public calls if those have gone; and a TileJSON source by setting its URL again.

The findings overlay and the scan coverage overlay fetch their own data. A failure of either marks the overlay failing in the same way, with the same notice and "Try again".

Tiles cancelled because the page is being left aren't counted, and MapLibre's errors are printed to the console once per kind.

### Terrain tiles that are put off

The server draws a few terrain tiles at a time and refuses the rest at once with a wait ([Decision 0016](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md)). MapLibre takes such a refusal as a failed tile and never asks again, so this site's own terrain tiles, under `/tiles/lidar/` and `/tiles/dem/`, are fetched through a protocol of their own, `patient+https` (`map/patientTiles.ts`), registered where the app starts (`map/tileProtocol.ts`). `loadPatiently` reads the refusal's code from its error envelope:

- A 429 or 503 with a `Retry-After` is asked for again after that wait, at least 1 s, and each later wait is longer by half the server's wait again, so 1, 1.5, 2 and so on times it, plus up to 400 ms at random. A tile is tried at most 8 times (`MAX_TRIES`) and waited for at most 30 s in all (`MAX_WAIT_MS`). A named wait past what is left gives the tile up at once. Nothing is asked for while the page is hidden.
- `elevation_credentials_missing` and `elevation_supply_refused` say the elevation supply isn't set up (`isSupplyNotSetUp`). Such a tile is answered as an empty tile: it is drawn blank, raises no error and isn't asked for again, and no parent tile stands in for it.
- Anything else fails the tile as MapLibre would have.

Each refusal is told to `onTileRefused` listeners, with the tile's address, the status, its code, the server's `note` or null when it sent none, and whether the tile is being asked for again (`TileRefusal`).

## The terrain notice

`CoverageNotice` (`features/layers/MapNotices.tsx`) speaks while either pane shows a terrain view. It says one thing, the most pressing first:

1. Why a tile of the terrain in view was refused, from `useTerrainLoading`'s `refusals`: the main pane's, or else the comparison pane's (`shownRefusal`). A refusal with a `note` comes before one without, so the comparison pane's is said when the main pane's has no words.
2. "Preparing the terrain here… The first look at a place can take a few seconds." once the main pane's terrain source has been loading for 1.5 s (`PREPARING_AFTER_MS`).
3. "No one-metre LIDAR here. The terrain views have nothing to show in this area yet." where every 5 km square in view has no data, or "Shaded squares have no one-metre LIDAR, so they show nothing, not flat ground." where some haven't.
4. Below `/meta`'s `terrain.fine_minzoom`, "Zoomed out this far, the terrain is a coarse overview. Zoom in for the one-metre detail." when `terrain.overview.built` is true, and otherwise "Zoomed out this far, only places someone has looked at closely are drawn. Zoom in to see the rest."

The words for a refusal (`refusalWords`) are the `note` the tile route sent with it (`terrain/refusals.py`, `TILE_NOTES`), whole and in bold, then "Asking again in a moment." while the tile is asked for again, or "Those parts are blank for now." once it is given up (nothing follows the note of a supply that isn't set up):

| Code | `note` |
|---|---|
| `tiles_busy` | "The terrain server is busy." |
| `rate_limited` | "The map has asked for a lot of terrain at once." |
| `elevation_unavailable` | "Some of the terrain here can't be read just now." |
| `elevation_preparing` | "Preparing the terrain here…" |
| `elevation_fetch_failed` | "Some of the terrain here couldn't be fetched." |
| `elevation_credentials_missing`, `elevation_supply_refused` | "No terrain here yet. This copy of the site can't fetch more, so these parts stay blank." |

A refusal that carries no `note`, because its code has none or the server is older than the notes, says nothing; the tile is still asked for again as the `Retry-After` says. While the notice says the terrain is blank and staying so, and the catalogue's `openmaptiles` overlay is switched off, it offers "Show the streets" (`StreetsOffer`). The terrain is blank and staying so for a tile given up, for a supply that isn't set up, and for a view with no one-metre elevation anywhere in it. With that overlay off, such a view shows only the dark background and any findings or records. The button switches the overlay on, and if focus went with the button it goes to the main pane's map (`MAIN_MAP_CANVAS`). It isn't offered while a tile is being asked for again. The notices let the pointer through, so a drag that starts on one moves the map, and the button takes its own presses. The notice offers no "Try again" of its own. A terrain view that goes on failing gets the view's toast with "Try again", as any layer does, and the notice and the toast can be on screen together. A tile answered blank for a supply that isn't set up raises no error, so it gets no toast.

`useTerrainLoadingOnMap` (`features/layers/terrainLoading.ts`) watches one pane, and `MapView` runs it for the main pane and for the comparison pane while there is one. Only the main pane's watcher says the terrain is being prepared. Each notes a refusal for its own pane when the tile's address starts with that pane's view's template up to its first placeholder (`terrainTilePrefix`) and isn't one the coarse stand-in asked for (`refusalIsOf`). A refusal being asked for again never replaces one given up, and is forgotten once the terrain is in or the pane starts to move. A refusal given up stays said until another view is chosen for that pane, the comparison is closed, or the pane goes idle having drawn a tile of the terrain and had none refused since it was last idle. MapLibre keeps a failed tile that is still in view and doesn't ask for it again, so that happens after a move to ground that draws, or after another attempt at the source that succeeds.

Each map notice, this one and the findings' "Not every finding in view is drawn" ([Findings](findings.md#drawing-findings-on-the-map)), is a `role="status"` region that stays on the page empty, so a screen reader hears the words when they come.

## Where there's one-metre LIDAR

`useCoverageOnMap` (`features/layers/coverage/useCoverageOnMap.ts`) asks `GET /terrain/coverage` for the view pushed out to a quarter-degree grid (`coverageBox`), from zoom 9 (`COVERAGE_MIN_ZOOM`), while a pane shows a terrain view or the switch is on. An answer stays fresh for an hour. `parseCoverage` checks it as it arrives and throws `CoverageError` on a malformed one.

- A pane showing a terrain view shades the 5 km British National Grid squares in view that no coverage tile holds, whatever the switch says (`gapsIn`). A square counts as covered when its middle is inside a tile. A view touching more than 900 squares (`MAX_CELLS`) isn't shaded.
- The switch, "Where there's one-metre LIDAR", outlines each tile of data. It starts off on every page load and isn't in the address.

The shading and outlines are drawn on the terrain, under every overlay. While the switch is on, its line in the layer panel (`CoverageDetail` in `features/layers/TerrainTools.tsx`) says "Zoom in to see the squares." when too far out; "In view:" with the captures, the years flown and how many squares are empty; or "No one-metre LIDAR in view.". When a view on screen is marked failing it adds that the map may be blank where these say there is data. A failed request offers "Try again".

## The height profile

`/profile?line=lng,lat,lng,lat,...` is the height profile (`features/layers/profile/`), opened from "Draw a height profile". The line lives in the address, five decimal places to a coordinate, so a profile can be shared. `parseLine` turns anything that isn't a run of valid pairs into an empty line, and keeps at most the `limits.profile.max_points` of `/meta` (200 on the live site). A server that doesn't give it keeps every point and refuses a line it can't take.

While the panel is open and the layer panel isn't over it, `useProfileOnMap` sets the map tool to `profile`: a click on either pane adds a point, records and findings don't open, double-click zoom is off, and the cursor is a cross. "Add a point at the cross" adds the ground at the middle of the uncovered map, where `ProfileCrosshair` draws a cross. "Remove the last point" and "Start again" edit the line. Opening the layer panel keeps the rest of the address, so the line survives it, and the map's clicks are the map's again until it closes. A profile opened from a link whose line isn't wholly in view is framed once, in the uncovered map, no closer than zoom 17.

`useProfileQuery` sends `POST /terrain/profile` with about one sample a metre, at most `limits.profile.max_samples`, 1,000 on the live site (`sampleCount`), so short lines are read from the 1 m grid. The panel and the map share the one answer. The chart (`ProfileChart.tsx`, `chart.ts`) is hand-drawn SVG. The pointer, a finger, or the arrow keys move a marker along it; Shift moves a tenth of the line, Home and End go to the ends, and Escape clears the marker. `useProfileHover` shares the marker, so the pointer within 14 px of the line on the map moves it too. Under the chart are the length, how often heights were read, the lowest, the highest and the difference.

| Answer | What the panel does |
|---|---|
| Every sample without a height | "There's no height data along this line", pointing to the LIDAR switch |
| 200 points | Says the line has the most points it can take |
| 400 | "That line can't be profiled", with no "Try again" |
| 429 `rate_limited`, 503 `elevation_unavailable`, `elevation_busy` or `elevation_preparing` with a `Retry-After` of at most 30 s | Says why in a sentence and "Asking again in N seconds.", then asks once more after that wait, held while the page is hidden |
| The same with a longer wait, a second refusal, or any other failure but those in the next row | Says why and offers "Try again"; nothing is asked again on its own |
| 503 `elevation_credentials_missing` or `elevation_supply_refused` | "The heights couldn't be loaded", with the refusal's `note` when it has one and no "Try again" |

Where it says why, the panel shows the refusal's `note` when the server sent one, and otherwise the error's `message`, which is written for a developer. The profile route gives a note for every refusal a visitor may meet ([Terrain](terrain.md#refusals)), so only an older server, or a fault of the server's own, leaves the panel the message.

"Copy a link to this profile" copies the address, and the profile can be added to an investigation.

## The status bar

`StatusBar` (`map/StatusBar.tsx`) runs along the foot of the map. It follows the pointer, and with no pointer on the map it uses the middle of the uncovered map (`visibleCentre`). It shows:

- A six-figure grid reference, British or Irish, from `map/gridref.ts`, or "Off the grid". The Helmert shift there is out by up to about 6 m in Great Britain, so it isn't trusted for ten figures. The exact reference from `GET /geo/point` is in the title once the server has answered, and the copy button copies the middle of the map, the server's reference when it has one.
- Latitude and longitude, to five places.
- The ground height from `GET /geo/point`, asked once the position has rested for 400 ms (`POINT_REST_MS`, `usePointDetail`). It is shown as measured, such as "161.4 m", only when `elevation_status` is `ready`. Any other height is the national overview's and shown as approximate, such as "≈161 m", and with no height a dash. The title then gives the reason in the server's words, `elevation_note`. Such a height is a button (`HeightWithReason`) with `aria-expanded`, and pressing it by keyboard, finger or mouse shows the same sentence in a box above the bar, which closes on Escape, a press elsewhere or another press of the height. While the box is closed the sentence is in the page as visually hidden text just after the readout. An answer from a server older than the note, or with no note, is shown as approximate with no sentence. A server without `/geo/point` isn't asked again, and the height is left out.
- The zoom, and the credits.

On a phone the bar keeps the grid reference, its copy button and the credits, and asks the server nothing.

## Scan coverage

The scan coverage overlay (`coverage` in `/meta`) shades the squares people have scanned. What counts as scanned and what `GET /squares/coverage` answers are in [Investigations](investigations.md). `useScanOnMap` (`features/scan/useScanOnMap.ts`) asks `GET /squares/coverage` for the main map's view, pushed out to a 0.02 degree grid, while the overlay is on and the box is at most 2,500 km² (`MAX_COVERAGE_KM2`, a copy of the backend's). A wider view asks nothing, clears the layer, and says "Zoom in to see scan coverage." in the layer panel and in the scan panel, which offers the overlay's switch too (`ScanCoverageStatus`). The squares are drawn under the street map (`STACKING`), filled in `--accent` from 10% for one scan to 25% for ten, with a thin outline, and from zoom 12 carry their count where the map has glyphs (`coverageLayers` in `map/overlayLayers.ts`). A failed request turns the overlay off with the layer panel's notice and "Try again". A result saved, at once or from a draft, asks for coverage again.

## Markers on the map

What a finding's marker and a record's square look like is fixed in [`docs/UI.md`, "Markers"](../UI.md#markers). How findings are drawn is [Findings](findings.md#drawing-findings-on-the-map), and how a tap picks one of several is [Findings](findings.md#picking-one-of-overlapping-findings). The map draws markers from code, with no sprite sheet: the record square is a signed distance field made by `squareSdf` (`map/markerImages.ts`), added to each pane as it loads. `useFindingHighlight` (`map/findingHighlight.ts`) points the findings overlay's highlight layers at one finding. Findings are drawn above records at every zoom ([Decision 0036](decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md)).

## Tests

Unit and component tests sit beside the code in `frontend/src/map/` and `frontend/src/features/layers/`. The browser tests are in `frontend/e2e/`. How they run is in [Testing](testing.md).

| Spec | Covers |
|---|---|
| `layers.spec.ts` | The panel, compare, the profile, 3D, coverage |
| `markers.spec.ts` | Markers, switches, panes kept in step |
| `height.spec.ts` | The readout's height |
| `refusals.spec.ts` | Refused terrain tiles and profiles |
| `resilience.spec.ts` | Failing layers, retries, a refused style |

## Constraints

- Zoom runs from 0 to 22 and pitch from 0 to 75. The terrain stops sharpening at zoom 16.
- The sun's altitude runs from 15° to 70°. Above about 48.6° the raking light drifts lighter than mid-grey.
- Slopes steeper than about 80% shade alike in raking light at tile zoom 15 and deeper, about 43% at tile zoom 12 and 28% at tile zoom 10, the price of `HILLSHADE_DEM_SCALE`.
- A profile has at most the points and samples `/meta`'s `limits.profile` gives. A terrain tile is waited for at most 30 s over 8 tries.
- Terrain coverage is asked for from zoom 9, and its gaps shaded only up to 900 squares in view. Scan coverage is asked for only up to `limits.scan.max_coverage_km2` (2,500 on the live site), and not at all from a server that doesn't give it.
- Vector layers are fetched again after a failure through two members MapLibre doesn't document. If an upgrade removes them, a failing vector layer isn't fetched again.
- The interface holds copies of values the backend owns: record zoom 12, but no words of its own for a terrain or profile refusal.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| The map store, the permalink and the address | `frontend/src/map/store.ts`, `permalink.ts`, `usePermalink.ts` |
| The panes, the style from `/meta`, and the crash and WebGL notices | `frontend/src/map/MapView.tsx`, `MapPane.tsx`, `style.ts`, `MapFailure.tsx` |
| The street map, records, findings and scan coverage overlays' layers | `frontend/src/map/osmLayers.ts`, `overlayLayers.ts` |
| The coarse stand-in under this site's own terrain views | `frontend/src/map/style.ts`, `tileRefresh.ts`, `MapPane.tsx`, `frontend/src/features/layers/terrainLoading.ts` |
| Raking light, 3D and the camera controls | `frontend/src/map/style.ts`, `RakingControl.tsx`, `SunDial.tsx`, `CameraControls.tsx` |
| Compare | `frontend/src/map/syncMaps.ts`, `SwipeHandle.tsx` |
| The layer panel and the view previews | `frontend/src/map/LayerPanel.tsx`, `frontend/src/features/layers/ViewPreview.tsx`, `tiles.ts`, `hillshade.ts` |
| Credits | `frontend/src/map/attribution.tsx`, `style.ts` |
| Tile health, toasts, reloads and the address refresh | `frontend/src/map/tileErrors.ts`, `tileNotices.ts`, `reloadSource.ts`, `tileRefresh.ts` |
| Patient terrain tiles | `frontend/src/map/patientTiles.ts`, `tileProtocol.ts` |
| The terrain notice | `frontend/src/features/layers/terrainLoading.ts`, `MapNotices.tsx` |
| Where there's one-metre LIDAR | `frontend/src/features/layers/coverage/`, `TerrainTools.tsx` |
| The height profile | `frontend/src/features/layers/profile/` |
| The status bar | `frontend/src/map/StatusBar.tsx`, `usePointDetail.ts`, `gridref.ts` |
| Scan coverage on the map | `frontend/src/features/scan/useScanOnMap.ts`, `ScanCoverageStatus.tsx` |

**Planned:**

| Part | Plan |
|---|---|
| A button for jumping to the current location (issue 27) | A "Go to my location" floating icon button in `CameraControls`, in the same column and built from the same `IconButton` as the zoom buttons, so it is as easy to tap on an iPhone. Pressing it asks `navigator.geolocation.getCurrentPosition` once, and moves the camera with `requestCamera`: the reported position, at zoom 15 if the map is further out and the current zoom otherwise, leaving bearing and pitch alone. If the device has no geolocation, or the request is refused, times out or fails, the map stays put and an error toast says why, in British English. No watching of the position, no marker, no new dependency and no API change. The page already allows `geolocation=(self)` in its `Permissions-Policy` header ([API](api.md)), and browsers ask only on a secure page, so a phone needs https. Tests come first in `frontend/src/map/MapView.test.tsx`, with geolocation stubbed: one for the move, one for a refusal. This doc's "Camera controls" paragraph and `docs/UI.md` change with the code. `pnpm e2e` should run, since the button column gains a control. |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Compare's first second view | "Compare two layers" opens on the first view of another group, which with today's catalogue is "Satellite, 2016", not a second terrain view | [Interface leftovers](../plans/interface-leftovers.md) |
| One way to try terrain again | A refused tile's notice has no "Try again" of its own; the view's toast offers it once the layer goes on failing, and both can be on screen at once | [Interface leftovers](../plans/interface-leftovers.md) |
| A height on a phone | The compact status bar shows no height, so a phone has neither the height nor the reason it is approximate | [Interface leftovers](../plans/interface-leftovers.md) |
| Limits from the server | The interface holds a copy of record zoom 12, which `/meta` now serves, until the deploy after | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0008 — Second looks are blind](decisions/0008-second-looks-are-blind.md)
- [Decision 0015 — Records are hidden during a blind second look](decisions/0015-records-are-hidden-during-a-blind-second-look.md)
- [Decision 0016 — Terrain requests never wait for elevation and tiles draw on threads of their own](decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md)
- [Decision 0036 — The map puts findings first, and record counts are a choice](decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md)
- [Decision 0047 — The build contract's choices that no other record explains are kept as one record, a point for each](decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 17
- [Decision 0063 — The coarse zooms of the terrain are made ahead of time and shown under the sharp tiles](decisions/0063-the-coarse-zooms-of-the-terrain-are-made-ahead-of-time-and-shown-under-the-sharp-tiles.md), point 2, the coarse stand-in
