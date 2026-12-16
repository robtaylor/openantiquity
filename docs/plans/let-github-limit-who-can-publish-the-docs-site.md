# Plan — Let GitHub limit who can publish the docs site: only the owner and a job from `main` can change what the site serves

**Status:** Deferred. The owner chose on 2026-12-15 to publish from a `gh-pages` branch that the branch ruleset leaves alone, and to pick this up later.

## Goal

GitHub refuses a change to the docs site, or to a pull request's preview of it, from anything but the owner and the publishing job taken from `main`. [Publish the docs site and a preview for each pull request](publish-the-docs-site-and-a-preview-for-each-pull-request.md) relies instead on who is trusted to write to the repository. This plan keeps the ways to close that gap that were weighed on 2026-12-15, what was read from GitHub and what wasn't confirmed, so the work can start from there.

## Prerequisites

- The docs site is published from a `gh-pages` branch, as the plan above describes.
- The owner's word to take this up. Nothing here is scheduled.

## Where things stand (2026-12-15)

- The owner chose the unguarded branch, as their tortok repository has it. Their reasons: the machine account can be trusted "as much as any contributor", and they want to get to landing features.
- Nothing in this plan is built, and WS1's questions are open.

## What an unguarded branch leaves open

The ruleset "branches: only the owner, but for the agent's own" (`28887231`) lets only an admin create, update, delete or force-push a branch, and leaves out `refs/heads/claude/**/*` and, since 2026-12-15, `refs/heads/gh-pages`. So GitHub applies none of those rules to that branch. The owner is an admin and passes the ruleset either way, so leaving the branch out adds the machine account and any job that can write.

Read from GitHub's settings and from `main`'s workflows on 2026-12-15:

- Two accounts can write to the repository. The owner is an admin, and the machine account, `robtaylor-openantiquity-agent`, has write access. Either can push to `gh-pages`, force-push it or delete it, with a token or signed in.
- A workflow's token can only read unless a job asks for more. One job on `main` asks for `contents: write`, in `agent-fix.yml`. Its script pushes to `claude/issue-N` alone. Since 2026-12-15 the `publish` job of `docs-site.yml` asks for it too, to push `gh-pages`.

Not checked: which GitHub Apps are installed on the repository, and what they may write.

Not confirmed: whether a workflow file in a pull request from a branch of this repository can ask for `contents: write` for itself and push to `gh-pages`. On the `pull_request` event GitHub runs the pull request's own copy of a workflow, so it is expected to. Whoever pushed the branch would also need leave to change workflow files. That is expected, not read. WS1 settles both.

What a bad write gets: the site at `robtaylor.github.io/openantiquity/` serves whatever the branch holds. That address shares one browser origin with the owner's other project sites. The plan for the site says what a script published there can reach, under "Where the site is served, and why that comes first".

The branch grows with every publish unless its history is squashed. Each publish adds the files that changed, the 12.6 MB search index among them, and each preview adds a site of about 18 MB.

A pull request from `gh-pages` would pass CI's gate. CI waits for the owner only on a pull request with a branch under `claude/`, because that was the one place the agent could push (`.github/workflows/ci.yml`). The machine account can push `gh-pages` now, so a pull request it opened from that branch would run CI's jobs at once, on code nobody had read. Those jobs hold a token that can only read and no secret, and they have the open network. A preview would still wait for a maintainer's go-ahead. Read from `ci.yml` on 2026-12-16, and not tried.

Nothing watches the branch for a write by anything but the publishing job. A cheap watch is for that job to compare the branch's tip with the commit it last pushed.

## The ways to close it that were weighed

### A ruleset for `gh-pages` with a deploy key

A second ruleset covers `gh-pages` and lets only the owner and one deploy key past it. The key is a secret of an environment that only `main`'s workflows can use, and the publishing job pushes with it. Previews stay plain folders on the branch.

- The owner makes the key. From memory, not read that day: a deploy key doesn't expire, and one with write access can push wherever no ruleset stops it, which today includes the `claude/` branches.
- Not confirmed: that a ruleset can let a deploy key past on a repository that a person owns. An organisation's may differ. GitHub's API lists `DeployKey` among the kinds of actor a ruleset can let past. The two documentation pages on rulesets that were tried on 2026-12-15 weren't found.

### Publish from Actions, with no branch

The repository's Pages source becomes GitHub Actions. A job uploads the built site as an artifact and `actions/deploy-pages` deploys it. A deployment goes through the `github-pages` environment, which can be limited to `main`. There is then no branch to write, no key, no change to the ruleset and no history.

Read from GitHub's documentation, its REST reference and `actions/deploy-pages` on 2026-12-15:

