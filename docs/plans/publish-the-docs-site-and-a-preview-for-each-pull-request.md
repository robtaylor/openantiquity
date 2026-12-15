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

`main`'s docs are a site anyone can read, and a pull request that changes the docs gets a preview of its own, without the preview's build running anything the pull request wrote. This implements [Decision 0051](../architecture/decisions/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md).

## Prerequisites

- Decision 0051 proposed
- The build exists: `docs/scripts/build-book.py`, described in [Layout and conventions, "The docs as a site"](../architecture/layout-and-conventions.md#the-docs-as-a-site)
- The owner's word to turn on GitHub Pages for the repository

## Where things stand (2026-12-15)

- The build and its checks run locally. CI runs `build-book.py --check`, which needs no mdBook.
- Nothing publishes the site, and no pull request gets a preview.
- The tests that need mdBook skip in CI until WS4 installs it. Two guards are held only by those tests: `runnable = false`, which keeps a Run button off Rust code blocks, and the default preprocessors being off, which keeps `{{#include}}` from reading a file. So is the check of links in the built pages, which only a full build makes.

## Where the site is served, and why that comes first

A project site on GitHub Pages under the owner's address, `robtaylor.github.io/<repository>/`, shares one origin with every other project site of his there, tortok's among them. A script in any page published on that origin can read those sites' local storage, and can register a service worker under its own path. That is the main reason the boundary for a hostile page (WS3) has to be chosen before any pull request's pages are published.

Where previews would go is an open choice:

- a `gh-pages` branch under `pr-preview/pr-N/`, as tortok does, which puts every preview on the main site's origin;
- a separate repository or a separate domain, which gives the previews an origin of their own;
- an artifact to download from the workflow run, which publishes nothing.

## Workstreams

### WS1 — Publish main's site

**Status:** Waits on the owner's word to turn on GitHub Pages.

A workflow on pushes to `main` builds the site and puts it on a `gh-pages` branch, which Pages serves.

**Exit criteria:**

- A push to `main` that changes the docs is on the site within a few minutes.
- A failed build publishes nothing.

### WS2 — A preview for each pull request that changes the docs

**Status:** Not started.

A workflow taken from `main` builds the pull request's documents with `main`'s copy of the script, in a job that can only read. A separate job, which never touches the pull request's tree, publishes what the first one built and links it from the pull request.

**Exit criteria:**

- A pull request from a branch, and one from a fork, get a preview or a clear note of why not.
- A change to the script, `book.toml` or the workflow in a pull request doesn't change how that pull request's preview is built.
- The preview is removed when the pull request closes.

### WS3 — The boundary for a hostile page

**Status:** Not started.

Choose and build what stands between a stranger's page and a reader's browser. What the review of the build found still open:

- Raw HTML in a page reaches the site, and with it script. The build's raw HTML check is for authors and can be fooled.
- A failed build must not be published: the publishing job reads the build's exit status, and a failed build removes its `html` folder.
- `uv run` may read `uv.toml` or `.python-version` from the folder it runs in, so the build runs from `main`'s checkout, never from the pull request's.
- `mdbook` is found on the caller's `PATH`, so the publishing workflow puts nothing from the pull request on `PATH` or in the environment.
- Links are checked in the built pages, the guarantee for links, only by a full build. The Markdown check is an early warning that mdBook's parser reads past.
- The pull request's tree is best taken from git objects, refusing entries of mode 120000, so no symbolic link reaches the disk.
- Whether a pull request changes the site should come from the script's own list of what it stages, not a new list of folders. `infra/preview_pr.py`'s `is_document` answers a different question.
- The search index is 11 MB.
- mdBook 0.5.2 puts six inline scripts on every page, which a content security policy would have to list by hash.

**Exit criteria:**

- A decision records the boundary chosen.
- A test page with script in it, built as a preview, runs none of it in a reader's browser.

### WS4 — mdBook in CI

**Status:** Not started.

Install a pinned mdBook in CI, checked by its hash, so the build's own checks after mdBook run on every pull request and the tests that build a site stop skipping there.

**Exit criteria:**

- CI's backend job runs `backend/tests/docs/test_build_book.py` with none skipped for want of mdBook.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] `main`'s docs are published.
- [ ] A pull request that changes the docs gets a preview built by `main`'s script.
- [ ] The boundary for a hostile page is decided and built.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [Decision 0051](../architecture/decisions/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md) — the build reads a pull request's documents as data
- [Layout and conventions, "The docs as a site"](../architecture/layout-and-conventions.md#the-docs-as-a-site) — the build as it is
- [Pull-request previews](pull-request-previews.md) — the app's previews, whose workflow already runs from `main`
