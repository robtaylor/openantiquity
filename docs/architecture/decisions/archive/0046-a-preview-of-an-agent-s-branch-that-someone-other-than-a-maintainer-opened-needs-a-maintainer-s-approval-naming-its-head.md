# Decision 0046 — A preview of an agent's branch that someone other than a maintainer opened needs a maintainer's approval naming its head

**Status:** Superseded by Decision 0055 (2026-12-15).

**Current architecture:** [infra/README.md, "Previews"](../../../../infra/README.md#previews), under [Decision 0055](../0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md).

<!--
Status words and their meaning: see ../README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of previews that deploy a pull request's head when a maintainer adds the `preview` label, facing a machine account that would soon be a collaborator and could push to a branch under `claude/` at any moment, we chose to deploy such a pull request only when the last review a maintainer sent was an approval naming the head, to achieve that a push after the maintainer's approval is never deployed, accepting that a push made while the maintainer reads is still deployed when they approve from a page they haven't reloaded.

## Context

Before this decision the `preview` label deployed the head of any pull request, whatever its branch and author, when a maintainer added it. `infra/preview_pr.py plan` gave `wait` while a fix run that might write the branch hadn't finished, and that was the only check on which commit the maintainer had read.

A preview runs the pull request's code at a public address, with a copy of the whole live database and the previews' sign-in secrets ([Decision 0045](../0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md)). So the label was a maintainer's word that they had read the commit the comment named. The workflow couldn't check it, and a push between their reading and the label was deployed.

That gap was small while only two things could push to a branch under `claude/`: a maintainer, and a fix run, whose end can be seen. On 2026-12-10 the owner agreed that pull requests written by an AI should come from a GitHub account of their own, so that the owner could review them on GitHub, which lets nobody approve their own pull request. That account was to be a collaborator with write access, kept to branches under `claude/` by the repository's rulesets. A collaborator can push at any moment, and a maintainer's reviews are public, so whoever held the account could time a push for the seconds between an approval and the label.

Three things were known about GitHub when this was decided.

- A review is recorded against the pull request's head as it is when the review is sent, and not against the commit the page showed. On 2026-12-13 a review was sent on a test pull request from a page loaded before a push, 31 seconds after that push. GitHub recorded it against the newer commit, by its REST and GraphQL answers alike. The old page counted two commits and offered a "Refresh" button, and still listed the first commit's one file.
- A review keeps the commit it was sent against when later commits are pushed. Of 124 reviews read on 40 merged pull requests of a public repository on 2026-12-13, 47 named a commit other than the pull request's final head.
- A workflow started by a review runs in the pull request's own context, and the `preview` environment takes runs from `main` alone. So a review could not itself start a deploy.

The owner was the only maintainer, and no collaborator had been invited. A maintainer opened the pull request for each branch a fix run pushed, because the repository doesn't let a workflow open one.

## Decision

1. For a pull request whose head branch was under `claude/`, in any case, and whose author wasn't a maintainer, the label deployed the head only when the last review a maintainer had sent was an approval naming that commit. Otherwise `plan` gave a new answer, `review`, and the comment said that a maintainer approves the commit and then adds the label.
2. A plain comment was no verdict and was passed over, as was a draft nobody had sent. Any other review a maintainer sent later withdrew the approval, a dismissed approval among them. Of two maintainers' reviews sent in the same second, the one that wasn't an approval of the head counted as the later.
3. Any maintainer's approval served whichever maintainer added the label. A review by anyone else counted for nothing, for or against.
4. The label stayed the trigger, and still had to be added by a maintainer in a run a maintainer ran. The wait for a fix run was checked before any review was read.
5. A pull request a maintainer opened kept the label alone, since GitHub lets nobody approve their own. So did every branch outside `claude/`, which only the owner can push to.
6. Any doubt was a no: a list of reviews that failed or couldn't be read, a list that filled ten pages of a hundred, an approval naming no commit, or twenty reviewers who weren't maintainers since a maintainer's last review.
7. Reloading the page before approving was left to the maintainer. The owner's words on 2026-12-13: "Its on maintainers to refresh before approving."

## Alternatives considered

- **The label alone, as before** — rejected because a collaborator's push between the maintainer's reading and the label would be deployed, and the collaborator could choose the moment.
- **A comment that names the commit**, such as `preview 94ed0e0`, in place of the approval — not chosen. It is stricter, because the maintainer copies the commit they read and a stale page can't change it. It needed a workflow on a new event, `issue_comment`, and a new habit. The owner preferred the approval and the label they already used.
- **Only the approval of the maintainer who added the label** — not chosen. With one maintainer it is the same rule. With more, a second maintainer's objection would have counted for nothing against the first's label.
- **A deploy started by the review itself** — rejected because the `preview` environment refuses a run in the pull request's context, and loosening that would hand the previews' tokens to a branch's own copy of the workflow.
- **The approval for every pull request from a branch under `claude/`** — rejected because a maintainer can't approve the pull requests they open themselves, which were all of the fix run's that day.

## Consequences

- A push after a maintainer's approval gets no preview until a maintainer approves the new head.
- A push that lands while a maintainer reads is deployed if they approve from the old page, because GitHub records the approval against the newer commit. GitHub's "Refresh" button and the previews' comment are what warn them.
- An approval here says that a maintainer read the commit and that it may run on a preview. It doesn't say the work should land. A maintainer who finds a fault on the preview sends a review that asks for changes.
- A pull request a maintainer opened from a branch under `claude/` still deploys on the label alone, so a collaborator's push to such a branch is deployed as before. This was accepted while no collaborator existed, and it was a reason not to invite one until an AI's pull requests were opened by the machine account.
- Twenty accounts that aren't maintainers can stop a preview by each sending a review that approves or asks for changes after the maintainer's approval. A collaborator can do it alone by dismissing that approval. Nothing is deployed by it, and the maintainer's next approval starts the count again.
- One account can stop a pull request's previews for good by sending it a thousand reviews of any kind, because the list is read from its start and no further than ten pages. Nothing is deployed by it. The way out is to close the pull request and have the account that opened it open another from the same branch. One a maintainer opens deploys on the label alone.
- A labelled run for such a pull request reads up to ten pages of reviews and asks GitHub about up to twenty reviewers.
- A fix run's wait and this rule can both stand between a label and a preview. The comment for the wait says so.
- The rule was tested against a stand-in for GitHub. It had not been seen on GitHub when this was written, because the owner had opened every pull request from a branch under `claude/`.

## Walk-back options

- **If a maintainer approves a commit they didn't read, from a stale page** — move to the comment that names the commit. `approved` in `infra/preview_pr.py` is the one place that reads reviews.
- **If someone fills a pull request with reviews** — read the reviews newest first, and stop at the first a maintainer sent.
- **If there is more than one maintainer and one's approval shouldn't serve another's label** — count only the reviews of whoever added the label.
- **If an approval must mean that the work should land** — the comment that names the commit keeps the two apart.
- **If the fix run opens its pull requests as the machine account** — nothing changes here: those pull requests then fall under this rule as they are.

## Links

- [Decision 0045](../0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — what a preview is and what it holds
- [`../../../plans/issue-agent.md`](../../../plans/issue-agent.md) — the fix run, and the follow-up this decision answers
- [`../../../plans/pull-request-previews.md`](../../../plans/pull-request-previews.md) — how the previews' workflow was built
