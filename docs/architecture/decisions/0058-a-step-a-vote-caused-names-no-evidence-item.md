# Decision 0058 — A step a vote caused names no evidence item

**Status:** Proposed.

**Current architecture:** [Activity, notifications and live events, "Who a step or a change of state names"](../activity.md#who-a-step-or-a-change-of-state-names).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of `tier_changed` events that name the evidence item whose adding, removal or verification moved a finding, facing a step caused by a vote, which names the voter as its actor, we chose to name no item on such a step, to keep how a person voted private, accepting that the timeline can't say which item a vote moved.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `services/findings.py` records a `tier_changed` with `evidence_id` only when an item's adding, removal or verification caused it, and with none when a vote did.

An item gives its votes only as counts. A step caused by a second look already named no one (Decision 0008), and Decision 0010 kept the people who answered from those who may not see answers.

On 2026-11-11, commit `3da2899` found that "A tier_changed caused by a vote carried the voter and the item, which said who voted on what and, from the step's direction, how. An item gives its votes only as counts, so the step now names no item." The contract said (line 454 at `d57a830`): "One caused by a vote names no item, because with the voter as actor it would say how they voted on it, and an item gives its votes only as counts."

## Decision

1. A `tier_changed` event caused by adding, removing or verifying an evidence item names it as `details.evidence_id`.
2. One caused by a vote names no item. It keeps the voter as its actor.

## Alternatives considered

- **A step that named the voter and the item**, as first built — changed in `3da2899`, because it said who voted on what and, from the step's direction, how.

## Consequences

- No event says how a person voted on an item.
- The follow-up timeline can't say which item a vote moved a finding by.

## Walk-back options

- **If the timeline needs the item** — name the item and drop the actor, as a second look's step does.

## Links

- Decision 0008 — second looks are blind.
- Decision 0010 — people who answered are named only to those who may see answers.
- Decision 0019 — answers and votes keep the weight they were given with.
