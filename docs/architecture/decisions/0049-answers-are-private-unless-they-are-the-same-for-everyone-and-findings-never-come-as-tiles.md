# Decision 0049 — Answers are private unless they are the same for everyone, and findings never come as tiles

**Status:** Proposed.

**Current architecture:** [The API, "Caching"](../api.md#caching).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of an API whose answers mostly depend on who is asking, facing shared caches that would hand one viewer's answer to another, we chose to send every answer private unless its route says it is the same for everyone, to keep tiles on paths a CDN can cache, and to send findings to the map as GeoJSON for each viewer rather than as tiles, to make a forgotten cache policy fail safe, accepting that findings on the map are never served from a shared cache.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `main.PrivateByDefaultMiddleware` sends an answer with no policy of its own as `private, no-cache` with `Vary: Cookie`, the tile routes are mounted at the root, and the map asks `GET /findings?format=geojson`.

What a viewer is sent of a finding depends on who they are: its position (Decision 0005), whether answers show (Decision 0008), and whether a moderator can open a hidden one.

The contract's first version, on 2026-11-10 (commit `8c85b74`), already said: "Tile endpoints sit outside `/api/v1` so a CDN can cache them by path", and "Findings reach the map through `GET /findings?bbox=&format=geojson`, not through cacheable tiles, because the answer depends on the viewer." The same day, commit `aece4f7` added (line 256 at `d57a830`): "A response that sets no cache policy of its own is sent `private, no-cache` with `Vary: Cookie`, because most answers depend on who is asking."

The middleware's docstring gives the reason for a default rather than a policy on each route: "A route that forgets `deps.private` must not let a shared cache hand one viewer's answer to another, so private is the default and a route that is the same for everyone, such as a tile, says so with its own `Cache-Control`." The security review of 2026-11-12 (commit `5617503`) added that an answer that sets a cookie is never cacheable, since a shared cache that kept it would hand the session to the next visitor.

## Decision

1. An answer whose route set no cache policy was sent `private, no-cache`, varying by cookie. One that set a cookie was sent `private, no-store` whatever the route said.
2. Only answers that were the same for everyone were publicly cacheable: tiles, the coverage layers, the context catalogue, and for five minutes `/meta`, `GET /sources`, record search, nearby records and a record's page. A test listed each route and failed when its policy and its row disagreed.
3. Tile endpoints sat outside `/api/v1`, so a CDN could cache them by path.
4. Findings reached the map as GeoJSON from `GET /findings`, answered for each viewer, and never as tiles.

## Alternatives considered

- **Findings as cacheable tiles** — rejected, as the contract's sentence says, because the answer depends on the viewer.
- **A cache policy set by each route, with no default** — the middleware's docstring rejects it because a route that forgot its policy could let a shared cache hand one viewer's answer to another.

## Consequences

- A new route is private until someone decides otherwise.
- Findings on the map cost a database query for every viewer and every view, and the map pages them where a view holds many.
- The tile paths can be put behind a CDN without changing the API. Decision 0001 gave a second reason for the same mounting: a split of terrain into a service of its own would need no API change.

## Walk-back options

- **If findings on the map cost too much** — cache the open findings' layer for signed-out visitors alone, who all see the same thing.

## Links

- Decision 0001 — the tile routes' mounting as a walk-back for splitting terrain off.
- Decision 0005 — sensitive findings are generalised by viewer.
- Decision 0008 — second looks are blind.
