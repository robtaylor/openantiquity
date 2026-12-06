# Decision 0063 — Reports the law gives 48 hours carry a due time and come first in the queue

**Status:** Proposed.

**Current architecture:** [Moderation, "The report queue"](../moderation.md#the-report-queue-1).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of a report queue that moderators read oldest first, facing two kinds of report the law expects dealt with within 48 hours, we chose to give a report for an intimate image or an untrue statement about a person a due time 48 hours after it was made, and to put reports with a due time first in the interface's queue, soonest due first, to meet those deadlines, accepting that other reports wait behind them.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `vocab.REPORT_REASONS` gives `intimate_image` and `defamation` `due_hours=48`, `moderation.due_at` sets `due_at` on an open report, and `queueOrder` in `features/moderation/describe.ts` puts those reports first.

The research on platform duties of 2026-11-10 ([`spikes/platform-duties-and-age.md`](spikes/platform-duties-and-age.md)) found two 48-hour limits. The Online Safety Act 2023, s.10(3A)-(3B), as amended by the Crime and Policing Act 2026, required content reported as an intimate image to be taken down "as soon as reasonably practicable, and no later than 48 hours" after the report. Under the Defamation (Operators of Websites) Regulations 2013 (SI 2013/3028), an operator keeping the s.5 defence had 48 hours to act on a notice of complaint.

Reports were built on 2026-11-10 (commit `8273505`) with `due_at`, and the interface the next day (commit `4406368`) gave moderators "the report queue (legal deadlines first)". The contract said (line 440 at `d57a830`): "A report for an intimate image or an untrue statement about a person carries `due_at`, 48 hours after it was made, because the law gives that long."

## Decision

1. A report for an intimate image or an untrue statement about a person carried `due_at`, 48 hours after it was made, while it was open.
2. The interface's queue put reports with a due time first, soonest due first, marked as due or overdue, then the rest oldest first.

## Alternatives considered

The alternatives weighed were not written down.

## Consequences

- A moderator opening the queue sees the reports with a legal deadline first.
- The API lists reports oldest first. The deadline order is the interface's.
- Other reports wait behind those with a deadline.

## Walk-back options

- **If another kind of report gains a legal deadline** — give its reason `due_hours` in `vocab.REPORT_REASONS`. `/meta` serves it to the interface.

## Links

- [`spikes/platform-duties-and-age.md`](spikes/platform-duties-and-age.md) — the law behind the 48 hours.
- Decision 0009 — no private messaging, and nothing a moderator writes reaches any one member.
- Decision 0013 — moderators hide what others posted.
