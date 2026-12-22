# Plan — A list entry's own words: the description, address, types and periods Historic England sent, on the record

**Status:** Proposed.

## Goal

A record from the National Heritage List says what its list entry says: the description and the address on its page, and its monument types and periods on the record, where the search and the kinds of feature read them. The words come from the extract Historic England sent on 2026-12-22. [Decision 0067](../architecture/decisions/0067-a-list-entry-s-words-are-stored-once-keyed-on-its-number-from-the-extract-historic-england-sent.md) records the design.

This is the work that [the plan to say more about a heritage record](say-more-about-a-heritage-record.md) waited on Historic England for. That plan keeps the photographs and the sentences from outside collections.

## Prerequisites

- The owner's approval of this plan and of Decision 0067, which is proposed.
- The owner's answer to question 2, for WS2 to WS4 to start before the terms are known.
- For WS5, and for any real entry in the repository: Historic England's terms for the extract. They weren't stated with the files. The reply that asks for them is Draft 1b in [Owner actions](owner-actions.md), WS6, and isn't sent.

## What exists (2026-12-22)

- **The extract.** Two archives on the owner's machine, 1.83 GB and not compressed: 47 files of listed buildings and five of the other designations, as MIDAS XML. [Records in England](../sources/records-england.md#list-entries-words-sent-as-an-extract) says what each record carries. None of it is stored, and it is in no repository.
- **The records it joins.** The development database holds every National Heritage List layer. Each scheduled monument, park and garden, battlefield and wreck in it joins the extract one to one on the list entry number. Of its 379,685 listed buildings, 379,490 join, and seven entries in the extract join nothing held. A World Heritage Site's records carry the entry number with the part's name after it, and the extract has no description for any of them. The layers of building preservation notices and certificates of immunity aren't in the extract.
- **What a record has today.** A name, a grade, dates, a geometry and the link to its list entry. No record from the List has a monument type or a period.
- **What the page shows today.** The category, type, periods, monument types and summary, where the record has them, and "Where it comes from" with the licence and credit. [Records](../architecture/records.md#a-records-page) describes it.
- **Loaders that fill a table other than `records`.** OS Open Names and the two boundary sets are reference loaders. [Ingest](../architecture/ingest.md#reference-loaders) describes their run: one transaction, a `sources` row, a recorded run and a guard against a load that loses most of its rows.
- **What a jobs machine on Fly can read.** The jobs app's key is Editor on the elevation bucket and has no role on the cache or the photos. Its machines have 2 GB of memory, and storage hands over a whole object at once. The terrain mirror's setting takes a local folder or an `s3://` address.
- **What the refresh runs.** Every loader whose source is bulk and enabled, once it is due, which by default is every seven days. A loader that isn't configured is passed over, and a source that is behind is reported as overdue and raises an issue.
- **What a source must declare.** Its licence, its reuse class and its credit, with no default, and a test requires a credit for every loader that declares a source.

## Design

Decision 0067 has the choices and what was set aside. In short:

- A table, `list_entries`, keyed on the list entry number, holds each entry's description, addresses, types with their years and phrases, periods, materials, kind of designation and the extract's date.
- A command on the laptop turns the archives into one compressed file of entries, without the files' headers. A reference loader fills the table from that file. A person runs it, and the nightly refresh never does.
- `GET /records/{id}` gives the entry's words for a record from a National Heritage List layer, and the page shows them under "From the list entry", credited and dated.
- One statement copies each entry's types and periods onto the records that carry its number, after a load and with each batch of a National Heritage List layer's write.
- The loader declares no source and can't be run until Historic England's terms are recorded.

## Where things stand (2026-12-22)

- WS1 The terms: waiting. The reply that asks for them is drafted and not sent.
- WS2 The table, the prepared file and the loader: not started. Needs the owner's answer to question 2.
- WS3 The record's page: not started.
- WS4 Types and periods on the record: not started.
- WS5 The live load: not started. Needs the terms and the three before it.

## Workstreams

### WS1 — The terms

**Status:** Waiting. Draft 1b in [Owner actions](owner-actions.md), WS6, asks Historic England for the terms, the credit, what may be shown and how to get a newer extract. The owner hasn't sent it.

When the answer comes it is recorded in `docs/sources/records-england.md`, and the extract's row in the catalogue of sources gets its reuse class. If the terms allow less than Decision 0067 shows, the decision is rewritten before any more code.

**Exit criteria:**

- Historic England's terms and credit for the extract are in `docs/sources/records-england.md`, with the date of the answer.

### WS2 — The table, the prepared file and the loader

**Status:** Not started. Needs the plan's approval and the owner's answer to question 2, and not the terms.

The model, its place in the data model's page, the command that prepares the file, and a reference loader in `ingest/reference/`. The tests come first, against a fixture of a few entries written by hand in the extract's shape. The fixture copies no real entry's words, since the repository is public and the terms aren't known. Its cases:

- a listed building with two addresses;
- a scheduled monument with a notice and a "MAP EXTRACT" line;
- a park with a long description, and an entry with none;
- the same entry in two files, once agreeing and once not;
- types with years after and before the common era, on a period's first year, and with no years;
- an entry with no point, and one outside the British Isles.

The command reads each file one record at a time, so a file of 106 MB never sits in memory as a tree. It never reads a header. It writes one line for a number, stops when two copies of an entry disagree, and drops the "MAP EXTRACT" line and the sentence after it.

The loader reads the prepared file from the folder a setting names, and unpacks it as a stream, never whole. The file's size isn't measured: the text is about 510 million characters, so it should come to a few hundred megabytes compressed, and the command prints what it wrote. The settings refuse a folder that is the same as the terrain mirror's or the national overview's, or inside either, as they already refuse those two for each other.

The loader works out each entry's periods from its types' years, by a new table of years for the periods from Neolithic to modern. A range that spans the Neolithic's start gets prehistoric as well. The Roman roads connector then shares the table, whose years from the Iron Age to the medieval are the ones it has today, so its present tests still pass. It leaves out and counts an entry without a point in the British Isles. It declares that its file is supplied by hand, and the refresh and its report learn to leave such a loader alone.

Until the terms are recorded the loader declares no source and isn't registered. Its tests run it through a subclass with a made-up source.

**Exit criteria:**

- The command's tests and the loader's pass against the fixture, on real PostGIS, with each case above.
- `fieldclub-ingest list` doesn't name the loader, and no command runs it.
- The settings refuse the prepared file's folder when it is the same as either terrain folder or nested with one, held by a test.
- The Roman roads connector's tests pass unchanged on the shared table of years.
- A loader that says its file is supplied by hand is left out of `fieldclub-jobs refresh-sources` and isn't reported as overdue, with a file there and without, held by tests.
- The data model's page and the ingest page describe the table, the command and the loader, and the layout page has a line for each new module.

### WS3 — The record's page

**Status:** Not started. Needs WS2, and the owner's answer to question 2.

`GET /records/{id}` gains the entry's words for a record whose source is a National Heritage List layer, and nothing for any other. The page shows them under "From the list entry": the addresses, then the description with its line breaks, then the materials, with Historic England's credit, the extract's date and the link to the entry. A long description is folded after its first paragraphs. When the record's own date is later than the extract's, the page says the entry has been amended since.

Lists, tiles, a finding's card and a download of records are unchanged.

**Exit criteria:**

- A listed building's page and a scheduled monument's each show the description and address from the fixture, credited and dated, in a browser test.
- A description longer than the fold shows its first paragraphs and opens in full, and a short one isn't folded.
- A record dated after the extract says the entry has been amended since, and one dated before doesn't.
- A record with no entry in the table shows what it showed before.
- The API's page and the records page describe the new field and the new section.

### WS4 — Types and periods on the record

**Status:** Not started. Needs WS2, and the owner's answer to question 2.

One statement copies types and periods from `list_entries` onto the records whose `external_id` leads with an entry's number. The loader runs it at the end of a load. The runner runs it for each batch of a National Heritage List layer that it writes, before that batch is committed, because the write replaces both columns with what the export has, which is nothing, and a search mustn't lose a layer's types while the layer is being written. A layer with no entries in the table, such as the building preservation notices, is written as it is today.

**Exit criteria:**

- After a load, a scheduled monument held carries its entry's types and periods, from the fixture, and a search for one of its types finds it.
- While its layer is written again, and after, the record carries them: a test reads a record between two batches.
- A record whose entry is missing is written as it is today, and a layer's run with an empty table writes what it writes today, held by the connectors' present tests.

### WS5 — The live load

**Status:** Not started. Needs WS1, WS2, WS3, WS4 and the owner's answer to question 3.

1. The loader declares its source, with the licence, the reuse class and the credit from Historic England's answer, gets its entry in the credits, and is registered. This is a code change of its own.
2. The prepared file is made on the owner's machine and put under `supplied/list-entries/` in the elevation bucket, and the jobs app is given the setting that names that folder.
3. The loader runs once on a jobs machine on Fly, started by hand.

- Before the load, the table's size is measured on a laptop's database with the whole extract loaded.
- After it, the count of rows is checked against the extract's 401,346 entries, less any left out, and a listed building, a scheduled monument and a park are opened on the live site.
- The previews' copy of the live database takes the table at its next daily copy.

**Exit criteria:**

- The live site shows a scheduled monument's description, address, types and periods, credited to Historic England with the extract's date.
- The table's size on the live database is written here.
- The source's row, with its licence and credit, shows wherever the site credits its sources.

## Decisions to write

None beyond Decision 0067. It is accepted when WS5's first exit criterion is met.

## Risks

| Risk | Impact | Mitigation |
|------|--------|------------|
| Historic England's terms forbid storing or showing the words, or never arrive | High | Nothing is loaded before they are recorded. WS2 to WS4 build against a fixture written by hand, so the cost is the work alone |
| The terms allow some fields and not others | Medium | Each field is a column of its own, and the loader leaves a column out |
| The words go stale as the list changes | Low | The page gives the extract's date, says when an entry was amended since, and links to the entry. The draft reply asks how to get a newer extract |
| A description holds something not meant for publication | Medium | The draft reply asks. The scheduled monuments' descriptions were read for their shape alone, and nobody has read them for content |
| The table is larger than expected | Low | It is measured on a laptop before the live load. The development database is 7 GB, and the text is about 510 million characters before compression |
| The prepared file is taken for elevation data, or pruned with it | Low | It sits under a prefix of its own, and the settings refuse a folder shared or nested with the mirror's or the overview's, whose code touches only its own |
| The extract's types reach downloads the terms don't allow | Medium | The draft reply asks what may be shown, and names the downloads |

## Left out

- Searching the descriptions. Decision 0067 says why, and what would bring it back.
- Photographs. They aren't in the extract, and Historic England's answer on them is awaited.
- Historic England's research records, the letter's first question, which isn't answered.
- Showing an entry that joins no record held. Seven of the extract's listed buildings do.
- Reading Historic England's pages by script, in any form.

## Open questions for the owner

1. **Will you send Draft 1b, the reply that asks for the terms?** Recommended: yes. It is in [Owner actions](owner-actions.md), WS6.
2. **May WS2 to WS4 be built before the terms arrive?** Recommended: yes. They store nothing of Historic England's, the fixture is made up, and the cost if the terms say no is the work alone.
3. **How does the prepared file reach the elevation bucket?** It is made on your machine, and the keys to the bucket are on Fly. The two ways are an upload through Tigris's dashboard, as you made the photos bucket, or a key for the laptop that you make. Recommended: the dashboard, since it adds no credential and the jobs app's key already reads that bucket.
4. **Should the first load wait for a newer extract?** The files are dated October and November 2026. Recommended: no. The page says how old the words are.

## Phase exit criteria

- [ ] Historic England's terms for the extract are recorded.
- [ ] The loader fills `list_entries` from a prepared file, and the refresh leaves it alone.
- [ ] A record's page shows its list entry's description and address, credited and dated.
- [ ] A scheduled monument carries its types and periods, and a search by type finds it.
- [ ] The live site shows all of it, and Decision 0067 is accepted.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [Decision 0067](../architecture/decisions/0067-a-list-entry-s-words-are-stored-once-keyed-on-its-number-from-the-extract-historic-england-sent.md) — the design.
- [Records in England](../sources/records-england.md#list-entries-words-sent-as-an-extract) — what the extract holds.
- [Owner actions](owner-actions.md), WS6 — the letters to Historic England.
- [Say more about a heritage record](say-more-about-a-heritage-record.md) — the plan this work came out of.
- [Records](../architecture/records.md) and [Ingest](../architecture/ingest.md) — the areas this changes.
