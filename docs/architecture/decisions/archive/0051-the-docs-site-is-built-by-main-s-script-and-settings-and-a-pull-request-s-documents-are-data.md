# Decision 0051 — The docs site is built by main's script and settings, and a pull request's documents are data

**Status:** Superseded by Decision 0056 (2026-12-15), before acceptance: a pull request's own builder builds its preview, and a job from `main` publishes it.

**Current architecture:** [Layout and conventions, "The docs as a site"](../../layout-and-conventions.md#the-docs-as-a-site).

<!--
Status words and their meaning: see ../README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of a docs preview for each pull request, facing pull requests from an agent and from strangers on a public repository, we chose to build every site with `main`'s script and settings and to read the pull request's documents only as data, to achieve a build that runs nothing a pull request wrote, accepting that what a browser does with a page's raw HTML is left for publishing to settle.

## Context

Today `docs/scripts/build-book.py` builds the docs as a site with mdBook, and nothing publishes it.

On 2026-12-15 the owner asked for a preview of the documentation on each pull request, with the site of their repository tortok as the model. Tortok's workflow builds the pull request's own checkout with the pull request's own copy of its script, in a job whose token can write to the repository, and publishes the result to GitHub Pages. This repository is public. It takes pull requests from the issue agent, whose branches a maintainer opens on its behalf, and from anyone with a GitHub account. A build that runs a pull request's script, or reads its settings, runs a stranger's code wherever the build runs.

The app's previews already met the same question. Their deploy runs `main`'s copy of `infra/fly_previews.py` over the pull request's tree, and refuses a symbolic link that leaves the tree. The previews themselves are [Decision 0045](../0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md).

## Decision

1. The site was to be built with mdBook, as the owner's other repositories built theirs.
2. The script, `book.toml`, the stylesheet and any theme were to come from the checkout the script was in. The tree given as `--source` was to be read as data. A `book.toml` or a `theme/` folder in it would have no effect.
3. No symbolic link under the source was to be followed or allowed, wherever it pointed. The app's previews allowed a link that stayed inside the tree, because their tree was built into an image and such a link harmed nothing. This build's output was to be published as a web page, and nothing in the documents needed a link.
4. The site was to carry markdown and raster images. SVG was left out, because a browser runs the script an SVG can hold. Anything else was to be linked on GitHub.
5. Names and titles were to be checked before they reached `SUMMARY.md`: a name the build took had to be letters and digits of any script, `-`, `_` and `.`, and every ASCII punctuation character in a title was to be escaped. So nothing in the source could add a line to the sidebar or name a file outside it.
6. mdBook was to get no inherited settings, and to run by its full path with a minimal environment, because an `MDBOOK_` variable could name a command for mdBook to run.

## Alternatives considered

- **The pull request's own script, as tortok did** — rejected because it ran a stranger's code in a job that held a token able to write.
- **The pull request's script, for maintainers' own pull requests only** — rejected because an agent's branch was opened by a maintainer, and held text nobody had read when its preview would be built.
- **Another site generator** — rejected because tortok's mdBook build and its checks already existed, and porting them was less work and risk than writing new ones.

## Consequences

- A pull request can't change how its own preview is built. A change to the script, `book.toml` or the stylesheet shows only once it is on `main`.
- Raw HTML in a page, and what a browser does with it, are not settled here. mdBook passes raw HTML through, and the build's check for raw HTML is for authors and can be fooled. Links are checked in the built pages, but only by a full build. Publishing must settle the rest: a separate origin, a content security policy, sanitising, or building only what a maintainer approved.
- The site's builder now exists in two repositories, here and in tortok, and they will drift. The upstream starter, claude-project-discipline, would be its natural home.

## Walk-back options

- **If a document needs a symbolic link** — allow a link to a file inside the tree, resolved and copied as a regular file, and test that no link leaves it.
- **If previews are only ever built for maintainers' own reviewed commits** — the boundary for raw HTML can be looser.

## Links

- [Decision 0045 — A maintainer's pull request gets a preview at one of ten fixed addresses](../0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — the app's previews, which met the same question
- [Plan: publish the docs site and a preview for each pull request](../../../plans/publish-the-docs-site-and-a-preview-for-each-pull-request.md)
