# Decision 0067 — A list entry's words are stored once, keyed on its number, from the extract Historic England sent

**Status:** Proposed.

**Current architecture:** [Records](../records.md) and [Ingest](../ingest.md).

**TL;DR.** In the context of a record's page that could say only a name, a grade and a date for anything on the National Heritage List, facing an extract of every list entry's words that has no public address and no stated terms, we chose to keep the words in a table of their own, keyed on the list entry number and filled by a loader a person runs, to achieve one copy that every layer's records share, accepting that nothing is loaded until Historic England's terms are recorded and that the words are as old as the extract.

## Context

Today a record from a National Heritage List layer holds what Historic England's open data holds: the list entry number, a name, a grade, dates and a geometry. It has no description, no address, no monument types and no periods, and its page links to the list entry for the rest. The list's own pages refuse a program.

Historic England sent an extract on request: about 401,000 list entries as MIDAS XML in two archives, 1.83 GB as sent. Each entry has its number, and most have a description, an address, monument types from Historic England's thesaurus with a first and last year for each, and materials. [Records in England](../../sources/records-england.md#list-entries-words-sent-as-an-extract) has the counts. The forces:

- **The terms weren't stated.** The files give the copyright as Historic England and name no licence. A list entry's page says its text is under the Open Government Licence v3.0. [Decision 0007](0007-the-record-index-stores-only-what-licences-allow.md) stores only what a licence allows.
- **The extract has no address to fetch.** Every other bulk source is downloaded by the nightly refresh on Fly. These archives arrived by file transfer and exist on the owner's machine.
- **One entry is more than one record.** A listed building is a record in the points layer and, for 10,080 of them, another in the polygons layer. A World Heritage Site is more than one record where its layer holds it in parts: 27 records for 18 sites.
- **The records are rewritten every week.** A National Heritage List layer's rows are written again from its export at each refresh, and that export will never carry the words.
- **The text is large beside what is held.** The descriptions come to about 510 million characters. The development database, with every source loaded, is 7 GB.
- **The join is nearly whole.** Every scheduled monument, park and garden, battlefield and wreck held joins the extract one to one. Of 379,685 listed buildings held, 379,490 join.
- **The types are what the product lacks most.** No record from the List has a monument type today. The extract gives a scheduled monument its types, of which EARTHWORK is the commonest. The search reads a record's types, the kinds of feature are matched against them, and an investigation's download carries them. The search's column is generated from the record's own columns, so only a type that is on the record is searched.
- **The jobs on Fly reach one bucket.** The jobs app's key is Editor on the elevation bucket and has no role on the other two. Its machines have 2 GB of memory.
- **A source must state its licence.** A loader's source has no default for its licence, its reuse class or its credit, and a test requires a credit for every loader that declares one.

## Decision

1. **A table of its own.** `list_entries` holds one row for each list entry, keyed on the list entry number: the description, the addresses, the monument types each with its first year, last year and phrase, the materials, the kind of designation, and the date the extract was made. A record finds its entry by the number that leads its `external_id`.
2. **One prepared file.** A command run where the archives are reads them one record at a time and writes one compressed file of entries, a line for each. It never reads a file's header, which names a member of staff, so the header stays on the machine the archives came to. The prepared file is what is supplied to a loader.
3. **A reference loader fills the table.** The loader is one of `ingest/reference/`, as OS Open Names is, so it takes the source's lock, writes its `sources` row and its run, replaces its rows in one transaction and refuses a load that would lose most of them. It keeps the entry's point as the row's geometry, which the loader base requires, and leaves out and counts an entry with no point in the British Isles.
4. **A person runs it.** The loader reads the prepared file from a folder named by a setting, a local folder or an `s3://` address, as the terrain mirror's setting is. On Fly that is a prefix of the elevation bucket, which the jobs app's key already reaches. A loader can declare that its files are supplied by hand. The nightly refresh leaves such a loader out whether or not a file is there, and the refresh's report doesn't call it overdue. It runs when someone asks for it, after a new extract arrives.
5. **Nothing is loaded before the terms are recorded.** The loader declares no source, and isn't registered, until Historic England's licence and credit are in `docs/sources/records-england.md`. No command can run it before then, and no prepared file is put where it could be read.
6. **The page reads the words, and lists don't.** `GET /records/{id}` gives the entry's description, addresses and materials, with the extract's date, for a record whose source is a National Heritage List layer. Lists, tiles, a finding's card and a download of records carry none of it.
7. **The types and periods go onto the record.** The loader works out each entry's periods from the years of its types, by a table of years for the periods from Neolithic to modern, with years before the Neolithic given as prehistoric, so a range that spans the Neolithic's start gets both. One statement then copies types and periods from `list_entries` onto the records that carry an entry's number. It runs at the end of a load, and for each batch of a National Heritage List layer's write, in the batch's own transaction, since that write replaces both columns and commits batch by batch. They are copied, not joined when read, because the search's column is generated from the record's own.
8. **The descriptions aren't searched at first.** The search index holds a record's name, its types and its summary. A description is read on the record's page and isn't indexed.
9. **The text is kept as sent, with one cut.** A line reading "MAP EXTRACT" and the sentence that follows it are dropped, since they point at a map that wasn't sent. The notices that open some scheduled monuments' descriptions stay, because they say how the record was made.
10. **An entry is loaded once.** An entry appears twice in 138 cases: 94 entries of another kind are repeated in the listed buildings' files, and 44 listed buildings are there twice. The prepared file holds one line for a number, and the command that writes it stops if two copies of an entry disagree.
11. **The page says how old the words are.** It gives the extract's date, and says so when the list entry was amended after that date, which the open data's own date for the record shows.

