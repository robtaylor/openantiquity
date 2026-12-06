# Decision 0066 — A Historic England feature with no identifier is keyed on its own grid coordinates, and the detailed mapping comes from the Hub's export

**Status:** Proposed.

**Current architecture:** [Ingest, the refresh and jobs, "A record is a thing"](../ingest.md#a-record-is-a-thing).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of Historic England layers that give their features no identifier of their own, facing keys that must stay the same from one refresh to the next, we chose to key each feature on a hash of the fields that name it and its shape in the source's own British National Grid coordinates, to a tenth of a metre, and to read the Aerial Investigation and Mapping detailed mapping from the Hub's GeoPackage export, to keep records stable across PROJ and datum-grid changes and get every feature, accepting a 4.7 GB download.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `FeatureKeys` in `ingest/adapters/common.py` hashes the native shape to one decimal place when the reader has it, ArcGIS layers are asked for British National Grid, and `he_aim_detailed_mapping.py` reads the Hub's GeoPackage export.

On 2026-11-10, commit `9e8ef4e` added `FeatureKeys` because "Several Historic England layers have no identifier of their own, so a key is built from the fields that name a feature and its geometry." It hashed the geometry in WGS84. On 2026-11-11, commit `3e16e07` found that "A reprojection moves with the PROJ version and datum grids, which would have renumbered every record", and keyed features on "the source's own British National Grid shape to a tenth of a metre".

The same day, commit `f3583c6` found that the detailed mapping's FeatureServer pages "grow to 50 MB near object id 400,000 and time out, so two full runs by that route stalled. The 4.7 GB export gives all 498,295 features."

The contract said (line 502 at `d57a830`): "A layer with no identifier of its own gets a key from `FeatureKeys` (`adapters/common.py`): a hash of the fields that name the feature and its geometry in the source's own British National Grid coordinates, to a tenth of a metre, so a change of PROJ or datum grid doesn't renumber it."

## Decision

1. A layer with no identifier of its own gets a key hashed from the fields that name the feature and its shape in the source's own British National Grid coordinates, rounded to a tenth of a metre. A reader with no native shape falls back to WGS84 to seven decimal places.
2. The detailed mapping is read from the Hub's GeoPackage export. It skips an exact repeat and tells two interpretations of one outline apart by a hash of their attributes.

## Alternatives considered

- **A key hashed from the shape in WGS84**, as first built in `9e8ef4e` — changed in `3e16e07`, because a reprojection moves with the PROJ version and datum grids, which would have renumbered every record.
- **The detailed mapping read page by page from its FeatureServer** — dropped in `f3583c6`, because its pages time out near object id 400,000 and two full runs stalled.

## Consequences

- An upgrade of PROJ or its grids doesn't renumber Historic England's records, so each keeps its id.
- A feature whose naming fields or outline change upstream gets a new key, and its old record goes at the next full run.
- The detailed mapping's refresh downloads 4.7 GB, kept for seven days.

## Walk-back options

- **If Historic England gives these layers identifiers** — key on them, and accept one renumbering.

## Links

- Decision 0043 — a download removes the copy it replaces, which the 4.7 GB export made necessary.
- Decision 0065 — a record is one thing on the ground.
