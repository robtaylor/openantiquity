# Handoff — The issue agent and the GitHub flows (two fresh fix runs to watch, and what waits on the owner)

**Created:** 2026-12-18
**Working tree:** clean
**Branch:** main. This file is committed on the laptop's `main` alone. The owner asked for a local handoff with no pull request, so it goes out with the next push of `main`.

<!--
Reminder: a handoff is ephemeral. At resolution, every load-bearing piece
below migrates into a docs/architecture/ (area doc, decision, spike) or
docs/plans/ home, and this file is then `git rm`'d in the same commit as the migration.

See docs/handoff-discipline.md for the migration table.
-->

## Goal & next-up

**Goal of this session:** The thread began on 2026-12-06 with the owner's request that an agent look at the repository's bugs and enhancements. By 2026-12-18 it had built the issue agent, the machine account its pull requests come from, the `/preview` go-ahead, the docs site with its previews and diagrams, and the rule that a plan is kept true as work lands. The last day switched on the problem report's email route, moved the site's contact address, landed the machine account's plan and Decision 0059, and cleared the agent's old work so the flow can be run from the start.

**Next session should pick up:** The owner said on 2026-12-18 that they would add `agent:fix` to issues 88 and 27 "to see how it works end to end". Watch each run, read each pull request's diff in full, and record what is seen in the plans. Follow-up 1 lists what those runs can show.

**Verification command:**

```sh
git status --short                           # Expect: nothing
git log --oneline -2 main                    # Expect: this handoff's commit on top of 1c95b39
git ls-remote origin refs/heads/main         # Expect: 1c95b39..., until the next push
gh run list --workflow ci.yml --branch main --limit 1   # Expect: success, for 1c95b39 or later
gh pr list --state open                      # Expect: none, or the pull requests the two fix runs opened
git ls-remote origin 'refs/heads/claude/*'   # Expect: nothing, or claude/issue-88 and claude/issue-27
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

On GitHub, at the owner's asking: pull request 89 was closed unmerged, and the branches `claude/issue-88` and `claude/old-issue-27` were deleted.

## Open follow-ups (priority-ordered)

### 1. Watch the two fix runs, and record what they show (hours, with the owner)

The owner adds the labels. No branch of the agent's is left on GitHub, so each run starts from `main`. It is given the issue's earlier comments. On issue 27 they are the owner's "should be easily usable on iphone" and the agent's three older comments. On issue 88 there is one, the agent's comment about pull request 89.

Each run should open a pull request as `robtaylor-openantiquity-agent` from `claude/issue-N`. On it CI's first job passes and the others are skipped, and no preview is built, until the owner's go-ahead. A go-ahead is a review of the head that approves it, or one of kind "Comment" whose first line is `/preview`.

What the runs can show that hasn't been seen on GitHub:

- CI's jobs and a preview starting on the owner's go-ahead on an agent's pull request. Three plans wait for it: [the issue agent's](../plans/issue-agent.md) in WS4, [the machine account's](../plans/ai-written-work-under-a-machine-account.md) in WS3 and WS6, and [the previews'](../plans/pull-request-previews.md) in WS8.
- A push after the go-ahead getting neither until a new go-ahead names the new head. It needs the agent's second push. A fix run is never given its pull request's reviews, so the request for a change is written on the issue, and `agent:fix` is added again.
- A maintainer's own push to a branch under `claude/` getting both by itself. A rebase onto `main` before landing is such a push.
- One real bug going from an issue to a landed pull request, with the fix checked on the preview. It is the first of the issue agent's phase exit criteria, and issue 88 is the candidate.

Read the agent's diff in full before running any of it on the laptop. On issue 88, look at how `NhleLayer.fetch` in `ingest/connectors/he_nhle_hub.py` hands over its records. The closed pull request 89 held every record of every Heritage List layer in memory and yielded them at the end, where the layers had streamed to the database in batches. That was read from its diff and not measured. The narrower change collects only for the layer that sets `parts_share_an_id`. Nothing about it is written on issue 88, so the new run may make the same choice. If it does, that is the request for a change of the second bullet above.

A preview doesn't run the ingest, so CI's tests are the check of issue 88's fix. Issue 85, the nightly refresh's warning, stays open until the fix is live and a night's refresh has passed.

Issue 27 is an enhancement. The second phase exit criterion asks that an enhancement's approach is agreed in its issue before any code is written, and on issue 27 nothing is agreed beyond the owner's one comment. A fix run there doesn't meet it. Say so when recording what the run shows.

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

### 3. Not built (days each, documents first)

- A review of the agent's pull requests when they open: [the issue agent's plan](../plans/issue-agent.md), WS5. The owner asked whether the agent runs the checks a session does. It doesn't, and the offer to design this is unanswered.
- A fix run started from a comment on a pull request, so that a reporter and the agent can go back and forth there.
- The record of the machine account itself and of who counts as a maintainer (commit `607d51b`): [the machine account's plan](../plans/ai-written-work-under-a-machine-account.md), WS5.

### 4. Lint checks for plan drift (a day)

`doctool.py lint` could check that a plan's "Where things stand" heading isn't dated before an entry under it, and that a plan whose boxes are all ticked isn't still Active. Offered on 2026-12-18 and not started. It is code, here and in `claude-project-discipline`.

## Critical context

- A second push to `main` cancels the CI run in progress on `main`. Wait for it to finish before pushing `main` again.
- CI's first job runs every suite when its own checkout times out. That happened on 2026-12-18 on pull request 113, a change to documents alone, and it isn't a fault in the change.
- That the `help@openantiquity.org` forward delivers is the owner's word. No session has sent mail through it.
- The heads of the two deleted branches are still in this laptop's git store: `2e2c4f2`, which was `claude/issue-88`, and `ed07f50`, which was `claude/old-issue-27`. The refs `origin/claude/issue-88` and `origin/claude/issue-27` name them until a `git fetch --prune`.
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

- Follow-up 1: what each run shows goes into the three plans it names, in the change that records it.
- Follow-up 2: each answer goes to the plan that asks for it. An accepted decision gets its status line.
- Follow-ups 3 and 4: each is a workstream of a plan already, or becomes one when it is started.
- Critical context: the two lines on CI go to [Testing](../architecture/testing.md) or the runbook if they aren't there. The rest lapses once the runs are recorded.
- Then `git rm docs/handoffs/issue-agent-and-github-flows-handoff.md` in the migration commit.
