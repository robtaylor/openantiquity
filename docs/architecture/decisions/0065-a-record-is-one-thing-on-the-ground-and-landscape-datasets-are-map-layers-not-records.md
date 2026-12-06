# Decision 0065 — A record is one thing on the ground, and landscape datasets are map layers, not records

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

**TL;DR.** In the context of a record index that feeds search, nearby results and the records suggested for a finding, facing publishers that give one site as several features, the same designations as both points and polygons, and landscape grids with millions of cells, we chose to join a site's features into one record, to enable only one layer of each points-and-polygons pair, and to keep landscape datasets out of `records` as map layers, so that each record is one thing someone could find, accepting more work in each connector.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `york_her_monuments.py` stores one record per `MonUID`, `ne_historic_parklands_undesignated.py` joins parts within `MAX_GAP_M` (2,000 m), the second layer of each NHLE pair is registered with `enabled=False`, and CRoW access land, the Historic Landscape Characterisation grid and the woodland opportunity map have no connector.

On 2026-11-10, the land connectors (commit `5c8cc01`) stored York "as one record per MonUID with all its parts as one geometry", and said: "CRoW access land, the NHLC 250 m grid and the woodland opportunity map are not records and have no connector." Review fixes the same day (commit `8d1afdf`) had the undesignated parklands "join the parts of a park into one record". The NHLE connectors (commit `fdfd3f4`) included the listed buildings as points and as polygons.

The contract gave the reasons, at `d57a830`:

- Line 494: "A record is a thing, not a feature." York's HER gave 9,662 features under about 5,200 `MonUID`s.
- Line 492: "Where a layer comes as points and as polygons of the same entries, only one is enabled, so no designation is found twice. The listed buildings keep their points, which cover every entry, and the notices and certificates keep their polygons."
- Line 496: CRoW access land (42,054 polygons), the Historic Landscape Characterisation grid (2.1 million cells) and the woodland opportunity map (552,503 cells) "hold no sites to find. They belong in the map layer catalogue, not in `records`, where they would fill search, nearby results and suggestions with polygons that are not sites."

## Decision

1. Where a source published several features for one thing, its connector joined them into one record. York's monuments were one record per `MonUID`, and an undesignated park's parts of one name and HER within 2 km of each other were one record.
2. Where a layer came as points and as polygons of the same entries, only one was enabled. The listed buildings kept their points, and the building preservation notices and certificates of immunity kept their polygons. The other was registered disabled: its records were stored when it was run and left out of search, lists and tiles.
3. Datasets that said what kind of land lay somewhere, rather than where a site was, were map layers and had no connector.

## Alternatives considered

The alternatives weighed were not written down.

## Consequences

- Search, nearby results and suggestions list sites, each once.
- A connector must know how its source splits a site, and joining parts by name and distance can merge two parks of one name that lie close together, or split one that is spread out.
- Landscape datasets can be seen on the map and can't be searched or suggested.
- The listed buildings' outlines are stored only if someone runs that layer by hand.

## Walk-back options

- **If a landscape dataset is wanted in search** — give it a category of its own and keep it out of suggestions, as survey coverage is kept out.

## Links

- Decision 0007 — the record index stores only what licences allow.
- Decision 0011 — the Wikidata cross-walk is stored but kept off the map.
