# Plan — AI-written work under a machine account: the owner reviews it in GitHub before it lands

**Status:** Proposed. The owner agreed the direction on 2026-12-10. Nothing is built, and the account isn't made.

## Goal

Pull requests an AI wrote come from a GitHub account of their own, so the owner can approve them or ask for changes. That covers the pull requests Claude Code sessions open and the ones that follow the issue agent's fix run. GitHub doesn't let a pull request's author approve it, and until now every one of these was opened under the owner's account.

No decision record covers this yet. One is written with the issue agent's, once the numbers of the drafts in pull request 37 are settled.

## Prerequisites

- The owner makes the account. A session can't make one or hold its password.
- [The issue agent's plan](issue-agent.md), whose fix run and previews this changes.

## Where things stand (2026-12-10)

- The owner said that day that a separate account for the system to use would let them do real code reviews in GitHub, and agreed it should serve both the sessions and the issue agent.
- WS0 to WS5: not started.

## What was checked

Read on 2026-12-10, in GitHub's documentation and in the repository's settings.

- **A pull request's author can't approve it.** Pull request 65, the fix run's first, was opened by hand under the owner's account, as every session's pull request is.
- **GitHub's terms allow one free machine account** beside a personal one, set up by a person who answers for it and used only for automated tasks.
- **A repository owned by a personal account has two levels, the owner and collaborators.** A collaborator pushes, manages labels, merges pull requests and submits reviews that count. The page names no way for any other account to label.
- **The rulesets keep a collaborator to branches under `claude/`.** Only the admin role creates, updates or deletes a branch outside `claude/**/*`, updates `main`, or makes a tag.
- **The gates count write access.** `MAY_LOOK` in `infra/agent_issue.py` and `MAY_DEPLOY` in `infra/preview_pr.py` are both `admin` and `write`. A collaborator's `agent:fix`, `agent:look` or `preview` label would pass as a maintainer's.
- **A fine-grained token doesn't reach this.** GitHub lists contributing to a repository as its collaborator among what fine-grained tokens can't do, and says only a classic token writes to a public repository its owner doesn't own. So the account's token is a classic one, which reaches every repository the account can. The account is given this repository alone.
- **Who makes an event decides whether CI runs.** An event made with a workflow's own token starts no run, except that a pull request opened or pushed to that way gets its runs in a state that waits for approval. The fix run's second push on 2026-12-10 showed that. An event made with a personal token or an app's token runs at once.
- **CI holds little.** `ci.yml` runs on `pull_request` with `contents: read`. The repository has no secret outside its three environments, and each environment names the branches that may use it.

## Workstreams

### WS0 — The account, and the outsider's tests

**Status:** Not started. The owner's to do.

The owner makes the account, turns on two-factor sign-in, and says in its profile that it is a machine account and whose. It is given no access yet. The owner signs `gh` in as it on their Mac, in a config folder of its own, so a session can act as it without touching the owner's own sign-in.

While it has no access it is the account without write access that two open exit criteria need. A session drives it through three things: a pull request from a fork, an issue through a form with a comment, and an attempt to add a label.

**Exit criteria:**

- The fork's pull request gets no preview and a comment that asks for a maintainer, and its CI waits for approval.
- The issue's form label starts only runs that skip every job.
- GitHub refuses the label, or offers no way to add one.

### WS1 — A maintainer is the owner

**Status:** Not started. It lands before the account is invited.

Both gates and the previews' rule count the admin role alone, so the machine account's label does what a stranger's would. Tests first. The docs that say "someone with write access" change with it.

**Exit criteria:**

- With a collaborator's answer from GitHub, the look run's and the fix run's gate say no, and the previews give `ask`.
- After WS2, the account's own `agent:fix` label on a test issue starts nothing, on GitHub.

### WS2 — The sessions work as the account

**Status:** Not started.

The owner invites the account as a collaborator. A session pushes its branch under `claude/`, opens the pull request as the account, and commits as the account with the `Co-developed-by` line. A preview of such a branch waits for the owner's label, as an agent's branch does today. The owner's own sign-in stays on the Mac for what only the owner may do: landing on `main`, settings and deploys.

Landing changes. A session lands a pull request only when the owner's approving review names its head commit. It rebases, waits for CI and fast-forwards `main` as now.

**Exit criteria:**

- A session's pull request is authored by the account, and the owner approves it in GitHub.
- A session refuses to land a pull request whose head has no approving review of the owner's.
- `CLAUDE.md` and the runbook say how a session pushes, opens and lands.

### WS3 — The fix run opens its pull request as the account

**Status:** Not started.

The job that already checks the agent's work and pushes it opens the pull request, with a token of the account's kept in the `agent` environment. That job runs `main`'s scripts on a fresh runner and runs nothing the agent wrote. The agent's sandbox still holds no GitHub credential. The comment on the issue links the open pull request.

**Exit criteria:**

- A fix run on a test issue leaves a pull request authored by the account, which the owner can approve.
- A test pins which job may read the token, and that the session's job can't.
- The token's expiry is in the runbook, with how to replace it.

### WS4 — An approval names the commit

**Status:** Not started. It takes up the follow-up in the issue agent's plan, "A preview of the commit a maintainer read".

A preview of an AI-written branch deploys the commit the owner's approving review names, in place of whatever the head is when a label is read.

**Exit criteria:**

- A push after the approval gets no preview until the owner approves the new head.

### WS5 — The record

**Status:** Not started.

A decision record, the issue agent's area doc and runbook, and the plan's line that says no personal token is made.

## Choices for the owner

1. **CI when the fix run's pull request opens.** Opened with the account's token, the pull request's CI runs at once, on code nobody has read. CI has a read-only token and no secret, but it has the open network, which the agent's sandbox doesn't. Recommended: keep CI waiting for the owner on a fix run's pull request, by a rule in `ci.yml` or an environment that needs the owner's approval. The other answer is to let it run, as a fork's does after its first.
2. **Whether sessions keep the owner's sign-in.** With both sign-ins on the Mac, the rule that a session lands only after an approval is a rule the session follows, and nothing in GitHub enforces it. Recommended: keep both for now, and say so. The stricter answer gives sessions the account's sign-in alone, and the owner merges and deploys.
3. **A token or an app for the fix run.** The account's classic token in Actions lasts until it expires and reaches all the account can. An app of the owner's own gives the fix run a token that lasts an hour and can do one thing, but its pull requests would come from a second identity. Recommended: the account's token, kept to one job, since one identity for all AI-written work is what was agreed.
4. **Who a session's commits are by.** Recommended: the account, with the `Co-developed-by` line, so the owner's name is on what the owner wrote.

## Risks

- **A standing credential.** Today nothing long-lived can write to the repository but the owner's own sign-in. The account's token can push under `claude/`, label and open pull requests until it expires. WS1 is what keeps a label of its from counting.
- **A collaborator's review counts.** The account can't approve its own pull requests, but it can approve the owner's. Nothing here relies on a review of the owner's work.
- **Upkeep.** An address, two-factor sign-in and a token that expires.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] The account authors every AI-written pull request, from sessions and from the fix run.
- [ ] No label of the account's starts a run or a preview.
- [ ] A session lands only what the owner approved in GitHub.
- [ ] The decision is recorded and the area docs describe what is built.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [`issue-agent.md`](issue-agent.md): the fix run, the previews' rule, and the follow-up WS4 takes up.
- [`../architecture/issue-agent.md`](../architecture/issue-agent.md): the gates and the jobs as they are.
- [`../../infra/README.md`](../../infra/README.md): the runbook for the label, the previews and the key.
