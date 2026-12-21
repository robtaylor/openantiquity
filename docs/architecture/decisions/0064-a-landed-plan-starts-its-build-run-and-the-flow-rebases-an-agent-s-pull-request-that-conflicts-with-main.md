# Decision 0064 — A landed plan starts its build run, and the flow rebases an agent's pull request that conflicts with main

**Status:** Proposed.

**Current architecture:** [Issue agent, "Plan runs and build runs"](../issue-agent.md#plan-runs-and-build-runs).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of the issue agent's plan PRs, facing a second `agent:fix` label that a maintainer had to add after landing a plan and plan PRs that fell into conflict with `main` as other decisions landed, we chose to have a workflow on `main` that wakes on every push to `main`, dispatches a build run for each plan that push landed, and rebases each open agent pull request that conflicts with `main`, renumbering a decision record whose number `main` has since taken, to achieve a flow that goes from an approved plan to its code with no step a maintainer must remember, accepting a paid session that starts by itself and a fresh go-ahead from the owner after each rebase.

## Context

Today a build run starts only when a maintainer adds `agent:fix` to an issue whose plan PR has landed, and nothing in the flow rebases a branch: `push` pushes without force and refuses work that doesn't sit on the branch's head.

A plan run opens a plan PR from `claude/issue-N-plan` as the machine account ([Decision 0061](0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md)). Landing it is the maintainer's approval. The maintainer then adds `agent:fix` to the issue a second time, and `infra/agent_fix.py kind` sees the landed plan and makes the run a build run. That run's brief holds the issue's title, body and comments as they stood when the label was added, which anyone could have written, and then a section that names the plan's pull request.

The owner asked for two changes: "i think we need to fix the general agent flow so rebasing happens, and we shouldn't need a agent:fix again on the issue - there's no public input, the implementation is fully driven from repo content that has been reviewed".

Pull request 128, the plan for issue 30, showed the second problem. The owner approved it, and it then conflicted with `main`. `doctool.py new decision` had numbered its record 0062, the next free number on the branch, and added a row at the end of the decision index. `main` had since taken 0062 and 0063 for other records, each with its own row in the same place. Plan PRs written in parallel take the same next number and append at the same line, so this conflict is the usual one for them, and it is mechanical.

These facts shaped the choice:

- `agent-fix.yml` starts on `issues: labeled`. Every job reads the issue's number from the event, and the workflow's concurrency group, `agent-fix-N`, is named from it before any job runs. A push to `main` names no issue, and one push can land more than one plan.
- GitHub starts no workflow from an event the workflow's own token made, but for `workflow_dispatch` and `repository_dispatch`, by its documentation. A dispatched run on `main` uses `main`'s workflow file and can take the `agent` environment, which admits runs from `main` alone.
- `deploy.yml` also starts on `workflow_dispatch`, so a token that may dispatch workflows may start a deploy.
- The ruleset `branches: only the owner, but for the agent's own` leaves out every branch under `claude/`, so the workflow's token can update those branches. The ruleset on `main` lets only a repository admin update it. None of the three rulesets was recorded as requiring a review or a status check, and CI's jobs must never be required checks.
- CI on a pull request with a branch under `claude/` runs only once the owner's go-ahead review names its head ([Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)). A rebase makes a new head, so any go-ahead already sent names a commit that is no longer the head.
- `doctool.py lint` reports two decision files that share a number. Its `archive` command already moves a record and repoints every link to it.
- The owner takes the simple, proven option, trusts the machine account as much as any contributor, and asked that these GitHub flows stay portable to other repositories where that is cheap.

## Decision

1. **A workflow on `main` acted on each push to `main`.** It started on `push` to `main` and ran `main`'s scripts alone. It had two jobs, each with its own permissions, and neither held a secret or ran an agent.
2. **Its first job dispatched a build run for each plan the push landed.** It listed the commits the push brought, from GitHub's comparison of the push's `before` and `after`, and the closed pull requests into `main`. A plan counted as landed by the push when its pull request was merged into `main`, its head was a branch `claude/issue-N-plan` in this repository, and its `merge_commit_sha` was one of the push's commits. Whoever opened it counted, as `landed_plan` already counted it. For each such plan the job dispatched `agent-fix.yml` on `main` with the issue's number as its one input. The job held `actions: write` for that, and `contents: read` and `pull-requests: read`. A push that landed no plan, which is most of them, dispatched nothing.
3. **`agent-fix.yml` took a dispatch as a second way in.** It gained `workflow_dispatch` with an input `issue`. Its run name and concurrency group took the issue's number from the event's issue or from that input, so a dispatched run and a label's run for one issue shared `agent-fix-N` and never overlapped. The suffix for another label applied to `issues` events alone. Every script read the issue's number through one function that took either, and the gate fetched the issue itself for a dispatch.
4. **A dispatched run could only build a landed plan.** Its gate went on only for a dispatch on `refs/heads/main` whose actor was `github-actions[bot]` or the repository's owner, on the run's first attempt and with debug logging off. The script's gate then required the issue to be open and not a pull request. `kind` ran as it does for a label. A dispatch whose kind came out `plan` or `fix` started no agent and posted nothing. One that came out `stale:P` posted the stale comment, as a label's run does.
5. **A dispatched build run's brief held no text a stranger wrote.** It held the issue's number, the plan's pull request and the commit it landed as, the deadline, the handoff section and the build section. It held none of the issue's title, body or comments. The frame's end line was still written, so the prompt read the brief as it reads any other. So the premise that the run had no public input was true by construction: the agent read the landed plan from `main`, which a maintainer had read and landed.
6. **A label still started a build run, with today's brief.** `agent:fix` on an issue whose plan had landed started a build run as before, for a build that stopped or needed another pass. Its brief kept the issue's text as it stood when the label was added, since a maintainer's comment asking for that pass is in the issue.
7. **The words changed to match.** The plan PR's body and the plan run's comment said that landing the plan starts the build run, and that a maintainer adds `agent:fix` only to have a build carry on. A dispatched run's comment said the plan had landed and the run started by itself. It removed no label, since none was added.
8. **The workflow's second job rebased each open agent pull request that conflicted with `main`.** It looked at the open pull requests into `main` whose head was a branch under `claude/` in this repository and whose author wasn't the repository's owner. For each it fetched the head and tested it against `main` with `git merge-tree`. It left a pull request alone when the merge was clean and the branch added no decision number `main` already held. A pull request that was only behind `main` was left for GitHub's rebase-and-merge. Otherwise it rebased the branch onto `main` in its own clone, with no hook able to run and with the built-in `union` merge for `docs/architecture/decisions/README.md` set in that clone's `info/attributes` alone, so two rows added at the same line both stayed.
9. **A decision number `main` had taken was renumbered by rule.** After the rebase, each decision record the branch added whose number `main` also held was given the next free number, in the order of their old numbers. A new command of `doctool.py`, `renumber`, moved the file with `git mv`, rewrote its heading and its index row, and repointed every link to it with the machinery `archive` uses. The job rewrote the bare words `Decision NNNN` for the old number on the lines the branch had added, and on no other line, since elsewhere they name `main`'s record. It committed that as the bot the fix run's commits name, with a fixed message.
10. **The job checked the result before pushing it.** It ran `main`'s copies of `doctool.py lint` and `build-book.py --check` against the rebased tree. It pushed only when the rebase had stopped on no other conflict and both checks passed, with `--force-with-lease` naming the head it had read, so a branch that had moved since was left alone. The job held `contents: write` and `pull-requests: write`, and nothing else.
11. **The job said what it did on the pull request.** After a push it commented with the new head, the decision numbers it changed, and that CI and the preview wait for the owner's go-ahead naming the new head. When it couldn't rebase, it commented that a maintainer rebases by hand, without quoting any path from the branch. It wrote at most one such comment for each head commit.
12. **The owner's review was not carried across a rebase.** A rebased head got CI and a preview only from a go-ahead naming it, as any other new head did. The protection of Decision 0055 stayed as it was.
13. **This changed one point in each of two records and nothing else in either.** In [Decision 0061](0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md), point 6's sentence that `agent:fix` after the landing started the build run. In [Decision 0059](0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md), point 6's last sentence, that no job could start or re-run a workflow. The fix run's own jobs still couldn't, and the dispatching job ran no agent.

## Alternatives considered

- **A `push` trigger on `agent-fix.yml` itself.** Rejected. A push names no issue, so the workflow's concurrency group couldn't be named before the gate had run, and a label's run and a push's run for one issue could overlap. One push can land two plans, which one run can't build. Every job would also have needed the issue's number handed on from the gate, where a dispatch carries it in the event.
- **A dispatched build run's brief with the issue's text, as today.** Rejected, since that keeps strangers' words in a run nobody started by reading them. The plan is what the run builds, and a maintainer who wants more in it says so before landing it.
- **Every label-started build run without the issue's text too.** Rejected for now. A maintainer adds the label to a landed plan's issue to ask for another pass, and writes what that pass is on the issue.
- **Rebasing every agent pull request that is behind `main`.** Rejected. Each rebase makes a new head and asks the owner for another go-ahead, so every push to `main` would cost the owner one review on each open agent pull request. GitHub's rebase-and-merge lands a branch that is only behind.
- **A run of the agent that rebases and resolves the conflict.** Rejected. `push` would have to accept a rewritten branch and push with force, which is a new path through the most guarded script, and each conflict would cost a session. The usual conflict is mechanical and needs no model. It stays as a walk-back for the conflicts the job can't mend.
- **Numbering a plan's decision when it lands.** Rejected. The landing would need a commit on `main` by the flow, which the ruleset on `main` refuses to anyone but an admin, and CI's docs checks would have to take a record with no number.
- **A `.gitattributes` on `main` with the `union` merge for the index.** Not taken. It would help a person rebasing by hand, but GitHub's own test of a pull request may not read it, and the job needs it in its own clone alone. It stays an option.
- **Carrying the owner's go-ahead across a rebase the job shows changed nothing but the base and the numbers.** Rejected. CI's gate would then trust a claim the job makes, which loosens the protection of Decision 0055. A go-ahead is one review.
- **Leaving the flow as it was.** Rejected by the owner.

## Consequences

- A plan PR that lands starts its build run with no step from a maintainer. A maintainer who adds `agent:fix` out of habit as well gets a second run after the first, which carries on from the first's branch and costs a second session.
- Landing a plan starts a paid session by itself. The fix run's key is billed per token. The one fix run with both skills measured so far cost 42 cents, and the workspace's spending limit stays the one bound on the total.
- A dispatched build run reads only what a maintainer landed, so it has no public input. What it loses is the issue's discussion. The plan has to carry what the build needs.
- A job that may dispatch workflows exists on `main`. It could dispatch `deploy.yml`, which is why it runs `main`'s script alone, reads only GitHub's own facts about pull requests and commits, and is not the job that reads an agent's commits.
- A dispatch from `github-actions[bot]` proves only that some workflow in the repository sent it. Today only the owner can add a workflow: the machine account's token has no `workflow` scope, and the workflow's own token can't change one. If a collaborator who can change workflows joins, the gate's test of the actor needs reading again. Whoever sends one, a dispatch can only start the build of a plan a maintainer landed.
- A rebased pull request needs the owner's go-ahead again before CI and its preview run. GitHub keeps the earlier review, shown against an older commit. The owner reads the force-push in the pull request's timeline and sends one review.
- A fix run that is writing a branch while the job rebases it has its push refused, since the branch moved. Its comment says so, and a maintainer adds the label again.
- A conflict that isn't the index row or a clashing decision number is left to a maintainer, with a comment.
- The rebase job runs git on an agent's commits with a token that can write branches under `claude/`. It runs no code from the branch: hooks are off, `main`'s copies of the two checks are the ones run, and a filter or merge driver the branch's own `.gitattributes` names has no configuration in the job's clone.
- `renumber` lives in `doctool.py`, which comes from `claude-project-discipline`, so the command is proposed there too, and the workflow uses nothing of this repository's but the branch prefix and the docs checks.

## Walk-back options

- **If dispatched runs start builds nobody wanted** — drop the dispatching job, and the label starts every build as before.
- **If the job's rebases cost the owner too many reviews** — rebase only plan PRs, or only on a maintainer's comment.
- **If conflicts the job can't mend become common** — have a run of the agent resolve them, with `push` taught to push a rebased branch.
- **If GitHub's own test of a pull request reads `.gitattributes`** — commit the `union` merge for the index, so the row conflict stops arising at all.

## Links

- [Decision 0061](0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) — the plan run and the build run, whose point 6 this changes
- [Decision 0059](0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md) — the issue agent, whose point 6 this changes
- [Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md) — the go-ahead a rebased head needs again
- [Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md) — the machine account that opens the pull requests this rebases
- [Plan: issue agent](../../plans/issue-agent.md), WS7 — the order of the work
