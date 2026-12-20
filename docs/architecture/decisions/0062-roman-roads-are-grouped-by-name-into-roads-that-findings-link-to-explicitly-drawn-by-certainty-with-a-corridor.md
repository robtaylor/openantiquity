# Decision 0062 — Roman roads are grouped by name into roads that findings link to explicitly, drawn by certainty with a corridor

**Status:** Proposed.

**Current architecture:** [Records and search](../records.md).

**TL;DR.** In the context of a Roman roads layer built on the Itiner-e segments, facing roads whose line is only vaguely known and a source that groups nothing, we chose a `roads` table built from segment names, an explicit link from a finding to a road, and a layer that draws certainty as line style and a fixed corridor, to achieve a map that shows how little is known and lets many findings attach to one road, accepting that names group imperfectly and that the corridor width is a convention and not a measurement.

## Context

Today the code stores about 1,460 Itiner-e segments for Britain and Ireland as records (`ItinerERoads`). Each has a `name`, a `segmentCertainty` of Conjectured or Hypothetical, and a date range. The records overlay draws them from zoom 15 as outlines in the colour of their category, mixed in with every other monument. A finding can link one record as evidence, so a finding links a segment and never a road. Itiner-e has no road identifier, only a segment's own number and its `name`.

The owner asked on issue 30 for a layer of known Roman roads that shows uncertainty, because the roads most worth working on are those whose route is only vaguely known. They agreed that poorly known roads get a corridor, that a road is a grouped entity with many findings linked to it, that the link is explicit and that grouping starts with `name`. They wanted the link in this plan, and the road-centred view of findings and any new data source in issues of their own. The owner asked whether any per-segment data could size a corridor. The Itiner-e fields the connector keeps are `name`, `type`, `segmentCertainty` and the two dates, and none of them is a positional error. A fixed width per certainty class is what the data supports.

## Decision

1. A road is a row of a new `roads` table, built after each ingest of the roads source from the segments' names, as `record_cell_counts` is rebuilt. A road's key is the source and the name, so its id survives the next ingest. A segment whose name is the connector's stand-in ("Roman road segment" and its number) forms a road of one.
2. A finding links a road as evidence of a new kind, `road_link`, with `road_id` and a relation. It reuses the evidence rules for who may add it, voting, removal and hiding. It has no strand in the confidence ladder, as a `record_link` with the relation `same_as` has none, so linking a conjectured line lifts no finding's tier.
3. The roads layer is an overlay of its own, from vector tiles of the segments, shown from a low zoom. A line's style follows its segment's certainty. Under it runs a soft corridor of a fixed width for each certainty class, labelled in the legend as indicative.
4. The corridor width is a constant for each class until there is evidence to tighten it. How the links and community agreement could narrow a road's corridor is left to a later plan.

## Alternatives considered

- **Style the roads inside the records overlay** — rejected because its outlines start at zoom 15, its filters work by category and source, and a line that runs for miles has to show from a low zoom.
- **Group by a curated list of roads** — rejected for the first version, as the owner chose to start from `name`. A curated list stays possible, because a road's key is stored.
- **A table of road links apart from evidence** — rejected because it would need its own rules for hiding, removal and voting, which evidence already has.
- **Link by proximity** — rejected by the owner. The 500 m suggestion radius is far too loose to say that a finding is on a road.
- **A corridor from a per-segment error** — rejected because the source has none.

## Consequences

- Many findings can link one road, and a finding can name the road it is on.
- A road named inconsistently in the source becomes several roads, and the plan's first spike counts how often.
- The schema, the tile service, `/meta`, the style, the layer panel, the permalink and the finding's evidence form all change.
- The corridor looks like a measurement and isn't. The legend says so.

## Walk-back options

Dropping the layer leaves the segments as records. Dropping `road_link` evidence leaves a link to a segment's record, as today. The `roads` table is derived, so it can be rebuilt or removed without losing any person's work, apart from the road links themselves.
