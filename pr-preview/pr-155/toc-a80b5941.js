// Populate the sidebar
//
// This is a script, and not included directly in the page, to control the total size of the book.
// The TOC contains an entry for each page, so if each page includes a copy of the TOC,
// the total size of the page becomes O(n**2).
class MDBookSidebarScrollbox extends HTMLElement {
    constructor() {
        super();
    }
    connectedCallback() {
        this.innerHTML = '<ol class="chapter"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="README.html">OpenAntiquity</a></span></li><li class="chapter-item "><li class="part-title">What it is</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/DESIGN.html">Product design</a></span></li><li class="chapter-item "><li class="part-title">How it is built</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/README.html">Architecture</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/layout-and-conventions.html">Layout and conventions</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/interface.html">The interface</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/map.html">The map</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/terrain.html">Terrain</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/records.html">Records and search</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/accounts.html">Accounts and drafts</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/findings.html">Findings</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/marking-and-explore.html">Marking and Explore</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/sensitivity.html">Location sensitivity</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/confidence.html">Confidence and second looks</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/evidence-and-discussion.html">Evidence and discussion</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/activity.html">Activity, notifications and live events</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/investigations.html">Investigations and scanning</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/moderation.html">Moderation</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/ingest.html">Ingest, the refresh and jobs</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/data-model.html">Data model</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/api.html">The API</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/testing.html">Testing</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/issue-agent.html">Issue agent</a></span></li><li class="chapter-item "><li class="part-title">The interface&#39;s rules</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/UI.html">Interface rules</a></span></li><li class="chapter-item "><li class="part-title">Where the data comes from</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/README.html">Sources</a><a class="chapter-fold-toggle"><div>❱</div></a></span><ol class="section"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/deep-links.html">Deep links</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/england-her-coverage.html">England HER coverage</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/finds-and-literature.html">Finds and literature sources</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/lidar-england-bulk-supply.html">England LIDAR bulk supply from Defra</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/lidar.html">LIDAR sources</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/map-layers.html">Map layer sources</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/monument-type-kinds.html">Monument type terms for each feature class</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/records-england.html">England records sources</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/records-scotland-wales-ni.html">Scotland, Wales and Northern Ireland record sources</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/sources/thematic-and-gazetteers.html">Thematic, gazetteer and vocabulary sources</a></span></li></ol><li class="chapter-item "><li class="part-title">Why it&#39;s built this way</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/README.html">Decisions</a><a class="chapter-fold-toggle"><div>❱</div></a></span><ol class="section"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0002-accounts-required-to-save.html">0002 Accounts are required to save</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0003-confidence-ladder.html">0003 Confidence is a ladder of rules</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0004-field-club-is-non-commercial.html">0004 Field Club is non-commercial</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0005-sensitive-findings-are-generalised-by-viewer.html">0005 Sensitive findings are generalised by viewer</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0007-the-record-index-stores-only-what-licences-allow.html">0007 The record index stores only what licences allow</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0008-second-looks-are-blind.html">0008 Second looks are blind</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.html">0009 Contributors are 16 or over and there is no private messaging</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.html">0010 People who answered are named only to those who may see answers</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0011-the-wikidata-cross-walk-is-stored-but-kept-off-the-map.html">0011 The Wikidata cross-walk is stored but kept off the map</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0012-the-national-overview-is-built-from-our-own-mirror.html">0012 The national overview is built from our own mirror</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.html">0013 Moderators hide what others posted</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0015-records-are-hidden-during-a-blind-second-look.html">0015 Records are hidden during a blind second look</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0016-terrain-requests-never-wait-for-elevation-and-tiles-draw-on-threads-of-their-own.html">0016 Terrain requests never wait for elevation and tiles draw on…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0017-the-public-name-is-open-antiquity-and-internal-identifiers-stay-fieldclub.html">0017 The public name is OpenAntiquity and internal identifiers stay…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.html">0018 Hosting moves to Fly.io with Managed Postgres and Tigris</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.html">0019 Answers and votes keep the weight they were given with</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0020-sign-in-providers-pictures-are-not-shown.html">0020 Sign-in providers&#39; pictures are not shown</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0021-what-is-written-and-drawn-beside-a-protected-finding-is-generalised-for-each-reader.html">0021 What is written and drawn beside a protected finding is…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0022-signed-out-drafts-belong-to-the-tab-that-made-them.html">0022 Signed-out drafts belong to the tab that made them</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0023-what-is-drawn-near-a-protected-finding-is-judged-by-distance-and-shown-as-whole-squares.html">0023 What is drawn near a protected finding is judged by distance and…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0024-drafts-taken-over-at-sign-in-wait-to-be-sent.html">0024 Drafts taken over at sign-in wait to be sent</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0025-spend-on-fly-is-watched-by-hand-each-week-and-bounded-by-limits.html">0025 Spend on Fly is watched by hand each week and bounded by limits</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0026-the-code-is-published-under-the-agpl-version-3.html">0026 The code is published under the AGPL version 3</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0027-the-web-app-never-fetches-elevation-and-a-deploy-checks-the-mirror-first.html">0027 The web app never fetches elevation</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0028-a-finding-s-shape-is-its-tapped-points-under-one-fixed-curve-within-size-caps-around-an-anchor-that-stays-put.html">0028 A finding&#39;s shape is its tapped points under one fixed curve</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0029-only-the-finder-changes-a-shape-a-change-keeps-the-second-looks-and-most-of-what-was-looked-at-stays.html">0029 Only the finder changes a shape</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0030-the-privacy-guard-measures-to-a-protected-finding-s-whole-shape-and-open-shapes-near-one-aren-t-generalised.html">0030 The privacy guard measures to a protected finding&#39;s whole shape</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0031-a-point-s-kind-is-switched-by-a-control-or-a-long-press-on-its-handle-and-overlapping-findings-are-picked-by-their-edges.html">0031 A point&#39;s kind is switched by a control or a long press on its…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.html">0032 Findings are open or protected</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0033-a-version-passes-over-stored-values-a-later-one-added.html">0033 A version passes over stored values a later one added</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0034-the-drawing-guidance-is-a-list-on-the-map-and-a-line-is-bent-by-dots-on-it-not-by-curve-handles.html">0034 The drawing guidance is a list on the map</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0035-a-version-reads-a-stored-class-it-has-no-name-for-as-not-sure.html">0035 A version reads a stored class it has no name for as not sure</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0036-the-map-puts-findings-first-and-record-counts-are-a-choice.html">0036 The map puts findings first</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0037-a-problem-report-is-public-so-it-carries-no-place-finer-than-a-one-kilometre-square.html">0037 A problem report is public</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0038-found-by-is-the-credit-kept-by-is-who-may-change-a-marking-and-keeping-passes-by-offer-and-acceptance.html">0038 Found by is the credit</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0039-other-people-s-changes-to-a-marking-are-suggestions-its-keeper-accepts-or-declines.html">0039 Other people&#39;s changes to a marking are suggestions its keeper…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0040-an-admin-takes-back-an-orphaned-marking-s-shape-and-never-deletes-the-finding.html">0040 An admin takes back an orphaned marking&#39;s shape and never deletes…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0041-the-admins-shapes-route-alone-sends-the-shape-before-a-change.html">0041 The admins&#39; shapes route alone sends the shape before a change</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0042-nothing-drawn-and-not-sent-is-replaced-or-thrown-away-without-asking.html">0042 Nothing drawn and not sent is replaced or thrown away without…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0043-a-download-removes-the-copy-it-replaces-before-it-fetches-and-its-partial-file-when-the-disk-fills.html">0043 A download removes the copy it replaces before it fetches</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0044-the-refresh-writes-down-each-of-its-runs-and-a-scheduled-workflow-raises-an-issue-when-it-is-behind.html">0044 The refresh writes down each of its runs</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.html">0045 A maintainer&#39;s pull request gets a preview at one of ten fixed…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.html">0047 The build contract&#39;s choices that no other record explains are…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0048-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.html">0048 Endpoints stay synchronous</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0049-terrain-tiles-are-rendered-from-raw-elevation-and-the-map-opens-on-multi-direction-shade.html">0049 Terrain tiles are rendered from raw elevation</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.html">0050 A fix run&#39;s pull request is opened by the machine account</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0052-github-deploys-the-jobs-app-with-a-deploy-token-of-its-own-after-the-site.html">0052 GitHub deploys the jobs app with a deploy token of its own</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0053-a-change-to-documents-alone-skips-the-slow-suites-and-the-tests-that-read-documents-run-with-the-docs.html">0053 A change to documents alone skips the slow suites</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0054-a-push-that-changes-only-documents-since-the-commit-a-preview-serves-keeps-that-preview.html">0054 A push that changes only documents since the commit a preview…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.html">0055 A maintainer&#39;s go-ahead review naming the head starts a preview…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.html">0056 The docs site is served from a gh-pages branch</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.html">0057 A pull request&#39;s docs preview is built in CI&#39;s Docs job and…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0058-the-build-renders-d2-diagrams-itself-and-a-rendered-svg-is-the-only-svg-the-site-carries.html">0058 The build renders D2 diagrams itself</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.html">0059 The issue agent runs in GitHub Actions on a maintainer&#39;s label</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.html">0060 New functionality gets a plan PR before a code PR</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.html">0061 The fix run&#39;s session has a session&#39;s tools and skills</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0062-the-fix-run-reads-the-public-web-through-a-guarded-fetcher-on-the-runner-s-side.html">0062 The fix run reads the public web through a guarded fetcher on the…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0063-the-coarse-zooms-of-the-terrain-are-made-ahead-of-time-and-shown-under-the-sharp-tiles.html">0063 The coarse zooms of the terrain are made ahead of time and shown…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0064-a-landed-plan-starts-its-build-run-and-the-flow-rebases-an-agent-s-pull-request-that-conflicts-with-main.html">0064 A landed plan starts its build run</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0065-roman-roads-are-grouped-by-name-into-roads-that-findings-link-to-explicitly-drawn-by-certainty-with-a-corridor.html">0065 Roman roads are grouped by name into roads that findings link to…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0066-a-fix-run-s-session-has-two-hours-and-its-record-says-where-the-time-went.html">0066 A fix run&#39;s session has two hours</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/0067-a-list-entry-s-words-are-stored-once-keyed-on-its-number-from-the-extract-historic-england-sent.html">0067 A list entry&#39;s words are stored once</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><span>Archive</span><a class="chapter-fold-toggle"><div>❱</div></a></span><ol class="section"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/archive/0001-synchronous-endpoints.html">0001 Plain synchronous endpoints</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/archive/0006-terrain-tiles-are-rendered-from-raw-elevation.html">0006 Terrain tiles are rendered from raw elevation</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/archive/0014-a-second-look-s-detail-is-asked-before-it-is-sent.html">0014 A second look&#39;s detail is asked before it is sent</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.html">0046 A preview of an agent&#39;s branch that someone other than a…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.html">0051 The docs site is built by main&#39;s script and settings</a></span></li></ol><li class="chapter-item "><span class="chapter-link-wrapper"><span>Spikes</span><a class="chapter-fold-toggle"><div>❱</div></a></span><ol class="section"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/browser-terrain-rendering.html">Can the browser render archaeological LIDAR visualisations without…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/can-the-fix-run-s-session-call-a-skill-and-start-sub-agents-through-the-key-proxy.html">Can the fix run&#39;s session call a skill and start sub-agents through the…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/can-the-issue-agent-s-runs-read-the-web-as-decision-0062-says.html">Can the issue agent&#39;s runs read the web as Decision 0062 says</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/deeper-terrain-tiles.html">Would terrain tiles drawn past zoom 16 show small features more clearly?</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/does-a-cold-terrain-tile-answer-faster-without-waiting-on-the-bucket.html">Does a cold terrain tile answer faster without waiting on the bucket</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/hosting-on-fly-io.html">Hosting on Fly.io</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/open-lidar-elevation.html">Is raw 1 m LIDAR elevation openly available for the whole UK?</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/open-site-records.html">Is there an open, storable index of known archaeological sites for each…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/platform-duties-and-age.html">What legal duties apply to a UK service where members aged 16 and over…</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/pull-request-previews-on-fly.html">Pull-request previews on Fly</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/volunteer-agreement-accuracy.html">How much volunteer agreement makes a LIDAR identification reliable?</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/architecture/decisions/spikes/what-the-children-s-code-the-law-and-the-sign-in-providers-ask-of-junior-accounts.html">What the children&#39;s code, the law and the sign-in providers ask of…</a></span></li></ol></li></ol><li class="chapter-item "><li class="part-title">What comes next</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><span>Plans</span><a class="chapter-fold-toggle"><div>❱</div></a></span><ol class="section"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/a-coarse-first-look-at-the-terrain.html">A coarse first look at the terrain</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/a-list-entry-s-own-words.html">A list entry&#39;s own words</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/ai-written-work-under-a-machine-account.html">AI-written work under a machine account</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/atlas-of-known-roman-roads.html">Atlas of known Roman roads</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/faster-backend-tests-in-ci.html">Faster backend tests in CI</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/interface-leftovers.html">Interface leftovers</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/issue-agent.html">Issue agent</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/junior-accounts.html">Junior accounts tied to a parent&#39;s</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/kinds-of-feature.html">Kinds under each class</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/let-github-limit-who-can-publish-the-docs-site.html">Let GitHub limit who can publish the docs site</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/lines-phase-2.html">Lines and shapes, phase 2</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/owner-actions.html">Owner actions</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/publish-the-docs-site-and-a-preview-for-each-pull-request.html">Publish the docs site and a preview for each pull request</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/pull-request-previews.html">Pull-request previews</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/report-a-problem.html">Report a problem</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/say-more-about-a-heritage-record.html">Say more about a heritage record</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/v1-england.html">v1 England</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><span>Archive</span><a class="chapter-fold-toggle"><div>❱</div></a></span><ol class="section"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/archive/decisions-to-write.html">Decisions to write</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/archive/lines-and-curves.html">Lines and curves for marking findings</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/plans/archive/two-sensitivity-levels.html">Two sensitivity levels</a></span></li></ol></li></ol><li class="chapter-item "><li class="part-title">Work in flight</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><span>Handoffs</span><a class="chapter-fold-toggle"><div>❱</div></a></span><ol class="section"><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/handoffs/hosting-on-fly-handoff.html">Hosting on Fly.io</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/handoffs/issue-agent-and-github-flows-handoff.html">The issue agent and the GitHub flows</a></span></li></ol><li class="chapter-item "><li class="part-title">Working on OpenAntiquity</li></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="CLAUDE.html">Working instructions</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/prose-style.html">Prose style</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="docs/handoff-discipline.html">Handoff discipline</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="SECURITY.html">Reporting a security problem</a></span></li><li class="chapter-item "><span class="chapter-link-wrapper"><a href="CHANGELOG.html">Changelog</a></span></li></ol>';
        // Set the current, active page, and reveal it if it's hidden
        let current_page = document.location.href.toString().split('#')[0].split('?')[0];
        if (current_page.endsWith('/')) {
            current_page += 'index.html';
        }
        const links = Array.prototype.slice.call(this.querySelectorAll('a'));
        const l = links.length;
        for (let i = 0; i < l; ++i) {
            const link = links[i];
            const href = link.getAttribute('href');
            if (href && !href.startsWith('#') && !/^(?:[a-z+]+:)?\/\//.test(href)) {
                link.href = path_to_root + href;
            }
            // The 'index' page is supposed to alias the first chapter in the book.
            // Check both with and without the '.html' suffix to be robust against pretty URLs
            if (link.href.replace(/\.html$/, '') === current_page.replace(/\.html$/, '')
                || i === 0
                && path_to_root === ''
                && current_page.endsWith('/index.html')) {
                link.classList.add('active');
                let parent = link.parentElement;
                while (parent) {
                    if (parent.tagName === 'LI' && parent.classList.contains('chapter-item')) {
                        parent.classList.add('expanded');
                    }
                    parent = parent.parentElement;
                }
            }
        }
        // Track and set sidebar scroll position
        this.addEventListener('click', e => {
            if (e.target.tagName === 'A') {
                const clientRect = e.target.getBoundingClientRect();
                const sidebarRect = this.getBoundingClientRect();
                sessionStorage.setItem('sidebar-scroll-offset', clientRect.top - sidebarRect.top);
            }
        }, { passive: true });
        const sidebarScrollOffset = sessionStorage.getItem('sidebar-scroll-offset');
        sessionStorage.removeItem('sidebar-scroll-offset');
        if (sidebarScrollOffset !== null) {
            // preserve sidebar scroll position when navigating via links within sidebar
            const activeSection = this.querySelector('.active');
            if (activeSection) {
                const clientRect = activeSection.getBoundingClientRect();
                const sidebarRect = this.getBoundingClientRect();
                const currentOffset = clientRect.top - sidebarRect.top;
                this.scrollTop += currentOffset - parseFloat(sidebarScrollOffset);
            }
        } else {
            // scroll sidebar to current active section when navigating via
            // 'next/previous chapter' buttons
            const activeSection = document.querySelector('#mdbook-sidebar .active');
            if (activeSection) {
                activeSection.scrollIntoView({ block: 'center' });
            }
        }
        // Toggle buttons
        const sidebarAnchorToggles = document.querySelectorAll('.chapter-fold-toggle');
        function toggleSection(ev) {
            ev.currentTarget.parentElement.parentElement.classList.toggle('expanded');
        }
        Array.from(sidebarAnchorToggles).forEach(el => {
            el.addEventListener('click', toggleSection);
        });
    }
}
window.customElements.define('mdbook-sidebar-scrollbox', MDBookSidebarScrollbox);


