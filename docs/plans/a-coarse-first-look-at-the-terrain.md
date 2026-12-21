# Plan — A coarse first look at the terrain: tiles made ahead for zooms 7 to 12, shown under the sharp ones

**Status:** Active. The owner approved it on 2026-12-21. The map's coarse layer is built and on a pull request. No tile has been made ahead yet.

## Goal

Wherever the map opens in England, coarse terrain is on the screen within about a second, and the sharp tiles replace it as they are made. This builds [Decision 0063](../architecture/decisions/0063-the-coarse-zooms-of-the-terrain-are-made-ahead-of-time-and-shown-under-the-sharp-tiles.md).

## Prerequisites

- Decision 0063, proposed with this plan.
- The [spike on a cold tile](../architecture/decisions/spikes/does-a-cold-terrain-tile-answer-faster-without-waiting-on-the-bucket.md), resolved on 2026-12-20. Its script, `compare_terrain_previews.py`, measures this plan's results.

## What is known and what isn't

- The map opens at zoom 14 on Avebury with 3D off, so a first look asks for styled tiles and no heights.
- A view's tiles at zoom 12 and below come from the national overview alone. On the live site on 2026-12-21, eight of them nobody had opened took 1.2 to 1.9 s to their first byte, as a sharp tile does, and 0.22 to 0.28 s once cached.
- A tile's address carries a version made from the style's version and both elevation editions. How often it has changed is not known.
- `fieldclub-terrain warm` draws and caches a box of tiles at given zooms and styles. Nothing runs it on a schedule.
- The tile cache deletes a tile 180 days after it was written.
- The hourly jobs app on Fly has no settings for the tile cache's bucket. The web app has.

## Where things stand (2026-12-21)

- WS1: not started.
- WS2: built, on a pull request. Its exit criteria wait for CI, for WS1's tiles and for the owner's look at a preview.
- WS3 to WS5: not started.

## Workstreams

### WS1 — Make the coarse tiles once, by hand, and measure

**Status:** Not started.

Run `fieldclub-terrain warm` over England at zooms 7 to 12 on a machine of the web app's image on Fly, started for the run and gone after it. The opening style and the heights first, then the other five styles. The same run makes the opening view's sharp tiles. `warm` gains what the run shows it needs, such as skipping the heights or a count of tiles already cached.

**Deliverables:**

- the tiles, in the live cache
- the run's numbers in this plan: tiles made, time taken, bytes stored, and what a cold coarse tile takes
- any change to `warm`, with its tests

**Exit criteria:**

- [ ] Twenty coarse tiles at places nobody has opened, across the six styles, answer from the cache on the live site: their `Server-Timing` holds a `cache` step and no `read`.
- [ ] The run's numbers are in this plan.

### WS2 — The coarse layer in the map

**Status:** Built, on a pull request (2026-12-21). It is seen on the live site once WS1 has run.

The build departed from the text below in five ways. A view has no opacity of its own, so the layer follows its view's visibility alone. Only the views this site draws have the layer, told by their tile addresses, since other publishers' raster views would only be asked for more tiles. The layer's tile addresses end `#coarse`, so that a refusal of one of them isn't said to leave the view blank. The layer is shown from zoom 12.5 and not 13, because MapLibre rounds a raster source's zoom and the view asks for its zoom-13 tiles from there. And the layer's source is declared before its view's: MapLibre has at most sixteen image tiles on their way at once, and a desktop screen's sharp tiles alone can fill that, which left the coarse tiles waiting behind them in the browser test.

One thing is left open. Where a sharp tile is given up, the coarse one now stays on screen, and the notice still says those parts are blank. The wording wants a look once WS1's tiles are on the live site.

For each raster view, a second source on the same tile addresses with its highest zoom at 12, and a layer under the view's own, shown from zoom 13. `/meta` already says where the 1 m data starts (`fine_minzoom`). The layer follows its view's opacity and visibility.

**Deliverables:**

- the source and layer in `frontend/src/map/style.ts`, with unit tests
- a browser test in fixture mode: with the sharp tiles held back, the coarse layer's tiles are asked for and painted
- `docs/architecture/terrain.md` and the map's area doc describe the layer

**Exit criteria:**

- [ ] The browser test passes in CI.
- [ ] On the live site, at three places nobody has opened, at zoom 14, coarse terrain is painted within a second of the map's first tile request. Seen in a browser, with the times recorded here.
- [ ] The owner has looked at the change from coarse to sharp on a preview and is content with how it reads.

### WS3 — Keep the coarse tiles made

**Status:** Not started. Waits on WS1's numbers.

Something has to run WS1 again when a tile's version changes, and before 180 days are up. WS1 says how long a run is, which decides between a step of the deploy, a scheduled machine, and a note in the owner's actions to run it by hand.

**Exit criteria:**

- [ ] The way is chosen from WS1's numbers, written into the decision's area doc, and built or scheduled.

### WS4 — What a tile weighs

**Status:** Not started. A look, then a choice for the owner.

A tile is 250 to 420 kB, about 6 MB for a screen with heights, and the body takes as long to arrive as a cached tile takes to answer. Measure on real tiles what each of these saves and costs: a higher PNG compression level, fewer grey levels for the styled tiles, and WebP. The heights have to stay exact.

**Exit criteria:**

- [ ] A table in this plan of size and encode time for each option, on the same twenty tiles, and the owner's choice.

### WS5 — Heights for 3D

**Status:** Not started. A look.

Find out, in a browser against a preview, whether the map's 3D terrain uses a coarser tile of heights it already holds while a finer one loads, and whether a second heights source capped at zoom 12 would give 3D the same first look.

**Exit criteria:**

- [ ] The answer is in this plan, with either a workstream to build it or the reason not to.

## What this plan leaves alone

- The two cache lookups that miss, about 530 ms of a cold tile. Whether the object store can answer a miss as fast as a hit is a question for its documentation, and is not asked here.
- A preview's coarse tiles, which are drawn on demand under its own prefix.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] WS1 and WS2 are live and their exit criteria met.
- [ ] WS3's way of keeping the tiles made is in place.
- [ ] WS4 and WS5 are each answered, and built or dropped.

## References

- `architecture/decisions/0063-the-coarse-zooms-of-the-terrain-are-made-ahead-of-time-and-shown-under-the-sharp-tiles.md` — the choice this builds
- `architecture/decisions/spikes/does-a-cold-terrain-tile-answer-faster-without-waiting-on-the-bucket.md` — where a cold tile's time goes
- `architecture/terrain.md` — how tiles are drawn and cached today
