# Plan — Publish the docs site and a preview for each pull request: main's docs on the web, and each pull request's beside them

**Status:** Active.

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

`main`'s docs are a site anyone can read, and a pull request that changes the docs gets a preview of its own. The job that builds a preview can only read and holds no secret, and the job that publishes it runs nothing the pull request wrote. [Decision 0051](../architecture/decisions/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md) chose `main`'s script to build every preview. The owner chose otherwise on 2026-12-15, as below, and a new record replaces 0051 before WS2 is built.

## Prerequisites

- Decision 0051 proposed
- The build exists: `docs/scripts/build-book.py`, described in [Layout and conventions, "The docs as a site"](../architecture/layout-and-conventions.md#the-docs-as-a-site)
- The owner's word to turn on GitHub Pages for the repository, and to leave the `gh-pages` branch out of the ruleset that lets only the owner update a branch: given on 2026-12-15, for when WS1 is ready to land. Neither setting is made yet.

## Where things stand (2026-12-15)

- The build and its checks run locally. CI runs `build-book.py --check`, which needs no mdBook.
- Nothing publishes the site, and no pull request gets a preview.
- The tests that need mdBook run in CI's Docs job, which installs it (WS4). Two guards are held only by those tests: `runnable = false`, which keeps a Run button off Rust code blocks, and the default preprocessors being off, which keeps `{{#include}}` from reading a file. So is the check of links in the built pages, which only a full build makes, and CI doesn't build the docs themselves yet.

## Where the site is served, and why that comes first

A project site on GitHub Pages under the owner's address, `robtaylor.github.io/<repository>/`, shares one origin with every other project site of theirs there, tortok's among them. A script in any page published on that origin can read those sites' local storage, and can register a service worker under its own path. That is the main reason the boundary for a hostile page (WS3) had to be chosen before any pull request's pages are published.

## What the owner chose on 2026-12-15

- **Previews go on the `gh-pages` branch under `pr-preview/pr-N/`, as tortok's do.** That puts every preview on the main site's origin. A separate repository or domain, and an artifact to download, were the other choices.
- **A pull request's own builder builds its preview.** An agent's pull request can then change how the docs are built and show the result, which `main`'s script alone would not allow. The build runs in a job that can only read and holds no secret, and saves the site as an artifact of the run.
- **A job taken from `main` publishes it.** It runs nothing from the pull request and reads the built site as data.
- **Who gets a preview.** A maintainer's pull request gets one on every push that changes the docs. An agent's gets one when a maintainer sends `/preview`, with CI and the app's preview, because the build runs the agent's code on a runner with the open network. A fork's never gets one.
- **A preview can hold script.** What is published is whatever the pull request's builder made. The owner accepted that, on this reasoning: the other sites known on the origin are documentation built with mdBook, which keeps reading preferences in a browser and nothing else, a maintainer has given the go-ahead before an agent's pages are published, and a preview's address marks it as a pull request's and not the project's documentation.
- **`gh-pages` stays out of the branch ruleset, as tortok's is.** GitHub then stops no one who can write to the repository from changing the branch. The owner chose this over a ruleset with a deploy key and over publishing from Actions with no branch: the machine account can be trusted "as much as any contributor", and they'd like to get to landing features. [Let GitHub limit who can publish the docs site](let-github-limit-who-can-publish-the-docs-site.md) keeps what was weighed, to pick up later.
- **Diagrams come second.** A later pull request brings tortok's step that renders D2 diagrams into this repository's builder (WS5).

Excluding `gh-pages` from the ruleset lets everything with write access update that branch, force-push it or delete it: the publishing job, the owner, the machine account with its token or signed in, and any job that asks for `contents: write`. The owner passes the ruleset either way, so the exclusion adds the machine account and every job that asks for `contents: write`, the publishing job among them. GitHub Apps installed on the repository weren't checked.

## Workstreams

### WS1 — Publish main's site

**Status:** Not started. The owner's word was given on 2026-12-15.

A workflow on pushes to `main` builds the site with `main`'s script and puts it at the root of a `gh-pages` branch, which Pages serves. Nothing but a build of `main` writes the root.

GitHub's documentation says a commit pushed with a workflow's own token starts no Pages build. tortok's `docs-site.yml` names no token but the workflow's own, and its script, `docs/scripts/publish-site.sh`, pushes to `origin` and names none. On tortok's `gh-pages`, a commit by `github-actions[bot]` was followed three seconds later by a "pages build and deployment" run. That was seen once, on 2026-12-15, so the first publish here checks it.

**Exit criteria:**

- A push to `main` that changes the docs is on the site within a few minutes.
- A failed build publishes nothing.

### WS2 — A preview for each pull request that changes the docs

**Status:** Not started.

A job that can only read builds the pull request's documents with the pull request's own copy of the script, and saves the site as an artifact. A separate workflow taken from `main`, which never touches the pull request's tree, publishes what the first one built under `pr-preview/pr-N/` and links it from the pull request. It takes the pull request's number from GitHub's record of the run and never from the artifact. This waits for `/preview` to be built, since an agent's pull request gets its pages by it.

**Exit criteria:**

- A maintainer's pull request gets a preview on a push that changes the docs, an agent's gets one on `/preview`, and a fork's gets a clear note of why not.
- A change to the script or `book.toml` in a pull request shows in that pull request's preview. A change to the publishing workflow doesn't change how it is published.
- The preview is removed when the pull request closes.

### WS3 — What the publishing job guards

**Status:** Not started. The boundary was chosen on 2026-12-15.

A preview can hold script, so nothing is built between a page and a reader's browser. What stands between a pull request and the site is the publishing job, which reads the artifact as data:

- It unpacks regular files and folders only, with no symbolic link and no path that leaves its folder, up to a limit on their number and size. The search index alone is 11 MB.
- It writes under `pr-preview/pr-N/` and nowhere else.
- A failed build publishes nothing. A failed build removes its `html` folder, and the publishing job takes only an artifact that a passed build saved.
- It runs no program from the artifact, and puts nothing from the pull request on `PATH` or in its environment.

Whether a pull request changes the site should come from the script's own list of what it stages, not a new list of folders. `infra/preview_pr.py`'s `is_document` answers a different question.

`main`'s site is still built by `main`'s script, with the checks the area doc lists. Two findings of the build's review stand for it: the raw HTML check is for authors and can be fooled, and links are checked in the built pages only by a full build.

**Exit criteria:**

- A decision records the boundary chosen and replaces Decision 0051.
- An artifact that holds a symbolic link, a path that leaves its folder, or more than the limit is refused, and nothing of it is published.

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
- **A second workflow.** When another workflow needs mdBook, as the one that publishes the site will (WS1), the step moves into a composite action under `.github/actions/`, so the pin stays in one place.
- **Nothing is cached.** Each run of the job downloads the archive once. It is one 4.8 MB file from GitHub's release host, which GitHub serves for this use, and a cache would add a step whose only guard is the same hash check.
- **The tests that build a site.** `needs_mdbook` in `backend/tests/docs/test_build_book.py` skips a test where mdBook isn't installed. The Docs job sets `DOCS_REQUIRE_MDBOOK=1` on its pytest step. Only the value `1` counts. With it, a test the mark covers fails in its set-up, which pytest reports as an error, when `mdbook` isn't on the `PATH`, and the message names `DOCS_REQUIRE_MDBOOK`. Without it, the mark skips. The backend job sets nothing, so the same tests skip there, and the Docs job is where they count.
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

**Status:** Not started. A second pull request, after WS1 and WS2.

Bring tortok's step that renders D2 diagrams, `docs/scripts/render-diagrams.sh` there, into this repository's builder, and install a pinned `d2` beside mdBook. The builder leaves SVG out of the site, because a browser runs the script one may hold. A diagram the build rendered itself is let past that rule and shown as an image, where a browser runs no script.

**Exit criteria:**

- A D2 file among the docs shows as a diagram in the site, and one that doesn't compile fails the build.
- An SVG that an author committed is still left out.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] `main`'s docs are published.
- [ ] A pull request that changes the docs gets a preview built by its own script and published by `main`'s workflow.
- [ ] The publishing job's guards are built, and a decision replaces 0051.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [Decision 0051](../architecture/decisions/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md) — the build reads a pull request's documents as data, to be replaced for previews
- [Layout and conventions, "The docs as a site"](../architecture/layout-and-conventions.md#the-docs-as-a-site) — the build as it is
- [Pull-request previews](pull-request-previews.md) — the app's previews, whose workflow already runs from `main`