- Not confirmed: what limit, if any, GitHub puts on the `github-pages` environment it makes. Its documentation recommends a rule so that only the default branch can deploy.
- A deployment takes one artifact. The pages read don't say in so many words that it replaces everything published before, and they document no way to change one folder of a site. When the owner last tried previews this way, they found a deployment could only replace the whole site.
- `actions/deploy-pages`' `action.yml` has a `preview` input for a pull request's preview. Its description says the feature is in alpha and not available to the public. GitHub's own example skips the deploy step on a pull request.
- A repository has one Pages site, served at `<owner>.github.io/<repository>`, and its source is set for that repository alone. A deployment is made for one repository, with an artifact of that repository.
- With Actions as the source, a `CNAME` file doesn't set a custom domain.

The owner's account already has a site of each kind under one address: tortok's is built from its `gh-pages` branch and claude-project-discipline's is deployed from Actions. So a deployment here replaces what is under `/openantiquity/` and nothing of another repository's.

Because a deployment replaces the whole site, as the owner found, previews take one of two shapes.

**Hosted previews, gathered on every publish.** The publishing job rebuilds the whole site each time: `main`'s docs at the root, and a folder for each open pull request, fetched from that pull request's build artifact.

- Every run has to look at every open pull request and decide which may have a preview, not only the one that changed.
- A preview lasts as long as its artifact, and drops out at the next publish after that.
- Every push of docs to any pull request deploys everything again, about 18 MB for each preview.
- One artifact that can't be used mustn't stop the rest.
- It is new machinery, where publishing to the branch stays close to tortok's workflow.
- A closed pull request's preview goes at the next publish, with no job to remove it.

**Previews to download.** Only `main`'s site is published. Each pull request's built docs are an artifact of its CI run, to download and open. No pull request's page is then served on the shared origin at all. It is the smallest first cut, and hosted previews can follow.

### Set aside, and not looked into

- The session set aside a domain of the project's own, such as one under `openantiquity.org`, for anything that holds previews. A script there would be same-site with the live app, which matters for its cookies. The owner wasn't asked.
- A GitHub App as the actor a ruleset lets past, in place of a deploy key, wasn't looked into. From memory, its tokens last an hour. The owner would make and install it.
- A host that gives each deployment an address of its own, and so an origin of its own for each preview, wasn't looked into. It would need an account and a credential that the owner would make.

## When to pick this up

- Someone else gets write access, or the machine account's access changes.
- The site or a preview is found changed by anything but the publishing job. Nothing watches for that today.
- GitHub makes previews of pull requests on Pages available to everyone.
- The docs move to an address of the project's own.

## Workstreams

### WS1 — Settle what wasn't confirmed

**Status:** Not started.

Answer each question from GitHub's documentation, or by trying it on a scratch repository:

- Can a ruleset on a person's repository let a deploy key past?
- Can a workflow in a pull request from a branch of the repository ask for `contents: write` and push to a branch that no ruleset covers? Can the machine account's token push a change to a workflow file?
- How long does a run's artifact last at most, and how large may a Pages site be? Ninety days and 1 GB are from memory.
- What limit does GitHub put on the `github-pages` environment when it makes it, and does a limit to `main` hold for every event that can start the publishing workflow?
- Which GitHub Apps are installed on the repository, and can any write to a branch?
- Does a deploy key expire, and can a ruleset let a GitHub App past in place of one?

**Exit criteria:**

- Each question has an answer with its source, written here or in a spike.

### WS2 — Choose

**Status:** Not started.

With WS1's answers, choose between the ruleset with a deploy key, publishing from Actions with gathered previews, and publishing from Actions with previews to download. The place to start is publishing from Actions with previews to download: GitHub then enforces who can deploy, every part is a documented feature, and no pull request's page is served on the shared origin. That was the session's recommendation on 2026-12-15, and the owner's own experience of previews from Actions weighs against the gathered kind.

**Deliverables:**

- A decision record that supersedes the docs site's decision on where it is published.

**Exit criteria:**

- The owner has accepted the decision.

### WS3 — Build it

**Status:** Not started.

Documents first, then the workflow and its tests, then the settings on GitHub, each of which the owner approves.

**Exit criteria:**

- A publish tried from a pull request's job is refused by GitHub, and that is seen on GitHub.
- `main`'s site still publishes, and each pull request's preview, hosted or to download, still works.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] GitHub refuses a change to the site from anything but the owner and the publishing job taken from `main`.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [Publish the docs site and a preview for each pull request](publish-the-docs-site-and-a-preview-for-each-pull-request.md) — the plan this hardens
- [Decision 0056](../architecture/decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) — the choice of the unguarded branch, and the alternatives it rejected
- [Layout and conventions](../architecture/layout-and-conventions.md#the-docs-as-a-site) — how the site is built today
