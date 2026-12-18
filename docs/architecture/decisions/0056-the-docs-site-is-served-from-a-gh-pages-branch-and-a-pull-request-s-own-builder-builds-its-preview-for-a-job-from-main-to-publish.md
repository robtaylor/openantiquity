# Decision 0056 — The docs site is served from a gh-pages branch, and a pull request's own builder builds its preview for a job from main to publish

**Status:** Accepted (2026-12-15). The owner accepted it that day, and `main`'s site has been live since then (points 1 to 4). Pull requests have had previews since 2026-12-18, built and published as Decision 0057 says (points 5 to 9), and diagrams have been rendered since that day, as Decision 0058 says (point 10). Those two records are proposed.

**Current architecture:** [Layout and conventions, "The docs as a site"](../layout-and-conventions.md#the-docs-as-a-site).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of publishing the docs as a site with a preview for each pull request, facing an agent that should be able to change how the docs are built, we chose GitHub Pages served from a `gh-pages` branch that the branch ruleset leaves alone, written by the script of the owner's tortok repository, with `main`'s site at its root and each preview under `pr-preview/pr-N/`, built by the pull request's own builder and published by a job taken from `main`, to achieve a site published in a way already proven and previews that show a change to the build itself, accepting that GitHub stops no one with write access from changing the branch and that a preview can hold script on the origin the owner's other project sites share.

## Context

Today nothing publishes the docs site. `docs/scripts/build-book.py` builds it with mdBook wherever someone runs it, and CI's Docs job installs mdBook for the tests that build small sites.

[Decision 0051](archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md), never accepted, had chosen to build every site, previews included, with `main`'s script and settings, and to read a pull request's documents as data. It left open where a preview would be served, and what a browser would do with raw HTML that mdBook passes through.

A project site on GitHub Pages under the owner's address, `robtaylor.github.io/<repository>/`, shared one origin with every other project site of theirs there. Two were known that day: tortok's, built from its `gh-pages` branch, and claude-project-discipline's, deployed from Actions. A script in a page published on that origin could read those sites' local storage, could put any address on the origin in the address bar, and could register a service worker under its own folder.

Tortok published its docs with a preview for each pull request under `pr-preview/pr-N/` on its `gh-pages` branch. One script, `docs/scripts/publish-site.sh`, wrote the branch, and kept it as a single commit with no history. The pull request's own job built the site and ran that script, with leave to write to the repository.

This repository's ruleset "branches: only the owner, but for the agent's own" let only an admin create, update, delete or force-push a branch, but for the fix run's `claude/` branches, and the owner was the one admin. A workflow's token couldn't push `gh-pages` under it. Two accounts could write to the repository: the owner, and the machine account that opened the fix run's pull requests.

On 2026-12-15 the owner read Decision 0051 and the plan, and chose otherwise. In their words, with the spelling and capitals mended: "Exception for gh-pages sounds right. I think better if agent generated docs are generated, could make review easier. It wouldn't appear to external users as official documentation. Making agents unable to modify documentation generation isn't ideal, but I get the reasoning. Could we separate PR documentation deployment to gh-pages separate to the documentation generation, and use the deployment job from main?"

Later that day a review of the first design showed that leaving `gh-pages` out of the ruleset opened the branch to everything that could write to the repository. The session put three ways to the owner: leave it out all the same, as tortok had it; a second ruleset that let only the owner and a deploy key past; or publish from Actions with no branch. It recommended the third. The owner chose the first: "I think we should stick to 1 - we can trust the machine account enough, I think - as much as any contributor. I'd like to get to landing features."

## Decision

1. The site was to be served by GitHub Pages from the root of a branch named `gh-pages`, at `https://robtaylor.github.io/openantiquity/`, with `main`'s site at that root.
2. `gh-pages` was to be left out of the ruleset "branches: only the owner, but for the agent's own". GitHub then stopped no one who could write to the repository from changing the branch: the owner, the machine account, and any job that asked for `contents: write`. GitHub Apps installed on the repository weren't checked.
3. Tortok's `publish-site.sh` was to write the branch, brought over as it was. It kept the branch as one commit, pushed each publish with a lease on the commit it was built on, and tried again when the branch had moved.
4. One job of a workflow on pushes to `main` was to build `main`'s site with `main`'s script and publish it, as tortok's did.
5. Pull-request previews were to sit on the same branch under `pr-preview/pr-N/`, so on the main site's origin.
6. A pull request's preview was to be built by the pull request's own copy of the builder, so that a change to the script, `book.toml` or the stylesheet showed in that pull request's preview. The build was to run in a job that asked for no more than reading the repository and held no secret, and to save the site as an artifact of the run.
7. A separate job, taken from `main`, was to publish a preview. It was to run nothing from the pull request, and to read the built site as data.
8. A maintainer's pull request was to get a preview on each push that changed the docs. An agent's was to get one when a maintainer sent `/preview`, the go-ahead review the owner had agreed that day for CI and the app's preview, which pull request 95 held and `main` didn't yet. A fork's pull request was never to get one.
9. A preview could hold script. What was published was whatever the pull request's builder made. That followed from the owner's choice of the pull request's own builder. The reason they gave for that choice was that a preview wouldn't appear to people outside the project as its official documentation.
10. Diagrams were to come in a later change, which would bring tortok's step that rendered D2 diagrams into this repository's builder.

## Alternatives considered

- **Decision 0051's rule, `main`'s script builds every preview** — rejected because an agent's pull request couldn't then show a change to how the docs were built, and the owner wanted agents able to change the documentation's generation and have it reviewed in its preview.
- **A second ruleset for `gh-pages` that let only the owner and a deploy key past** — rejected because the owner judged the machine account as much to be trusted as any contributor and wanted to get to landing features. It hadn't been confirmed that a ruleset could let a deploy key past on a repository a person owned.
- **Publishing from Actions with no branch** — rejected for the owner's same reasons. GitHub would then have enforced who could deploy, but a deployment replaced the whole site, so every publish would have had to gather each open pull request's preview again, or previews would have been left to download.
- **An artifact to download in place of a published preview** — put to the owner as part of publishing from Actions, and rejected with it. A reviewer had to download and open it by hand, where the owner had asked for generated previews to make review easier.
- **A separate repository or domain for previews** — weighed by the session and not put to the owner, because it meant a second repository or domain to keep. A domain under `openantiquity.org` would also have put a preview's script same-site with the live app.
- **A new publishing script that guarded against a hostile site and kept the branch's history, with `main`'s build in a job that could only read** — the session's first design, dropped by the session for tortok's script and one job after the owner asked for the proven way. `main`'s site came from `main`'s script and documents. What a pull request's built site needed checking for was left to the work on previews.

## Consequences

- An agent could change how the docs were built and show the result in its pull request's preview.
- A preview ran whatever script its builder put in it, on the origin the owner's other project sites shared. Such a script could show any address on the origin, so an address alone didn't mark a page as a preview. The main docs' addresses were among them. What stood between an agent's pull request and a published preview was a maintainer's go-ahead, and the publishing job reading the artifact as data.
- The session's own reasons for thinking the origin's risk small were not the owner's: the other sites known there were documentation built with mdBook, which by the session's reading kept reading preferences in a browser and nothing else.
- `gh-pages` could be changed, force-pushed or deleted by anything with write access, and nothing watched it. It held only built pages. [Let GitHub limit who can publish the docs site](../../plans/let-github-limit-who-can-publish-the-docs-site.md) kept the ways to close that.
- The branch had no history. An earlier state of the site was to be built again from `main`, not found on the branch.
- The job that built a preview could only read as long as the pull request left its workflow alone.
- Publishing needed two settings made once by hand: `gh-pages` left out of the ruleset, and GitHub Pages turned on for the branch's root. The script made the branch.
- GitHub's documentation said a push with a workflow's own token started no Pages build. Tortok's branch had shown one start, once.
- For a preview, the build and the publishing were separate jobs with an artifact between them, where tortok's were one.

## Walk-back options

- **If a site on the shared origin starts to keep something worth stealing in a browser** — move the previews off the origin, or stop publishing them and attach the artifact.
- **If the branch is found changed by anything but the publishing job, or someone else gets write access** — take up the plan that lets GitHub limit who can publish.
- **If a push with the workflow's own token starts no Pages build** — publish from Actions, which that plan describes, or start the build through GitHub's API.
- **If agents' previews are abused** — build them with `main`'s script as Decision 0051 proposed, which needs no change to the publishing job.

## Links

- [Decision 0051 — The docs site is built by main's script and settings, and a pull request's documents are data](archive/0051-the-docs-site-is-built-by-main-s-script-and-settings-and-a-pull-request-s-documents-are-data.md) — superseded by this record
- [Plan: publish the docs site and a preview for each pull request](../../plans/publish-the-docs-site-and-a-preview-for-each-pull-request.md)
- [Plan: let GitHub limit who can publish the docs site](../../plans/let-github-limit-who-can-publish-the-docs-site.md) — the alternatives set aside, kept for later
