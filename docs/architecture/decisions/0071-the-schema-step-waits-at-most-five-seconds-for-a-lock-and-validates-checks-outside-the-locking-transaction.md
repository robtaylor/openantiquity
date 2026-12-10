# Decision 0071 — The schema step waits at most five seconds for a lock and validates checks outside the locking transaction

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

**TL;DR.** In the context of a schema step that runs on the live database while the old version still serves (Decision 0046), facing a step that queued every query on a table behind one long query, we chose to limit each wait for a lock to 5 seconds, to skip a column change whose columns exist, and to add a changed vocabulary check `NOT VALID` and validate it in a second transaction, to keep the site answering through a deploy, accepting that a deploy which can't get its locks fails.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `db.SCHEMA_LOCK_TIMEOUT_MS` is 5,000, each `ALTER TABLE` in `extras.sql` that adds columns runs only when `fieldclub_has_columns` finds one missing, and `_sync_enum_checks` adds a check `NOT VALID` that `_validate_checks` validates in a second transaction.

On 2026-11-12, commit `16b9bc7` found that the release ran `create_schema` while the old version served, that "ALTER TABLE ... ADD COLUMN IF NOT EXISTS takes an ACCESS EXCLUSIVE lock even when the columns exist, and with no lock_timeout a long query made it wait while every other query on the table queued behind it." It also found that the activity kind check "was rebuilt only when it lacked the text shape_extended, which worked once for one kind." It set the lock timeout to five seconds, "so a deploy that can't get its locks fails, changes nothing, and leaves the old version serving", skipped each `ALTER TABLE` whose columns were there, and made again any check whose values differed from its enumeration's, "adding it NOT VALID and validating it in a second transaction so the table isn't scanned under the strongest lock."

The contract said (line 97 at `d57a830`): "A vocabulary check whose values differ from its enumeration's is dropped and added again `NOT VALID`, which scans no rows, and a second transaction validates it, which lets reads and writes go on."

## Decision

1. The schema step, which already ran under an advisory lock, limited each wait for a lock on a table to 5 seconds. A longer wait failed the run, and the transaction changed nothing.
2. Every `ALTER TABLE` in `extras.sql` that added columns ran only when one of them was missing.
3. A vocabulary check whose values differed from its enumeration's was dropped and added again `NOT VALID`, and a second transaction validated it.

## Alternatives considered

- **The schema step without a lock timeout**, as built before `16b9bc7` — changed because a long query made every other query on the table queue behind the deploy.
- **A check rebuilt only when it lacked one known value** — changed in `16b9bc7` because it worked once for one kind.

## Consequences

- A deploy that can't get its locks within 5 seconds fails and leaves the old version serving.
- A changed check is validated while reads and writes go on.

## Walk-back options

- **If deploys fail too often on the timeout** — raise `SCHEMA_LOCK_TIMEOUT_MS`, or deploy when the site is quiet.

## Links

- Decision 0046 — the schema is built at each deploy, with no migration history.
