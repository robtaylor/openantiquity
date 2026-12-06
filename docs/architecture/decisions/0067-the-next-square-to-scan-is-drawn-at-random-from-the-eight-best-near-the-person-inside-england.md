# Decision 0067 — The next square to scan is drawn at random from the eight best near the person, inside England

**Status:** Proposed.

**Current architecture:** [Investigations and scanning, "The next square"](../investigations.md#the-next-square).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of "scan a square", which hands people 1 km squares with 1 m elevation that few have looked at, facing people asking at the same place at the same moment and an elevation catalogue whose partial tiles reach the sea, Wales and Scotland, we chose to rank nearby squares by how many people have had them and then by distance, pick at random among the best eight, and hand out only squares whose centre lies inside England's boundary, to spread people out over land there is data for, accepting that a coastal square may still be mostly sea.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `squares.next_square` ranks a pool of up to 40 squares and picks among the best `CHOICES`, 8, and a square needs its 5 km tile in `terrain/catalogue.py` and its centre inside England in `admin_areas`.

"Scan a square" was built on 2026-11-10 (commit `4f4a092`), handing out "a 1 km square with 1 m elevation that few people have had, never one the person has done, spread at random among the best candidates." The same day, commit `36dde2e` found that "The catalogue lists partial tiles at the coast and the borders, so the tile alone handed out squares at sea or in Wales and Scotland. A square now also needs its centre inside England's boundary in admin_areas."

The contract said (line 170 at `d57a830`) that `GET /squares/next` "picks at random among the best eight, so people asking at once are spread out", and "The catalogue lists partial tiles at the coast and the borders, so the tile alone would hand out squares at sea or in Wales and Scotland. Nothing reads the rasters, so a coastal square whose centre is offshore is lost and one whose centre is just inland may be mostly sea."

## Decision

1. The next square was chosen from the squares near the person that they hadn't done, ranked by how many people had had them, skips included, then by distance, and picked at random among the best eight.
2. A square had elevation to scan when the 5 km tile that held it was in the catalogue and its centre was inside England's boundary. Until the boundary was loaded, the tile alone decided and a warning was logged.

## Alternatives considered

- **The catalogue's tile alone deciding**, as first built in `4f4a092` — changed in `36dde2e`, because partial tiles at the coast and the borders handed out squares at sea or in Wales and Scotland.

Why eight, and what else was weighed for spreading people out, wasn't written down.

## Consequences

- Two people asking at the same place at once usually get different squares, and the count spreads them further as results come in.
- No square is handed out whose centre is at sea or outside England.
- A coastal square whose centre is offshore is never handed out, and one whose centre is just inland may be mostly sea, because nothing reads the rasters.

## Walk-back options

- **If coastal squares matter** — test a square's share of land from the rasters or a coastline, instead of its centre.

## Links

- Decision 0057 — scan coverage is left as given.
