# Plan — AI-written work under a machine account: the owner reviews it in GitHub before it lands

**Status:** Active. The owner agreed the direction on 2026-12-10 and made the account that evening. WS0 and WS1 were done the same night: the gates' change is on `main` as `607d51b`, and the outsider's tests were run. Choice 5 is answered and done. Choice 6 was answered on 2026-12-11: WS4 is built before the account is given any access. The account has been a collaborator since 2026-12-14. A test on 2026-12-13 showed that a review doesn't name the commit its page showed, so WS4's rule closes less than it was meant to. The owner chose that rule the same day, and it is on `main` as `3c60d96`. Pull request 75, which the account opened, showed it on GitHub on 2026-12-14. The owner approved WS3 on 2026-12-15, which answers choices 1 and 3. It is on `main` since that day as `c55b27b`. The owner made the account's token the same day, and a fix run on issue 88 opened pull request 89 as the account. On 2026-12-15 the owner also agreed to replace approve-then-label with a `/preview` review (WS6). It is on `main` since that night as `945c891`. A `/preview` review ran on GitHub once that night, on the owner's own pull request 98, and none has been sent on an agent's pull request. It would have made a session's pull request wait for a go-ahead on every push, and the owner answered choice 7 the same day: sessions keep opening their pull requests as the owner, so WS2 ends at the invitation. Two of WS1's exit criteria and three of WS6's are still to see on GitHub, and WS5, the record, is still to do.

## Goal

Pull requests the issue agent's fix run opens come from a GitHub account of their own, so the owner can approve them or ask for changes. GitHub doesn't let a pull request's author approve it, and until the account existed every one was opened under the owner's account. The plan first covered the pull requests Claude Code sessions open as well. The owner dropped that half on 2026-12-15 (choice 7): a session's pull request stays the owner's.

Two parts have records: the previews' rule, in Decision 0055, which replaced Decision 0046 on 2026-12-15, and the fix run's pull request, in Decision 0050. No record yet covers the account itself and how sessions use it. WS5 writes it.

## Prerequisites

