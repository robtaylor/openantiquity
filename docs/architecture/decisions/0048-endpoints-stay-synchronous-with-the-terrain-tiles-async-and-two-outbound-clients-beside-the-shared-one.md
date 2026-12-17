# Decision 0048 — Endpoints stay synchronous, with the terrain tiles async and two outbound clients beside the shared one

**Status:** Accepted (2026-12-17). It supersedes Decision 0001.

**Current architecture:** [The API, "How the app is built"](../api.md#how-the-app-is-built).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of Decision 0001's plain synchronous endpoints and one shared outbound client, facing terrain tiles that held every worker thread, strangers' servers that could hold the shared client's connections, and one publisher whose certificate the shared client can't verify, we chose to restate the rule with its three exceptions: the terrain tile endpoints are `async` on threads of their own, fetches of addresses others chose use a guarded client of their own, and the GB1900 gazetteer's connector builds a client that trusts its issuer's intermediate, so the rule says what the code does, accepting a rule with exceptions to keep in mind.

## Context

This record was drafted on 2026-12-05, after every exception was built. The code does this today: API endpoints are plain `def` functions on FastAPI's thread pool, except `GET /events/stream` and the two terrain tile routes in `api/tiles.py`, which are `async`. Outbound HTTP uses `fieldclub.http.get_client()`, except `safe_fetch`, which keeps a client of its own with eight connections, and `portsmouth_gb1900_gazetteer.py`, which builds one with `http.build_client(verify=trust_store())`.

Decision 0001, accepted in part on 2026-11-30, chose plain synchronous endpoints because async SQLAlchemy's failure modes were easy to hit and hard to review, and CPU work such as rendering a tile had to stay off the event loop. Its third point said outbound HTTP used one shared synchronous client, and its fourth that the event stream was the one `async` endpoint. Its status line already named the terrain tile routes as an exception to its first and fourth points.

Three changes moved the code away from it, each for a reason written down at the time:

- **The terrain tile routes.** Decision 0016 found that tiles waiting on elevation downloads of 13 seconds to three minutes took every thread of the shared pool, and `/meta`, findings and sign-in went unanswered. It made the tile endpoints `async`, drawing each tile on threads of their own with a bounded queue. It noted that they touch no database session, so they bring none of the two session styles Decision 0001 avoided.
- **The guarded client.** On 2026-11-10, commit `725b049` found that a per-read timeout let a server drip its headers for hours, and gave fetches of addresses others chose "a client of its own with eight connections, so a stalled fetch never takes the shared client's". Decision 0047, point 13, holds the reason.
- **The gazetteer's client.** On 2026-11-10, commit `52c4606` found that the GB1900 gazetteer's download host "sends an incomplete certificate chain, so the connector's client adds the issuer's published intermediate". The connector's docstring says the shared client can't verify it, and that the intermediate it adds expires on 2 November 2027.

Hosting had also moved from Cloud Run, which Decision 0001's consequences named, to Fly (Decision 0018).

## Decision

1. Endpoints were plain `def` functions on FastAPI's thread pool, with synchronous SQLAlchemy 2 sessions on psycopg 3, as Decision 0001 chose.
2. Two kinds of endpoint were `async`: the event stream, on one listener per process (Decision 0001, point 4), and the terrain tile routes, which drew on threads of their own and touched no database session (Decision 0016).
3. Outbound HTTP used the shared synchronous client from `fieldclub.http`, with two exceptions. A fetch of an address someone else chose used `safe_fetch`'s guarded client (Decision 0047, point 13). A connector whose server sent an incomplete certificate chain built a client with `http.build_client(verify=...)`, which kept the project's timeout and `User-Agent`. The GB1900 gazetteer's was the one such connector.

## Alternatives considered

- **Async everywhere, async for the terrain path with a second session style, and a separate terrain service** — weighed and rejected in Decision 0001, and the separate service again in Decision 0016.
- **A bound on renders inside plain `def` endpoints, or a larger shared pool**, for the terrain tiles — rejected in Decision 0016.
- **The shared client for untrusted fetches**, as first built — changed in `725b049` (Decision 0047, point 13).

What else was weighed for the gazetteer's certificate wasn't written down.

## Consequences

- The rule reads as the code is, and its exceptions each have a record.
- Decision 0001's consequences carry over. The code stays simple to write and review, and tests use the ordinary `TestClient`. Each request holds a thread for its whole duration, waits on an upstream service included, and FastAPI's one pool has 40 threads by default (Decision 0016's context).
- A new `async` endpoint, or a new client, needs a reason of the same weight.
- The gazetteer's refresh fails from November 2027 until its intermediate is replaced or the host sends its full chain.

## Walk-back options

- **If the gazetteer's host sends its full chain** — use the shared client there and drop the third exception.
- **If another endpoint needs very high concurrency** — make that endpoint `async` with its own client, as Decision 0001's walk-back said.

## Links

- Decision 0001 — the rule this restates. It stays as it is until the owner accepts this record.
- Decision 0016 — terrain requests never wait for elevation, and tiles draw on threads of their own.
- Decision 0047, point 13 — a fetch of an address a member chose uses a client of its own.
- Decision 0018 — hosting on Fly.
