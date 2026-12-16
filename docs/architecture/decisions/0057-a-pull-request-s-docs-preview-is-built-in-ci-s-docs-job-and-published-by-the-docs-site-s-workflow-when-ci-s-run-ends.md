# Decision 0057 — A pull request's docs preview is built in CI's Docs job and published by the docs site's workflow when CI's run ends

**Status:** Proposed.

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

**TL;DR.** In the context of giving each pull request that changes the docs a preview of them, facing a build that runs the pull request's own code and a publish that needs a token able to write the `gh-pages` branch, we chose to build in CI's Docs job and to publish from a second job of `docs-site.yml` that `main` supplies and GitHub starts when CI's run ends, to achieve one copy of the rule for whose code runs and a publishing job that runs nothing from the pull request, accepting that a preview waits for the whole of CI's run.

## Context

Today a pull request gets no preview of its documents. CI's Docs job installs mdBook and runs the tests that build small sites, but doesn't build the docs themselves. `docs-site.yml` has one job, which publishes `main`'s site on a push to `main` or when started by hand, and nothing calls `publish-site.sh`'s `preview` or `remove`.

[Decision 0056](0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) had settled what a preview was: built by the pull request's own builder in a job that could only read, published under `pr-preview/pr-N/` by a job taken from `main` that read the built site as data, by itself for a maintainer's pull request and on a go-ahead for an agent's, never for a fork's. It left open how the publishing job was started and what it checked. This record settled those.

What was known on 2026-12-16:

- **CI's gate already held the rule for whose code ran.** A job of `ci.yml` ran for a pull request only when `gate` said so: at once when neither branch was under `claude/`, or when the owner had opened it and sent the event, and otherwise only for the owner's go-ahead review naming the head ([Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)). The repository's tests ran that rule against cases.
- **A pull request's copy of a workflow was what ran for it.** So a publishing job from `main` couldn't take CI's word that the gate had been applied. It had to decide for itself, from GitHub's own record.
- **GitHub's documentation gave `workflow_run` as the way from an unprivileged run to a privileged one.** Read that day: a workflow started by `workflow_run` ran at the default branch's last commit, could hold a write token when the earlier run couldn't, and started whatever the earlier run's conclusion. Its example fetched the earlier run's artifact with `actions/download-artifact`, given the run's id and a token, into the runner's temporary folder and not the checkout. The same pages said to treat such an artifact as untrusted data.
- **By the documentation, no setting had to change.** GitHub's default policy on events was said to block `pull_request_target` in a public repository, and the page named no other event. The repository's one policy of its own covered `preview.yml` alone. Whether a `workflow_run` run of `docs-site.yml` started had not been seen.
- **What a run's record held had been seen once.** On 2026-12-15 the `workflow_run` event for CI's run for a review carried the pull request's head commit, who started the run and who started that attempt.
- **A build was cheap and a wait wasn't.** Building the docs took one second on a laptop and made 153 files of 18.6 MB, 4.1 MB zipped. Of CI's last thirteen finished runs for pull requests, the three that skipped the suites, as a change to documents alone does, took 61 to 82 seconds, and the ten that ran them took 21 to 31 minutes.
- **`publish-site.sh` already swept up after closed pull requests.** Given their numbers in `PREVIEW_CLOSED`, any publish took their previews away in the same push. Tortok's workflow filled it in a step of the job, with one request for the hundred closed pull requests most recently updated.
- **The script staged a site with git.** It ran `git add` over the folder it was given. Tried that day with the script's own two lines: git applied a filter that a `.gitattributes` in the folder named, when git's settings defined one of that name, and it staged a folder that held a `.git` as a link to a repository and not as its files.
- **`docs-site.yml`'s job ran whenever the ref was `main`, and one run at a time for each ref.** GitHub's documentation gave a `workflow_run` run's ref as the default branch, whatever started the earlier run.
- **Pages had limits.** GitHub's documentation gave a soft limit of ten builds an hour for a site not built by a workflow of its own, and 1 GB for a published site. Each push to `gh-pages` started a build.