// ---------------------------------------------------------------------------
// Support for dynamically adding headers to the sidebar.

(function() {
    // This is used to detect which direction the page has scrolled since the
    // last scroll event.
    let lastKnownScrollPosition = 0;
    // This is the threshold in px from the top of the screen where it will
    // consider a header the "current" header when scrolling down.
    const defaultDownThreshold = 150;
    // Same as defaultDownThreshold, except when scrolling up.
    const defaultUpThreshold = 300;
    // The threshold is a virtual horizontal line on the screen where it
    // considers the "current" header to be above the line. The threshold is
    // modified dynamically to handle headers that are near the bottom of the
    // screen, and to slightly offset the behavior when scrolling up vs down.
    let threshold = defaultDownThreshold;
    // This is used to disable updates while scrolling. This is needed when
    // clicking the header in the sidebar, which triggers a scroll event. It
    // is somewhat finicky to detect when the scroll has finished, so this
    // uses a relatively dumb system of disabling scroll updates for a short
    // time after the click.
    let disableScroll = false;
    // Array of header elements on the page.
    let headers;
    // Array of li elements that are initially collapsed headers in the sidebar.
    // I'm not sure why eslint seems to have a false positive here.
    // eslint-disable-next-line prefer-const
    let headerToggles = [];
    // This is a debugging tool for the threshold which you can enable in the console.
    let thresholdDebug = false;

    // Updates the threshold based on the scroll position.
    function updateThreshold() {
        const scrollTop = window.pageYOffset || document.documentElement.scrollTop;
        const windowHeight = window.innerHeight;
        const documentHeight = document.documentElement.scrollHeight;

        // The number of pixels below the viewport, at most documentHeight.
        // This is used to push the threshold down to the bottom of the page
        // as the user scrolls towards the bottom.
        const pixelsBelow = Math.max(0, documentHeight - (scrollTop + windowHeight));
        // The number of pixels above the viewport, at least defaultDownThreshold.
        // Similar to pixelsBelow, this is used to push the threshold back towards
        // the top when reaching the top of the page.
        const pixelsAbove = Math.max(0, defaultDownThreshold - scrollTop);
        // How much the threshold should be offset once it gets close to the
        // bottom of the page.
        const bottomAdd = Math.max(0, windowHeight - pixelsBelow - defaultDownThreshold);
        let adjustedBottomAdd = bottomAdd;

        // Adjusts bottomAdd for a small document. The calculation above
        // assumes the document is at least twice the windowheight in size. If
        // it is less than that, then bottomAdd needs to be shrunk
        // proportional to the difference in size.
        if (documentHeight < windowHeight * 2) {
            const maxPixelsBelow = documentHeight - windowHeight;
            const t = 1 - pixelsBelow / Math.max(1, maxPixelsBelow);
            const clamp = Math.max(0, Math.min(1, t));
            adjustedBottomAdd *= clamp;
        }

        let scrollingDown = true;
        if (scrollTop < lastKnownScrollPosition) {
            scrollingDown = false;
        }

        if (scrollingDown) {
            // When scrolling down, move the threshold up towards the default
            // downwards threshold position. If near the bottom of the page,
            // adjustedBottomAdd will offset the threshold towards the bottom
            // of the page.
            const amountScrolledDown = scrollTop - lastKnownScrollPosition;
            const adjustedDefault = defaultDownThreshold + adjustedBottomAdd;
            threshold = Math.max(adjustedDefault, threshold - amountScrolledDown);
        } else {
            // When scrolling up, move the threshold down towards the default
            // upwards threshold position. If near the bottom of the page,
            // quickly transition the threshold back up where it normally
            // belongs.
            const amountScrolledUp = lastKnownScrollPosition - scrollTop;
            const adjustedDefault = defaultUpThreshold - pixelsAbove
                + Math.max(0, adjustedBottomAdd - defaultDownThreshold);
            threshold = Math.min(adjustedDefault, threshold + amountScrolledUp);
        }

        if (documentHeight <= windowHeight) {
            threshold = 0;
        }

        if (thresholdDebug) {
            const id = 'mdbook-threshold-debug-data';
            let data = document.getElementById(id);
            if (data === null) {
                data = document.createElement('div');
                data.id = id;
                data.style.cssText = `
                    position: fixed;
                    top: 50px;
                    right: 10px;
                    background-color: 0xeeeeee;
                    z-index: 9999;
                    pointer-events: none;
                `;
                document.body.appendChild(data);
            }
            data.innerHTML = `
                <table>
                  <tr><td>documentHeight</td><td>${documentHeight.toFixed(1)}</td></tr>
                  <tr><td>windowHeight</td><td>${windowHeight.toFixed(1)}</td></tr>
                  <tr><td>scrollTop</td><td>${scrollTop.toFixed(1)}</td></tr>
                  <tr><td>pixelsAbove</td><td>${pixelsAbove.toFixed(1)}</td></tr>
                  <tr><td>pixelsBelow</td><td>${pixelsBelow.toFixed(1)}</td></tr>
                  <tr><td>bottomAdd</td><td>${bottomAdd.toFixed(1)}</td></tr>
                  <tr><td>adjustedBottomAdd</td><td>${adjustedBottomAdd.toFixed(1)}</td></tr>
                  <tr><td>scrollingDown</td><td>${scrollingDown}</td></tr>
                  <tr><td>threshold</td><td>${threshold.toFixed(1)}</td></tr>
                </table>
            `;
            drawDebugLine();
        }

        lastKnownScrollPosition = scrollTop;
    }

    function drawDebugLine() {
        if (!document.body) {
            return;
        }
        const id = 'mdbook-threshold-debug-line';
        const existingLine = document.getElementById(id);
        if (existingLine) {
            existingLine.remove();
        }
        const line = document.createElement('div');
        line.id = id;
        line.style.cssText = `
            position: fixed;
            top: ${threshold}px;
            left: 0;
            width: 100vw;
            height: 2px;
            background-color: red;
            z-index: 9999;
            pointer-events: none;
        `;
        document.body.appendChild(line);
    }

    function mdbookEnableThresholdDebug() {
        thresholdDebug = true;
        updateThreshold();
        drawDebugLine();
    }

    window.mdbookEnableThresholdDebug = mdbookEnableThresholdDebug;

    // Updates which headers in the sidebar should be expanded. If the current
    // header is inside a collapsed group, then it, and all its parents should
    // be expanded.
    function updateHeaderExpanded(currentA) {
        // Add expanded to all header-item li ancestors.
        let current = currentA.parentElement;
        while (current) {
            if (current.tagName === 'LI' && current.classList.contains('header-item')) {
                current.classList.add('expanded');
            }
            current = current.parentElement;
        }
    }

    // Updates which header is marked as the "current" header in the sidebar.
    // This is done with a virtual Y threshold, where headers at or below
    // that line will be considered the current one.
    function updateCurrentHeader() {
        if (!headers || !headers.length) {
            return;
        }

        // Reset the classes, which will be rebuilt below.
        const els = document.getElementsByClassName('current-header');
        for (const el of els) {
            el.classList.remove('current-header');
        }
        for (const toggle of headerToggles) {
            toggle.classList.remove('expanded');
        }

        // Find the last header that is above the threshold.
        let lastHeader = null;
        for (const header of headers) {
            const rect = header.getBoundingClientRect();
            if (rect.top <= threshold) {
                lastHeader = header;
            } else {
                break;
            }
        }
        if (lastHeader === null) {
            lastHeader = headers[0];
            const rect = lastHeader.getBoundingClientRect();
            const windowHeight = window.innerHeight;
            if (rect.top >= windowHeight) {
                return;
            }
        }

        // Get the anchor in the summary.
        const href = '#' + lastHeader.id;
        const a = [...document.querySelectorAll('.header-in-summary')]
            .find(element => element.getAttribute('href') === href);
        if (!a) {
            return;
        }

        a.classList.add('current-header');

        updateHeaderExpanded(a);
    }

    // Updates which header is "current" based on the threshold line.
    function reloadCurrentHeader() {
        if (disableScroll) {
            return;
        }
        updateThreshold();
        updateCurrentHeader();
    }


    // When clicking on a header in the sidebar, this adjusts the threshold so
    // that it is located next to the header. This is so that header becomes
    // "current".
    function headerThresholdClick(event) {
        // See disableScroll description why this is done.
        disableScroll = true;
        setTimeout(() => {
            disableScroll = false;
        }, 100);
        // requestAnimationFrame is used to delay the update of the "current"
        // header until after the scroll is done, and the header is in the new
        // position.
        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                // Closest is needed because if it has child elements like <code>.
                const a = event.target.closest('a');
                const href = a.getAttribute('href');
                const targetId = href.substring(1);
                const targetElement = document.getElementById(targetId);
                if (targetElement) {
                    threshold = targetElement.getBoundingClientRect().bottom;
                    updateCurrentHeader();
                }
            });
        });
    }

    // Takes the nodes from the given head and copies them over to the
    // destination, along with some filtering.
    function filterHeader(source, dest) {
        const clone = source.cloneNode(true);
        clone.querySelectorAll('mark').forEach(mark => {
            mark.replaceWith(...mark.childNodes);
        });
        dest.append(...clone.childNodes);
    }

    // Scans page for headers and adds them to the sidebar.
    document.addEventListener('DOMContentLoaded', function() {
        const activeSection = document.querySelector('#mdbook-sidebar .active');
        if (activeSection === null) {
            return;
        }

        const main = document.getElementsByTagName('main')[0];
        headers = Array.from(main.querySelectorAll('h2, h3, h4, h5, h6'))
            .filter(h => h.id !== '' && h.children.length && h.children[0].tagName === 'A');

        if (headers.length === 0) {
            return;
        }

        // Build a tree of headers in the sidebar.

        const stack = [];

        const firstLevel = parseInt(headers[0].tagName.charAt(1));
        for (let i = 1; i < firstLevel; i++) {
            const ol = document.createElement('ol');
            ol.classList.add('section');
            if (stack.length > 0) {
                stack[stack.length - 1].ol.appendChild(ol);
            }
            stack.push({level: i + 1, ol: ol});
        }

        // The level where it will start folding deeply nested headers.
        const foldLevel = 3;

        for (let i = 0; i < headers.length; i++) {
            const header = headers[i];
            const level = parseInt(header.tagName.charAt(1));

            const currentLevel = stack[stack.length - 1].level;
            if (level > currentLevel) {
                // Begin nesting to this level.
                for (let nextLevel = currentLevel + 1; nextLevel <= level; nextLevel++) {
                    const ol = document.createElement('ol');
                    ol.classList.add('section');
                    const last = stack[stack.length - 1];
                    const lastChild = last.ol.lastChild;
                    // Handle the case where jumping more than one nesting
                    // level, which doesn't have a list item to place this new
                    // list inside of.
                    if (lastChild) {
                        lastChild.appendChild(ol);
                    } else {
                        last.ol.appendChild(ol);
                    }
                    stack.push({level: nextLevel, ol: ol});
                }
            } else if (level < currentLevel) {
                while (stack.length > 1 && stack[stack.length - 1].level > level) {
                    stack.pop();
                }
            }

            const li = document.createElement('li');
            li.classList.add('header-item');
            li.classList.add('expanded');
            if (level < foldLevel) {
                li.classList.add('expanded');
            }
            const span = document.createElement('span');
            span.classList.add('chapter-link-wrapper');
            const a = document.createElement('a');
            span.appendChild(a);
            a.href = '#' + header.id;
            a.classList.add('header-in-summary');
            filterHeader(header.children[0], a);
            a.addEventListener('click', headerThresholdClick);
            const nextHeader = headers[i + 1];
            if (nextHeader !== undefined) {
                const nextLevel = parseInt(nextHeader.tagName.charAt(1));
                if (nextLevel > level && level >= foldLevel) {
                    const toggle = document.createElement('a');
                    toggle.classList.add('chapter-fold-toggle');
                    toggle.classList.add('header-toggle');
                    toggle.addEventListener('click', () => {
                        li.classList.toggle('expanded');
                    });
                    const toggleDiv = document.createElement('div');
                    toggleDiv.textContent = '❱';
                    toggle.appendChild(toggleDiv);
                    span.appendChild(toggle);
                    headerToggles.push(li);
                }
            }
            li.appendChild(span);

            const currentParent = stack[stack.length - 1];
            currentParent.ol.appendChild(li);
        }

        const onThisPage = document.createElement('div');
        onThisPage.classList.add('on-this-page');
        onThisPage.append(stack[0].ol);
        const activeItemSpan = activeSection.parentElement;
        activeItemSpan.after(onThisPage);
    });

    document.addEventListener('DOMContentLoaded', reloadCurrentHeader);
    document.addEventListener('scroll', reloadCurrentHeader, { passive: true });
})();