## Alternatives considered

- **Columns on `records`** — rejected because a listed building's description would be stored once for its point and again for its polygon, every weekly rewrite of 400,000 rows would carry 500 MB of text that hadn't changed, and each National Heritage List connector would have to read the archives.
- **The description in a record's `summary`** — rejected because lists, cards and the search index all read `summary`, and a park's description runs to a median of 11,000 characters.
- **Loading from the laptop into the live database** — rejected because the runbook keeps the database's address and password with the two apps on Fly, and a load from a laptop would put them on one.
- **Running the loader on a web machine** — rejected because the load would share the memory that serves visitors, and a machine that suspends itself when nobody is visiting could cut a long run.
- **Supplying the archives as sent** — rejected because a folder in a bucket hands over a whole object at once, and an archive of 1.7 GB doesn't fit a jobs machine's 2 GB of memory. The prepared file is compressed, and is unpacked as a stream. The archives also carry the header.
- **A bucket other than the elevation's** — rejected because the jobs app's key would need a new role, and the jobs app is the one that holds Defra's login.
- **Each connector looking its entries up as it writes** — rejected because a connector has no database session, and one statement after the write does the same with no entry held in memory.
- **The Roman roads connector's rule for years** — rejected as it stands because it knows four periods, from Iron Age to medieval, and reads a range of 0 to 0 as Roman. The new table of years serves both, and the roads keep their own reading of 0 to 0.
- **Keeping the archives on the jobs volume** — rejected because the volume has 10 GB, about half of it in use, and a volume is reached only through a running machine.
- **A connector whose rows are records** — rejected because the entries aren't new records. They are more words for records already held, and a second record for the same thing would double it on the map.
- **Indexing the descriptions for search from the start** — rejected for now because the index would grow by an amount nobody has measured, and the types already let a search for a kind of monument find it.
- **Waiting for the terms before designing anything** — rejected because the design stores nothing of Historic England's, and the terms may take weeks.

## Consequences

- A record's page can say what the thing is in Historic England's own words, with its address, and a scheduled monument gains its types and periods.
- One more table, about 400,000 rows and several hundred megabytes, in the live database and in every preview's copy of it.
- The words are a snapshot. They go stale as the list changes, until someone asks Historic England for a new extract and runs the loader again.
- A load needs a person, to prepare the file, put it in the bucket and start the run.
- A load replaces every row in one transaction, so for its length the table takes about twice its room on a disk billed by the gigabyte.
- The extract's types and periods reach an investigation's download with the record, so the terms have to allow that too.
- The elevation bucket holds a file that isn't elevation, under a prefix of its own.
- If Historic England's terms forbid storing or showing the words, the table stays empty and the page stays as it is.

## Walk-back options

- **If the terms allow less than the design shows** — leave out what they forbid at the loader, since each part is a column of its own.
- **If the fields join the Open Data Hub layers** — read them in the connectors as any other field, and drop the table and its loader.
- **If people ask to search the words** — measure the index on a copy of the database, then add the description to it at the lowest weight.

## Links

- [Decision 0007](0007-the-record-index-stores-only-what-licences-allow.md) — the record index stores only what licences allow.
- [Decision 0043](0043-a-download-removes-the-copy-it-replaces-before-it-fetches-and-its-partial-file-when-the-disk-fills.md) — why the jobs volume holds one copy of each source's file.
- [Plan: a list entry's own words](../../plans/a-list-entry-s-own-words.md) — the order of the work.