## Decision

1. CI's Docs job was to build the docs as its last step on a pull request or a review, with the pull request's own `build-book.py`, and to save `.book/html` as an artifact named `docs-site`, kept for a day. It was to build whether or not the pull request changed the docs, from the checkout the job already had: GitHub's merge with `main` for a pull request's run, and the head for a review's. The build's `--ref` was to be the head commit, which always fits what `--ref` accepts where a branch's name might not, and its title was to name the pull request.
2. `docs-site.yml` was to run on `workflow_run` too, when a run of CI completed, and to gain a second job, `preview`. The job was to act only for a CI run that a pull request or a review had started from a branch of this repository and whose record named a pull request. For a review's run it was to act only when the repository's owner had sent the review and started the attempt, as `preview.yml` did, so that a stranger's reviews started nothing that asked GitHub questions.
3. `preview` was to decide for itself whether the head might be published, from GitHub's record and nothing the pull request wrote. The pull request was the one the run's record named, and it counted only if GitHub listed it as the one open pull request into `main` whose head was the run's head commit. The record's own list could only say no. For a run a pull request started, its author, whoever started the run and whoever started that attempt all had to be maintainers. For a run a review started, a maintainer's go-ahead had to name the head. Both were the previews' rules, and the go-ahead was read by the same code.
4. Whether a pull request changed the docs was to be `main`'s rule over GitHub's list of its changed files: a file under `docs/` or `theme/`, `book.toml`, or a Markdown file at the repository's top. A list GitHub might have cut short counted as a change. A pull request that changed none got no preview, and one it had was taken away.
5. The artifact was to be fetched only after that decision, by `actions/download-artifact` at a pinned commit, into a folder of the runner's temporary space. Before publishing, `main`'s script was to check that it held regular files and folders alone, none with a name that began `.git`, within caps on their number and total size set well above the site's, with an `index.html` at its top. Nothing from it was to be run, put on the `PATH` or read as settings, by the job or by git. A run with no such artifact published nothing and failed nothing.
6. `publish-site.sh preview` was to publish it. No event of a pull request closing was to be used. Each publish, of `main`'s site or of a preview, was to pass in `PREVIEW_CLOSED` the numbers of the hundred closed pull requests most recently updated, asked of GitHub in a step of the job as tortok's workflow did.
7. One comment on the pull request, by `github-actions[bot]` and with a marker of its own, was to carry the preview's address and the head commit it was built for, and to say so when the preview was taken away. A fork's pull request got no preview and no comment.
8. `preview` was to hold `contents: write`, `actions: read`, `pull-requests: write` and `pages: read`, the last to read the site's address for its comment as tortok's workflow did, with no environment and no secret, and `publish` was to gain `pull-requests: read` for the list of closed pull requests. A `workflow_run` run's ref was `main` whatever started it, so two rules of `docs-site.yml` were to change with the trigger. `publish` was to run for a push or a run by hand alone, and no longer for any run whose ref was `main`. The rule that a newer run cancelled an older one was to move from the workflow to the `publish` job.

## Alternatives considered

