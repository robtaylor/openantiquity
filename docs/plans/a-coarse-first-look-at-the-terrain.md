# Plan — A coarse first look at the terrain: tiles made ahead for zooms 7 to 12, shown under the sharp ones

**Status:** Active. The owner approved it on 2026-12-21. The coarse tiles for England are made, in all six styles, and the map's coarse layer is live. On the live site a coarse tile often waits behind the sharp ones being drawn, and WS6, proposed, is about that. Keeping the tiles made, their weight and the heights for 3D are not started.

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

- WS1: done. A run on Fly made the tiles on 2026-12-21, and twenty of them answered from the cache on the live site.
- WS2: on `main` and live, as pull request 143. Its browser test passes in CI. Its one-second criterion is not met: four of six coarse tiles measured on the live site arrived after 1.6 to 4.0 s.
- WS3 to WS5: not started.
- WS6: proposed, for the wait WS2's measurement found. It waits for the owner's word.

## Workstreams

### WS1 — Make the coarse tiles once, by hand, and measure

**Status:** Done on 2026-12-21. Both exit criteria are met.

The run was one machine on Fly in the web app's organisation, of the web app's image, with four dedicated cores and 8 GB, started by hand for the run and removed when it ended. It ran `warm` three times with eight tiles in hand at once, and nothing failed:

| Step | Tiles | Time |
|---|---|---|
| England at zooms 7 to 12, the opening style and the heights | 14,893 map tiles, each a picture and a height tile | about 40 min |
| The opening view at zooms 13 to 16, the opening style | 277 map tiles | 38 s |
| England at zooms 7 to 12, the other five styles | 14,893 map tiles, five pictures each | 1 h 04 min |

That is about 89,000 pictures and 15,000 height tiles. The bytes stored were not read from the store. The twenty tiles of the first exit criterion weighed 73 to 417 kB, 173 kB on average, which puts the pictures at something like 15 GB. A coarse tile nobody had made took 0.7 to 1.5 s on the live site before the run. `warm` needed no change.

Run `fieldclub-terrain warm` over England at zooms 7 to 12 on a machine of the web app's image on Fly, started for the run and gone after it. The opening style and the heights first, then the other five styles. The same run makes the opening view's sharp tiles. `warm` gains what the run shows it needs, such as skipping the heights or a count of tiles already cached.

**Deliverables:**

- the tiles, in the live cache
- the run's numbers in this plan: tiles made, time taken, bytes stored, and what a cold coarse tile takes
- any change to `warm`, with its tests

**Exit criteria:**

- [x] Twenty coarse tiles at places nobody has opened, across the six styles, answer from the cache on the live site: their `Server-Timing` holds a `cache` step and no `draw`. Met on 2026-12-21. All twenty held `wait`, `select`, `cache` and `other` and nothing else. The first byte came after 0.23 to 0.39 s for sixteen of them, and after 0.56, 0.93 and 1.14 s for the rest. The criterion said no `read` when it was written. A coarse tile has no `read` step either way, and `draw` is what a tile made on demand shows.
- [x] The run's numbers are in this plan. Met on 2026-12-21, in the table above.

### WS2 — The coarse layer in the map

**Status:** On `main` and live since 2026-12-21, as pull request 143. Its second exit criterion is not met: on the live site a coarse tile often waits behind the sharp ones being drawn, and WS6 is about that.

The build departed from the text below in five ways. A view has no opacity of its own, so the layer follows its view's visibility alone. Only the views this site draws have the layer, told by their tile addresses, since other publishers' raster views would only be asked for more tiles. The layer's tile addresses end `#coarse`, so that a refusal of one of them isn't said to leave the view blank. The layer is shown from zoom 12.5 and not 13, because MapLibre rounds a raster source's zoom and the view asks for its zoom-13 tiles from there. And the layer's source is declared before its view's: MapLibre has at most sixteen image tiles on their way at once, and a desktop screen's sharp tiles alone can fill that, which left the coarse tiles waiting behind them in the browser test.

One thing is left open. Where a sharp tile is given up, the coarse one now stays on screen, and the notice still says those parts are blank. The wording wants a look once WS1's tiles are on the live site.

For each raster view, a second source on the same tile addresses with its highest zoom at 12, and a layer under the view's own, shown from zoom 13. `/meta` already says where the 1 m data starts (`fine_minzoom`). The layer follows its view's opacity and visibility.

**Deliverables:**

- the source and layer in `frontend/src/map/style.ts`, with unit tests
- a browser test in fixture mode: with the sharp tiles held back, the coarse layer's tiles are asked for and painted
- `docs/architecture/terrain.md` and the map's area doc describe the layer

**Exit criteria:**

- [x] The browser test passes in CI. Met on 2026-12-21, on pull request 143, at both screen sizes.
- [ ] On the live site, at three places nobody has opened, at zoom 14, coarse terrain is painted within a second of the map's first tile request. Seen in a browser, with the times recorded here. Not met on 2026-12-21. In Chrome on the laptop, at three such places, the six coarse tiles asked for had arrived 0.18, 0.84, 1.59, 2.61, 3.98 and 3.98 s after the first tile request, and the last sharp tile after 2.8 to 5.1 s. Every one was read from the cache, in 59 to 374 ms. The four late ones had waited 1.1 to 3.1 s for a thread first.
- [ ] The owner has looked at the change from coarse to sharp on a preview and is content with how it reads. The owner looked on the live site on 2026-12-21 and found it much faster. How the change from coarse to sharp reads has not been asked.

### WS3 — Keep the coarse tiles made

**Status:** Not started. WS1's numbers are in.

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

### WS6 — A tile already made doesn't wait behind one being drawn

**Status:** Proposed on 2026-12-21. It waits for the owner's word.

A machine draws at most four tiles at once, and every tile request takes one of those four threads before the cache is looked in. A screen of sharp tiles nobody has opened holds each thread for a second or more, so a coarse tile that takes 59 to 374 ms to read waits behind them: 1.1 to 3.1 s at four of the six measured for WS2.

Two ways, the first the smaller:

- tiles below `fine_minzoom` get a few threads of their own. Those are the tiles WS1 makes and WS3 keeps made, so they are nearly always a read
- every tile's look in the cache runs on threads of its own, and only a tile that isn't there takes a drawing thread. A sharp tile opened before gains too. It changes more of the drawing path

**Deliverables:**

- the change, with tests that a made tile is answered while every drawing thread is held
- its times before it lands, measured on a preview as the cold path's were
- `docs/architecture/terrain.md` says which threads a tile takes

**Exit criteria:**

- [ ] WS2's second exit criterion is met on the live site.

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