- The owner makes the account. A session can't make one or hold its password.
- [The issue agent's plan](issue-agent.md), whose fix run and previews this changes.

## Where things stand (2026-12-18)

- On 2026-12-10 the owner said that a separate account for the system to use would let them do real code reviews in GitHub, and agreed it should serve both the sessions and the issue agent.
- The owner made the account that evening, `robtaylor-openantiquity-agent`, with two-factor sign-in and a profile that says it is a machine account and whose. It had no access to the repository until 2026-12-14. They gave the address its commits carry, which answers choice 4.
- WS0: done. With the owner's word, the account opened pull request 70 from a fork and issue 71, and tried three labels. Each came out as intended, and both were closed.
- WS1: on `main` as `607d51b` through pull request 69, and done but for two exit criteria that need an act as the account. Its review found more than the plan had: see "What was checked" and choices 5 and 6. The owner's own run of `template-check.yml` by hand ran its job under the new condition.
- Choice 5: the owner chose to remove the runs, and the nineteen that could do harm were deleted that night. The runbook, under "What can only be checked on the real platform", lists them and what is left.
- Choice 6: on 2026-12-11 the owner chose to build WS4 first, in the words "we should only build the last review by a maintainer". On 2026-12-13 they chose its rule, and it landed that day.
- The invitation: on 2026-12-14 the owner had the account invited as a collaborator, in the words "yes, please do!". They had asked whether it should be a maintainer. It isn't one: a repository a person owns gives another account write access and nothing more, and the gates and the previews' rule count the admin role alone.
- WS4: done. Pull request 75 showed its rule on GitHub on 2026-12-14.
- WS3: approved on 2026-12-15, in the words "yes, build the fix run opening its own pull request". Two fix runs on issue 27 had left the owner a link to open the pull request by hand, and they asked for a title that says what the change does and a description that links the issue and says what was done. It was built that day and is on `main` as `c55b27b`, through pull request 79, with its reasons in [Decision 0050](../architecture/decisions/0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md). The owner agreed the same day to an environment of its own for the token, `agent-pr`. It was created that day and takes runs from `main` alone. The owner made the token that afternoon and stored it there as `AGENT_PR_TOKEN`, good for 90 days. The fix run on issue 88 then opened pull request 89 as the account, and CI and the previews both waited on it for the owner's approval. Left: CI starting on the owner's go-ahead. Pull request 89 never had one, and was closed unmerged on 2026-12-18. On 2026-12-15 the owner added the label to it with no approval, and the previews gave `review` and built nothing, as WS4's rule says.
- The token's date: the expiry reminder is on `main` since 2026-12-15 as `e0e6e68`. `infra/credentials.toml` gives `AGENT_PR_TOKEN` the date 2027-03-15, and a check each morning keeps an issue open from 21 days before it.
- WS6: agreed on 2026-12-15, and on `main` since that night. A maintainer's review whose first line is `/preview` takes the place of approve-then-label, and the label is deleted. Seen on GitHub that night on the owner's own pull request 98. Its first three exit criteria are open, since no go-ahead has been sent on an agent's pull request. [The previews' plan](pull-request-previews.md), WS8, follows the same work.
- Choice 7: answered on 2026-12-15. Sessions keep opening their pull requests as the owner.
- WS2 ends at the invitation, by choice 7. WS5: not started.
- Waiting on the owner: a go-ahead on the next fix run's pull request, and their word for the two checks of WS1 that need an act as the account.
- This plan reached `main` on 2026-12-18. Until then it was kept on a branch, as pull request 68, while its workstreams landed.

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
- **A review names the head as it is when the review is sent, not the commit its page showed.** Seen on pull request 70 on 2026-12-13. The owner's Chrome had the pull request's changes open at its first commit. The account pushed a second. The page then counted two commits and offered a "Refresh" button, and still showed the first commit's one file. A comment-only review sent from it 31 seconds after the push was recorded with the second commit, by both of GitHub's interfaces.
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

**Status:** Done but for two exit criteria. They waited for the invitation, which was made on 2026-12-14, and each now needs an act as the account, with the owner's word. Neither had been tried by 2026-12-18. It landed on `main` on 2026-12-10 as `607d51b`, through pull request 69.

Both gates and the previews' rule count the admin role alone, so the machine account's label does what a stranger's would. Tests first. The docs that say "someone with write access" change with it.

A label isn't all a collaborator has. They can start a workflow by hand and run any run again. So a job that is given an environment says in its `if` who may start that attempt: `deploy.yml` and `agent-lockdown-check.yml` run for the owner alone, `template-check.yml` by the clock or for the owner, and the jobs after `decide` in `preview.yml` go on for a later attempt only when the owner started it. A test holds every job with an environment to that.

**Exit criteria:**

- With a collaborator's answer from GitHub, the look run's and the fix run's gate say no, and the previews give `ask`. Met in the tests.
- The owner can still start an owner-only job. Seen on 2026-12-10: the owner's run of `template-check.yml` by hand ran its job.
- Now that the account is a collaborator, its own `agent:fix` label on a test issue starts nothing, on GitHub.
- Now that the account is a collaborator, a run of `deploy.yml` it starts by hand skips its job, on GitHub.

### WS2 — The sessions work as the account

**Status:** Closed. The invitation was made on 2026-12-14. The rest was dropped on 2026-12-15 (choice 7): sessions keep pushing, opening and landing with the owner's sign-in.

Before the invitation: WS1 was on `main`, the runs made before it were dealt with (choice 5, done on 2026-12-10), and the owner had answered choice 6. The runbook's sentence that only a maintainer or an agent's run can push under `claude/` stopped being true on the day of the invitation, and changed with it.