- **A workflow of its own for the build, so a preview needn't wait for CI's suites** — rejected because it needed a second copy of CI's gate, the rule that decides whether an agent's code runs at all. A pull request of documents alone waited a minute or so either way.
- **Publishing from `preview.yml`, which `workflow_run` already started** — rejected because that workflow acted when CI's run was requested and every one of its jobs assumed so, and because the owner meant to lift the docs site into another repository by itself.
- **`pull_request_target`, for the publish or to take a preview away on close** — rejected because GitHub's default policy blocked it, so it needed a setting changed, and because it carried no run whose artifact to fetch.
- **The pull request's `closed` event, run from the pull request's own copy of the workflow** — rejected because the job that took a preview away would then have been the pull request's.
- **Listing the previews on the branch and asking GitHub about each pull request**, in place of the hundred most recently updated — rejected as new code where tortok's one request was proven. It would have missed none, where the request missed a preview only if more than a hundred closed pull requests were updated between two publishes.
- **Asking a builder what the site was built from**, which the plan had preferred to a new list of folders — rejected because the publishing job ran nothing from the pull request, and `main`'s builder answered by walking a tree, not by judging names. A list that took in too much cost a preview nobody needed.
- **Building only when the docs changed** — rejected because the rule would then have lived in two places that could disagree, the pull request's `ci.yml` and `main`'s job, and because a build took a second and checked the built pages' links on every pull request.
- **Publishing a preview for every pull request CI built**, with no rule for what changed the docs — rejected because it put a comment on every pull request and started a Pages build for each, against a soft limit of ten an hour.
- **Fetching the artifact through the API and unpacking it with the repository's own code** — rejected as more to write and test than the action GitHub's documentation showed for this, which `agent-fix.yml` already used within one run. A flaw in the action's unpacking would have let a build a maintainer had allowed write outside its folder, beside a token that could write `gh-pages` and the `claude/` branches. By the rulesets as read, those were branches the machine account could write already.
- **A comment on a fork's pull request saying why it had no preview** — rejected because it gave the publishing job a path for strangers' pull requests for the sake of a note.

## Consequences

- A preview appeared only when CI's whole run had ended: about a minute for documents alone, and 21 to 31 minutes when the suites ran. A pull request that changed the builder, its stylesheet or `book.toml` wasn't documents alone to CI, so the changes the owner most wanted to see in a preview waited for the suites.
- Every pull request's CI run built the docs, so the check of links in the built pages, which only a full build made, ran in CI for the first time.
- Every CI run started a run of `docs-site.yml`, as it started one of `preview.yml`, and most did nothing.
- A merged pull request's preview went with the push that merged it, if GitHub had marked it closed by the time the job asked, and otherwise with the next publish. One closed without merging stayed until the next push to `main` or the next preview. The comment didn't change when a preview went that way.
- The job that published a preview held a token that could write while it handled a pull request's artifact. What stood between them was the action's unpacking into a folder apart, and `main`'s check of what it unpacked.
- The publishing job's script imported the app previews' script for the rules they shared. Lifting the docs site into another repository took that file with it, or a copy of those rules.
- Nothing held two runs for one pull request in order. One that had decided for an earlier head could publish after a later head's run only by stalling for longer than CI took to run, about a minute, and the next push put it right.
- Each publish of a preview was a Pages build, counted against the soft limit of ten an hour.
- A pull request that changed the docs carried a second comment from `github-actions[bot]`, beside the app preview's.
- Not seen until it was built: that `workflow_run` started `docs-site.yml` with no change to the policy on events, what the record of a run a pull request started held and whether it named the pull request, and which artifacts GitHub listed for a run started again.

## Walk-back options

- **If GitHub refuses to start `docs-site.yml` on `workflow_run`** — ask the owner to allow the event for that workflow in the repository's policy, as was done for `preview.yml`.
- **If the record of a pull request's run doesn't name its pull request** — find it by the head commit alone, through GitHub's list of the pull requests a commit heads.
- **If the wait behind CI's suites gets in a reviewer's way** — move the build to a workflow of its own, with the gate's rule in one place that both read.
- **If previews of closed pull requests linger and it matters** — list the previews on the branch and ask about each, or take them away on the close event, which needs the policy changed.
- **If the action's unpacking is found to write outside its folder** — fetch the artifact through the API and unpack it with the repository's own checks.

## Links

- [Decision 0056 — The docs site is served from a gh-pages branch, and a pull request's own builder builds its preview for a job from main to publish](0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) — what a preview is, which this record builds on
- [Decision 0055 — A maintainer's go-ahead review naming the head starts a preview and CI, and the preview label is retired](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md) — the go-ahead and CI's gate
- [Plan: publish the docs site and a preview for each pull request](../../plans/publish-the-docs-site-and-a-preview-for-each-pull-request.md)
