# Handoff — The issue agent and the GitHub flows (the flow to change before it runs again, and what waits on the owner)

**Created:** 2026-12-18
**Working tree:** clean
**Branch:** main

<!--
Reminder: a handoff is ephemeral. At resolution, every load-bearing piece
below migrates into a docs/architecture/ (area doc, decision, spike) or
docs/plans/ home, and this file is then `git rm`'d in the same commit as the migration.

See docs/handoff-discipline.md for the migration table.
-->

## Goal & next-up

**Goal of this session:** The thread began on 2026-12-06 with the owner's request that an agent look at the repository's bugs and enhancements. By 2026-12-18 it had built the issue agent, the machine account its pull requests come from, the `/preview` go-ahead, the docs site with its previews and diagrams, and the rule that a plan is kept true as work lands. The last day switched on the problem report's email route, moved the site's contact address, landed the machine account's plan and Decision 0059, and cleared the agent's old work so the flow could be run from the start. Fix runs on issues 88 and 27 then opened pull requests 115 and 116. Neither had been simplified or reviewed, and the one for issue 27, an enhancement, had no plan agreed first. The owner had both closed, to change the flow before it runs again.

**Next session should pick up:** [The issue agent's plan](../plans/issue-agent.md), WS5. The owner approved its design on 2026-12-19, as pull request 117. Decisions 0060 and 0061 are accepted. The spike that is WS5's step 1 was resolved on 2026-12-20, with the first real runs' costs in it. Step 2, the session's tools and prompt, step 3, what the run says of the two skills, and step 4, a plan PR first for a feature, were built on 2026-12-19. The first part of step 5, the check's scripted session with the new tools, was built on 2026-12-20 and passed on GitHub's runner that day, in run 50562765239 on the trial branch. The owner chose that day to go to real runs with no further trial. A plan run on issue 30 opened pull request 128, a fix run on issue 88 simplified and reviewed its work and opened pull request 130, and a plan run on issue 27 opened pull request 129. The three pull requests wait for the owner's review. Pull request 128's decision record took the number 0062, which the web-access decision took on `main` an hour later, so it needs a new number before it lands. WS5 has two exit criteria open: a build run once a plan has landed, and CI's result on an agent's second push. The next work is WS6. Its step 2, the fetcher's front, was built on 2026-12-20 as `infra/agent_fetch.py`, and the first half of step 3 was built that day too: `tools` installs Smokescreen, the front and `web-fetch`, `agent_sandbox.Fetcher` starts the two as services, and the check tries them, which passed on GitHub's runner in run 50691575669. The sandbox check also moved to a script of its own that day, `infra/agent_check.py`. Next is moving the units and the fetcher to a module beneath the runner and the check, and then step 3's second half, the session using the fetcher.

**Verification command:**

```sh
git status --short                           # Expect: nothing
gh run list --workflow ci.yml --branch main --limit 1   # Expect: success
gh pr list --state open                      # Expect: none
git ls-remote origin 'refs/heads/claude/*'   # Expect: nothing, until WS5 is built and the runs are started again
grep -c '^\*\*Status:\*\* Proposed' docs/architecture/decisions/006[01]-*.md   # Expect: 0 for 0060, which is accepted, and 1 for 0061 until its spike is resolved
curl -s -A 'openantiquity-docs-check' --max-time 20 https://openantiquity.org/api/v1/meta \
  | python3 -c 'import json,sys; a=json.load(sys.stdin)["app"]; print(a["contact"], a["report_email"], a["commit"][:7])'
# Expect: help@openantiquity.org twice, and f9356d0 or the commit of a later deploy
uv run docs/scripts/doctool.py lint          # Expect: 0 error(s), 0 warning(s)
```

## Done this session

The last day only. Earlier days are in the plans under References.

| Commit | Subject | Notes |
|---|---|---|
| `294500b` to `153ad5f` | Diagrams in the docs, drawn with d2 | Pull request 107. Decision 0058 is still Proposed |
| `7f33293` | Bring six plans' status lines up to date | Pull request 109 |
| `7ab69b1`, `71fc36e`, `a9333a2` | "Plans stay true" in `CLAUDE.md`, and the plans brought in line with it | Pull request 111. The same rule is proposed to `claude-project-discipline` as its pull request 3 |
| `f9356d0` | Give the report form its email address, and the site's contact too | Pull request 112. Deployed that evening, and seen on the live site |
| `16a0900` | Plan AI-written work under a machine account | Pull request 68, which had sat as a draft since 2026-12-10 |
| `a92a1bd` | Record the report address and the contact seen on the live site | Pull request 113 |
| `782e8ee` | Record what was chosen for the issue agent, and why | Pull request 110. Decision 0059, which the owner accepted that day |
| `1c95b39` | Stop the machine account's plan waiting on pull request 89 | Pull request 114. Three lines in one plan |
| `8f5a58f` | Decisions 0060 and 0061, the two rules in `CLAUDE.md`, and the plan's WS5 | Pull request 117. Documents alone |
| `810e171` | The findings of WS5's spike, with Decision 0061 and the plan brought in line with them | Pull request 118. Documents alone. The spike's code is on the branch `trial/fix-run-skills` |
| `5894646` | WS5's step 2: the session's skill and sub-agent tools, its skill rules, the prompt's two steps, and `init_fault` | Pull request 122. `infra/agent_runner.py`, `infra/agent_rules.py`, `infra/agent_fix.py` and their tests |
| `6e11464` | WS5's step 3: `pack` reads the log for the two skills, the report's `review`, the comment's and the pull request's lines on both, and the session's cost in the job's log | Pull request 123. The same three scripts, `.github/workflows/agent-fix.yml` and their tests |
| `9c2ae84` | The words of the comment and the pull request move to `infra/agent_words.py`, and the issue's branch to `infra/agent_rules.py` | Pull request 124. No behaviour changes |
| Pull request 125 | WS5's step 4: `gate` decides whether a run writes a plan, builds a landed plan or fixes, a plan run is held to documents on `claude/issue-N-plan`, and its pull request closes nothing | `infra/agent_fix.py`, `infra/agent_rules.py`, `infra/agent_words.py`, the workflow and their tests. |
| This change | The first part of WS5's step 5: the check's scripted session calls `simplify`, a denied skill and a sub-agent that calls `code-review` | `infra/agent_api.py`, `infra/agent_runner.py`, `infra/agent_rules.py` and their tests. The check passed on GitHub's runner in run 50562765239. No trial has run the job's steps after the check |

On GitHub, at the owner's asking: pull requests 89, 115 and 116 were closed unmerged, and the agent's branches were deleted each time. GitHub still holds the commits of 115 and 116 under `refs/pull/115/head` and `refs/pull/116/head`.

## Open follow-ups (priority-ordered)

### 1. Build WS5, then watch the two fix runs (days, then hours with the owner)

WS5 comes first, and the plan gives its order. Then the owner adds the labels. No branch of the agent's is left on GitHub, so each run starts from `main`. It is given the issue's earlier comments, the agent's own from the earlier runs among them.

Each run should open a pull request as `robtaylor-openantiquity-agent` from `claude/issue-N`. On it CI's first job passes and the others are skipped, and no preview is built, until the owner's go-ahead. A go-ahead is a review of the head that approves it, or one of kind "Comment" whose first line is `/preview`.

What the runs can show that hasn't been seen on GitHub:

- CI's jobs and a preview starting on the owner's go-ahead on an agent's pull request. Three plans wait for it: [the issue agent's](../plans/issue-agent.md) in WS4, [the machine account's](../plans/ai-written-work-under-a-machine-account.md) in WS3 and WS6, and [the previews'](../plans/pull-request-previews.md) in WS8.
- A push after the go-ahead getting neither until a new go-ahead names the new head. It needs the agent's second push. A fix run is never given its pull request's reviews, so the request for a change is written on the issue, and `agent:fix` is added again.
- A maintainer's own push to a branch under `claude/` getting both by itself. A rebase onto `main` before landing is such a push.
- One real bug going from an issue to a landed pull request, with the fix checked on the preview. It is the first of the issue agent's phase exit criteria, and issue 88 is the candidate.

