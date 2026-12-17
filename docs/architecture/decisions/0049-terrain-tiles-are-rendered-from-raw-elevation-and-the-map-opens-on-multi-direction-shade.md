# Decision 0049 — Terrain tiles are rendered from raw elevation, and the map opens on Multi-direction shade

**Status:** Accepted (partial) (2026-12-17). It supersedes Decision 0006. Its fourth point is built in part: the mirror holds England alone, and a tile carries the years its surveys were flown, not which survey each height came from.

**Current architecture:** [Terrain, "Styles and rendering"](../terrain.md#styles-and-rendering).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of Decision 0006, which chose to render our own archaeological visualisations on the server from raw elevation and named the combined blend as the default view, facing the owner's finding that Multi-direction shade was by far the most useful view, we chose to keep everything Decision 0006 chose and open the map on Multi-direction shade, with the combined blend still offered, so that the first view shows banks and ditches whichever way they run, accepting a default the owner picked by use rather than by measurement.

## Context

This record was drafted on 2026-12-05, after the change was built. The code does this today: `styles.DEFAULT_STYLE` is `multi_shade`, which the map opens on and `fieldclub-terrain warm` renders unless told otherwise, and `composite`, the combined blend, is one of the six styles served. The rest of Decision 0006 holds as built, with two gaps the terrain area doc lists: the mirror holds England's 2022 composite alone, and each 5 km tile carries only the years its surveys were flown, not which survey each pixel came from.

Decision 0006, accepted in part on 2026-11-30, chose to render visualisations on the server from raw elevation with our own numpy versions of the Relief Visualization Toolbox's algorithms, because the publishers' renderings hid faint earthworks and MapLibre quantised slope and had no blend modes. Its first point made the combined blend the default layer.

On 2026-11-13, commit `fed0cd8` opened the map on Multi-direction shade. Its message gave the reason: "The owner asked for it as the view the map opens on: "its by far the most useful one". It is lit from three sides in red, green and blue, so a bank or ditch that runs along the light of an ordinary hillshade still shows. Composite stays in the list." The style's comment in `terrain/styles.py` says the same: "lit from three sides, it hides nothing that happens to run along the light."

Two later decisions changed who fetches elevation. Decision 0016 had the API add a missing tile in the background and answer at once, and Decision 0027 kept the web app from fetching at all, with each deploy checking the mirror first.

## Decision

1. OpenAntiquity rendered its own visualisations from raw elevation on the server, with its own numpy implementations of the Relief Visualization Toolbox's algorithms and presets. The map opened on Multi-direction shade. The combined blend was still served.
2. Tiles were rendered on demand, each from its own bounds plus a buffer, and cached without expiry under a key that included the style's version.
3. Stretches were fixed and linear. Nothing was stretched per tile.
4. Elevation was read through one interface, from our own mirror of cloud-optimised files: a bucket in production and a local folder in development. One mosaic for each nation, with per-survey provenance, stayed the aim, with the two gaps the Context names.
5. A tile not in the mirror was added from the publisher's bulk supply, never from a web service on the path of a map tile. Who added it, and when, was left to Decisions 0016 and 0027.
6. The same elevation was served as Terrarium-encoded tiles, for 3D terrain, the height readout, profiles and a light the user could steer.
7. A coverage layer showed where LIDAR existed, its capture year and resolution. Coarse terrain was labelled as such.

## Alternatives considered

- **The combined blend as the default view**, as Decision 0006 chose — changed at the owner's request in `fed0cd8`, because Multi-direction shade was the most useful view and, lit from three sides, hides nothing that runs along the light.
- **Hot-linking the National Library of Scotland's tiles, rendering in the browser, depending on `rvt_py`, pre-rendering the country, and reading a publisher's web service for each tile** — weighed and rejected in Decision 0006. The National Library of Scotland's three-light hillshade stays as a comparison layer.

## Consequences

- A first-time visitor sees a view in which a bank or ditch shows whichever way it runs.
- `fieldclub-terrain warm` renders Multi-direction shade by default, so that is the style whose tiles are cached first.
- Decision 0006's other consequences carry over, except two that later decisions moved on from. "The first visitor to an uncached area waits for an upstream fetch and a render" and "the first view of it waits for a download of 40 to 90 MB" no longer hold: no request waits for the mirror (Decision 0016, point 1), and the web app never fetches (Decision 0027).

## Walk-back options

- **If another view proves more useful to most people** — change `DEFAULT_STYLE`. Every style stays in the layer panel.
- **The walk-backs of Decision 0006** still apply: pre-rendering the most-used zooms, and filling a mirror from the publisher's tile download.

## Links

- Decision 0006 — the rule this restates. It stays as it is until the owner accepts this record.
- Decision 0012 — the national overview is built from our own mirror.
- Decision 0016 — terrain requests never wait for elevation.
- Decision 0027 — the web app never fetches elevation, and a deploy checks the mirror first.
