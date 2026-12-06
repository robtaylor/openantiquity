# Decisions

A decision record captures a choice worth understanding later: the context, the options considered, and the rationale for the one taken. It's the *why* behind a piece of the architecture. The *what the code does now* lives in the [architecture reference](../README.md), one doc per area. Each decision links forward to the area doc it shaped, and each area doc links back to the decisions behind it.

For the full convention, see [Claude Project Discipline — Decision records](https://robtaylor.github.io/claude-project-discipline/decisions.html).

## The rule: immutable and past-tense

A decision record is a record of a choice at the moment it was made, not a description of the system now. Its body is **never rewritten** when the code moves; edit the area doc instead. Only two lines change after acceptance: the `**Status:**` line and the `**Current architecture:**` forward-link.

When a decision itself changes, **write a new record that supersedes the old one**. Set the old one's status to `Superseded by Decision NNNN (YYYY-MM-DD)` and move it to [`archive/`](archive/):

```sh
uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md
```

No dated `## Amendment` blocks. A change to *what the code does* is an area-doc edit; a change to *why* is a new decision.

## Three kinds of claim, aged differently

1. **Why the decision was made.** Past tense, as the state at decision time. Lives here, never rewritten.
2. **What the current architecture is.** Present tense, kept in step with the code. Lives in the area doc.
3. **What's decided but not built yet.** Lives in the area doc's `## Implementation status`, with a plan or issue, and drains into (2) as each piece lands.

Write all three in the same present tense and a reader can't tell *why we did it* from *what the code does* from *what we still intend*.

## Status legend

- **Proposed** — drafted, not yet ratified. Open the body with what the code does today, so the proposal can't be mistaken for reality.
- **Accepted (YYYY-MM-DD)** — the decision is in effect in the code.
- **Accepted (partial) (YYYY-MM-DD)** — ratified and partly built; the area doc's Implementation status says which parts.
- **Superseded by Decision NNNN (YYYY-MM-DD)** — replaced; lives in `archive/`.
- **Withdrawn (YYYY-MM-DD)** — abandoned without replacement; lives in `archive/`.

**Status must match the code.** A Status line is a claim about the codebase. Verify it against the implementation before setting it; don't trust the previous status or that a feature "shipped". Don't bump Proposed → Accepted just because a design merged.

## Index

| # | Title | Status |
|---|---|---|
| [0001](0001-synchronous-endpoints.md) | Plain synchronous endpoints | Accepted (partial) (2026-11-30) |
| [0002](0002-accounts-required-to-save.md) | Accounts are required to save | Accepted (2026-11-30) |
| [0003](0003-confidence-ladder.md) | Confidence is a ladder of rules | Accepted (partial) (2026-11-30) |
| [0004](0004-field-club-is-non-commercial.md) | Field Club is non-commercial | Accepted (2026-11-30) |
| [0005](0005-sensitive-findings-are-generalised-by-viewer.md) | Sensitive findings are generalised by viewer | Accepted (2026-11-30) |
| [0006](0006-terrain-tiles-are-rendered-from-raw-elevation.md) | Terrain tiles are rendered from raw elevation | Accepted (partial) (2026-11-30) |
| [0007](0007-the-record-index-stores-only-what-licences-allow.md) | The record index stores only what licences allow | Accepted (partial) (2026-11-30) |
| [0008](0008-second-looks-are-blind.md) | Second looks are blind | Accepted (2026-11-30) |
| [0009](0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md) | Contributors are 16 or over and there is no private messaging | Accepted (2026-11-30) |
| [0010](0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md) | People who answered are named only to those who may see answers | Accepted (2026-11-30) |
| [0011](0011-the-wikidata-cross-walk-is-stored-but-kept-off-the-map.md) | The Wikidata cross-walk is stored but kept off the map | Accepted (2026-11-30) |
| [0012](0012-the-national-overview-is-built-from-our-own-mirror.md) | The national overview is built from our own mirror | Accepted (2026-11-30) |
| [0013](0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.md) | Moderators hide what others posted and every moderation route needs the welcome step | Accepted (2026-11-30) |
| [0014](archive/0014-a-second-look-s-detail-is-asked-before-it-is-sent.md) | A second look's detail is asked before it is sent | Superseded by Decision 0008 (2026-11-11), before acceptance: the API took the answer alone and its detail after it (point 8). |
| [0015](0015-records-are-hidden-during-a-blind-second-look.md) | Records are hidden during a blind second look | Accepted (2026-11-30) |
| [0016](0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.md) | Terrain requests never wait for elevation and tiles draw on threads of their own | Accepted (2026-11-30) |
| [0017](0017-the-public-name-is-open-antiquity-and-internal-identifiers-stay-fieldclub.md) | The public name is OpenAntiquity and internal identifiers stay fieldclub | Accepted (2026-11-30) |
| [0018](0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md) | Hosting moves to Fly.io with Managed Postgres and Tigris | Accepted (partial) (2026-11-30) |
| [0019](0019-answers-and-votes-keep-the-weight-they-were-given-with.md) | Answers and votes keep the weight they were given with | Accepted (2026-11-30) |
| [0020](0020-sign-in-providers-pictures-are-not-shown.md) | Sign-in providers' pictures are not shown | Accepted (2026-11-30) |
| [0021](0021-what-is-written-and-drawn-beside-a-protected-finding-is-generalised-for-each-reader.md) | What is written and drawn beside a protected finding is generalised for each reader | Accepted (2026-11-30) |
| [0022](0022-signed-out-drafts-belong-to-the-tab-that-made-them.md) | Signed-out drafts belong to the tab that made them | Accepted (2026-11-30) |
| [0023](0023-what-is-drawn-near-a-protected-finding-is-judged-by-distance-and-shown-as-whole-squares.md) | What is drawn near a protected finding is judged by distance and shown as whole squares | Accepted (2026-11-30) |
| [0024](0024-drafts-taken-over-at-sign-in-wait-to-be-sent.md) | Drafts taken over at sign-in wait to be sent | Accepted (2026-11-30) |
| [0025](0025-spend-on-fly-is-watched-by-hand-each-week-and-bounded-by-limits.md) | Spend on Fly is watched by hand each week and bounded by limits | Accepted (2026-11-30) |
| [0026](0026-the-code-is-published-under-the-agpl-version-3.md) | The code is published under the AGPL version 3 | Accepted (2026-11-30) |
| [0027](0027-the-web-app-never-fetches-elevation-and-a-deploy-checks-the-mirror-first.md) | The web app never fetches elevation, and a deploy checks the mirror first | Accepted (partial) (2026-11-30) |
| [0028](0028-a-finding-s-shape-is-its-tapped-points-under-one-fixed-curve-within-size-caps-around-an-anchor-that-stays-put.md) | A finding's shape is its tapped points under one fixed curve, within size caps, around an anchor that stays put | Accepted (2026-11-30) |
| [0029](0029-only-the-finder-changes-a-shape-a-change-keeps-the-second-looks-and-most-of-what-was-looked-at-stays.md) | Only the finder changes a shape, a change keeps the second looks, and most of what was looked at stays | Accepted (2026-11-30) |
| [0030](0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.md) | The privacy guard measures to a protected finding's whole shape, and open shapes near one aren't generalised | Accepted (2026-11-30) |
| [0031](0031-a-point-s-kind-is-switched-by-a-control-or-a-long-press-on-its-handle-and-overlapping-findings-are-picked-by-their-edges.md) | A point's kind is switched by a control or a long press on its handle, and overlapping findings are picked by their edges | Accepted (2026-11-30) |
| [0032](0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.md) | Findings are open or protected, and the restricted level is dropped | Accepted (2026-11-30) |
| [0033](0033-a-version-passes-over-stored-values-a-later-one-added.md) | A version passes over stored values a later one added | Accepted (2026-11-30) |
| [0034](0034-the-drawing-guidance-is-a-list-on-the-map-and-a-line-is-bent-by-dots-on-it-not-by-curve-handles.md) | The drawing guidance is a list on the map, and a line is bent by dots on it, not by curve handles | Accepted (2026-11-30) |
| [0035](0035-a-version-reads-a-stored-class-it-has-no-name-for-as-not-sure.md) | A version reads a stored class it has no name for as not sure | Accepted (2026-11-30) |
| [0036](0036-the-map-puts-findings-first-and-record-counts-are-a-choice.md) | The map puts findings first, and record counts are a choice | Accepted (2026-11-30) |
| [0037](0037-a-problem-report-is-public-so-it-carries-no-place-finer-than-a-one-kilometre-square.md) | A problem report is public, so it carries no place finer than a one-kilometre square | Accepted (2026-11-30) |
| [0038](0038-found-by-is-the-credit-kept-by-is-who-may-change-a-marking-and-keeping-passes-by-offer-and-acceptance.md) | Found by is the credit, kept by is who may change a marking, and keeping passes by offer and acceptance | Accepted (2026-11-30) |
| [0039](0039-other-people-s-changes-to-a-marking-are-suggestions-its-keeper-accepts-or-declines.md) | Other people's changes to a marking are suggestions its keeper accepts or declines | Accepted (partial) (2026-11-30) |
| [0040](0040-an-admin-takes-back-an-orphaned-marking-s-shape-and-never-deletes-the-finding.md) | An admin takes back an orphaned marking's shape and never deletes the finding | Accepted (2026-11-30) |
| [0041](0041-the-admins-shapes-route-alone-sends-the-shape-before-a-change.md) | The admins' shapes route alone sends the shape before a change | Accepted (2026-11-30) |
| [0042](0042-nothing-drawn-and-not-sent-is-replaced-or-thrown-away-without-asking.md) | Nothing drawn and not sent is replaced or thrown away without asking | Accepted (2026-11-30) |
| [0043](0043-a-download-removes-the-copy-it-replaces-before-it-fetches-and-its-partial-file-when-the-disk-fills.md) | A download removes the copy it replaces before it fetches, and its partial file when the disk fills | Accepted (2026-11-30) |
| [0044](0044-the-refresh-writes-down-each-of-its-runs-and-a-scheduled-workflow-raises-an-issue-when-it-is-behind.md) | The refresh writes down each of its runs, and a scheduled workflow raises an issue when it is behind | Accepted (2026-11-30) |
| [0045](0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) | A maintainer's pull request gets a preview at one of ten fixed addresses, with a database forked from a nightly copy of the live one | Accepted (2026-12-06) |
| [0046](archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md) | A preview of an agent's branch that someone other than a maintainer opened needs a maintainer's approval naming its head | Superseded by Decision 0055 (2026-12-15) |
| [0046](0046-the-schema-is-built-on-the-live-database-at-each-deploy-with-no-migration-history.md) | The schema is built on the live database at each deploy, with no migration history | Proposed |
| [0047](0047-ingest-fails-a-run-rather-than-store-rows-it-doubts.md) | Ingest fails a run rather than store rows it doubts | Proposed |
| [0048](0048-the-service-binds-0-0-0-0-so-only-requests-through-fly-s-proxy-reach-it.md) | The service binds 0.0.0.0, so only requests through Fly's proxy reach it | Proposed |
| [0049](0049-answers-are-private-unless-they-are-the-same-for-everyone-and-findings-never-come-as-tiles.md) | Answers are private unless they are the same for everyone, and findings never come as tiles | Proposed |
| [0050](0050-each-address-may-ask-for-2-400-tiles-a-minute-and-the-render-queue-keeps-drawing-within-the-server-s-means.md) | Each address may ask for 2,400 tiles a minute, and the render queue keeps drawing within the server's means | Proposed |
| [0051](0051-a-provider-sign-in-keeps-its-flow-in-a-signed-cookie-and-links-accounts-only-by-addresses-it-can-trust.md) | A provider sign-in keeps its flow in a signed cookie, and links accounts only by addresses it can trust | Proposed |
| [0052](0052-an-emailed-link-never-says-whether-an-account-exists-keeps-its-token-out-of-logs-and-is-limited-in-layers.md) | An emailed link never says whether an account exists, keeps its token out of logs, and is limited in layers | Proposed |
| [0053](0053-a-link-opened-in-another-browser-signs-in-only-when-the-address-is-typed-in-full.md) | A link opened in another browser signs in only when the address is typed in full | Proposed |
| [0054](0054-a-handle-given-up-is-held-back-for-a-year-and-an-account-holds-back-at-most-three.md) | A handle given up is held back for a year, and an account holds back at most three | Proposed |
| [0055](0055-deleting-an-account-keeps-what-was-contributed-credited-to-a-former-member.md) | Deleting an account keeps what was contributed, credited to a former member | Proposed |
| [0056](0056-every-photo-is-drawn-again-into-a-new-file-one-at-a-time-in-a-process.md) | Every photo is drawn again into a new file, one at a time in a process | Proposed |
| [0057](0057-a-finding-seen-only-as-its-square-isn-t-placed-more-closely-through-its-records-its-title-or-a-distance.md) | A finding seen only as its square isn't placed more closely through its records, its title or a distance | Proposed |
| [0058](0058-a-step-a-vote-caused-names-no-evidence-item.md) | A step a vote caused names no evidence item | Proposed |
| [0059](0059-a-mention-keeps-a-thumbnail-only-from-youtube-s-and-vimeo-s-image-hosts.md) | A mention keeps a thumbnail only from YouTube's and Vimeo's image hosts | Proposed |
| [0060](0060-a-shape-from-a-client-is-checked-for-empty-and-short-parts-before-geos-sees-it.md) | A shape from a client is checked for empty and short parts before GEOS sees it | Proposed |
| [0061](0061-a-fetch-of-an-address-a-member-chose-uses-a-client-of-its-own-and-holds-no-database-connection.md) | A fetch of an address a member chose uses a client of its own and holds no database connection | Proposed |
| [0062](0062-notes-are-read-by-a-markdown-parser-of-our-own-that-takes-time-in-proportion-to-their-length.md) | Notes are read by a Markdown parser of our own that takes time in proportion to their length | Proposed |
| [0063](0063-reports-the-law-gives-48-hours-carry-a-due-time-and-come-first-in-the-queue.md) | Reports the law gives 48 hours carry a due time and come first in the queue | Proposed |
| [0064](0064-a-live-event-carries-ids-alone-is-announced-only-when-the-signed-out-feed-lists-it-and-one-address-holds-few-streams.md) | A live event carries ids alone, is announced only when the signed-out feed lists it, and one address holds few streams | Proposed |
| [0065](0065-a-record-is-one-thing-on-the-ground-and-landscape-datasets-are-map-layers-not-records.md) | A record is one thing on the ground, and landscape datasets are map layers, not records | Proposed |
| [0066](0066-a-historic-england-feature-with-no-identifier-is-keyed-on-its-own-grid-coordinates-and-the-detailed-mapping-comes-from-the-hub-s-export.md) | A Historic England feature with no identifier is keyed on its own grid coordinates, and the detailed mapping comes from the Hub's export | Proposed |
| [0067](0067-the-next-square-to-scan-is-drawn-at-random-from-the-eight-best-near-the-person-inside-england.md) | The next square to scan is drawn at random from the eight best near the person, inside England | Proposed |
| [0068](0068-the-interface-refuses-a-meta-it-can-t-read-asks-once-more-past-the-cache-and-then-doesn-t-start.md) | The interface refuses a /meta it can't read, asks once more past the cache, and then doesn't start | Proposed |
| [0069](0069-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md) | Endpoints stay synchronous, with the terrain tiles async and two outbound clients beside the shared one | Proposed |
| [0070](0070-terrain-tiles-are-rendered-from-raw-elevation-and-the-map-opens-on-multi-direction-shade.md) | Terrain tiles are rendered from raw elevation, and the map opens on Multi-direction shade | Proposed |
| [0071](0071-the-schema-step-waits-at-most-five-seconds-for-a-lock-and-validates-checks-outside-the-locking-transaction.md) | The schema step waits at most five seconds for a lock and validates checks outside the locking transaction | Proposed |
| [0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md) | A fix run's pull request is opened by the machine account, and CI on it waits for the owner's approval | Accepted (2026-12-15) |
| [0051](archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md) | The docs site is built by main's script and settings, and a pull request's documents are data | Superseded by Decision 0056 (2026-12-15), before acceptance: a pull request's own builder builds its preview, and a job from `main` publishes it. |
| [0052](0052-github-deploys-the-jobs-app-with-a-deploy-token-of-its-own-after-the-site.md) | GitHub deploys the jobs app with a deploy token of its own, after the site | Accepted (2026-12-15) |
| [0053](0053-a-change-to-documents-alone-skips-the-slow-suites-and-the-tests-that-read-documents-run-with-the-docs.md) | A change to documents alone skips the slow suites, and the tests that read documents run with the docs | Accepted (2026-12-15) |
| [0054](0054-a-push-that-changes-only-documents-since-the-commit-a-preview-serves-keeps-that-preview.md) | A push that changes only documents since the commit a preview serves keeps that preview | Accepted (2026-12-15) |
| [0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md) | A maintainer's go-ahead review naming the head starts a preview and CI, and the preview label is retired | Accepted (2026-12-15) |
| [0056](0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) | The docs site is served from a gh-pages branch, and a pull request's own builder builds its preview for a job from main to publish | Accepted (partial) (2026-12-15) |

(`new decision` appends rows for you. `uv run docs/scripts/doctool.py lint` checks this table against the files.)

## Adding a new decision

```sh
uv run docs/scripts/doctool.py new decision "Short title"
```

That copies `0000-template.md` to the next free number and adds the index row. The four-digit number is a stable ID, cited as "Decision NNNN" from docs, code, and commits. Never reuse or renumber it, including after a record moves to `archive/`. Then add the `**Current architecture:**` link to the area doc this decision shapes, and a link back from that area doc's "Decisions behind this" section.
