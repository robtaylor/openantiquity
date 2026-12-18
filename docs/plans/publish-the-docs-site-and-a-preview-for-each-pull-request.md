# Plan — Publish the docs site and a preview for each pull request: main's docs on the web, and each pull request's beside them

**Status:** Active. All five workstreams are on `main`, the last since 2026-12-18. Some of their exit criteria haven't been seen on GitHub yet, and each workstream says which. The plan also waits for the owner to say whether Decisions 0057 and 0058 are accepted.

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

`main`'s docs are a site anyone can read, and a pull request that changes the docs gets a preview of its own. The job that builds a preview can only read and holds no secret, and the job that publishes it runs nothing the pull request wrote. [Decision 0056](../architecture/decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) records where the site is served and who builds and publishes a preview. It replaces [Decision 0051](../architecture/decisions/archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md), which had `main`'s script build every preview.

## Prerequisites

- [Decision 0056](../architecture/decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) accepted by the owner on 2026-12-15
- The build exists: `docs/scripts/build-book.py`, described in [Layout and conventions, "The docs as a site"](../architecture/layout-and-conventions.md#the-docs-as-a-site)
- The owner's word to turn on GitHub Pages for the repository, and to leave the `gh-pages` branch out of the ruleset that lets only the owner update a branch: given on 2026-12-15, for when WS1 was ready to land. Both were made that night.

## Where things stand (2026-12-18)

- The build and its checks run locally. CI runs `build-book.py --check`, which needs no mdBook.
- `main`'s docs have been published at `https://robtaylor.github.io/openantiquity/` since 2026-12-15 (WS1). A pull request's preview and what guards it have been on `main` since 2026-12-18 (WS2 and WS3), as [Decision 0057](../architecture/decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md) says, which is proposed. The first preview was published that day, for pull request 68. `/preview`, which it waited for, has been on `main` since 2026-12-15 ([Decision 0055](../architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)).
- The tests that need mdBook run in CI's Docs job, which installs it (WS4). Two guards are held only by those tests: `runnable = false`, which keeps a Run button off Rust code blocks, and the default preprocessors being off, which keeps `{{#include}}` from reading a file. So is the check of links in the built pages, which only a full build makes. CI's Docs job builds the docs on a pull request's run and on a review's, for the preview, and the workflow that publishes the site builds them on each push to `main`.
- The build renders the docs' diagrams with d2, which both of those jobs install, and has done on `main` since 2026-12-18 (WS5), as [Decision 0058](../architecture/decisions/0058-the-build-renders-d2-diagrams-itself-and-a-rendered-svg-is-the-only-svg-the-site-carries.md) says, which is proposed. The first diagram is in `main`'s site.

## Where the site is served, and why that comes first

A project site on GitHub Pages under the owner's address, `robtaylor.github.io/<repository>/`, shares one origin with every other project site of theirs there, tortok's among them. A script in any page published on that origin can read those sites' local storage, and can register a service worker under its own path. That is the main reason the boundary for a hostile page (WS3) had to be chosen before any pull request's pages are published.

## What the owner chose on 2026-12-15

- **Previews go on the `gh-pages` branch under `pr-preview/pr-N/`, as tortok's do.** That puts every preview on the main site's origin. The session also weighed a separate repository or domain for previews, and put neither to the owner. An artifact to download was put to them that day, as part of publishing from Actions, and not chosen.
- **A pull request's own builder builds its preview.** An agent's pull request can then change how the docs are built and show the result, which `main`'s script alone would not allow. The build runs in a job that can only read and holds no secret, and saves the site as an artifact of the run.
- **A job taken from `main` publishes it.** It runs nothing from the pull request and reads the built site as data.
- **Who gets a preview.** A maintainer's pull request gets one on every push that changes the docs. An agent's gets one when a maintainer sends `/preview`, with CI and the app's preview, because the build runs the agent's code on a runner with the open network. A fork's never gets one.
- **A preview can hold script.** What is published is whatever the pull request's builder made. That follows from the owner's choice of the pull request's own builder. The reason they gave for that choice was that a preview wouldn't appear to people outside the project as its official documentation. The session's own reasons were that the other sites known on the origin are documentation built with mdBook, and that a maintainer has given the go-ahead before an agent's pages are published. A script in a preview can show any address on the origin, so the address alone doesn't mark a page as a preview.
- **`gh-pages` stays out of the branch ruleset, as tortok's is.** GitHub then stops no one who can write to the repository from changing the branch. The owner chose this over a ruleset with a deploy key and over publishing from Actions with no branch: the machine account can be trusted "as much as any contributor", and they'd like to get to landing features. [Let GitHub limit who can publish the docs site](let-github-limit-who-can-publish-the-docs-site.md) keeps what was weighed, to pick up later.
- **Diagrams come second.** A later pull request brings tortok's step that renders D2 diagrams into this repository's builder (WS5).

Excluding `gh-pages` from the ruleset lets everything with write access update that branch, force-push it or delete it: the publishing job, the owner, the machine account with its token or signed in, and any job that asks for `contents: write`. The owner passes the ruleset either way, so the exclusion adds the machine account and every job that asks for `contents: write`, the publishing job among them. GitHub Apps installed on the repository weren't checked.

## Workstreams

### WS1 — Publish main's site

**Status:** Live since 2026-12-15, through pull request 98. The two settings are made, and the first exit criterion was seen on 2026-12-16. The other two haven't been seen on GitHub.

A workflow on pushes to `main` builds the site with `main`'s script and puts it at the root of the `gh-pages` branch, which Pages serves at `https://robtaylor.github.io/openantiquity/`. It is tortok's way, with tortok's script.

What gets built:

- **`docs/scripts/publish-site.sh`.** Tortok's script, brought over as it is but for the comment that names its tests. `site <dir>` puts a built site at the branch's root and keeps what is under `pr-preview/`. `preview <number> <dir>` and `remove <number>` come with it for WS2, and nothing calls them yet. The branch is one commit with no history. Each publish builds a new commit on the branch as just fetched and pushes it with a lease on that commit, and tries again, up to ten times, when the branch has moved. The script makes the branch when there is none, writes `.nojekyll`, refuses a site with no `index.html` or with a `pr-preview` of its own, and pushes nothing when the branch already matches.
- **`.github/workflows/docs-site.yml`.** Triggers: `push` to `main`, and `workflow_dispatch`, with no `paths` filter, because a push that leaves the docs as they were builds the same tree and pushes nothing. `permissions: {}` at the top, and `defaults: run: shell: bash`. A concurrency group for each ref, `docs-site-` and the ref, as tortok has, in which a newer run cancels an older one. A run started on another branch is in a group of its own, so it cancels nothing of `main`'s. One job, `publish`, on `ubuntu-24.04` with `timeout-minutes: 10`. It holds `contents: write` and nothing more, and runs only when `github.ref` is `refs/heads/main`. That condition stops a mistake, not a writer: a branch's own copy of the workflow can drop it. Its actions are pinned by commit with the version as a comment, as every workflow's are. The steps, in order:
  1. check out `main` with `ref: main`, so every run, one started again later included, builds `main`'s head as it is then. The checkout keeps the workflow's token for git, which the push needs;
  2. install mdBook with the Docs job's step, copied, and uv with `enable-cache: false`;
  3. `uv run docs/scripts/build-book.py --ref main`;
  4. `bash docs/scripts/publish-site.sh site .book/html`, with `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` set to `github-actions[bot]` and its `users.noreply.github.com` address, as tortok's step sets them.
- **Tests.** `backend/tests/docs/test_publish_site.py` runs the script against bare repositories made in the test, with the thirteen cases of tortok's `publish-site.test.mjs` and two more: a site with no `index.html`, and the path the workflow takes, from a shallow checkout to `origin` with the site in a folder git ignores. `backend/tests/infra/test_docs_site_workflow.py` reads the workflow: its triggers, the permissions at the top and on the job, the job's condition, that the concurrency group names the ref, the order of the steps, that the checkout names `main` and keeps its credentials, that the mdBook step is the Docs job's word for word, that the folder published is the one `book.toml` has the build write, and that the job runs no script but `build-book.py` and `publish-site.sh`. The tests every workflow already meets hold for this one too: pinned actions, no `${{ }}` in a `run`, and no cache in a job that can write.
- **The runbook, the area doc and the changelog.** `infra/README.md` gets a section, "The docs site": how a publish runs, the two settings, how to check the site, and how to turn it off. [Layout and conventions](../architecture/layout-and-conventions.md#the-docs-as-a-site) says what publishes the site, in the present tense, once it does. `CHANGELOG.md` says where the docs are.

The session's choices in this design, which the owner can overrule:

- **Tortok's script, not a new one.** The first design had a script in Python that refused symbolic links, hidden files and a site over a size, and kept the branch's history. Tortok's is proven, keeps the branch small and lets two publishes land at once. `main`'s site comes from `main`'s script and documents, which `build-book.py` has checked. What a pull request's built site needs checking for is WS3's.
- **One job, as tortok has.** The first design built in a job that could only read and published from another. The build that runs here is `main`'s own.
- **The mdBook step is copied, not shared.** WS4 had the step move into an action under `.github/actions/` once a second workflow needed it. `backend/tests/infra/test_workflow_caches.py` lets no job that can write use an action from the checkout, and the publishing job can write. So the step stays in `ci.yml`, the new workflow holds a copy, and a test keeps the two the same.
- **No `site-url` yet.** mdBook's page for an address that isn't there takes its styles from the origin's root, so it shows unstyled, as tortok's does. A preview needs an address of its own there, so this is left for WS2.

What was done by hand on 2026-12-15, in this order, on the owner's word for the two settings:

1. Before the pull request landed, `refs/heads/gh-pages` was added to the branches the ruleset "branches: only the owner, but for the agent's own" leaves out. Under the ruleset the workflow's token isn't expected to be able to make the branch, which wasn't tried.
2. It landed as `a2737b0`. The push to `main` ran the workflow, and the script made the branch: one commit with no parent, by `github-actions[bot]`, dated 39 seconds after the push began.
3. GitHub Pages was turned on for the root of `gh-pages`. Its first build was of that commit.
4. The site answered: the front page and a page under `docs/` with 200, and an address that isn't there with 404. Then, on 2026-12-16, the push that landed pull request 99 changed the docs, and the page it changed was on the site within 38 seconds of the push, with no step by hand.

The last check mattered because GitHub's documentation says a commit pushed with a workflow's own token starts no Pages build. Here one did, on 2026-12-16: the workflow pushed the branch with its own token, and a Pages build whose pusher was `github-actions[bot]` was made three seconds after the workflow's commit. Tortok's `docs-site.yml` names no token but the workflow's own, and its script, `docs/scripts/publish-site.sh`, pushes to `origin` and names none. On tortok's `gh-pages`, a commit by `github-actions[bot]` was followed three seconds later by a "pages build and deployment" run. That was seen once, on 2026-12-15.

**Exit criteria:**

- A push to `main` that changes the docs is on the site within a few minutes, with no step by hand. Seen on 2026-12-16, within 38 seconds.
- A failed build publishes nothing. Not seen on GitHub: no build has failed. The script's test for a site with no `index.html` and the order of the job's steps hold it.
- A run started again after a newer one has published builds `main`'s head and publishes nothing older. Not seen on GitHub: no run has been started again.

### WS2 — A preview for each pull request that changes the docs

**Status:** Steps 1 to 5 were built on 2026-12-16, with WS3, in one pull request, 102, which reached `main` on 2026-12-18 as `93773a3`. Step 6 was seen in part that day, and so was the first exit criterion for a maintainer's pull request. Designed in [Decision 0057](../architecture/decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md), which is proposed.

A pull request's own builder builds its docs in CI's Docs job, which can only read, and saves the site as an artifact. A second job of `docs-site.yml`, taken from `main` and started by GitHub when CI's run ends, decides from GitHub's own record whether the head may be published, fetches the artifact, checks it and publishes it under `pr-preview/pr-N/`. It runs nothing from the pull request. An agent's pull request gets its pages on `/preview`, because CI builds nothing for it before a go-ahead and the publishing job asks for the same go-ahead.

In order:

1. **The builder takes a title.** `build-book.py --title` sets the site's title for one build, so a preview's pages say which pull request they are. It refuses a title over 72 characters, a blank one, or one with a character that isn't printable, which takes in every control character.
2. **CI builds and saves the site.** The Docs job gains two last steps that run for a pull request or a review and not for a push: `build-book.py --ref <head commit> --title "OpenAntiquity (pull request N)"`, and `actions/upload-artifact` of `.book/html` as `docs-site`, kept one day, replacing one of that name the run already has and failing when there is nothing to save. The build is a full one, so the check of links in the built pages runs on every pull request from then on.
3. **`infra/docs_preview.py`, which only `main`'s copy runs.** `plan` takes the CI run's event, head commit, the pull request its record names, who started the run and who started the attempt, and prints `publish`, `remove` or `none`, with the pull request's number for the first two. The number counts only when GitHub lists that pull request as the one open one into `main` with that head. It prints `remove` only when the `gh-pages` branch holds a preview for that pull request, so a pull request that never changed the docs costs no fetch of the branch. It finds the pull request and reads a go-ahead with `infra/preview_pr.py`'s own functions, so there is one copy of each rule. `check <folder>` refuses a folder that holds anything but regular files and folders, a name that begins `.git` in any case, more than 5,000 files or 100 MB, or no `index.html`. `comment` writes or edits the one comment. Its tests run it against a stand-in for `gh`, as the previews' tests do.
4. **`docs-site.yml` gains the trigger and the job.** `workflow_run` for CI, type `completed`. The job `preview` acts for a run that a pull request or a review started from a branch of this repository and whose record names a pull request, and for a review's run only when the owner sent the review and started the attempt, as `preview.yml`'s `decide` does. It holds `contents: write`, `actions: read`, `pull-requests: write` and `pages: read`, the last for the site's address in the comment. Its steps: check out `main`'s scripts, `plan`, fetch the artifact with `actions/download-artifact` into the runner's temporary space when the plan is `publish` and the run has one, `check`, `publish-site.sh preview` or `remove`, `comment`. A `workflow_run` run's ref is `main` whatever started it, so `publish` gains `github.event_name != 'workflow_run'` in its condition, or it would publish `main`'s site after every CI run, and the workflow's concurrency rule moves to the `publish` job. Both jobs fill `PREVIEW_CLOSED` in a step, with tortok's one request for the hundred closed pull requests most recently updated, and `publish` gains `pull-requests: read` for it. A failed request leaves `PREVIEW_CLOSED` empty, says so in the run's log, and the publish goes on: the next one sweeps. `backend/tests/infra/test_docs_site_workflow.py` holds the job and its steps exactly and changes with them, and the note beside `KNOWN_TRIGGERS` in `test_workflows.py` gains what `docs-site.yml` does with `workflow_run`.
5. **The runbook and the area doc** say what runs when, how to read a run that published nothing, and how to take a preview away by hand.
6. **See it on GitHub.** The trigger works only once it is on `main`. The first check is the push that lands it: when CI's run for that push ends, a run of `docs-site.yml` should start in which neither job does anything, which shows whether GitHub starts the workflow on `workflow_run` with the policy on events as it is. The first preview is for the first pull request opened after that. Seen on 2026-12-18. CI's run for the landing push ended, and GitHub started a run of `docs-site.yml` on `workflow_run` in which both jobs were skipped, with the policy on events as it was. Pull request 68, a maintainer's draft of documents alone, was pushed next. CI's run took 64 seconds, the run it started published `pr-preview/pr-68/` and wrote the comment within 25 seconds more, and GitHub Pages served the page within two minutes of that. The preview's title named the pull request, it held the pull request's own page, and `main`'s site stayed as it was. Pull request 106, which changed the runbook too, got its preview after a run of the suites, and lost it at the publish its landing push started. On pull request 107 a run that a newer push had cancelled ended after the head had moved, and the job published nothing for it, saying the commit wasn't the pull request's head.

The session's choices in that design, which the owner hasn't made and can change:

- **A preview waits for the whole of CI's run.** That is about a minute for a pull request of documents alone and 21 to 31 minutes when the suites run. A change to the builder, its stylesheet or `book.toml` isn't documents alone to CI, so it waits for the suites. A workflow of its own for the build would be quicker and would need a second copy of CI's gate.
- **A preview goes when the pull request is merged, or at the next publish after it closes**, not at the moment it closes. Each publish takes away the previews of the hundred closed pull requests most recently updated. A preview's comment doesn't change when it goes.
- **A fork's pull request gets no note.** This plan asked for a clear note of why not. The run's log says why, and the pull request gets no comment.
- **Whether a pull request changes the docs is a list of names** that `main` holds: under `docs/` or `theme/`, `book.toml`, or a Markdown file at the top. This plan first preferred the builder's own list of what it stages.

**Exit criteria:**

- A maintainer's pull request gets a preview on a push that changes the docs, an agent's gets one on `/preview`, and a fork's gets none. Seen on GitHub for a maintainer's, on 2026-12-18 on pull request 68. Not seen there: an agent's, and a fork's.
- A change to the script or `book.toml` in a pull request shows in that pull request's preview. A change to the publishing workflow doesn't change how it is published. Not seen on GitHub.
- A pull request that stops changing the docs loses its preview, and a merged one loses it with the push to `main` or the publish after. Seen on GitHub for a merged one, on 2026-12-18 on pull request 106. Not seen there: a pull request that stops changing the docs.

### WS3 — What the publishing job guards

**Status:** Built with WS2 on 2026-12-16, held by tests, and on `main` since 2026-12-18. On GitHub its checks have passed one site, pull request 68's, and have refused none. The boundary was chosen on 2026-12-15, and [Decision 0057](../architecture/decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md), which is proposed, says how the job keeps it.

A preview can hold script, so nothing is built between a page and a reader's browser. What stands between a pull request and the site is the publishing job, which reads the artifact as data:

- It decides before it fetches anything. A run whose record names no pull request, or one that isn't GitHub's one open pull request into `main` from this repository with that head, or that neither a maintainer nor a maintainer's go-ahead stands behind, publishes nothing. For a review's run, the owner must have sent the review and started the attempt.
- `actions/download-artifact`, at a pinned commit, unpacks the artifact into a folder of the runner's temporary space, outside the checkout. That it writes nowhere else rests on the action.
- `main`'s script then refuses a folder that holds a symbolic link or anything else that isn't a regular file or a folder, more than 5,000 files or 100 MB, or no `index.html`. It refuses a name that begins `.git` too, because `publish-site.sh` stages the folder with git, which would read a `.gitattributes` there and take a folder holding a `.git` for a repository. The site is 153 files and 18.6 MB today, of which the search index is 12.1 MB.
- `publish-site.sh` writes under `pr-preview/pr-N/` and nowhere else, with the number `plan` printed.
- A failed build publishes nothing. The steps that build and save the site are the Docs job's last, so a run has an artifact only when that job passed.
- It runs no program from the artifact, and puts nothing from the pull request on `PATH` or in its environment.

`main`'s site is still built by `main`'s script, with the checks the area doc lists. Two findings of the build's review stand for it: the raw HTML check is for authors and can be fooled, and links are checked in the built pages only by a full build.

**Exit criteria:**

- [Decision 0056](../architecture/decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) is accepted in full, and the publishing job's limits are in the area doc. Met on 2026-12-18, when the record's status was set.
- An unpacked artifact that holds a symbolic link, a name that begins `.git`, more than the caps or no `index.html` is refused, and nothing of it is published.
- A run that no maintainer stands behind fetches nothing.

### WS4 — mdBook in CI

**Status:** Built, ahead of WS1, and seen on GitHub on 2026-12-15.

Install a pinned mdBook in CI, checked by its hash, so the tests that build a site stop skipping there. Those tests build small sites of their own. The Docs job still doesn't build the real docs, so the checks a build makes after mdBook has run aren't made on the real pages until a workflow builds them (WS1 and WS2).

What was built:

- **One step in the Docs job of `ci.yml`, before `uv run pytest tests/docs`.** It is a few lines of shell and no script of the repository's. The pin is in its `env`: the version, and the SHA-256 that GitHub's release page gave on 2026-12-15 for `mdbook-v0.5.4-x86_64-unknown-linux-gnu.tar.gz`. The owner's tortok repository pins the same version and hash, as its `docs-site.yml` read on that day shows. The step is this, and a test compares its lines exactly:

  ```yaml
  - name: Install mdBook
    shell: bash
    env:
      MDBOOK_VERSION: "0.5.4"
      MDBOOK_SHA256: "3f28de05dafca9d0f2eab99c662116b0e37b89b1d96a08f8f430b9eeae958cd7"
    run: |
      mkdir "$RUNNER_TEMP/mdbook-bin"
      curl --fail --silent --show-error --location \
        --proto '=https' --proto-redir '=https' --max-redirs 5 \
        --max-time 60 --retry 2 --retry-delay 5 --max-filesize 20000000 \
        --user-agent "OpenAntiquity-CI (+https://github.com/robtaylor/openantiquity)" \
        --output "$RUNNER_TEMP/mdbook.tar.gz" \
        "https://github.com/rust-lang/mdBook/releases/download/v${MDBOOK_VERSION}/mdbook-v${MDBOOK_VERSION}-x86_64-unknown-linux-gnu.tar.gz"
      echo "${MDBOOK_SHA256}  ${RUNNER_TEMP}/mdbook.tar.gz" | sha256sum --check --strict -
      tar -xzf "$RUNNER_TEMP/mdbook.tar.gz" -C "$RUNNER_TEMP/mdbook-bin" mdbook
      "$RUNNER_TEMP/mdbook-bin/mdbook" --version
      echo "$RUNNER_TEMP/mdbook-bin" >> "$GITHUB_PATH"
  ```

- **What each line is for.** `mkdir` fails when the folder exists. `curl` keeps the request and every redirect on HTTPS, follows at most five redirects, gives each try 60 seconds, makes three tries in all when a try times out or the server answers 408, 429, 500, 502, 503 or 504, and refuses a file over 20 MB. `sha256sum` ends the step before anything is unpacked when the file doesn't match the pin. `tar` takes out the one member `mdbook`, and fails when the archive has no such member. The program is then run by its full path, so one that is missing or can't run on the runner fails the step, and the log records the version. Only then is the folder appended to `$GITHUB_PATH`.
- **The shell.** The step sets `shell: bash`, so it stops at the first failing command, a failure inside a pipeline included. Its text holds no `${{ }}` expression.
- **The hash is the guard.** Once the archive matches the pinned hash its bytes are known, so nothing after the check looks inside it. The folder is outside the checkout and holds one program. The hash guards the download. It doesn't guard the job against a pull request, whose own scripts the job has already run by then, and whose own copy of the step this is. The step has no `if` and no `continue-on-error`, and the job's permissions don't change.
- **A second workflow.** The workflow that publishes the site (WS1) needs mdBook too. It holds a copy of the step, and a test keeps the copy the same as this one, because a job that can write may use no action from the checkout. The first plan here was a composite action under `.github/actions/`.
- **Nothing is cached.** Each run of the job downloads the archive once. It is one 4.8 MB file from GitHub's release host, which GitHub serves for this use, and a cache would add a step whose only guard is the same hash check.
- **The tests that build a site.** `needs_mdbook`, in `backend/tests/docs/tools.py` since WS5 with `needs_d2` beside it, skips a test where mdBook isn't installed. The Docs job sets `DOCS_REQUIRE_MDBOOK=1` on its pytest step. Only the value `1` counts. With it, a test the mark covers fails in its set-up, which pytest reports as an error, when `mdbook` isn't on the `PATH`, and the message names `DOCS_REQUIRE_MDBOOK`. Without it, the mark skips. The backend job sets nothing, so the same tests skip there, and the Docs job is where they count.
- **Tests.** `backend/tests/infra/test_ci_workflow.py` holds the Docs job to the step: its lines exactly, its place before the pytest step, a pin that is a version and 64 hexadecimal digits, `DOCS_REQUIRE_MDBOOK` on the pytest step, neither step with an `if` or a `continue-on-error`, and no other job that installs or requires mdBook. A second test there runs the step's own text under `bash -eo pipefail`, with a stand-in for `curl` first on the `PATH` that hands over an archive made in the test, and `RUNNER_TEMP` and `GITHUB_PATH` in a temporary folder. With the archive's hash as the pin, the step writes `mdbook` and the path line. With another hash, with an archive that holds no `mdbook`, or when `curl` fails, it ends without the path line. The test skips where `sha256sum` is missing. A test beside `needs_mdbook` holds the mark's three outcomes, and a mark that skipped where it should fail fails it. No test reaches the network: the Docs job of this change's own pull request is the step's first real download.
- **Docs.** `docs/architecture/testing.md` and "The docs as a site" in `layout-and-conventions.md` say what the Docs job does with mdBook.

On a pull request CI runs the pull request's own copy of the step, as it runs its own tests. The Docs job can only read the repository, and holds no secret but its own read-only token.

Seen on GitHub on 2026-12-15, in the Docs job of the CI run for this change's pull request, 96: the archive matched the pinned hash, `tar` found `mdbook` at the archive's top, the program printed `mdbook v0.5.4`, the step took under a second, and `tests/docs` ran with 167 passed and none skipped. So the build's tests hold with mdBook 0.5.4. The real docs have only been built with 0.5.2, on a laptop.

Not seen on GitHub: the step ending on an archive that doesn't match the pin, and the job failing when mdBook is missing. Tests hold both, the first by running the step's own text against a stand-in for `curl`. Where the release redirects wasn't recorded, because `curl` runs silent. It stayed on HTTPS within five redirects, or the step would have failed.

**Exit criteria:**

- CI's Docs job runs `backend/tests/docs/test_build_book.py` with none skipped. Met, and seen on GitHub on 2026-12-15.
- The Docs job fails when mdBook is missing. Met by a test of the mark and by a run on a laptop with mdBook taken off the path. Not seen on GitHub.
- The step ends before unpacking when the archive doesn't match the pinned hash. Met by a test that runs the step's own text. Not seen on GitHub.

### WS5 — Diagrams

**Status:** Designed on 2026-12-16 in [Decision 0058](../architecture/decisions/0058-the-build-renders-d2-diagrams-itself-and-a-rendered-svg-is-the-only-svg-the-site-carries.md), which is proposed. All seven steps were built on 2026-12-18, tests first, and reached `main` that day as pull request 107. They are held by tests run on a laptop with d2 0.9.0 and mdBook 0.5.2, and by CI's Docs job, which has installed d2 and run them since that pull request. The first diagram showed in that pull request's preview and then in `main`'s site. The diagram tests are in `backend/tests/docs/test_build_book_diagrams.py`, beside `test_build_book.py`, which was near the size a source file may be.

A diagram is written in [D2](https://d2lang.com), kept as text beside the docs, and rendered to an SVG by the build. Nothing rendered is committed. The conventions are tortok's: where a diagram lives, the shared pieces, the layout flags, the release of d2 and how the linter treats a link to a diagram. What differs is that the builder renders, into the source it assembles, and checks what d2 wrote.

In order:

1. **The linter knows a rendered diagram.** `doctool.py lint` lets a link to `<name>.svg` stand when `<name>.d2` is beside it and the name doesn't start with `_`, with tortok's `is_rendered_diagram`. `doctool.py` is a copy of the one in the owner's claude-project-discipline repository, the same byte for byte today. After this it differs by that function, as tortok's copy does, and the comment in `build-book.py` that calls it upstream's copy is changed to say so. The function passes an SVG beside a `.d2` anywhere in the repository, and the builder renders only under `docs/`, so a diagram kept elsewhere passes the linter and fails a full build as a link to nothing. `build-book.py --check` needs no change: it never asks whether a link's target is there.
2. **The builder lists the diagrams.** A diagram is a `.d2` file under `docs/` whose name doesn't start with `_`, read with the guards a page is read with. Each one's `<name>.svg` is added to the set of paths `rewrite_links` is given, and not to the files copied from the source, so a link to it stays relative whatever lies beside the source. `.svg` stays out of the kinds of file the site carries.
3. **The builder renders**, once the folders a build clears are cleared and before the pages are written. When `docs/` holds a diagram, it copies into a temporary folder outside `.book/src`, laid out as under `docs/`, every `.d2` file there, shared pieces included, and every image file there: one of the raster kinds in `CARRIED`, or an `.svg`. Each is read with `read_regular`, as a page is, so one over `MAX_FILE_BYTES` fails the build whether or not a diagram uses it. The copied images are never added to the site's files. It runs `d2` on the copies once for each diagram with `--layout=elk`, tortok's three ELK flags and `--bundle=false`, an environment of `PATH` and `HOME` alone, and 60 seconds for each diagram. d2 writes each SVG into a second temporary folder, apart from the copies, so a render never meets an SVG copied from the source. The builder writes the SVGs into `.book/src`, each as `<name>.svg` where the pages expect it, only once every diagram has rendered and passed the check in step 4, so nothing of a render that fails is kept. A diagram is one board: one with `layers`, `scenarios` or `steps`, for which d2 writes a folder of SVGs, fails the build. d2 is found on the `PATH` and run by its full path. A diagram that doesn't compile fails the build and names the diagram by its path in the source, and so does a missing d2 when there is a diagram to render. An icon whose file isn't among the copies fails the same way: one that is missing, or one named by a relative path that leaves `docs/`, such as `../../../frontend/public/favicon.svg`. d2 still embeds a file named by an absolute path from wherever it is on the machine. A tree with no diagram needs no d2, and nothing is copied for one.
4. **The builder checks what d2 wrote**, before it writes one into `.book/src`. It reads each SVG with `html.parser`, as it reads the built pages, and compares the names of elements and attributes in lower case, as that parser gives them. It fails the build for one over the size a carried file may be or not UTF-8, one with a `script` element whatever prefix its name carries, one with an attribute whose name begins `on`, one with an `href` or `xlink:href` that begins `javascript:` once its entities are decoded, its white space and control characters removed and its letters lowercased, and one with an `image` element whose `href` or `xlink:href` isn't a `data:` address. A search of the text for `on…=` would refuse a label that says `on = true`, which is why it reads attributes. So a diagram takes an icon or an image from a file under `docs/`, which d2 embeds, and a link. An icon named by a web address fails the build with a message that says to keep it as a file, since d2 is told to fetch nothing. The builder's docstring, which is its contract, says which SVGs the site holds and why. `test_build_book.py` gains tests for a stray SVG beside a source, each thing the check refuses, an ordinary diagram that passes it, one with an icon from a file and a link that passes it, an icon whose file is missing, no `.d2` in the site, a missing d2, and a diagram that doesn't compile. Each refusal is tested on an SVG written in the test, which needs no d2: d2 can't be made to write a `script` element or an attribute beginning `on`. One test puts a link of `JaVaScRiPt:` through d2, and one an icon with a web address, the two refusals a source can reach.
5. **d2 in the two workflows.** CI's Docs job and the `publish` job of `docs-site.yml` install d2 0.9.0 in a step of its own, after mdBook's and of the same shape, so mdBook's step and the test of its exact lines stay as they are. The archive is 18 MB, so the step's limit on a download's size is its own. It is checked against the SHA-256 that tortok pins and that GitHub's record of the release gave on 2026-12-16, then `d2-v0.9.0/bin/d2` alone is unpacked into a folder of its own under `$RUNNER_TEMP`, which goes on the path. The step is the same in both files, word for word, with a test that holds them together and one that runs it against a stand-in for `curl` whose archive has that layout. The tests that render a diagram carry a mark of their own, run in the Docs job with `DOCS_REQUIRE_D2=1`, which fails them when d2 is missing, and skip on a machine without it. Three existing tests change with it: `test_publish_s_steps_are_these_in_this_order_and_it_runs_no_other_script` in `test_docs_site_workflow.py`, and `test_the_docs_job_runs_the_tests_that_read_documents` and `test_nothing_else_in_ci_installs_mdbook_or_requires_it` in `test_ci_workflow.py`, the last with a twin for d2. Seen on the first real runs, on 2026-12-18: the archive passed its check and held that member, `d2 --version` printed `v0.9.0`, and the step took under a second in CI's Docs job and in `publish`, which took 18 seconds in all, where the three publishes before it took 9, 15 and 20.
6. **A first diagram**, so the path is used and seen: how a pull request's docs preview is built and published, in `docs/architecture/diagrams/`, shown in the area doc's "Docs previews". Its image text says what it shows, and the prose there stays whole without it.
7. **The documents.** In the area doc: "The docs as a site" (a build needs d2 once there is a diagram, how to add a diagram, and that a render by hand is written outside the repository, as `d2 x.d2 /tmp/x.svg`), "What the check refuses" (the checks of a rendered SVG), "Publishing" and the status row. In the testing doc, the Docs job and `DOCS_REQUIRE_D2`. In the runbook, how to move d2's pin. The changelog. Decision 0056's status line, which names point 10 as not built.

A pull request's diagrams are rendered by its own builder in CI's Docs job, as its pages are, so its preview shows them and d2 reads a pull request's files only in a job that can't write. The Markdown as GitHub shows it has a broken image where a diagram is, since the SVG isn't committed. tortok accepts the same: the site is where a diagram is seen.

The session's choices in that design, which the owner hasn't made and can change:

- **The builder renders, and writes the SVG into `.book/src`.** tortok's `render-diagrams.sh` writes each SVG beside its `.d2`, in the repository, has git ignore it, and fails on an SVG whose source is gone. Here that would need an ignore rule and an exception to the rule that the site carries no SVG from the repository, and the script renders its own checkout's folder whatever tree the builder was asked to build. The cost of the builder's way is that no SVG lies beside the source to open in an editor.
- **`doctool.py` here stops being upstream's copy, by one function.** One other way is to add the function upstream first, in the owner's claude-project-discipline repository, and take the new copy. Either way both copies can be one again once upstream has it. A third way needs no change to `doctool.py`: a page's image names the `.d2` source, which is there, and the builder turns it into the rendered SVG. That leaves tortok's convention for a page, and the builder then has to tell an image from a link.

The owner made one choice on 2026-12-17. The design had refused every icon, image and link in a diagram. The owner said: "that seems like an odd restriction, any SVGs could only come from our codebase, no?" and "I believe previews can only happen after a maintainer has approved". A diagram now takes links, and icons and images from files under `docs/`. The check refuses script and an icon named by a web address, and nothing else but the size. Two things the session chose in making that change, which the owner can change: an icon is a file under `docs/` and never fetched at build time, and a link in a diagram isn't followed from a page, which shows the diagram as an image.

Building and reviewing it on 2026-12-18 added four refusals the design hadn't listed, and Decision 0058 was changed that day to say so, while it was still proposed: an SVG that isn't UTF-8, a `script` element under a prefix, a diagram of more than one board, and writing no SVG into the site's source unless every diagram passed. They are the session's choices, which the owner can change.

**Exit criteria:**

- A D2 file among the docs shows as a diagram in the site, and one that doesn't compile fails the build. Met on a laptop: `test_a_diagram_shows_in_the_site_and_no_source_does` and `test_a_diagram_that_doesn_t_compile_fails_the_build_naming_it`, and a full build of the docs on 2026-12-18, which put `docs-preview.svg` beside "Layout and conventions" in the site. Seen on GitHub that day for a diagram that shows: in pull request 107's preview, and in `main`'s site once it had landed. Not seen there: a diagram that fails a build.
- An SVG that an author committed is still left out, and one lying beside a diagram's source doesn't change where the page's image points. Met: `test_the_site_carries_no_d2_source_and_no_svg_from_the_source`, `test_a_link_to_a_diagram_stays_relative_whatever_lies_beside_its_source` and `test_a_stray_svg_beside_the_source_is_left_out_and_the_rendered_one_shown`.
- A diagram with an icon from a file under `docs/` and a link shows in the site. Met: `test_a_diagram_with_an_icon_and_an_image_from_files_under_docs_and_a_link_shows_in_the_site`.
- The check fails an SVG that holds a script, an attribute that handles an event, a `javascript:` address or an image named by a web address, and a diagram whose link is a `javascript:` address or whose icon is a web address fails the build. Met: `test_the_check_refuses_an_svg_that_holds_script_or_names_an_image_by_address`, on SVGs written in the test, and `test_a_diagram_that_reaches_a_refusal_through_d2_fails_the_build`, through d2.
- No `.d2` file is in the site. Met: the build tests above, and the full build of the docs on 2026-12-18. `main`'s site and pull request 107's preview answered 404 for the diagram's source that day.
- `doctool.py lint` and `build-book.py --check` pass on a page that shows a diagram, on a machine without d2. Met: `test_the_linter_and_the_check_pass_a_page_that_shows_a_diagram_without_d2`, with nothing on the path.

## Phase exit criteria

When all of these are true, this plan closes:

- [x] `main`'s docs are published.
- [x] A pull request that changes the docs gets a preview built by its own script and published by `main`'s workflow. Seen on 2026-12-18, on pull request 68.
- [x] The publishing job's guards are built, and Decision 0056 is accepted in full. Its last points, the previews and the diagrams, have been on `main` since 2026-12-18.
- [ ] All workstreams shipped or explicitly deferred to a successor plan. All five are on `main`, the last since 2026-12-18. Some of their exit criteria haven't been seen on GitHub yet, and each workstream says which.
- [ ] The owner has said whether Decisions 0057 and 0058 are accepted. Keeping the plan open for this is the session's choice.

## References

- [Decision 0056](../architecture/decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) — where the site is served, and who builds and publishes a preview
- [Decision 0051](../architecture/decisions/archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md) — superseded: `main`'s script was to build every preview
- [Let GitHub limit who can publish the docs site](let-github-limit-who-can-publish-the-docs-site.md) — the ways to guard the branch that were set aside
- [Layout and conventions, "The docs as a site"](../architecture/layout-and-conventions.md#the-docs-as-a-site) — the build as it is
- [Pull-request previews](pull-request-previews.md) — the app's previews, whose workflow already runs from `main`