The owner had the account invited as a collaborator on 2026-12-14: a session sent the invitation with the owner's sign-in and accepted it with the account's.

What was planned beyond it, and dropped: a session pushing its branch under `claude/`, opening its pull request and committing as the account, and landing only what the owner's approving review named. Under WS6 such a pull request would be an agent's, and would wait for a go-ahead on every push. A session's work still lands on the owner's word in the session. The owner reviews it on GitHub with comments, since an author can't approve their own pull request.

### WS3 — The fix run opens its pull request as the account

**Status:** Built, and on `main` since 2026-12-15 as `c55b27b`, through pull request 79 ([Decision 0050](../architecture/decisions/0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md)). Seen on GitHub on 2026-12-15: the fix run for issue 88 passed every job and opened pull request 89, authored by `robtaylor-openantiquity-agent`, from `claude/issue-88`. On it CI's `gate` passed and every other job was skipped, and the previews wrote their comment and built nothing. Not yet seen: CI starting on the owner's go-ahead, which WS6 changes from an approval and the label to a `/preview` review or an approval. The runbook's section "The machine account's token" says how the owner makes and stores the token.

A job of its own, after the one that checks the agent's work and pushes it, opens the pull request, with a token of the account's kept in an environment of its own, `agent-pr`. That job runs `main`'s scripts on a fresh runner and runs nothing the agent wrote. The agent's job is in a different environment, and its sandbox still holds no GitHub credential. The agent's report gives the pull request's title. Its description links the issue and quotes the agent's account of the work, as the comment on the issue does. The comment links the open pull request. CI on such a pull request waits for the owner's approving review, as choice 1 says.

With no token set, a fix run does what it did before: it leaves the branch and a link for a maintainer to open the pull request. So the change landed before the owner made the token.

**Exit criteria:**

- A fix run on a test issue leaves a pull request authored by the account, which the owner can approve. Met on 2026-12-15: pull request 89, from the fix run on issue 88.
- That pull request's CI runs once the owner's approving review names its head, and not before. The rule is tested as a table of events (`test_ci_workflow.py`). Seen on pull request 89: nothing ran before an approval. Still to see: the run an approval starts. WS6 adds the `/preview` review as a second way to start it.
- A test pins which job may read the token, and that the session's job can't. Met: `test_agent_fix_workflow.py` holds that the token is named once in the file, in the `open` job's one step, and that the `fix` job names no GitHub secret.
- The token's expiry is in the runbook, with how to replace it. The runbook says how to make and replace it. Met: `infra/credentials.toml` gives the token made on 2026-12-15 the date 2027-03-15, 90 days on by the owner's word. The expiry reminder, on `main` as `e0e6e68`, keeps an issue open from 21 days before it.

### WS4 — An approval names the commit

**Status:** Done. On `main` since 2026-12-13 as `3c60d96`, through pull request 74, and seen on GitHub on 2026-12-14, on pull request 75. The owner chose on 2026-12-11 to build it before the invitation, and chose the rule on 2026-12-13. WS6 replaces its label step and widens what counts as the go-ahead.

A preview of an AI-written branch deploys the commit the owner's approving review names, in place of whatever the head is when a label is read. A push after the review changes the head, so nothing is built until the owner reviews the new commit.

The rule, as the owner chose it on 2026-12-13 ([Decision 0046](../architecture/decisions/archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md)). Their words: "1) sounds good. Its on maintainers to refresh before approving."

- It applies to a pull request from a branch under `claude/` that a maintainer didn't open. `plan` gives `deploy` only when the last review a maintainer sent, plain comments aside, is an approval that names the head commit. A dismissed approval, or a later review that asks for changes, withdraws it. Otherwise `plan` gives `review`, and the comment says to approve that commit and then add the label.
- Any maintainer's approval serves, and a review by anyone else counts for nothing. A list of reviews that can't be read, or fills ten pages, approves nothing. These details were the session's, not the owner's.
- The `preview` label still starts the run. GitHub runs a review's event in the pull request's own context, which the `preview` environment refuses. The owner approves and then adds the label.
- A maintainer's own branches build as now.

