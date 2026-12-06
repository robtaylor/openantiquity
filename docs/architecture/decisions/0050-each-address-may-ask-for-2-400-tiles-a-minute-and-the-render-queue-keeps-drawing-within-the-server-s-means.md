# Decision 0050 — Each address may ask for 2,400 tiles a minute, and the render queue keeps drawing within the server's means

**Status:** Proposed.

**Current architecture:** [The API, "Rate limits"](../api.md#rate-limits).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of public tile routes that one map panned hard asks about 1,200 times a minute, facing several people who can share one address, we chose a limit of 2,400 terrain tiles and 2,400 record tiles a minute for each address, counted without a session, and left the tile threads' queue as the guard on drawing, to stop one client holding every tile thread without refusing a busy household, accepting that the limit alone doesn't protect the server.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `TILES_PER_MINUTE` is 2400 in `api/tiles.py` and `api/record_tiles.py`, through `ratelimit.rate_limit_by_address`.

The security review of 2026-11-12 (commit `5617503`) rate-limited the public answers, tiles and scan coverage, by address alone, at 600 tiles a minute, "so they never touch a session". The fixes to that review the same day (commit `fa71fd9`) raised the tile budget to 2,400. The contract, brought up to date the same day (commit `ae50893`), said from then on (line 285 at `d57a830`): "One map panned hard asks for about 1,200 a minute, and several people can share an address; the tile threads' queue is what keeps drawing within the server's means".

The tile routes' docstring gives the rest: the limit stops one client holding every tile thread and every request slot by asking for tiles nobody has drawn yet, and "a household, a school or a mobile network puts several people behind one address, so the limit is twice that." Decision 0016 had given terrain tiles threads of their own and a bounded queue, past which a tile is answered 503 `tiles_busy`.

## Decision

1. Each address could ask for 2,400 terrain tiles and 2,400 record tiles a minute, counted by address alone without looking up a session.
2. The limit was set loose on purpose, at about twice what one map panned hard asked for.
3. What kept drawing within the server's means was the tile threads' queue (Decision 0016), not the limit.

## Alternatives considered

- **600 tiles a minute for each address**, as first built in commit `5617503` — raised in commit `fa71fd9`. The contract's sentence gives the reason: one map panned hard asks for about 1,200 a minute, and several people can share an address.

## Consequences

- One person panning hard, or a few behind one address, isn't refused.
- One client can still ask for many tiles. The render queue answers `tiles_busy` when the threads are full.
- Limits are per process, so with several machines each keeps its own count.

## Walk-back options

- **If one address takes the render threads from everyone else** — lower the limit, or count tiles not yet drawn more heavily than cached ones.

## Links

- Decision 0016 — terrain tiles draw on threads of their own, with a bounded queue.
- Decision 0049 — tiles are public and cacheable by path.
