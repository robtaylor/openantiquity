# Decision 0054 — A handle given up is held back for a year, and an account holds back at most three

**Status:** Proposed.

**Current architecture:** [Accounts and drafts, "Handles and display names"](../accounts.md#handles-and-display-names).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of handles that appear in `@mentions` and in `/u/<handle>` links, facing a handle given up and taken at once by a stranger, who would then receive the old mentions and links, we chose to hold a given-up handle back from everyone else for a year, let whoever gave it up take it back, and hold back only an account's latest three, to keep old references from passing to someone else without letting one account reserve names, accepting that a handle someone gave up can't be had by anyone else for a year.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `auth/handles.py` sets `HANDLE_COOLING_OFF` to 365 days and `MAX_HELD_BACK_PER_ACCOUNT` to 3, kept in `released_handles`, and a taken handle is refused as `handle_held_back`.

The security review of 2026-11-12 (commit `5617503`) brought in the hold: "a handle given up is held back for a year (released_handles)". The fixes to that review the same day (commit `fa71fd9`) capped the handles an account holds back. The contract said (line 315 at `d57a830`): "A handle given up, by a change or by deleting the account, is held back from everyone else for a year (`released_handles`, `handle_held_back`); whoever gave it up may take it back, and an account holds back only its latest three, so changing name again and again can't reserve names."

The module's docstring gives the reason for the hold: it is there "so old `@mentions` of it and links to `/u/<handle>` don't pass to a stranger at once."

Decision 0017 reserved the project's own names. That reservation, and the comparison of names by their look-alike skeleton, are not this record's subject.

## Decision

1. A handle given up, by a change or by deleting the account, was held back from everyone else for a year.
2. Whoever gave it up could take it back.
3. An account held back only its latest three given-up handles.

## Alternatives considered

- **No cap on the handles an account holds back**, as built in `5617503` — capped in `fa71fd9`, because changing name again and again would reserve a name each time.

Why a year, and what else was weighed for the hold itself, wasn't written down.

## Consequences

- An `@mention` or a link to a profile keeps pointing at no one, or at the same person, for at least a year after the handle is given up.
- A handle someone gave up four changes ago is free for anyone.
- A deleted account's handle is free for anyone after a year.

## Walk-back options

- **If held handles get in people's way** — shorten `HANDLE_COOLING_OFF`.

## Links

- Decision 0017 — the public name, and the project's names reserved.