What the rule closes, after the test of 2026-12-13 ("What was checked"): a push between the owner's approval and the label. That is the gap an agent could aim for, since an approval is public the moment it is sent. What it leaves open: a push that arrives while the owner is reading, when the owner then approves from the page as it stood. GitHub records that approval against the pushed commit. Nobody outside can see when the owner is reading, and a push that misses is in the diff the owner reads next.

Closing that too needs the go-ahead to name the commit in the owner's own words: a comment such as `preview 94ed0e0`, built only when it is the head. The owner chose the rule as it stands, with reloading before approving left to the maintainer. Decision 0046 keeps the comment as its walk-back.

An approval under this rule says the commit may run on a preview. It doesn't say the work should land. On 2026-12-15 the owner found that the wrong meaning for an approval, which is one of WS6's two reasons.

What was checked when it was built: the script's tests against a stand-in for GitHub, with thirty-five deliberate faults each caught by a test; and, read from GitHub, that a review keeps the commit it was sent against after later pushes, and that the list of reviews comes a hundred to a page. Pull request 75 then showed the rule itself on GitHub, as the exit criteria say.

It leans on WS3. GitHub doesn't let an author approve their own pull request, and the fix run opens its pull requests under the owner's login until WS3. Those keep the label, and the gap, until the fix run opens them as the account.

**Exit criteria:**

- A review submitted from a page opened before a push names the older commit. Not so: it names the newer one, seen on pull request 70 on 2026-12-13.
- A push after the approval gets no preview until the owner approves the new head. Seen on pull request 75 on 2026-12-14: the push gave `review`, the owner's label gave `review` with the words "it approves another commit", and the label deployed the new head once the owner had approved it.
- The label on an account's pull request with no approval of its head deploys nothing, and the comment says what is missing. Seen on pull request 75 the same day.

Both needed a pull request the account opened from a branch under `claude/`. GitHub refused the account one between two of the repository's branches while it had no access, with `must be a collaborator`, so the owner had it invited first. The session pushed a throwaway branch as the owner, the account opened pull request 75 from it, and the owner's sign-in added the labels and sent the reviews. It was closed without landing and the branch deleted.

Pull request 75 showed more than the criteria ask. The account's own label on a head the owner had approved deployed nothing and read no review. An approval the owner then dismissed gave `review`. A review kept the commit it named after a push, and kept the time it was sent when its summary was edited and when it was dismissed. A pull request that changes no file outside the docs gets no preview and never reaches the rule, so the branch carried one line of text under `infra/`.

Not seen: a collaborator dismissing the owner's approval, and who GitHub lists a draft review to. The runbook keeps both in its list.

### WS5 — The record

**Status:** Not started. Decisions 0050 and 0055 record the fix run's pull request and the go-ahead. What is left is the account itself and WS1's rule that a maintainer is the owner: Decision 0059, accepted on 2026-12-18, says no record covers that rule yet.

A decision record, the issue agent's area doc and runbook, and the plan's line that says no personal token is made.

### WS6 — A `/preview` review in place of approve-then-label

**Status:** Built. On `main` since 2026-12-15 as `945c891`, through pull request 95 ([Decision 0055](../architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md), which replaces Decision 0046). The `preview` label was deleted from the repository the same night. The review path ran on GitHub once that night, on the owner's own pull request 98: a `/preview` review started CI's run for it, in which the gate alone ran, and the previews' run kept the preview that already served the head. No go-ahead has been sent on an agent's pull request, and no maintainer has pushed to a branch under `claude/` since, so the first three exit criteria are open. Checked on 2026-12-18: pull request 89 had no review, and no push since 2026-12-15. It was closed unmerged that evening. [`infra/README.md`](../../infra/README.md), "What can only be checked on the real platform", says what was seen and what is still to see.

