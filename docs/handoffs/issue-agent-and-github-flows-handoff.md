# Handoff — The issue agent and the GitHub flows (the flow to change before it runs again, and what waits on the owner)

**Created:** 2026-12-18
**Updated:** 2026-12-27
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

**Next session should pick up:** three plan pull requests wait for the owner's word, and nothing is to be built before it.

- Pull request 157: [the issue agent's plan](../plans/issue-agent.md), WS9, a look at a bug that runs the code in the fix run's sandbox and pushes nothing, with Decision 0068 proposed. The owner asked for it on 2026-12-22. Once it is approved and landed, WS9's eleven steps are a code pull request.
- Pull request 155: the plan for the list entries' words Historic England sent, with Decision 0067 proposed. Its four questions for the owner are at the end of the plan, and Draft 1b in [the owner's list](../plans/owner-actions.md), WS6, is the owner's to send. The owner said on 2026-12-22 that it would be looked at later.
- Pull request 148: three plans' statuses and a proposed WS6 for the coarse terrain.

The other thing that waits is a fix run with the two-hour session and the web fetcher, which the owner starts by adding `agent:fix` to an issue. Issue 30 is the candidate. It is WS6's step 4 and the evidence for Decisions 0062, 0064 and 0066, all still Proposed.

**Verification command:**

```sh
git status --short                           # Expect: nothing
gh run list --workflow ci.yml --branch main --limit 1   # Expect: success
gh pr list --state open                      # Expect: 157, 155, 148, and the machine account's 130 and 129
gh api user --jq .login                      # Expect: robtaylor, before any push or gh write
grep -c '^\*\*Status:\*\* Proposed' docs/architecture/decisions/006[246]-*.md   # Expect: 1 each
uv run docs/scripts/doctool.py lint          # Expect: 0 error(s), 0 warning(s)
```

## Done this session

From 2026-12-19 to 2026-12-22. Each is on `main` unless it says otherwise, and the plans say how far each got.

- The issue agent's WS5, WS6 steps 1 to 3, WS7 and WS8: the session's tools and skills, the web fetcher, a landed plan starting its build with a rebase, and the two-hour session with its record of time.
- The scripted trial was dropped from WS6 on the owner's word, as `aca4923`.
- A test of a hostile note's render time failed on `main` twice. It now times its own thread's processor time against half a second, as pull request 154.
- The map opens in 3D, as pull request 147, and the coarse terrain's first two workstreams are live.
- Historic England sent two archives on 2026-12-22 with no terms. They were surveyed by a streaming read, and the counts are in [the sources page](../sources/records-england.md) on pull request 155. Nothing from them is stored.

## Open follow-ups (priority-ordered)

### 1. After the owner's word on the plan pull requests

- **157 approved:** land it, then build WS9 as one code pull request, tests first. The plan's "Still to settle" has three questions to put to the owner before the code.
- **155 approved:** land it. WS2 to WS4 are built only if the owner says yes to the plan's question 2, against a made-up fixture. Nothing is loaded before the terms are recorded.
- **148 approved:** land it.
- **A fix run on issue 30:** when the owner adds the label, read the run's record for the session's length, the time in tools and the hosts fetched. Then set Decisions 0062, 0064 and 0066 from what was seen.
- The machine account's pull requests 129 and 130 need the owner's approving review. Read an agent's diff in full before running any of it on the laptop.

### 2. Answers the owner owes (the owner)

New since 2026-12-18:

- The three points in pull request 147's body, and whether the map should open flat on a slow device or a phone.
- WS8's two choices, 400 turns and the command word, and the step limits of 141 and 224 minutes.
- The fix run is billed to an API key from a Console workspace, not the owner's plan. The owner thought otherwise on 2026-12-19 and hasn't answered the evidence.
- The fetcher's step-3 choices, and those in pull requests 123 and 125. Whether the fetcher's count of bytes should include the TLS bytes.
- [The plan for faster backend tests in CI's](../plans/faster-backend-tests-in-ci.md) WS3 and WS4: the session recommends dropping both and closing the plan.
- `claude-project-discipline`'s pull requests 3 and 4.
- Whether Decisions 0060 and 0061 should have waited for the owner's word.
- Historic England drafts 2 and 3, unsent.
- Sharper aerial imagery: the satellite layer is Sentinel-2 at 10 metres because it is the only imagery with terms that allow it. Measuring the Environment Agency's aerial photography against where members look was offered on 2026-12-27 and not asked for.

Carried:

- Whether anyone but the owner has an account on the live site. [The owner's list](../plans/owner-actions.md), WS16, says what has to be settled before anyone else has one. The answer also decides whether a deploy still needs no asking.
- Whether Decisions 0057 and 0058 are accepted.
- The three choices in [the interface leftovers](../plans/interface-leftovers.md).
- Whether the `check` step's search for the key counts for the exit criterion on a leaked credential in the issue agent's plan, WS4, or the agent is to be told to write a test that looks for the real one.
- Their word for the two checks of the gates that need an act as the machine account, and for the repository's debug setting, which a look run with debug logging needs for one run.
- Whether the worktrees `docs-site` and `mdbook-in-ci`, both superseded and unmerged, and the local branch `notes-joins`, which failed its review, can go. `docs-site` holds two untracked files.
- The keepers' second looks, in [lines phase 2](../plans/lines-phase-2.md).
- Whether to delete the previews' 45 older runs, which stay until 2027-01-09, and the trial runs.
- Claude Code's `cleanupPeriodDays` setting was to be looked at before about 2026-12-24. That date passed without it.
- Tokens expire on 2027-03-05, the previews', and 2027-03-15, the machine account's and the jobs app's.

### 3. Not built (days each, plan first)

- WS9 of [the issue agent's plan](../plans/issue-agent.md), once approved. WS6's step 5, the reading look's own web tools, may be dropped by it.
- The coarse terrain's WS3 to WS5, the notice's wording, and asking how the change from coarse to sharp reads.
- A fix run started from a comment on a pull request, so that a reporter and the agent can go back and forth there. The owner noted on 2026-12-20 that adding `agent:look` again for each answer may weigh on maintainers.
- An unfinished run starting its own continuation.
- The record of the machine account itself and of who counts as a maintainer: [the machine account's plan](../plans/ai-written-work-under-a-machine-account.md), WS5.
- Smaller: a shared base for the loopback servers in the tests, a module for the session's log, a watch on Smokescreen's releases, and rows for the Archaeology Data Service in `docs/sources/`.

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

- The two Historic England archives are in the owner's Downloads folder. They are untrusted and unlicensed: read them only by streaming from the zip with `python3 -I`, never extract them, and store, load or commit nothing from them. Each file's header names a member of Historic England's staff, which stays out of anything pushed. The survey's scripts were in a scratch folder that is gone, and its counts are in the sources page.
- Decisions 0067 and 0068 are on two branches, numbered apart on purpose, so neither needs `doctool.py renumber` whichever lands first.
- In this Mac's zsh a loop variable named `path` is the search path. Naming one that way broke every later command in the same call on 2026-12-27.
- A reading look can't run code. Until WS9 is built, `agent:fix` is the only run that executes anything.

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
