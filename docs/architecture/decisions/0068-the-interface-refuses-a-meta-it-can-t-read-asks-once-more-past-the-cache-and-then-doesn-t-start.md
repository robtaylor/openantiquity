# Decision 0068 — The interface refuses a /meta it can't read, asks once more past the cache, and then doesn't start

**Status:** Proposed.

**Current architecture:** [The API, "Reading `/meta`"](../api.md#reading-meta).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of an interface that takes its vocabularies, ladder and layer catalogue from `/meta`, facing an answer that lacks something the interface reads, we chose to check every field it can't work without at start-up, ask once more past the browser's cache when the check fails, and otherwise stop the whole app rather than one screen, to fail plainly instead of half working, accepting that a `/meta` the interface can't read leaves nothing but "The map couldn't start", which is safe because the interface and the API ship in one image.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `parseMeta` in `frontend/src/api/meta.ts` throws `MetaError` for a missing field, `fetchMeta` in `api/useMeta.ts` asks once more with `cache: "reload"`, and a second refusal shows `BootScreen`.

The interface's shell was built on 2026-11-10 (commit `35d506a`) with `parseMeta`. On 2026-11-29, commit `cec9754` found that "`index.html` is never cached but `/meta` may be kept for five minutes, so just after a deploy the browser could hand the new interface the old server's copy, which `parseMeta` refuses, and the whole app failed to start." It asked once more past the cache, so that "only a second refusal fails". The same day, commit `cdef83b` wrote down "why parseMeta refusing an older /meta is accepted".

The contract said (line 506 at `d57a830`): "A second refused answer stops the whole app at start-up rather than one screen. That is accepted on purpose: the interface and the API ship in one image, so a rollback takes both back together."

## Decision

1. `parseMeta` checks every field of `/meta` the interface can't work without, and refuses an answer that lacks one.
2. A refused answer is asked for once more with `cache: "reload"`. A request that fails is not asked again this way.
3. A second refusal stops the whole app at start-up, rather than one screen.
4. A field the interface requires ships in the API's answer in the same release as the interface that requires it, or earlier.

## Alternatives considered

- **Failing only the screen that needs the missing field** — named in the contract's sentence and turned down, because the interface and the API ship in one image, so a rollback takes both back together.
- **No second ask past the cache**, as before `cec9754` — changed because just after a deploy the browser could hand the new interface the old server's cached copy.

## Consequences

- A `/meta` the interface can't read shows "The map couldn't start" and the parser's message, rather than screens that half work.
- A deploy whose interface needs a field its API doesn't send stops the site at start-up. Rolling back the image mends both.
- During a deploy an older version may serve beside a new one, so a required field must ship first.

## Walk-back options

- **If the interface and the API ever ship apart** — make `parseMeta` refuse only what the start-up screen needs, and check the rest where it is used.

## Links

- Decision 0033 and Decision 0035 — how a version treats stored values a later one added.
