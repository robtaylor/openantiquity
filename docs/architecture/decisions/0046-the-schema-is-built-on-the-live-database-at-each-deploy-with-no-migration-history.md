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

**TL;DR.** In the context of a schema changed by every few deploys while the old version still serves, facing a schema step that queued every query on a table behind one long query, we chose to build what the database lacks from the models and `extras.sql` at each deploy, under a 5-second lock timeout and with no table scanned under the strongest lock, rather than keep a migration history, to keep the site answering through a deploy, accepting that the schema step only ever adds.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `db.create_schema()` runs in the release command of every deploy, `SCHEMA_LOCK_TIMEOUT_MS` is 5,000, and a vocabulary check is made again `NOT VALID` and validated in a second transaction.

The contract's first version, on 2026-11-10, said: "Until the first release there's no migration history. `fieldclub.db.create_schema()` builds everything from the models plus `models/extras.sql`. Alembic starts at the first deploy."

On 2026-11-12, commit `16b9bc7` found that the release ran `create_schema` while the old version served, that `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` took an `ACCESS EXCLUSIVE` lock even when the columns existed, and that with no `lock_timeout` one long query made it wait while every other query on the table queued behind it. The activity kind check was rebuilt only when it lacked one value, which worked once for one kind.

On 2026-11-13, commit `793ae4e` replaced the contract's sentence about Alembic with a description of the release, and the contract said from then on (line 97 at `d57a830`): "There's no migration history." It went on: "A vocabulary check whose values differ from its enumeration's is dropped and added again `NOT VALID`, which scans no rows, and a second transaction validates it, which lets reads and writes go on." Neither the commit nor the contract gave a reason for dropping Alembic.

## Decision

1. There is no migration history. Each deploy's release command runs `create_schema`, which creates what the database lacks from the models and `models/extras.sql`, on the live database while the old version still serves.
2. It works under an advisory lock, and each wait for a lock on a table is limited to 5 seconds. A longer wait fails the run, and the transaction changes nothing.
3. Every `ALTER TABLE` in `extras.sql` that adds columns runs only when one of them is missing.
4. A vocabulary check whose values differ from its enumeration's is dropped and added again `NOT VALID`, and a second transaction validates it, so no table is scanned under the strongest lock.

## Alternatives considered

- **Alembic from the first deploy** — the contract's plan until 2026-11-13 (commit `8c85b74`, line 67). It was dropped in commit `793ae4e`, which gave no reason.
- **The schema step without a lock timeout**, as built before `16b9bc7` — replaced because a long query made every other query on the table queue behind the deploy.
- **A check rebuilt when it lacked a known value, under the strongest lock**, as built before `16b9bc7` — replaced because it worked once for one kind, and validating a check under `ACCESS EXCLUSIVE` scans the table while nothing else can read it.

Why a migration tool was set aside in favour of an additive schema step wasn't written down.

## Consequences

- A deploy that can't get its locks within 5 seconds fails and leaves the old version serving.
- The schema step only ever adds. It drops no table, column or index, renames nothing and changes no column's type, so such a change needs work by hand outside the release.
- Every column `extras.sql` adds must be nullable or have a default, and a backfill is a command of its own.
- Running the step again changes nothing, so a failed deploy can simply be run again.

## Walk-back options

- **If a change needs a rename, a drop or a change of type** — write it as a guarded statement in `extras.sql`, or bring in a migration tool from that release on.

## Links

- Decision 0027 — the release checks the terrain mirror before it touches the schema.
- Decision 0033 and Decision 0035 — how a version treats stored values a later one added.
