# Decision 0055 — A maintainer's go-ahead review naming the head starts a preview and CI, and the preview label is retired

**Status:** Accepted (2026-12-15).

**Current architecture:** [infra/README.md, "Previews"](../../../infra/README.md#previews) and [Testing, "CI"](../testing.md#ci).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of pull requests an agent writes, facing a preview that took a maintainer's approval of the head and then the `preview` label, we chose one review as the go-ahead, an approval or an unedited comment whose first line is `/preview`, naming the head, delivered to the previews' workflow through CI's run for it and read from GitHub's state rather than from the event, to achieve one step and an approval that means "good to merge" again, accepting a workflow that wakes on every CI run, a maintainer's own pushes and reopenings deploying whatever is under them, and a release run that anyone's review of a closed pull request starts.

## Context

Before this decision an agent's pull request got CI and a preview only after a maintainer approved its head in a review and then added the `preview` label ([Decision 0046](archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md), [Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md)). `infra/preview_pr.py plan` gave `ask`, `review` or `wait` for a pull request it wouldn't deploy, read the fix workflow's unfinished runs on a label, and `preview.yml` took the label off after each labelled run. A maintainer's own pull request from a branch under `claude/` deployed on the label alone, and every branch outside `claude/` deployed on its own when its author and pusher were maintainers.

On 2026-12-15 the owner found the label an unneeded second step. They also found the meaning of the approval wrong: a maintainer approved a commit before seeing it run, so the approval said "may run on a preview" and not "good to merge". They agreed a replacement that day, and turned down one variant of it: "I'd prefer if maintainer PRs don't require /preview comment".

Four things about GitHub shaped how a review could reach the previews.

- A workflow run on `pull_request_review` has the ref `refs/pull/N/merge`. The `preview` environment takes runs from `main` alone, so such a run could never hold the tokens. `pull_request_target`, which runs `main`'s copy, has no review type.
- GitHub's documentation said a `workflow_run` run uses the default branch's workflow file and commit, and has secrets even when the run that triggered it had none. It said `requested` doesn't fire on a re-run, and that `workflow_run` chains at most three deep. None of this had been seen on a run here.
- CI already ran on `pull_request_review: submitted`, so every review started a CI run.
- In a `workflow_run` event the list `pull_requests` can be empty, as for a fork, or name a pull request the run doesn't belong to, and a fork's author chooses its branch's name. Only the head commit was GitHub's own fact about the run.

Three more things shaped what a run for a review read.

- Runs for one pull request shared a concurrency group, and GitHub kept one run waiting and replaced it with any newer one. A run for a go-ahead could wait up to the length of a deploy behind a running run, about 75 minutes at most, and any review sent meanwhile replaced it. So a run couldn't take the review that started it to be the newest one: it had to read GitHub's state and act on it, whichever event started it.
- The REST list of reviews gave a review's body as it was when read, not as it was sent, and someone with write access might be able to edit another person's review summary. GraphQL gave a review's `lastEditedAt`, null for one never edited. Two answers read from this repository on 2026-12-15 showed both shapes.
- The repository had an Actions policy, "Previews may run on pull_request_target", that covered `.github/workflows/preview.yml` and allowed it the event `pull_request_target` alone. GitHub's documentation called such a list an allow-list, so a `workflow_run` run needed it widened, though no run here had shown that. Widening it was the owner's to approve.

## Decision

1. A go-ahead was a review a maintainer sent that named the pull request's head commit and was either an approval or a review of kind "Comment" whose body's first line was `/preview`. A review and not a plain comment, because GitHub records a review against a commit. A command counted only when GraphQL said its review had never been edited: `lastEditedAt` present and null, for the review whose `databaseId` was the REST entry's `id`. The review's `node_id` was checked against a strict pattern and passed as a GraphQL variable, never in the query. Only a maintainer's command was asked about. An approval needed no such check, since its state couldn't be edited into being.
2. On opened, reopened and synchronize, `plan` gave `deploy` when the sender, whoever ran the run and the author were all maintainers, on any branch, `claude/` included. Anything else gave `review`: nothing was built, and the comment said a maintainer's `/preview` review or approval starts it, after reloading the page. Closing, a pull request gone from `main`, a stale run and documents alone kept their rules.
3. `preview.yml` gained a second trigger, `workflow_run` on the workflow named CI with `types: [requested]`, and acted only when `github.event.workflow_run.event` was `pull_request_review` and both `github.event.workflow_run.actor.login` and `github.event.workflow_run.triggering_actor.login` were the repository's owner. The first was whoever sent the review. The second was whoever started the attempt, and differed only on a re-run of CI, which GitHub's documentation said `requested` didn't fire for. The two only ever said no: a review by anyone else ran no job and joined no pull request's group, and `plan` still asked GitHub about every review before it deployed. `plan --action=review` trusted only `workflow_run.head_sha`, as a key.
4. A review's run followed the same order as a push's, with the go-ahead in place of who was behind the event. It read the pull request once, by the number the run's group named. A pull request GitHub said was closed or off `main` was released. Otherwise, through `GET /repos/{repo}/commits/{sha}/pulls`, the commit had to be the head of exactly one open pull request of this repository into `main`, and that one, or the run did nothing. A stale head did nothing, and documents alone were released. Then it gave `deploy` when any review on the pull request was a maintainer's go-ahead naming the head, whatever was sent after it. The go-ahead-shaped reviews of the head were tried newest first, and after twenty people who weren't maintainers the answer was no. With none, it gave `review` when the newest review, alone in its second, was a maintainer's unedited go-ahead naming another commit, and the comment said to reload and send it again. Anything else gave `none` and wrote nothing. A draft nobody had sent was passed over. A review that couldn't be read, and a list that failed or filled ten pages of a hundred, were a no.
5. Since any maintainer's go-ahead naming the head deployed, every later review of that head would have built again. So on a run's first attempt `same-build` let a review's run through the comparison a push's took, and a review also kept a slot that already served the head, with the comment giving the preview's address as a deploy's did. A later attempt of a review's run, which only the owner could take past `decide`, always built: with the label gone, that was how the owner built a commit again. A push's run at the served head still built.
6. Both events shared one concurrency group per pull request, named by its number. A review's run took the number from `workflow_run.pull_requests[0].number`, for the group alone. CI's runs for anything but the owner's review, and a review's run with no number, had a group of their own.
7. CI's gate kept deciding from the event alone. On `pull_request`, a pull request with a branch under `claude/` ran CI only when the owner was its author and the event's sender. On `pull_request_review`, it ran for such a pull request whoever its author was, when the owner sent the review, it named the head, and it was an approval or a review of kind "Comment" whose body started `/preview`. A test tied the gate's `/preview` to the script's.
8. The `preview` label was retired. `plan` lost `ask` and `wait`, the script lost `unlabel` and its read of the fix workflow's runs, and the workflow lost its label conditions and its step that took the label off. An approval went back to meaning "good to merge".

## Alternatives considered

- **Approve, then add the label, as before** — rejected because the owner found the label an unneeded second step, and approving before seeing the preview the wrong meaning for "approve".
- **A plain comment, `/preview`, in place of a review** — rejected because a comment names no commit. GitHub records a review against the head when it is sent, so a review says which commit the maintainer let through.
- **`/preview` required on a maintainer's own pull request from a `claude/` branch** — turned down by the owner: "I'd prefer if maintainer PRs don't require /preview comment". A maintainer's own push deploys on any branch.
- **A run on `pull_request_review` that deploys** — rejected because its ref is `refs/pull/N/merge`, which the `preview` environment refuses, and loosening the environment would hand the tokens to a branch's own copy of the workflow.
- **A run that acted on anyone's review** — rejected. With the state deciding, a stranger's review would have taken a waiting run's place in a pull request's group, released a closed pull request's slot again, and built an approved commit again whenever its preview had failed. The owner had agreed that only a maintainer's review started anything, and said so when they read that.
- **The newest review sent by anyone, as the go-ahead** — rejected. GitHub replaces a waiting run with a newer one, so a later review by anyone, for up to the length of a deploy, cancelled the go-ahead: its own run never read the list, and the later review's run found something else newest.
- **The last review a maintainer sent, as the go-ahead** — rejected because the maintainer's own later comment, a line comment on the change, cancelled it.
- **Trusting the body the REST list gives** — rejected because it is the body as it is now, which someone other than the maintainer may have written.
- **The pull request named by the `workflow_run` event** — rejected because the list can be empty or name a pull request the run doesn't belong to. The script trusts the head commit alone, as a key.

## Consequences

- GitHub's documentation described an Actions policy's list of events as an allow-list, and said a run on an event outside it failed with an error. The policy "Previews may run on pull_request_target" listed that one event for `preview.yml`. So the review path couldn't run until `workflow_run` was added, and each CI run would have left a failed run of the previews' workflow. Widening the policy was the owner's to approve, and they were asked that day.
- One review started both CI and the preview of the commit it named. An approval went back to meaning "good to merge", and a maintainer who wanted a preview first sent `/preview`.
- A maintainer's own pull request never needed `/preview`. A maintainer who pushed on top of agent commits they hadn't read deployed those too. Opening or reopening a pull request was itself a maintainer's go-ahead for whatever the head then was, an agent's commits included: a push while it was closed started no run, and the reopening deployed that head.
- A push by anyone but a maintainer always waited for a go-ahead naming the new head, a fix run's push and the machine account's included. A fix run's later push was handled by that rule, and an earlier run for an older head was stopped by `stale`, so the wait for unfinished fix runs went.
- A go-ahead stood until the head moved: the owner's review after it started a run that deployed the same head again, and kept the preview when the slot already served it. The owner built a commit again by re-running a go-ahead's run for it.
- When the slot didn't serve the head, because a deploy had failed or the preview no longer answered, each later review of the owner's built the head again. The commit built was always one a maintainer's go-ahead named.
- The workflow could name only the repository's owner, as CI's gate did, where `plan` took anyone with the admin role. Another admin's go-ahead started nothing, and in a repository an organisation owned no review would have.
- Go-ahead-shaped reviews of the head from twenty accounts that weren't maintainers, newer than the maintainer's or sent in its second, hid it. Nothing was deployed by them, and a maintainer's newer go-ahead was found first.
- A pull request with a thousand reviews had no go-ahead at all: the script read ten pages of a hundred, as it had before this decision, and took a full list as a no. One account could send that many, each starting a CI run and a previews run, and the way out was to block it and open a new pull request.
- The owner's review of a closed pull request started a run that released its slot again. It was a release of a pull request GitHub said was closed, and when no slot was held it did only the sweep every release did. Their review of a pull request that changed only documents released too, as a push did.
- An edited `/preview` was no go-ahead, and a failed or odd GraphQL answer was a no. A command cost one GraphQL call, and only a maintainer's.
- Every CI run started a run of the previews' workflow, and every job of one for anything but the owner's review was skipped.
- Anyone could review a public pull request, but only the owner's review started a run in that pull request's group, where it could replace a run that waited. Since a run read the state, the newer run did what the replaced one would have, unless the replaced one was a pull request event that only its own run could act on, such as a maintainer's push, whose preview was then lost until the next push or go-ahead. A wrong number from the event could do the same to another pull request's waiting run.
- CI was looser than the script: a body that started `/PREVIEW` or `/previews` ran CI and gave no preview, and CI didn't ask whether a review was edited.
- None of the new path had been seen on GitHub when this was written: that `requested` fires for CI's run for a review and carries the head commit and the number, that the event's `workflow_run.actor.login` and `workflow_run.triggering_actor.login` both name whoever sent the review, that the `preview` environment admits a `workflow_run` run, that a pull request's author can send a review of kind "Comment" on their own pull request, that an edit by an account other than the author sets `lastEditedAt`, and whether a collaborator with write access can edit another person's review summary at all.

## Walk-back options

- **If `requested` doesn't fire for a review's run, or carries no number** — move to `completed`, or to a comment command on `issue_comment`, whose run also uses `main`'s copy.
- **If `workflow_run.actor.login` or `workflow_run.triggering_actor.login` isn't whoever sent the review** — the owner's review runs no job. Give every review's run a group of its own, let `plan` say who sent the newest review from GitHub's list, and make the claim itself refuse a second slot for one pull request.
- **If the policy can't be widened for `workflow_run`** — move to a comment command on `issue_comment` with a policy of its own, or keep approve-then-label.
- **If a maintainer's own pushes deploy unread agent commits** — require `/preview` on a maintainer's pull request from a branch under `claude/`, the variant the owner turned down.

## Links

- [Decision 0046](archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md) — the approve-then-label rule this supersedes
- [Decision 0045](0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — what a preview is and what it holds
- [Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md) — CI's gate on an agent's pull request, which this changes
- [Decision 0054](0054-a-push-that-changes-only-documents-since-the-commit-a-preview-serves-keeps-that-preview.md) — a push of documents alone keeps the preview