Read the agent's diff in full before running any of it on the laptop. On issue 88, look at how `NhleLayer.fetch` in `ingest/connectors/he_nhle_hub.py` hands over its records. The closed pull request 89 held every record of every Heritage List layer in memory and yielded them at the end, where the layers had streamed to the database in batches. Pull request 115 collected only for the layer that sets `parts_share_an_id`, which is the narrower change. Both were read from their diffs, and neither was run.

A preview doesn't run the ingest, so CI's tests are the check of issue 88's fix. Issue 85, the nightly refresh's warning, stays open until the fix is live and a night's refresh has passed.

Issue 27 carried the label `enhancement` on 2026-12-18 and issue 88 the label `bug`. With WS5 built, the label is what makes issue 27's first run write a plan alone, so check it is still there before `agent:fix` is added. The run that builds comes only after a maintainer has landed the plan PR.

Landing either pull request needs the owner's approving review.

### 2. Answers the owner owes (the owner)

- Whether anyone but the owner has an account on the live site. [The owner's list](../plans/owner-actions.md), WS16, says what has to be settled before anyone else has one. The answer also decides whether a deploy still needs no asking.
- Whether Decisions 0057 and 0058 are accepted. [The docs site's plan](../plans/publish-the-docs-site-and-a-preview-for-each-pull-request.md) says what else it waits for.
- `claude-project-discipline`'s pull request 3, which is the owner's to merge.
- The three choices in [the interface leftovers](../plans/interface-leftovers.md).
- Whether the `check` step's search for the key counts for the exit criterion on a leaked credential in the issue agent's plan, WS4, or the agent is to be told to write a test that looks for the real one.
- Their word for the two checks of the gates that need an act as the machine account, and for the repository's debug setting, which a look run with debug logging needs for one run.
- Whether the worktrees `docs-site` and `mdbook-in-ci`, both superseded and unmerged, and the local branch `notes-joins`, which failed its review, can go.
- The keepers' second looks, in [lines phase 2](../plans/lines-phase-2.md).
- Whether to delete the previews' 45 older runs, which stay until 2027-01-09, and the one failed trial run.
- Claude Code's `cleanupPeriodDays` setting, which was to be looked at before about 2026-12-24. The session's notes hold no more than that.

### 3. Not built (days each, plan first)

- [The issue agent's plan](../plans/issue-agent.md), WS5: `/simplify` and `/code-review` in the session, and a plan PR first for a feature. It is designed, in Decisions 0060 and 0061, its steps 2, 3 and 4 are built, and so is step 5: the check passed on GitHub's runner and the first real runs went as designed on 2026-12-20. A build run of a landed plan is the next thing to see. The plan lists what the build still has to settle.
- The rule's place in `claude-project-discipline`: the owner will merge it there with the other project's process. Nothing is proposed there until they ask, and the additions made here aren't in the other project's rule yet.
- A fix run started from a comment on a pull request, so that a reporter and the agent can go back and forth there.
- The record of the machine account itself and of who counts as a maintainer (commit `607d51b`): [the machine account's plan](../plans/ai-written-work-under-a-machine-account.md), WS5.

### 4. Lint checks for plan drift (a day)

`doctool.py lint` could check that a plan's "Where things stand" heading isn't dated before an entry under it, and that a plan whose boxes are all ticked isn't still Active. Offered on 2026-12-18 and not started. It is code, here and in `claude-project-discipline`.

## Critical context

- A second push to `main` cancels the CI run in progress on `main`. Wait for it to finish before pushing `main` again.
- CI's first job runs every suite when its own checkout times out. That happened on 2026-12-18 on pull request 113, a change to documents alone, and it isn't a fault in the change.
- That the `help@openantiquity.org` forward delivers is the owner's word. No session has sent mail through it.
- The heads of the first two deleted branches are still in this laptop's git store: `2e2c4f2`, which was pull request 89's, and `ed07f50`, which was `claude/old-issue-27`. The refs `origin/claude/issue-88` and `origin/claude/issue-27` name them until a `git fetch --prune`.
- The rule that a change is simplified before it is committed was in the owner's private instructions alone until 2026-12-18. The owner had thought the repository's `CLAUDE.md` held it, and found that day that the rules they had in mind are in another of their projects. The rules proposed here are that project's, in its own words at the owner's asking: `/simplify` before a commit, `/code-review` before a PR, and a plan PR before a code PR. On 2026-12-19 the owner had it added to, in words that can go into that project's rule too: a change that touches no code needs neither skill, a small feature's plan may be one entry in its area doc, a plan's author and reviewers ask whether the design is the simplest that meets the need, an approved plan lands before its code PR opens, and "the source directories" stands for `src/`. The owner asked the first of `/code-review`. The session wrote it to cover `/simplify` too, and the owner read that and approved it. The owner means to merge both projects' process, and this project's agent flow, into `claude-project-discipline`.
- The spike that is WS5's first step found that a session with both skills and their sub-agents sends nothing the key proxy doesn't already pass. Its code is on the branch `trial/fix-run-skills`, which is kept on purpose and never merged. A push to that branch runs its trial on GitHub's runner again. Since 2026-12-19 the branch sits on step 2's commit and takes its flags from it, so rebase it onto each later step before pushing.
- The fix run's design is the third of 2026-12-18. The first made the review a second session, and the second a reviewer of the project's own on Opus with the code stacked on its plan. Independent reviews found that telling whether an issue has a plan by searching for its number fails, and that a plan run that ran out of time could push code. Decision 0061 has what was chosen and why.
- The owner on 2026-12-18, of a pull request that recorded the closing of pull request 89: "I don't think we need to record this about 89 in our architecture decisions". The session read that as a call for less record. It cut the change to the three plan lines the closing had made false, and landed those. The owner hasn't said whether that was what they meant.
- A plan lands on `main` before the work it orders. The machine account's plan sat on a draft pull request for eight days while its work landed, and that confused the owner.

## References

- [`hosting-on-fly-handoff.md`](hosting-on-fly-handoff.md) — the hosting thread's handoff, which is separate
- [`issue-agent.md`](../plans/issue-agent.md) — the agent's workstreams and open exit criteria
- [`ai-written-work-under-a-machine-account.md`](../plans/ai-written-work-under-a-machine-account.md) — the machine account
- [`pull-request-previews.md`](../plans/pull-request-previews.md) — the go-ahead, as WS8
- [`report-a-problem.md`](../plans/report-a-problem.md) — the email route, live since 2026-12-18
- [`owner-actions.md`](../plans/owner-actions.md) — everything that is the owner's
- [Decision 0059](../architecture/decisions/0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md) — what was chosen for the agent, and why
- [`infra/README.md`](../../infra/README.md), "What can only be checked on the real platform" — what has been seen on GitHub and what hasn't

## Migration note

- Follow-up 1: WS5's progress goes into the issue agent's plan as it lands, and what each run shows goes into the three plans the follow-up names.
- Follow-up 2: each answer goes to the plan that asks for it. An accepted decision gets its status line.
- Follow-ups 3 and 4: each is a workstream of a plan already, or becomes one when it is started.
- Critical context: the two lines on CI go to [Testing](../architecture/testing.md) or the runbook if they aren't there. The rest lapses once the runs are recorded.
- Then `git rm docs/handoffs/issue-agent-and-github-flows-handoff.md` in the migration commit.
