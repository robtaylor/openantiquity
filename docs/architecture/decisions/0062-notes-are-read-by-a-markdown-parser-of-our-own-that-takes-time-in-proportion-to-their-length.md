# Decision 0062 — Notes are read by a Markdown parser of our own that takes time in proportion to their length

**Status:** Proposed.

**Current architecture:** [Investigations and scanning, "The page"](../investigations.md#the-page).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of investigation notes written by members and read by anyone, signed out included, facing text that could carry HTML or make a parser take quadratic time in a reader's tab, we chose a small Markdown subset parsed by our own code into plain data, rendered as React elements, with every search remembered and every look ahead drawn from one budget, to keep a note's text only text and its reading time in proportion to its length, accepting a parser to maintain and a subset of Markdown.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `features/investigations/notesSyntax.ts` parses headings, paragraphs, lists, strong, emphasis and links into data, `Markdown.tsx` renders it, `BUDGET_PER_CHAR` is 40, `MAX_DEPTH` is 8 and an address is at most 2,048 characters.

Investigations were built on 2026-11-11 (commit `7fea9e3`) with "Markdown notes (parsed by hand, rendered as elements, never as HTML)". The same day, commit `5bc15e7` found that "Unclosed emphasis or links made the hand-written Markdown parser quadratic, so one member's 50,000-character note could hold a reader's tab for seconds." It remembered each search for a closer or a link's `](` for the rest of the paragraph, drew every look ahead from one budget, and capped nesting and addresses. The interface fixes of the security review on 2026-11-12 (commit `a32624a`) made the heading pattern stop backtracking.

The contract said (line 563 at `d57a830`): "Notes come from other members and are read signed out, so the parse takes time in proportion to the note's length whatever it holds".

## Decision

1. Notes, and every item's own note, were read with a small Markdown parser of the project's own: headings, paragraphs, lists, strong, emphasis and links. Anything else Markdown has was shown as written.
2. The parser yielded plain data that was rendered as React elements, so HTML in a note stayed as the characters it was, and a link became one only for an http or https address.
3. The parse took time in proportion to the note's length whatever it held: each search was remembered for the rest of the paragraph, every look ahead drew on a budget of 40 characters per character of the note, emphasis nested at most eight deep, and an address was at most 2,048 characters.

## Alternatives considered

- **The hand-written parser without a budget**, as first built in `7fea9e3` — changed in `5bc15e7`, because unclosed emphasis or links made it quadratic.

The alternatives weighed against writing a parser at all were not written down. The plan that asked for this record names a Markdown library as the other way, but no record says one was weighed.

## Consequences

- A note can't run script or carry markup into a reader's page.
- A long or hostile note costs a reader time in proportion to its length.
- Notes support only part of Markdown. Tables, images and code blocks show as written.
- The parser is the project's own to maintain and test.

## Walk-back options

- **If members need more of Markdown** — add it to the parser under the same budget, or adopt a library that renders to elements and has a linear-time guarantee.

## Links

- Decision 0021 — positions written in notes are generalised for each reader.
