# Decision 0060 — A shape from a client is checked for empty and short parts before GEOS sees it

**Status:** Proposed.

**Current architecture:** [The API, "Rules every route follows"](../api.md#rules-every-route-follows).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of an API that takes GeoJSON shapes from anyone signed in, facing a GEOS fault that ends the whole process on a polygon with an empty hole, we chose to check every client geometry's structure before shapely sees it, and to keep the check whatever GEOS is installed, so that no shape can end the process, accepting a hand-written check beside the geometry library.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `schemas.shapes.check_shape` checks every part of a client's geometry, and `ingest.base.without_empty_parts` strips empty members and holes from publishers' shapes.

GEOS treated a polygon with an empty hole as valid and then crashed the process in `contains`, `covers`, `within` and `relate` ([libgeos/geos#1604](https://github.com/libgeos/geos/issues/1604)), seen in GEOS 3.13.1 and 3.14.1. The shapely wheel the project shipped bundled GEOS 3.14.1.

On 2026-11-12, the fixes to the security review (commit `fa71fd9`) said: "Refuse GeoJSON with empty or short parts before GEOS sees it, which crashed the API process." The contract said (line 410 at `d57a830`): "A geometry's structure is checked before shapely sees it (`schemas/shapes.py`): every part non-empty, a line of two positions or more, a ring of four or more that closes, a position of two or three finite numbers. GEOS can crash the process on a polygon with an empty hole."

GEOS fixed the fault in pull request 1607, after 3.14.1. The interface leftovers plan recorded that "The project's guards against it stay", and the check's docstring says to keep it "whatever GEOS is installed: a shape must never be able to end the process."

## Decision

1. Every GeoJSON geometry a client sent had its structure checked before shapely saw it: every part non-empty, a line of two positions or more, a ring of four or more that closed, a position of two or three finite numbers.
2. The check was to stay whatever GEOS was installed.

## Alternatives considered

- **Relying on a GEOS release with the fix** — not open on 2026-11-12, when no fix existed. It was a later choice: once GEOS fixed the fault in pull request 1607, the interface leftovers plan recorded that the project's guards stay, and the check's docstring gives the reason, that a shape must never be able to end the process.

## Consequences

- No shape from a client reaches GEOS with an empty or short part.
- The check is the project's own code, and has to know every GeoJSON type's depth.
- Ingest has its own guard for publishers' shapes, so neither path depends on the GEOS version.

## Walk-back options

- **If the check refuses a shape a member needs** — widen it for that case, and keep the rest.

## Links

- Decision 0028 — a finding's shape, within size caps.
