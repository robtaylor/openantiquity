# Plan — Atlas of known Roman roads: a roads layer, roads as grouped entities and findings linked to them

**Status:** Proposed.

## Goal

The map shows the Roman roads of Britain and Ireland as a layer of their own, drawn so that a vague route looks vague. A road is one thing that many findings can be linked to, by a link someone makes. This is issue 30. [Decision 0065](../architecture/decisions/0065-roman-roads-are-grouped-by-name-into-roads-that-findings-link-to-explicitly-drawn-by-certainty-with-a-corridor.md) holds the choices.

The owner settled these on the issue: show uncertainty and give poorly known roads a corridor, treat a road as a grouped entity, link explicitly and not by proximity, group by `name` to start with, keep this plan to Itiner-e, and put road-centred findings and new data sources in issues of their own.

## Prerequisites

- The owner approves Decision 0065 and this plan.
- Nothing new is fetched. The roads are already stored by the `aarhus-itinere-roman-roads` source ([Records](../architecture/records.md)), with its licence and credit in its `sources` row.

## What exists (2026-12-20)

- **The segments.** `ItinerERoads` stores about 1,460 segments wholly in Britain and Ireland as records of category `monument`. Each has `name`, a summary starting "Conjectured line." or "Hypothetical line.", and `raw` with `segmentCertainty`, `type`, `lowerDate` and `upperDate`. A segment without a name is called "Roman road segment" and its number. The lines often sit off the agger that LIDAR shows.
- **How they are drawn.** The records overlay draws an outline only from zoom 15 (`OUTLINE_MINZOOM`), in the colour of the category, with nothing for certainty ([Records](../architecture/records.md#the-records-on-the-map)). The filters switch a source off, not roads on alone.
- **How a finding links them.** Evidence of kind `record_link` points at one record, so a finding links a segment. `GET /records/{id}/findings` lists the findings linked to it ([Records](../architecture/records.md#a-record-and-its-findings)).
- **No grouping.** Nothing ties segments of one road together, and no road has an identifier.
- **Privacy.** Roads are open data and need no generalising ([Decision 0030](../architecture/decisions/0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.md)). Whatever shows a road's findings applies each viewer's sensitivity rules.

## Design

Proposed. Nothing here is built.

### Roads

A `roads` table holds one row for each road: `source_key`, `name`, the key the pair makes, the segment count, the union of its segments' lines and a certainty summary. A `road_segments` table says which record is a segment of which road. A rebuild after each ingest of the source (the way `record_tiles.refresh_counts` runs) groups the source's records by `raw` name, upserts roads by key so ids survive, and deletes a road that has no segment left. Both tables are derived.

A segment with the stand-in name makes a road of one. The first spike counts how many names group more than one segment and how many roads would split or merge wrongly, since the name is the only key.

### The roads layer

A new overlay type `roads` joins `records`, `findings` and `coverage` in the catalogue (`layers.py`), so `/meta`, `style.ts`, the layer panel and the permalink gain it. The permalink's `o` key carries it like any overlay.

- **Tiles.** `GET /tiles/roads/{z}/{x}/{y}.mvt` serves one layer of segments with `road_id`, `name`, `certainty` and `record_id`. Roads are open, so a tile is the same for every viewer. About 1,460 segments are small enough to serve from zoom 5 with simplification at low zoom. It uses the token and ETag rules of the record tiles.
- **Line style by certainty.** A Conjectured segment is a solid line at reduced opacity. A Hypothetical one is a faint dashed line. The records overlay stops drawing the road source's outlines, so a segment isn't drawn twice.
- **Corridor.** Under each line runs a soft band, wider for Hypothetical than for Conjectured. Widths are constants in the backend, served in `/meta` with the tiles. They are written in metres and the style turns them into pixels by zoom. The legend calls them indicative. No per-segment error exists in the source, so no per-segment width is invented.
- **Legend and credit.** The layer's row in the panel shows the three styles, the sentence on the corridor and the Itiner-e credit.
- **Opening a road.** A click on a line opens the road's name and certainty and a link to its segment's record page. The road's own page waits for the follow-up issue.

### Linking a finding to a road

`EvidenceKind` gains `road_link`. `evidence.road_id` is a new nullable column, `SET NULL` when a road is deleted, and the item keeps the road's key and name as a record link keeps its reference, so it survives a rebuild that drops the road.

- Only someone who sees the finding's exact position adds it, on a finding that isn't withdrawn, as for other evidence.
- It carries a relation of `related` or `part_of`. `same_as` isn't offered, because a finding isn't a road.
- It has no strand in the confidence ladder. A conjectured line can't lift a finding's tier.
- The finding's evidence form offers road names by search, and a finding's page shows the road with its certainty. The map highlights the linked road while that finding is selected, as `useFindingHighlight` does for the finding.
- A list of findings along a road isn't built here. It is the first follow-up issue below.

Decision 0065 point 4 leaves narrowing a corridor as findings and agreement accumulate to a later plan. This plan only keeps what it would need: the link, the road and its certainty.

## Workstreams

### WS1 — Spike: how names group

**Status:** Not started.

Read the cached export, which the ingest keeps under `var/ingest/`, and count roads by name: how many segments each name has, how many names are stand-ins, and how many near-identical names (case, spacing, "Via" and "Road") would split a road. The result goes in a spike doc under `docs/architecture/decisions/spikes/`, and normalisation of names is settled from it.

**Exit criteria:**

- The spike is Resolved and says what normalisation the grouping applies, with counts.
- The owner has seen it.

### WS2 — Roads and their segments

**Status:** Built (2026-12-21), without WS1: the grouping key is the stripped `raw` name as it is, with no normalisation, until the spike says otherwise. `models/records.py` has `Road` and `RoadSegment`, `services/roads.py` has `refresh_roads`, and `ingest/runner.py` calls it after a run of a road source. The tables are in `data-model.md`. A road's key is `<source>:name:<name>`, or `<source>:segment:<external id>` for a segment with no name.

The two tables in `models/records.py`, their checks and indexes, the rebuild service called from `ingest/runner.py`, and the data model's rows.

**Exit criteria:**

- A test on real PostGIS ingests a recorded fixture of segments and gets the expected roads, with unnamed segments alone.
- A second ingest keeps each road's id and removes a road whose segments are gone.

### WS3 — Road tiles and `/meta`

**Status:** Not started. Needs WS2.

The roads tile route and service, the roads overlay in the catalogue, its tile address with the token, the corridor widths, and the API doc.

**Exit criteria:**

- A tile test reads back a segment's `certainty` and `road_id`.
- `/meta` lists the overlay and the corridor widths.
- The generated API types are regenerated.

### WS4 — The layer, its styles and the corridor

**Status:** Not started. Needs WS3.

`roadsLayers` in the map's style code, the panel row with the legend, the permalink key, and the records overlay leaving the road source's outlines out.

**Exit criteria:**

- Unit tests build the style layers for each certainty and the corridor width by zoom.
- The permalink round-trips the overlay.
- The end-to-end suite shows the layer from a low zoom. It can't run in the build environment, so a maintainer runs it.
- A person looks at the layer and says whether a vague road reads as vague.

### WS5 — Linking a finding to a road

**Status:** Not started. Needs WS2.

The evidence kind, the column, the checks in `services/findings.py`, the schema and route changes, the road search for the form, the finding's page and the map highlight. [Evidence and discussion](../architecture/evidence-and-discussion.md), [Data model](../architecture/data-model.md) and [Confidence](../architecture/confidence.md) change with it.

**Exit criteria:**

- A test links a finding to a road and sees the item on the finding, and sees that the tier doesn't change.
- A signed-out viewer, and one who sees only the square, can't add or see what they may not.
- Removing the link works, and a deleted road leaves the item's name in place.

### WS6 — Docs and follow-up issues

**Status:** Not started. The issue texts are below.

Move Decision 0065 to Accepted, with its forward link on the area doc. Records, Map, Data model, API and Evidence and discussion describe what shipped, and this plan is archived.

**Exit criteria:**

- Every area doc above says what the code does.
- The two follow-up issues exist.

## Phase exit criteria

- [ ] The roads layer shows from a low zoom, styled by certainty with a corridor.
- [ ] A finding links a road explicitly, and its page and the map show the road.
- [ ] Linking a road changes no finding's tier.
- [ ] The two follow-up issues are open.
- [ ] All workstreams shipped or deferred to a successor plan.

## Questions for the owner

- Should the stand-in segments, the ones with no name, appear in the road search for linking? A road of one called "Roman road segment 12345" is hard to pick by name. The plan leaves them out of the search and linkable from the segment's record page only.
- Is "related" and "part of" enough for the link's relation, or should a road link say whether the finding is on the line, beside it or crosses it?

## Issues for the maintainer to open

The owner asked for these texts to be pasted here.

### Issue: a road's page, with the findings along it

A road is a grouped entity ([plan](atlas-of-known-roman-roads.md)). Give it a page that opens from the map and from a finding. The page shows the road's name, its segments and their certainty, and the findings linked to it, grouped by tier so that findings of different confidence are seen together. Its list must apply each viewer's sensitivity rules, as `GET /records/{id}/findings` does. From a selected finding the map shows the road and the other findings attached to it. Decide how a road with hundreds of links pages, and whether the corridor narrows as links and agreement build up.

### Issue: more sources for roads

The first plan uses Itiner-e alone, which is also all of romanroadsmap.com's road geometry. Decide which other sources to add, each with a `sources` row, licence and credit before any data is stored. Candidates from that site's list: Pleiades for Roman place names along roads (CC BY 3.0), GeoNames for modern towns near them (CC BY 4.0), and, for Great Britain, OS Open Roads to show which numbered modern roads follow a Roman one and OS Boundary-Line to measure a road in each county (both Open Government Licence v3.0, each with its own credit). The Roman Roads Research Association gazetteer is catalogued as link-only. For each candidate say what it adds to the map, whether it is stored or queried live, and the size.

## References

- [Decision 0065](../architecture/decisions/0065-roman-roads-are-grouped-by-name-into-roads-that-findings-link-to-explicitly-drawn-by-certainty-with-a-corridor.md) — the choices this plan builds
- [Records and search](../architecture/records.md) — the segments, their tiles and their overlay today
- [The map](../architecture/map.md) — layers, the panel and the permalink
- [Evidence and discussion](../architecture/evidence-and-discussion.md) — evidence a road link extends
- [Confidence](../architecture/confidence.md) — the strands a road link has none of
- [Decision 0030](../architecture/decisions/0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.md) — why open roads need no generalising
