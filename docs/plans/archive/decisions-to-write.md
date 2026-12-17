# Plan — Decisions to write: record the reasons the build contract held

**Status:** Implemented (2026-12-17).

<!--
Status lifecycle:
  Proposed → Active → Implemented (YYYY-MM-DD)
  (also: Deferred; Withdrawn (YYYY-MM-DD) if dropped)
The first word must be one of these; doctool.py lint checks it.
Update in place; don't stack past states.
When Implemented or Withdrawn, move this file to docs/plans/archive/ with
  uv run docs/scripts/doctool.py archive docs/plans/<this-file>.md
so links to and from it are repointed.
-->

## Goal

Write a decision record for each choice whose reason was held only by `docs/ARCHITECTURE.md`, the build contract. The area docs replaced the contract on 2026-11-30, and an area doc holds no reasons. Each reason below is quoted as the contract gave it, so removing the contract lost none of them.

## Prerequisites

- The area docs under [`architecture/`](../../architecture/README.md) say what the code does today for each choice.
- The contract's last version is in the repository's history, at commit `d57a830`. The line numbers below are its.

## Where things stand (2026-12-17)

- WS1 The reasons, by topic: done. 35 entries were kept from a reading of the whole contract against every decision record. An entry was left out when a record already holds its reason. On the owner's word, the drafts written for them were replaced on 2026-12-15 by one record, [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), with a numbered point for each rule. Each entry below names its point. The owner accepted the record on 2026-12-17. Line 520's entry is struck: it has no point, because features now add sources and layers of their own to the main map's style, so the contract's reason no longer describes the code.
- WS2 Records that need a successor: done. The owner accepted both successors on 2026-12-17. [Decision 0048](../../architecture/decisions/0048-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md) superseded Decision 0001 and [Decision 0049](../../architecture/decisions/0049-terrain-tiles-are-rendered-from-raw-elevation-and-the-map-opens-on-multi-direction-shade.md) superseded Decision 0006, and both old records are in the archive.

## Workstreams

### WS1 — The reasons, by topic

**Status:** Done. The owner accepted Decision 0047 on 2026-12-17.

Each entry gives the contract's line, the sentence quoted exactly, the choice it explains, and the area doc that describes the behaviour today. One record may take several entries of a topic. The plan expected the owner to say which alternatives were weighed. Decision 0047 found none on record unless a point names one.

#### Schema and deploys

