# Spike — Does a cold terrain tile answer faster without waiting on the bucket

**Status:** Resolved (2026-12-20) — NO; a cold screen took 5.3 to 5.4 s against 5.2 to 5.9 s, because a burst of tiles runs short of processor before it runs short of threads.

## Question

Does a screen of terrain tiles nobody has opened arrive at least a third sooner on Fly when the API answers a tile before caching it, GDAL opens a mirror file by its name alone, and twelve tile threads run in place of four?

## Why this is in question

A first look at the map shows blank terrain for a few seconds. The tiles' `Server-Timing` header, measured on the live site on 2026-12-20, says where a cold tile's time goes:

| Step | Median, one styled tile asked for alone |
|---|---|
| `cache`, the tile's lookup, which misses | 280 ms |
| `elev-cache`, the elevation's lookup, which misses | 264 ms |
| `read`, from the mirror | 680 ms, from 330 to 2,090 |
| `elev-store`, caching the elevation | 106 ms |
| `draw` | 7 ms |
| `encode`, the PNG | 116 ms |
| `store`, caching the PNG | 58 ms |

A screen of 24 cold tiles took 3.7 s. Twelve of them started at once and twelve waited 1.4 to 2.4 s for a tile thread. One machine has four tile threads, so more than one machine answered, and a screen that reaches a single machine would wait longer. So the time is spent waiting on the object store and on a thread, not drawing. Three changes follow from that, and none is proven where it runs:

- answering before caching should take `elev-store` and `store` out of the answer;
- opening by name should shorten `read`, if GDAL's listing of the mirror's folder is part of it. A test against the stand-in store shows GDAL lists the folder when left to itself. How long that takes on Tigris, and how often GDAL asks again, isn't known;
- twelve threads should take the `wait` from a screen of cold tiles. A cold tile waits and doesn't compute, but the machine has two shared cores, so the threads may slow each other's `encode`.

The header stops at the first byte. About 0.25 s before it belongs to no server step, and the body of 250 to 420 kB arrives after it. Neither is in question here.

## Approach

Two previews on Fly, each a `shared-cpu-2x` machine with 2 GB reading the live site's mirror, each caching tiles under its own pull request's prefix. One serves `main`'s code and the other the spike's branch, `tile-cold-path` (pull request 136). A preview takes its Fly settings from `main`, so that branch sets twelve tile threads as the default for the length of the spike.

- **Q1.** Does each change shorten its own step?
  - Step 1: ask each preview for five styled tiles and their height twins, one at a time, at places nobody has opened. Take the previews in turn for each place, so both meet the bucket at the same time of day.
  - Step 2: compare `elev-store` and `store`, then `read`, by median and range.
- **Q2.** Does a cold screen arrive sooner?
  - Step 1: ask each preview for one screen of 24 cold tiles at once, at different places, twice each.
  - Step 2: compare the whole screen's time, the `wait` step, and `encode` for the threads' cost.

Requests go one a second but for the screen, with the project's `User-Agent`. The script is [`compare_terrain_previews.py`](compare_terrain_previews.py), beside this record.

## Decision matrix

| Outcome | Means | Action |
|---|---|---|
| A change doesn't shorten its step | It was the wrong reading of that step | Take that change out before the pull request leaves draft, and say so here |
| The steps shorten but the screen isn't a third sooner | The lookups that miss, the body or the time before the first byte hold it back | Land what shortened its step, and plan the rest from the numbers |
| The steps shorten and the screen is a third sooner | The reading was right | The pull request leaves draft without the spike's default and lands with `fly.toml` setting the threads |

## Findings

Measured on 2026-12-20 between two previews: one serving `main`'s code with four tile threads, the other this spike's with twelve. Times are in milliseconds unless they say seconds.

**One tile at a time, eight places, medians for the styled tile:**

| Step | `main` | Spike |
|---|---|---|
| `cache`, a miss | 264 | 288 |
| `elev-cache`, a miss | 262 | 278 |
| `read` | 431 | 427 |
| `elev-store` | 104 | 0.1 |
| `draw` | 5.6 | 11 |
| `encode` | 124 | 128 |
| `store` | 59 | 0.1 |
| First byte | 1,528 | 1,433 |

- Answering before caching took the two writes out of the answer, about 165 ms of a styled tile and about 70 ms of a height tile.
- Opening by name made no difference to `read`. What did was which preview asked first. The first to read a place took 413 to 1,397 ms, median 618. The second took 206 to 681 ms, median 284, at all eight places, whichever preview it was. So a read's time follows whether the object store has that mirror file's bytes to hand, and GDAL's listing is no part of it once a process has run for a while.
- The two lookups that miss cost a styled tile about 530 ms, more than its read. A lookup that hits mostly takes 20 to 60 ms.

**One screen of 24 cold tiles at once, two screens each:**

| | `main`, four threads | Spike, twelve threads |
|---|---|---|
| The whole screen | 5.9 s and 5.2 s | 5.3 s and 5.4 s |
| Tiles refused `tiles_busy` | 4 of 24, both times | none |
| `wait`, median | 2,221 and 2,159 | 1,633 and 726 |
| `read`, median | 225 and 185 | 1,855 and 904 |
| `draw`, median | 7.7 and 7.2 | 51 and 95 |
| `encode`, median | 125 and 121 | 427 and 570 |
| The same screen again, cached | 1.6 s, with the 4 refused before drawn now | 1.1 s |

- Twelve threads shortened the wait for a thread and lengthened every step that computes by more: `encode` three to four times over, `draw` seven to thirteen. The machine has two shared cores. Reading that as the burst being short of processor is an inference from those steps; nothing measured the processor itself.
- On four threads a tile holds its thread for about a second, and about half of that is the two lookups that miss.
- A preview is one machine, and its four threads and queue of 16 refuse the last 4 of a screen of 24. The live site answered all 24 of the same kind of screen earlier that day, 12 at once, so more than one machine took them.

## Outcome

No. With all three changes a cold screen arrives no sooner. Opening by name does nothing for a read and comes out. Twelve tile threads trade the wait for a thread for slower computing on two shared cores and come out. Answering before caching does what it set out to, for a tile asked for alone, and that is a tenth of its time and none of a screen's. Whether a tenth is worth a pool of threads is for pull request 136, which carried the spike. What holds a cold tile back is the two lookups that miss, the first read of a mirror file, and the processor when a screen asks at once, so a first look is better served by tiles that are already made than by making them faster.