On 2026-12-15 the owner tried the label on pull request 89 and raised two things. The label looked like an unneeded step once they had reviewed. And a maintainer who approves to get a preview, then finds a fault in it, has approved work that shouldn't land. They agreed this rule the same day, in the words "that preview plan sounds right":

- **The go-ahead** is a review a maintainer sends that names the head commit: either an approval, or a review of kind "Comment" whose first line is `/preview`. It starts CI and the preview, with no label. It is a review and not a plain comment because GitHub records a review against a commit.
- **An approval goes back to meaning that the work should land.**
- **A maintainer's own pushes need no go-ahead,** on any branch, `claude/` included. The owner asked for that.
- **A push by anyone else waits for a go-ahead that names the new head,** on an agent's pull request and on a maintainer's alike.
- **The `preview` label is retired.**
- **CI follows the same rule.** Before WS6, CI ran at once on an agent's push to a pull request the owner opened from a `claude/` branch. It now waits there, as the preview does. This was the session's choice, told to the owner the same day.

It leaves open what WS4 left open. A review names the head as it is when sent, so a push that arrives while the owner is reading is covered by a review sent from the old page. Reloading first is still the maintainer's part.

**Exit criteria:**

- A `/preview` review on an agent's pull request starts CI and a preview of the commit it names, with no label, on GitHub.
- A push after it gets neither until a go-ahead names the new head.
- A maintainer's own push to a branch under `claude/` gets both by itself.
- The `preview` label no longer exists, and nothing reads one. Done on 2026-12-15: the label was deleted once the change was on `main`, and neither `preview.yml` nor `infra/preview_pr.py` names a pull request's label.

## Choices for the owner

1. **CI when the fix run's pull request opens.** Opened with the account's token, the pull request's CI runs at once, on code nobody has read. CI has a read-only token and no secret, but it has the open network, which the agent's sandbox doesn't. Recommended: keep CI waiting for the owner on a fix run's pull request, by a rule in `ci.yml` or an environment that needs the owner's approval. The other answer is to let it run, as a fork's does after its first. Answered on 2026-12-15: the owner approved the build with CI waiting for them. It is to be a rule in `ci.yml`: on a pull request from a branch under `claude/` that someone other than the owner opened, the jobs run when the owner's approving review names the head.
2. **Whether sessions keep the owner's sign-in.** With both sign-ins on the Mac, the rule that a session lands only after an approval is a rule the session follows, and nothing in GitHub enforces it. Recommended: keep both for now, and say so. The stricter answer gives sessions the account's sign-in alone, and the owner merges and deploys. Settled by choice 7 on 2026-12-15: sessions keep the owner's sign-in and use no other.
3. **A token or an app for the fix run.** The account's classic token in Actions lasts until it expires and reaches all the account can. An app of the owner's own gives the fix run a token that lasts an hour and can do one thing, but its pull requests would come from a second identity. Recommended: the account's token, kept to one job, since one identity for all AI-written work is what was agreed. Answered on 2026-12-15: the account's token, in one job. The owner agreed to keep it in an environment of its own, `agent-pr`, and not in `agent` as this plan first said, so that the job that runs the agent can't be handed it.
4. **Who a session's commits are by.** Recommended: the account, with the `Co-developed-by` line, so the owner's name is on what the owner wrote. Answered on 2026-12-10: the owner gave the address the account's commits carry, a project alias of their own. Since choice 7 a session's commits stay the owner's, with the `Co-developed-by` line.
5. **The runs made before WS1.** Such a run keeps the workflow file of its day, and anyone with write access can run it again for 30 days. An old `deploy.yml` run would have put its commit live and run its release command against the live database. Answered on 2026-12-10: remove the runs. Nineteen were deleted that night, as the owner: all seven `deploy.yml` runs, the seven `template-check.yml` runs and the one `agent-lockdown-check.yml` run on `main`, and the four `agent-look.yml` runs from before commit `d77357b`. Each of the others was read for what a re-run could do. The agent's other runs refuse a later attempt or skipped every job. A run from a branch is refused its environment when run again, seen on the owner's re-run of a template check from a branch. The previews' 45 older runs on `pull_request_target` stay until 2027-01-09. One of them could put back on a preview a commit a maintainer had deployed there, and no other. Deleting them too is open to the owner.
6. **A push between the owner's reading and the label.** The `preview` label deploys the head as it is when the label is read. Today only a maintainer or an agent's run can push under `claude/`, and the label waits while a fix run may still write. A collaborator can push at any moment, so a commit the owner hasn't read could be deployed to a preview, which holds a day-old copy of the live data. Answered on 2026-12-11: WS4 is built before the invitation. It was built on 2026-12-13.
7. **What starts CI and a preview on a session's pull request.** Under WS6 a pull request the account opens is an agent's. So once sessions open theirs as the account (WS2), none gets CI or a preview until the owner sends `/preview`, and each later push waits for another. Today a session's pull request is the owner's and gets both at once, which is how a session finds what its local runs miss before the owner is asked to look. There are three answers. Accept the wait: nothing an AI wrote runs unread, at the cost of a go-ahead for each push. Or have a session open the pull request as the account and push with the owner's sign-in, and let the rule count a maintainer's push whoever opened the pull request: the owner can then approve it, CI and previews run as now, and a maintainer's push on top of an agent's commits runs those too. Or leave sessions opening their pull requests as the owner, and drop that half of WS2. The session recommended the second. Answered on 2026-12-15: the third, in the owner's words "i think 3 is fine from my perspective". The session agreed. It keeps one identity for a session's work and widens no rule. What it gives up is the owner's approval on GitHub of a session's pull request, where a review with comments still works.