- **97** — "A vocabulary check whose values differ from its enumeration's is dropped and added again `NOT VALID`, which scans no rows, and a second transaction validates it, which lets reads and writes go on." Choice: the schema is changed online with no migration history, under a 5-second lock timeout and with no table scan inside the locking transaction, rather than with versioned migrations. No record says why there is no migration tool. Area doc: [Data model](../../architecture/data-model.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), points 26 and 27.
- **100** — "Assert assumptions. A wrong assumption about an upstream payload should fail loudly in ingest, not write bad rows." Choice: ingest fails a run rather than storing doubtful rows. Area doc: [Ingest, the refresh and jobs](../../architecture/ingest.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 28.

#### The edge: addresses, caching, tiles

- **248** — "The header is believed from any sender, so it is safe only because every request comes through the proxy: the service binds `0.0.0.0`, and Fly's private network, which is IPv6 and bypasses the proxy, reaches only a service bound to the machine's private address. Binding `::` or `fly-local-6pn` would let another machine in the organisation choose its own address." Choice: the bind address is a security control. Decision 0018 records trusting `Fly-Client-IP`, not why the bind address must stay `0.0.0.0`. Area doc: [The API](../../architecture/api.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 1.
- **256** — "A response that sets no cache policy of its own is sent `private, no-cache` with `Vary: Cookie`, because most answers depend on who is asking." Choice: private-by-default caching, with a short public allow-list. Area doc: [The API](../../architecture/api.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 2.
- **285** — "Tile endpoints sit outside `/api/v1` so a CDN can cache them by path." and "One map panned hard asks for about 1,200 a minute, and several people can share an address; the tile threads' queue is what keeps drawing within the server's means:" Choice: the 2,400-a-minute tile limit per address, sized loose on purpose, with the render queue as the real guard. Decision 0001 gives a different reason for the path (a later split of the service). Area doc: [The API](../../architecture/api.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), points 3 and 34.
- **418** — "Findings reach the map through `GET /findings?bbox=&format=geojson`, not through cacheable tiles, because the answer depends on the viewer." Choice: findings as per-viewer GeoJSON, never vector tiles. Area doc: [Location sensitivity](../../architecture/sensitivity.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 17.

#### Sign-in

- **307** — "A cookie rather than a server-side row binds the flow to the browser that started it, which stops a callback address being replayed into someone else's browser, and costs no write per click." Choice: OAuth state in a signed cookie, not a table. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 4.
- **307** — "Only Google's and Apple's verified addresses count as verified, and Microsoft's only with the domain-owner flag (`xms_edov`), because a Microsoft directory can set any address." Choice: which providers may link accounts by email. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 5.
- **307** — "Addresses are CITEXT, and Postgres `lower()` folds a few non-ASCII capitals to ASCII letters (`İ` to `i`), so an address the database matches counts as the same only when the two differ in nothing but ASCII case." Choice: a second, stricter comparison on top of CITEXT before linking. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 6.
- **311** — "`POST /auth/email/start` stores a SHA-256 of a fresh token and emails the link for any well-formed address, without looking the address up, so the answer never says whether an account has it." Choice: no account enumeration through the email link. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 7.
- **311** — "Three links an hour per mailbox for each caller, an IPv6 caller counted by its /48, twenty per mailbox from all callers together, counting `ann+tag@` as `ann@`, and ten per caller, so one stranger can't use up an address's budget and lock its owner out." and "A browser that has signed in to the mailbox by link before asks from a budget of its own, ten an hour, outside the shared twenty, so strangers on many addresses can't lock it out either". Choice: the layered email-link budgets and the known-browser cookie. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 9.
- **311** — "The token is in the link's fragment, so it stays out of server logs." Choice: fragment, not query string. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 8.
- **311** — "A masked address alone can't stop someone sending their own link to a victim and signing the victim in to the sender's account, because anyone can choose an address that masks the same as the victim's." Choice: a link opened in another browser needs the address typed in full, never prefilled (login-CSRF defence). Decision 0022 touches the drafts side only. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 10.
- **315** — "A handle given up, by a change or by deleting the account, is held back from everyone else for a year (`released_handles`, `handle_held_back`); whoever gave it up may take it back, and an account holds back only its latest three, so changing name again and again can't reserve names." Choice: the one-year hold and the cap of three, and the owner's choice of 2026-12-15 to hold a given-up handle for good. Decision 0017 records reserving the project's names, not this or the skeleton matching. Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 11.

#### Account deletion and photos

- **329** — "Their contributions stay, credited to "former member", because they were published under an open licence and other people's work builds on them: findings, answers, evidence, votes, comments, mentions, square surveys and investigation items." Choice: deletion keeps contributions and anonymises them. Decision 0004 records the open licence, not what deletion keeps. The same paragraph also gives "whose row stays so that the same image stays refused to everyone" and "The files are deleted only after the deletion commits, so a failure leaves orphaned files rather than rows without one." Area doc: [Accounts and drafts](../../architecture/accounts.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 35.
- **448** — "The pixels are copied into a new image, turned the way the EXIF orientation says, scaled to at most 4096 pixels across and saved as a JPEG, or a PNG when it has transparency, so no EXIF, GPS, XMP, ICC profile or text survives." Choice: re-encode every upload rather than strip metadata, with one decode at a time per process. Area doc: [Evidence and discussion](../../architecture/evidence-and-discussion.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), points 15 and 24.

#### Privacy beyond the sensitivity decisions

- **283** — "A record's linked findings leave out withdrawn ones, hidden ones for all but their finder and moderators, and every finding the viewer doesn't see exactly, because naming the record would place the finding as closely as the record is placed: its own page leaves the link out for them (`redacted`)." Choice: record-to-finding links are generalised too. Area doc: [Records and search](../../architecture/records.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 18.
- **416** — "A title search matches `title_public` for them, so it can't read a hidden position out a figure at a time." Choice: a separate redacted title column for search. Area doc: [Location sensitivity](../../architecture/sensitivity.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 19.
- **454** — "One caused by a vote names no item, because with the voter as actor it would say how they voted on it, and an item gives its votes only as counts." Choice: vote-caused tier changes are anonymous. Decision 0010 covers second looks, not votes. Area doc: [Activity, notifications and live events](../../architecture/activity.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 22.
- **470** — "Thumbnails are kept only on https and only from YouTube's and Vimeo's image hosts: a page's own image is never kept, because the member chose its site and it would learn who looked at the finding." Choice: no arbitrary third-party images. Area doc: [Evidence and discussion](../../architecture/evidence-and-discussion.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 23.
- **525** — "The distance to the place is given only for an exact position, because one measured from the middle of a square would look more exact than the square is." Choice: no distance for a generalised finding. Area doc: [Evidence and discussion](../../architecture/evidence-and-discussion.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 20.
- **170** — "Coverage counts each result as it was given: a square stays marked after the finding marked there is hidden, withdrawn or deleted, because a survey keeps only a count of findings. It shows no more than that somebody marked something in a public 1 km square." Choice: coverage is not reconciled with findings, judged safe. Area doc: [Investigations and scanning](../../architecture/investigations.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 21.

#### Robustness against untrusted input

- **410** — "GEOS can crash the process on a polygon with an empty hole." Choice: every client geometry is checked for structure before shapely sees it (upstream libgeos/geos#1604). No record. Area doc: [The API](../../architecture/api.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 12.
- **472** — "These fetches use a client of their own with eight connections, so they never take the shared client's." and "end the request's transaction before fetching, so no database connection waits on a stranger's server." Choice: isolating fetches of member-chosen addresses. Area doc: [Evidence and discussion](../../architecture/evidence-and-discussion.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 13.
- **563** — "Notes come from other members and are read signed out, so the parse takes time in proportion to the note's length whatever it holds:" Choice: a home-made linear-time Markdown subset, not a library. Area doc: [Investigations and scanning](../../architecture/investigations.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 14.
- **440** — "A report for an intimate image or an untrue statement about a person carries `due_at`, 48 hours after it was made, because the law gives that long." Choice: legal deadlines drive queue order. The law is cited in `spikes/platform-duties-and-age.md`, but no decision record holds it. Area doc: [Moderation](../../architecture/moderation.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 36.

#### Event stream

- **460** — "The square never leaves the server: a client receives `{id, kind, finding, investigation, actor}` and refetches through the API." and "An event the hub can't check is skipped, never announced unchecked." Choice: events carry ids only, filtered against the signed-out feed, and fail closed. With 580, "An event is a hint, never data to show". Decision 0001 records only that the stream exists. Area doc: [Activity, notifications and live events](../../architecture/activity.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 25.
- **460** — "One address may hold `FIELDCLUB_EVENTS_MAX_PER_ADDRESS` streams, 8 unless set and never more than a quarter of `FIELDCLUB_EVENTS_MAX_STREAMS`, so a few addresses can't take a process's every stream". Choice: per-address stream caps. Area doc: [Activity, notifications and live events](../../architecture/activity.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 16.

#### Ingest and records

- **494** — "A record is a thing, not a feature." Choice: connectors join several features into one record (York's 9,662 features become about 5,200 records, and parkland parts within 2 km are merged). Area doc: [Ingest, the refresh and jobs](../../architecture/ingest.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 29.
- **492** — "Where a layer comes as points and as polygons of the same entries, only one is enabled, so no designation is found twice." Choice: which half of each NHLE pair is enabled. Area doc: [Ingest, the refresh and jobs](../../architecture/ingest.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 30.
- **496** — "They belong in the map layer catalogue, not in `records`, where they would fill search, nearby results and suggestions with polygons that are not sites." Choice: landscape datasets (CRoW, HLC, woodland) are not records. Area doc: [Ingest, the refresh and jobs](../../architecture/ingest.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 31.
- **502** — "A layer with no identifier of its own gets a key from `FeatureKeys` (`adapters/common.py`): a hash of the fields that name the feature and its geometry in the source's own British National Grid coordinates, to a tenth of a metre, so a change of PROJ or datum grid doesn't renumber it." Choice: stable synthetic keys. The same line also gives "which is the Hub's 4.7 GB GeoPackage export because its FeatureServer pages time out near object id 400,000". Area doc: [Ingest, the refresh and jobs](../../architecture/ingest.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), points 32 and 33.
- **170** — "picks at random among the best eight, so people asking at once are spread out." and "The catalogue lists partial tiles at the coast and the borders, so the tile alone would hand out squares at sea or in Wales and Scotland." Choice: how the next square is chosen. Area doc: [Investigations and scanning](../../architecture/investigations.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 37.

#### Interface

- **506** — "A second refused answer stops the whole app at start-up rather than one screen. That is accepted on purpose: the interface and the API ship in one image, so a rollback takes both back together." Choice: strict `/meta` parsing, with the cached-copy retry. Area doc: [The API](../../architecture/api.md). Record: [Decision 0047](../../architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 38.
- **520** — "Features reach the main MapLibre map through `map/mainMap.ts` and draw their own marks over it in DOM and SVG positioned with `map.project`, re-rendered as the map moves (`map/useMapFrame.ts`), so they never change the map's style." Choice: overlays outside MapLibre's style. Area doc: [The map](../../architecture/map.md). No point. The sentence described how the Explore and marking work drew its marks when commit `51f4418` wrote it on 2026-11-11. Three hours later commit `cde5d33` added map sources and layers for coverage and the height profile, and on 2026-11-13 commit `64f8e78` had the map draw a path of more than 200 points. It was never a rule for every feature, so it needs no record.

#### What was left out

About 25 more reasons were left out as lower value. Most are interface details: why a scan result waits for the terrain (566), why the coverage switch stays out of the permalink (573), the record thinning and outline zooms (549), Enter in the search box (553), and the stream's reconnect rules (580). Others are small server mechanisms: unknown hosts are served for health checks (249), the coverage route is rate-limited without a session (269), evidence keeps a record's reference after it leaves the index (148), the folders and locks in the terrain mirror (486), and the download kept for a day (490). Many more sentences explain a mechanism that the code or an area doc makes plain, and were skipped.

**Deliverables:**

- A decision record for each entry or group of entries, written in the past tense, with the alternatives that were weighed, a status set from the code, and a forward-link to its area doc.
- An entry struck from this list with the reason, where the owner judges it isn't worth a record.

**Exit criteria:**

- Every entry has a record or is struck.
- `uv run docs/scripts/doctool.py lint` reports no errors.

### WS2 — Records that need a successor

**Status:** Done. The owner accepted Decisions 0048 and 0049 on 2026-12-17, and Decisions 0001 and 0006 were archived that day.

Two decisions described a rule the code had moved on from by choice, and no later record said so in full.

**Deliverables:**

- **Decision 0001, plain synchronous endpoints.** The terrain tile routes are `async`, which Decision 0016 records as an exception. `safe_fetch` keeps a guarded HTTP client of its own, and one connector builds a client for its certificate, against the decision's third point. No record held why. [Decision 0048](../../architecture/decisions/0048-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md) restates the rule with its three exceptions. See [The API](../../architecture/api.md).
- **Decision 0006, terrain tiles are rendered from raw elevation.** The default view is `multi_shade`, not the combined blend its first point names. No record held the change. [Decision 0049](../../architecture/decisions/0049-terrain-tiles-are-rendered-from-raw-elevation-and-the-map-opens-on-multi-direction-shade.md) restates the decision with that view as the one the map opens on. See [Terrain](../../architecture/terrain.md).

**Exit criteria:**

- Each has a successor record, and the old one is archived with `uv run docs/scripts/doctool.py archive`, or the owner rules that its status line says enough.

## Phase exit criteria

When all of these are true, this plan closes:

- [x] Every entry of WS1 has a decision record or is struck with its reason.
- [x] Decisions 0001 and 0006 each have a successor or a ruling.
- [x] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [`architecture/decisions/README.md`](../../architecture/decisions/README.md): the index, the status legend and the rule that a record is immutable.
- [`../interface-leftovers.md`](../interface-leftovers.md): where the code was found to differ from a decision.
- [`../v1-england.md`](../v1-england.md): WS9, the check that produced this list.
