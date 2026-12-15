# Plan — Publish the docs site and a preview for each pull request: main's docs on the web, and each pull request's beside them

**Status:** Proposed.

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
- The tests that need mdBook skip in CI until WS4 installs it. Two guards are held only by those tests: `runnable = false`, which keeps a Run button off Rust code blocks, and the default preprocessors being off, which keeps `{{#include}}` from reading a file. So is the check of links in the built pages, which only a full build makes.

## Where the site is served, and why that comes first

A project site on GitHub Pages under the owner's address, `robtaylor.github.io/<repository>/`, shares one origin with every other project site of his there, tortok's among them. A script in any page published on that origin can read those sites' local storage, and can register a service worker under its own path. That is the main reason the boundary for a hostile page (WS3) had to be chosen before any pull request's pages are published.

## What the owner chose on 2026-12-15

- **Previews go on the `gh-pages` branch under `pr-preview/pr-N/`, as tortok's do.** That puts every preview on the main site's origin. A separate repository or domain, and an artifact to download, were the other choices.
- **A pull request's own builder builds its preview.** An agent's pull request can then change how the docs are built and show the result, which `main`'s script alone would not allow. The build runs in a job that can only read and holds no secret, and saves the site as an artifact of the run.
- **A job taken from `main` publishes it.** It runs nothing from the pull request and reads the built site as data.
- **Who gets a preview.** A maintainer's pull request gets one on every push that changes the docs. An agent's gets one when a maintainer sends `/preview`, with CI and the app's preview, because the build runs the agent's code on a runner with the open network. A fork's never gets one.
- **A preview can hold script.** What is published is whatever the pull request's builder made. The owner accepted that, on this reasoning: the other sites known on the origin are documentation built with mdBook, which keeps reading preferences in a browser and nothing else, a maintainer has given the go-ahead before an agent's pages are published, and a preview's address marks it as a pull request's and not the project's documentation.
- **Diagrams come second.** A later pull request brings tortok's step that renders D2 diagrams into this repository's builder (WS5).

Excluding `gh-pages` from the ruleset lets every identity with write access update that branch: the publishing job, and the machine account's token, which sits in an environment only `main`'s workflows can use.

## Workstreams

### WS1 — Publish main's site

**Status:** Not started. The owner's word was given on 2026-12-15.

A workflow on pushes to `main` builds the site with `main`'s script and puts it at the root of a `gh-pages` branch, which Pages serves. Nothing but a build of `main` writes the root.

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

**Status:** Not started.

Install a pinned mdBook in CI, checked by its hash, so the build's own checks after mdBook run on every pull request and the tests that build a site stop skipping there.

**Exit criteria:**

- CI's backend job runs `backend/tests/docs/test_build_book.py` with none skipped for want of mdBook.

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