## Risks

- **A standing credential.** Today nothing long-lived can write to the repository but the owner's own sign-in. The account's token can push under `claude/`, label and open pull requests until it expires. WS1 is what keeps a label of its from counting. The token made on 2026-12-15 expires on 2027-03-15. The owner agreed on 2026-12-15 to leave a `gh-pages` branch out of the branch ruleset for the docs site. It was made that night, so the token can update that branch too. A pull request from that branch would pass CI's gate, which waits only for a branch under `claude/`: [Let GitHub limit who can publish the docs site](let-github-limit-who-can-publish-the-docs-site.md) has that among what an unguarded branch leaves open.
- **A collaborator's review counts.** The account can't approve its own pull requests, but it can approve the owner's. Nothing here relies on a review of the owner's work.
- **A collaborator can change what the agent reads.** It can edit an issue's text and anyone's comments before the owner's label, where a stranger can edit only their own. The owner reads the issue before adding a label, as the runbook already asks.
- **A collaborator can cancel runs,** a deploy part-way included, and approve a fork's waiting CI, which holds no secret.
- **Upkeep.** An address, two-factor sign-in and a token that expires.

## Phase exit criteria

When all of these are true, this plan closes:

- [x] The account authors the fix run's pull requests. Seen on pull request 89.
- [ ] No label of the account's starts a run or a preview. Held by the tests. WS1's two checks on GitHub are open.
- [ ] A `/preview` review is the go-ahead for CI and a preview, and the `preview` label is gone. The label has been gone since 2026-12-15. WS6's first three exit criteria are open.
- [ ] The decision is recorded and the area docs describe what is built.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [`issue-agent.md`](issue-agent.md): the fix run, the previews' rule, and the follow-up WS4 takes up.
- [`../architecture/issue-agent.md`](../architecture/issue-agent.md): the gates and the jobs as they are.
- [`../../infra/README.md`](../../infra/README.md): the runbook for the label, the previews and the key.
