# Decision 0061 — A fetch of an address a member chose uses a client of its own and holds no database connection

**Status:** Proposed.

**Current architecture:** [Evidence and discussion, "The safe fetch"](../evidence-and-discussion.md#the-safe-fetch).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of mentions, and the channel scan, that fetch addresses other people chose, facing a stranger's server that can answer slowly or not at all, we chose to make those fetches on a client of their own with eight connections and to end the request's transaction before fetching, to keep a stalled server from taking the shared client's connections or the database's, accepting a second HTTP client beside the one Decision 0001 named.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `safe_fetch.get_client` builds a client with a pool of eight (`_POOL_SIZE`), and `POST /mentions/preview` and `POST /findings/{id}/mentions` end the transaction before they fetch.

Decision 0001, point 3, said outbound HTTP used one shared synchronous client.

On 2026-11-10, commit `725b049` found that "A per-read timeout let a server drip its headers one byte at a time for hours." It bounded every socket operation by the fetch's deadline, "through a network backend on a client of its own with eight connections, so a stalled fetch never takes the shared client's."

The same day, commit `b008a09` made preview and add "end the request's transaction before fetching, and add reads the finding again afterwards, so slow upstream pages can't starve the database pool."

The contract said (line 472 at `d57a830`): "These fetches use a client of their own with eight connections, so they never take the shared client's", and the routes "end the request's transaction before fetching, so no database connection waits on a stranger's server."

## Decision

1. Every fetch of an address someone else chose went through `safe_fetch.fetch`, on a client of its own with eight connections.
2. The routes that fetched such an address ended the request's transaction before fetching, and read what they needed again afterwards.

## Alternatives considered

- **The shared client for these fetches**, as first built in `25d0f1c` — changed in `725b049`, so that a stalled fetch never takes the shared client's connections.
- **Holding the request's transaction through the fetch**, as first built — changed in `b008a09`, so that slow upstream pages can't starve the database pool.

## Consequences

- A slow or hostile server can hold at most eight connections of the guarded client, and no database connection.
- Outbound HTTP has more than one client, against Decision 0001's third point.
- A route that fetches reads the finding twice, once before and once after.

## Walk-back options

- **If eight connections are too few for real use** — raise `_POOL_SIZE`. The shared client is unaffected.

## Links

- Decision 0001 — one shared outbound client.
- Decision 0069 — restates Decision 0001 with this client as an exception.
