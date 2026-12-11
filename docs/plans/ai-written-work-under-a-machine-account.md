# Plan — AI-written work under a machine account: the owner reviews it in GitHub before it lands

**Status:** Active. The owner agreed the direction on 2026-12-10 and made the account that evening. WS0 and WS1 were done the same night: the gates' change is on `main` as `607d51b`, and the outsider's tests were run. The account has no access yet. Choice 5 is answered and done. Choice 6 was answered on 2026-12-11: WS4 is built before the account is given any.

## Goal

Pull requests an AI wrote come from a GitHub account of their own, so the owner can approve them or ask for changes. That covers the pull requests Claude Code sessions open and the ones that follow the issue agent's fix run. GitHub doesn't let a pull request's author approve it, and until now every one of these was opened under the owner's account.

No decision record covers this yet. One is written with the issue agent's, once the numbers of the drafts in pull request 37 are settled.

## Prerequisites

- The owner makes the account. A session can't make one or hold its password.
- [The issue agent's plan](issue-agent.md), whose fix run and previews this changes.

## Where things stand (2026-12-10)

- The owner said that day that a separate account for the system to use would let them do real code reviews in GitHub, and agreed it should serve both the sessions and the issue agent.
- The owner made the account that evening, `robtaylor-openantiquity-agent`, with two-factor sign-in and a profile that says it is a machine account and whose. It has no access to the repository. They gave the address its commits carry, which answers choice 4.
- WS0: done. With the owner's word, the account opened pull request 70 from a fork and issue 71, and tried three labels. Each came out as intended, and both were closed.
- WS1: done, on `main` as `607d51b` through pull request 69. Its review found more than the plan had: see "What was checked" and choices 5 and 6. The owner's own run of `template-check.yml` by hand ran its job under the new condition.
- Choice 5: the owner chose to remove the runs, and the nineteen that could do harm were deleted that night. The runbook, under "What can only be checked on the real platform", lists them and what is left.
- Choice 6: on 2026-12-11 the owner chose to build WS4 first, in the words "we should only build the last review by a maintainer".
- WS2 to WS5: not started.

## What was checked

Read on 2026-12-10, in GitHub's documentation and in the repository's settings.

- **A pull request's author can't approve it.** Pull request 65, the fix run's first, was opened by hand under the owner's account, as every session's pull request is.
- **GitHub's terms allow one free machine account** beside a personal one, set up by a person who answers for it and used only for automated tasks.
- **A repository owned by a personal account has two levels, the owner and collaborators.** A collaborator pushes, manages labels, merges pull requests and submits reviews that count. The page names no way for any other account to label.
- **The rulesets keep a collaborator to branches under `claude/`.** Only the admin role creates, updates or deletes a branch outside `claude/**/*`, updates `main`, or makes a tag.
- **The gates count write access.** `MAY_LOOK` in `infra/agent_issue.py` and `MAY_DEPLOY` in `infra/preview_pr.py` are both `admin` and `write`. A collaborator's `agent:fix`, `agent:look` or `preview` label would pass as a maintainer's.
- **A fine-grained token doesn't reach this.** GitHub lists contributing to a repository as its collaborator among what fine-grained tokens can't do, and says only a classic token writes to a public repository its owner doesn't own. So the account's token is a classic one, which reaches every repository the account can. The account is given this repository alone.
- **Who makes an event decides whether CI runs.** An event made with a workflow's own token starts no run, except that a pull request opened or pushed to that way gets its runs in a state that waits for approval. The fix run's second push on 2026-12-10 showed that. An event made with a personal token or an app's token runs at once.
- **Anyone with write access can start a workflow by hand, and run any run again.** GitHub's page on re-runs says a re-run uses the commit and the ref of the first run, for 30 days, and that a job run again alone uses the other jobs' outputs from the attempt before. `deploy.yml` asked only that the ref be `main`. The jobs after `decide` in `preview.yml` asked nothing about a later attempt. Read on 2026-12-10, in the evening, with the next two.
- **A collaborator can edit and delete anyone's comments and an issue's text**, by GitHub's page on a personal repository's permission levels. They can also cancel a run and approve a fork's waiting CI.
- **`gh` keeps one active account for the whole Mac.** A plain `gh auth login` as the account made it the active one, and every `gh` and every `git push` over https on the Mac acted as it until the owner switched back. A second config folder doesn't keep two sign-ins apart: gh 2.106.0 keeps every folder's tokens in the same keychain entries (`internal/config/config.go`). `gh auth token --user` gives one stored account's token by name.
- **CI holds little.** `ci.yml` runs on `pull_request` with `contents: read`. The repository has no secret outside its three environments, and each environment names the branches that may use it.

## Workstreams

### WS0 — The account, and the outsider's tests

**Status:** Done on 2026-12-10.

The owner makes the account, turns on two-factor sign-in, and says in its profile that it is a machine account and whose. It is given no access yet. The owner signs `gh` in as it on their Mac beside their own sign-in, which stays the active one. A session names the account for one command with `gh auth token --user`, and never switches the active account, which every other `gh` on the Mac reads.

While it has no access it is the account without write access that two open exit criteria need. A session drives it through three things: a pull request from a fork, an issue through a form with a comment, and an attempt to add a label.

**Exit criteria:**

- The fork's pull request gets no preview, and its CI waits for approval. Seen on pull request 70: the previews' run skipped every job, nothing was deployed, and CI stopped at `action_required`. It got no comment either. This plan had expected one that asks for a maintainer, which is what a branch of the repository gets. A fork's pull request is skipped by the first job's condition.
- The issue's form label starts only runs that skip every job. Seen on issue 71: the form's `bug` label went on in the account's name and started a look run and a fix run, and each skipped every job. The account's comment started no run. The issue was opened through GraphQL's `createIssue` with `issueTemplate`, which adds a form's label as the web page does. The REST interface drops a label from an account without access.
- GitHub refuses the label, or offers no way to add one. Seen: `agent:look` and `agent:fix` on the issue and `preview` on the pull request were each answered 403 by the REST interface, and `agent:fix` was answered `FORBIDDEN` by GraphQL.

The fork `robtaylor-openantiquity-agent/openantiquity` is left in place, with the test's branch.

### WS1 — A maintainer is the owner

**Status:** Done but for the two exit criteria that need the invitation. It landed on `main` on 2026-12-10 as `607d51b`, through pull request 69.

Both gates and the previews' rule count the admin role alone, so the machine account's label does what a stranger's would. Tests first. The docs that say "someone with write access" change with it.

A label isn't all a collaborator has. They can start a workflow by hand and run any run again. So a job that is given an environment says in its `if` who may start that attempt: `deploy.yml` and `agent-lockdown-check.yml` run for the owner alone, `template-check.yml` by the clock or for the owner, and the jobs after `decide` in `preview.yml` go on for a later attempt only when the owner started it. A test holds every job with an environment to that.

**Exit criteria:**

- With a collaborator's answer from GitHub, the look run's and the fix run's gate say no, and the previews give `ask`. Met in the tests.
- The owner can still start an owner-only job. Seen on 2026-12-10: the owner's run of `template-check.yml` by hand ran its job.
- After WS2, the account's own `agent:fix` label on a test issue starts nothing, on GitHub.
- After WS2, a run of `deploy.yml` the account starts by hand skips its job, on GitHub.

### WS2 — The sessions work as the account

**Status:** Not started.

Before the invitation: WS1 is on `main`, the runs made before it are dealt with (choice 5, done on 2026-12-10), and the owner has answered choice 6. The runbook's sentence that only a maintainer or an agent's run can push under `claude/` stops being true that day, and changes with it.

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

**Status:** Not started. The owner chose on 2026-12-11 to build it before the invitation.

A preview of an AI-written branch deploys the commit the owner's approving review names, in place of whatever the head is when a label is read. A push after the review changes the head, so nothing is built until the owner reviews the new commit.

The rule as put to the owner, who has not yet confirmed its details:

- It applies to a pull request from a branch under `claude/` that a maintainer didn't open. `plan` gives `deploy` only when the maintainer's latest review that approves or asks for changes is an approval, hasn't been dismissed, and names the head commit. A plain comment builds nothing.
- The `preview` label still starts the run. GitHub runs a review's event in the pull request's own context, which the `preview` environment refuses. The owner approves and then adds the label.
- A maintainer's own branches build as now.

To settle first, on GitHub: that a review submitted from a page opened before a push names the commit the page showed, and not the newer one. If it names the newer one, a review closes no more than the label does.

It leans on WS3. GitHub doesn't let an author approve their own pull request, and the fix run opens its pull requests under the owner's login until WS3. Those keep the label, and the gap, until the fix run opens them as the account.

**Exit criteria:**

- A review submitted from a page opened before a push names the older commit. Seen on GitHub.
- A push after the approval gets no preview until the owner approves the new head.
- The label on an account's pull request with no approval of its head deploys nothing, and the comment says what is missing.

### WS5 — The record

**Status:** Not started.

A decision record, the issue agent's area doc and runbook, and the plan's line that says no personal token is made.

## Choices for the owner

1. **CI when the fix run's pull request opens.** Opened with the account's token, the pull request's CI runs at once, on code nobody has read. CI has a read-only token and no secret, but it has the open network, which the agent's sandbox doesn't. Recommended: keep CI waiting for the owner on a fix run's pull request, by a rule in `ci.yml` or an environment that needs the owner's approval. The other answer is to let it run, as a fork's does after its first.
2. **Whether sessions keep the owner's sign-in.** With both sign-ins on the Mac, the rule that a session lands only after an approval is a rule the session follows, and nothing in GitHub enforces it. Recommended: keep both for now, and say so. The stricter answer gives sessions the account's sign-in alone, and the owner merges and deploys.
3. **A token or an app for the fix run.** The account's classic token in Actions lasts until it expires and reaches all the account can. An app of the owner's own gives the fix run a token that lasts an hour and can do one thing, but its pull requests would come from a second identity. Recommended: the account's token, kept to one job, since one identity for all AI-written work is what was agreed.
4. **Who a session's commits are by.** Recommended: the account, with the `Co-developed-by` line, so the owner's name is on what the owner wrote. Answered on 2026-12-10: the owner gave the address the account's commits carry, a project alias of their own.
5. **The runs made before WS1.** Such a run keeps the workflow file of its day, and anyone with write access can run it again for 30 days. An old `deploy.yml` run would have put its commit live and run its release command against the live database. Answered on 2026-12-10: remove the runs. Nineteen were deleted that night, as the owner: all seven `deploy.yml` runs, the seven `template-check.yml` runs and the one `agent-lockdown-check.yml` run on `main`, and the four `agent-look.yml` runs from before commit `d77357b`. Each of the others was read for what a re-run could do. The agent's other runs refuse a later attempt or skipped every job. A run from a branch is refused its environment when run again, seen on the owner's re-run of a template check from a branch. The previews' 45 older runs on `pull_request_target` stay until 2027-01-09. One of them could put back on a preview a commit a maintainer had deployed there, and no other. Deleting them too is open to the owner.
6. **A push between the owner's reading and the label.** The `preview` label deploys the head as it is when the label is read. Today only a maintainer or an agent's run can push under `claude/`, and the label waits while a fix run may still write. A collaborator can push at any moment, so a commit the owner hasn't read could be deployed to a preview, which holds a day-old copy of the live data. Answered on 2026-12-11: WS4 is built before the invitation.

## Risks

- **A standing credential.** Today nothing long-lived can write to the repository but the owner's own sign-in. The account's token can push under `claude/`, label and open pull requests until it expires. WS1 is what keeps a label of its from counting.
- **A collaborator's review counts.** The account can't approve its own pull requests, but it can approve the owner's. Nothing here relies on a review of the owner's work.
- **A collaborator can change what the agent reads.** It can edit an issue's text and anyone's comments before the owner's label, where a stranger can edit only their own. The owner reads the issue before adding a label, as the runbook already asks.
- **A collaborator can cancel runs,** a deploy part-way included, and approve a fork's waiting CI, which holds no secret.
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
