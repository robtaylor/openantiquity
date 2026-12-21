# Decision 0063 — The coarse zooms of the terrain are made ahead of time and shown under the sharp tiles

**Status:** Proposed.

**Current architecture:** [Terrain](../terrain.md).

**TL;DR.** In the context of a map whose terrain tiles are drawn when first asked for, facing a first look that stays blank for seconds wherever nobody has looked before, we chose to make every tile of zooms 7 to 12 ahead of time and to show them under the sharp tiles until those arrive, accepting a second layer in the map, a warming run to keep, and up to about a megabyte more to download on a screen.

## Context

Today every terrain tile is drawn when it is first asked for and kept in the tile cache for 180 days, under a key that carries the elevation's edition and the style's version ([Decision 0049](0049-terrain-tiles-are-rendered-from-raw-elevation-and-the-map-opens-on-multi-direction-shade.md), point 2). Zooms 7 to 12 are drawn from the national overview's 8 m file, and zooms 13 to 16 from the 1 m mirror. The map opens at zoom 14.

A tile nobody has opened took 1.2 to 2.4 s to its first byte on Fly, and a screen of them over 5 s. A cached screen took 1.1 s. The [spike on a cold tile](spikes/does-a-cold-terrain-tile-answer-faster-without-waiting-on-the-bucket.md) tried three ways to make a cold tile faster and none made a screen arrive sooner: the time goes on two cache lookups that miss, the first read of a mirror file, and the processor when a screen asks at once.

England's 5,877 mirror tiles cover about 147,000 square kilometres. At zooms 13 to 16 that is about 1.4 million map tiles for each of six styles and the heights, some 3 TB at the 250 to 420 kB a tile weighs. At zooms 7 to 12 it is about 6,000 tiles a kind, 40,000 in all, on the order of 12 GB.

The owner asked for a first look that isn't blank, by a coarse layer under the sharp one with the coarse zooms made ahead.

## Decision

1. Every tile of zooms 7 to 12 over England was to be made ahead of time, for each served style and for the heights, the opening style first. Zooms 13 to 16 stayed drawn on demand.
2. From zoom 13 up, the map was to show under each raster view the same view's tiles of zoom 12, enlarged, until the sharp tile over them arrived. They are the tiles the view already shows at zoom 12, at the same addresses, so the server gained no route and no new kind of tile.
3. The same run was to make the opening view's own sharp tiles.
4. The tiles were to be made by the terrain's own `warm` command on a machine with the web app's settings, which hold the tile cache's bucket. They were not to be made by asking the site for them.
5. The run was to be repeated when a tile's version changes and before the cache's 180 days are up.

## Alternatives considered

- **Make every zoom ahead of time** — rejected because it is about 3 TB and weeks of a machine's time, made again whenever a style's version changes, for tiles most of which nobody will open.
- **Make a cold tile faster** — rejected because the spike measured it: answering before caching, opening a mirror file by name and more tile threads left a cold screen no sooner.
- **The coarse layer without making its tiles ahead** — rejected as the whole answer because the first visitor to each coarse tile would still wait for it. It is what the map does wherever the warming run hasn't reached, and it is the fallback if the run is dropped.
- **Warm by asking the site for each tile** — rejected because the site limits how many tiles one address may ask for, and the tiles would be drawn on the two shared cores that are serving visitors.
- **Warm from the hourly jobs app** — rejected because that app has no settings for the tile cache's bucket, and giving it a key to that bucket is a new grant for no gain over a machine that already has one.
- **A larger machine** — rejected because it costs every month, and the lookups that miss and the first read of a mirror file don't shorten with more cores.

## Consequences

- Wherever in England the map opens, coarse terrain is there in the time of a cached tile, and the sharp tiles replace it as they are made.
- A screen at zoom 13 or more asks for one to four coarse tiles besides its own, up to about a megabyte more to download.
- 3D terrain's heights are not helped by this: the heights' source is separate, and whether the map can show coarse heights first is not known.
- There is a warming run to keep: a tile's version changes with a style or a new national overview, and the cache drops a tile 180 days after it was written.
- A preview keeps its tiles under its own prefix, so its coarse tiles are drawn on demand.
- The tiles made ahead are on the order of 12 GB in the cache's bucket, pence a month.

## Walk-back options

- **If the coarse layer reads as a flaw, not a help** — remove the layer from the map. The tiles made ahead cost nothing to leave and expire by themselves.
- **If the warming run proves a burden** — stop running it. The coarse layer then fills in as people look, as every tile does today.

## Links

- `spikes/does-a-cold-terrain-tile-answer-faster-without-waiting-on-the-bucket.md` — what a cold tile's time is spent on
- Decision 0049 — tiles are rendered on demand from raw elevation
- Decision 0016 — tiles draw on threads of their own
