# Decision 0057 — A finding seen only as its square isn't placed more closely through its records, its title or a distance

**Status:** Proposed.

**Current architecture:** [Location sensitivity, "Queries for a reader who sees only the square"](../sensitivity.md#queries-for-a-reader-who-sees-only-the-square).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of protected findings shown to most readers only as a 1 km square (Decision 0005), facing ways round the square that don't carry a position at all, we chose to leave a record's link to such a finding out on both pages, to match a title search against a title with its positions hidden, and to give the distance to a named place only for an exact position, and we judged scan coverage safe as it is, to keep the square as exact as such a reader gets, accepting that those readers see less of how findings and records connect.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choices were built. The code does what it describes: `records.linked_findings` lists only findings the reader sees exactly, `GET /findings?q=` matches `title_public` for the rest, `FindingHead.tsx` shows the distance only for an exact position, and coverage counts results as given (`services/squares.py`).

Decision 0005 generalised a protected finding to its 1 km square for readers who may not see it exactly. Decision 0021 guarded what is written and drawn beside such a finding. Four more ways in were closed, or judged harmless, as the build went on:

- **A record's findings.** On 2026-11-11, commit `9443943` made `GET /records/{id}/findings` "a route of its own because a record's page is the same for everyone and this is not", listing only the findings the viewer sees exactly. The contract said (line 283 at `d57a830`) that the list leaves out "every finding the viewer doesn't see exactly, because naming the record would place the finding as closely as the record is placed: its own page leaves the link out for them (`redacted`)."
- **A title search.** On 2026-11-11, commit `94b1030` hid positions written in a title from those who see only the square, and added: "Title searches match a stored title_public for them, so no search can read a hidden position." The contract said (line 416): "A title search matches `title_public` for them, so it can't read a hidden position out a figure at a time."
- **A distance.** On 2026-11-11, a review of a finding's page (commit `a018d17`) had "A square's nearest place ... named without a distance". The contract said (line 525): "The distance to the place is given only for an exact position, because one measured from the middle of a square would look more exact than the square is."
- **Scan coverage.** The contract said (line 170), from 2026-11-10 (commit `1ef6c61`): "Coverage counts each result as it was given: a square stays marked after the finding marked there is hidden, withdrawn or deleted, because a survey keeps only a count of findings. It shows no more than that somebody marked something in a public 1 km square."

## Decision

1. A record's linked findings leave out every finding the viewer doesn't see exactly, and that finding's page leaves out the record for them.
2. A title search matches the title with its positions hidden for every finding the reader doesn't see exactly.
3. A finding's page gives the distance to the nearest named place only for an exact position.
4. Scan coverage isn't reconciled with findings. A square stays marked after the finding marked there is hidden, withdrawn or deleted, which was judged safe because coverage shows no more than that somebody marked something in a public 1 km square.

## Alternatives considered

- **A distance to the nearest place for a square**, as shown before `a018d17` — dropped because a distance measured from the middle of a square would look more exact than the square is.
- **A finding's records on the record's own page, which is the same for everyone** — turned down in `9443943`, which gave the list a route of its own because who may see a finding exactly differs by viewer.

The alternatives weighed for the title search and for coverage were not written down.

## Consequences

- Someone who sees a finding only as its square can't learn its place from the record it is linked to, from guessing a title one figure at a time, or from a distance.
- They also can't see which records support a protected finding, and records' pages say less to them about the findings near them.
- Coverage can show a marked square after its finding is gone. It never shows more than the square.

## Walk-back options

- **If a new route names a finding beside something that has a place** — it needs the same rule. `tests/test_routes.py` names a leak test for every route that returns a position.

## Links

- Decision 0005 — sensitive findings are generalised by viewer.
- Decision 0021 — what is written and drawn beside a protected finding is generalised for each reader.
- Decision 0032 — findings are open or protected.
