# Decision 0047 — Ingest fails a run rather than store rows it doubts

**Status:** Proposed.

**Current architecture:** [Ingest, the refresh and jobs, "The runner"](../ingest.md#the-runner).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of records read from many publishers whose payloads change without notice, facing the risk of storing rows built on a wrong guess about a payload, we chose to have a connector raise and the run fail when an assumption about the payload doesn't hold, to keep bad rows out of the index, accepting that one surprise from a publisher stops that source's refresh until the code is changed.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: a connector or the runner raises when a payload breaks what it expects, and a failed run is recorded in `ingest_runs`, deletes nothing and raises `IngestFailedError`.

The contract held the rule from its first version on 2026-11-10 (commit `8c85b74`, line 70), among the conventions every module followed, and still held it at `d57a830`, line 100: "Assert assumptions. A wrong assumption about an upstream payload should fail loudly in ingest, not write bad rows."

The backend's foundation, built the same day (commit `60bff7b`), already had the runner refuse a full run that saw nothing (`EmptyIngestError`) and one that would remove too much of what was stored (`ShrinkTooLargeError`).

## Decision

1. A connector asserted what it assumed about a publisher's payload, and raised when that didn't hold, rather than storing what it could make of it.
2. The runner refused a record that broke the rules for `records` with `InvalidRecordError`, a full run that saw nothing, and a full run that would remove more of the stored records than the shrink limit allowed.
3. A failed run recorded its error, deleted none of the source's rows, and raised.

## Alternatives considered

The alternatives weighed were not written down.

## Consequences

- A record in the index came from a payload that met every assumption its connector makes.
- A change at a publisher stops that source's refresh until a connector is changed. Its last good records stay in the index meanwhile.
- Batches a failed run had already committed stay, and the next run upserts them again.
- A failed run is seen only when someone or something reads `ingest_runs`. Decision 0044 added the check that raises an issue.

## Walk-back options

- **If a source fails too often on payload details that don't matter** — loosen that connector's assumption, and keep the rule for the rest.

## Links

- Decision 0044 — the refresh writes down each run, and a workflow raises an issue when it is behind.
