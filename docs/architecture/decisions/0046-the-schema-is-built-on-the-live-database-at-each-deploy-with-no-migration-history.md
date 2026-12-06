# Decision 0046 — The schema is built on the live database at each deploy, with no migration history

**Status:** Proposed.

**Current architecture:** [Data model, "Creating the schema"](../data-model.md#creating-the-schema).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of a schema that changes as the site is built, facing the choice between a migration history and a step that builds what the database lacks, we chose to run `create_schema` from the models and `extras.sql` at each deploy, with no migration history, in place of the Alembic history the contract first planned, accepting a reason for the change that was never written down.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: each deploy's release command runs `db.create_schema()`, which builds what the database lacks from the models and `models/extras.sql`, and there is no migration tool in the backend.

The contract's first version, on 2026-11-10 (commit `8c85b74`, line 67), said: "Until the first release there's no migration history. `fieldclub.db.create_schema()` builds everything from the models plus `models/extras.sql`. Alembic starts at the first deploy." The module's docstring in `db.py` still says "Until the first release there's no migration history".

On 2026-11-13, commit `793ae4e` replaced the sentence about Alembic with a description of the release. From then on the contract said (line 97 at `d57a830`): "There's no migration history. Every deploy runs `fieldclub-release` ... once, before any machine is replaced." Neither the commit nor the contract gave a reason for dropping Alembic.

## Decision

1. There was no migration history. Each deploy's release command ran `create_schema`, which created what the database lacked from the models and `models/extras.sql`, on the live database while the old version still served.
2. Running the step again changed nothing.

## Alternatives considered

- **Alembic from the first deploy** — the contract's plan until 2026-11-13 (commit `8c85b74`, line 67). It was dropped in commit `793ae4e`, which gave no reason.

Why a migration tool was set aside wasn't written down.

## Consequences

- A change that `create_all` and the guarded statements in `extras.sql` can't express, such as a rename or a change of a column's type, has no place in the release.
- A failed deploy can be run again, because the step is safe to repeat.

## Walk-back options

- **If a change needs a rename, a drop or a change of type** — write it as a guarded statement in `extras.sql`, or bring in a migration tool from that release on.

## Links

- Decision 0071 — the lock timeout and checks validated outside the locking transaction.
- Decision 0027 — the release checks the terrain mirror before it touches the schema.
- Decision 0033 and Decision 0035 — how a version treats stored values a later one added.
