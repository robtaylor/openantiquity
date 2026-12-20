# Spike — Does a cold terrain tile answer faster without waiting on the bucket

**Status:** Open. Time-box: one day. Stop when the two previews have been measured once each way.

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

Two previews on Fly, each a `shared-cpu-2x` machine with 2 GB reading the live site's mirror, each caching tiles under its own pull request's prefix. One serves `main`'s code and the other this branch. A preview takes its Fly settings from `main`, so the branch sets twelve tile threads as the default for the length of the spike.

- **Q1.** Does each change shorten its own step?
  - Step 1: ask each preview for five styled tiles and their height twins, one at a time, at places nobody has opened. Take the previews in turn for each place, so both meet the bucket at the same time of day.
  - Step 2: compare `elev-store` and `store`, then `read`, by median and range.
- **Q2.** Does a cold screen arrive sooner?
  - Step 1: ask each preview for one screen of 24 cold tiles at once, at different places, twice each.
  - Step 2: compare the whole screen's time, the `wait` step, and `encode` for the threads' cost.

Requests go one a second but for the screen, with the project's `User-Agent`.

## Decision matrix

| Outcome | Means | Action |
|---|---|---|
| A change doesn't shorten its step | It was the wrong reading of that step | Take that change out before the pull request leaves draft, and say so here |
| The steps shorten but the screen isn't a third sooner | The lookups that miss, the body or the time before the first byte hold it back | Land what shortened its step, and plan the rest from the numbers |
| The steps shorten and the screen is a third sooner | The reading was right | The pull request leaves draft without the spike's default and lands with `fly.toml` setting the threads |

## Findings

(Filled in as the spike runs.)

## Outcome

(At resolution.)
