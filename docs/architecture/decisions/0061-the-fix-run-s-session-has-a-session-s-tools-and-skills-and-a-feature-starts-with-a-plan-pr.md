# Decision 0061 — The fix run's session has a session's tools and skills, and a feature starts with a plan PR

**Status:** Accepted (2026-12-20).

**Current architecture:** [Issue agent, "The fix run"](../issue-agent.md#the-fix-run).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of a fix run whose pull requests reached a maintainer after the agent's own tests and nothing more, facing an owner whose rule has a change simplified before it is committed, reviewed before its PR opens, and planned in a PR of its own when it adds functionality, we chose to give the session the skill and sub-agent tools, so that its change goes through `/simplify` and `/code-review` as a session's does, and to have a feature start with a plan PR that a maintainer lands before any code is written, to achieve pull requests that have had what a session's change has had before a maintainer reads them, accepting runs that cost more and a review that is a check of quality and not a guard.

## Context

Today the fix run's session has six tools: Read, Grep, Glob, Edit, Write and Bash. It can call no skill and start no sub-agent. Its prompt orders a failing test, the change, and the suites with the lint and type checks. Nothing simplifies or reviews the work before `open` opens the pull request, and a run on an enhancement writes code at once. Its pull requests 115 and 116, on issues 88 and 27, were closed unmerged for that.

The owner's rule has `/simplify` run before a change to code is committed and `/code-review` before its PR opens, and has new functionality start with a plan PR, kept separate from its code PR ([Decision 0060](0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.md)). The owner asked that the fix run follow the rule, and that its session have the tools and skills a session uses when it changes code or documents.

Those come to three things. The first is the two skills. The second is sub-agents: `/simplify` starts four, and `/code-review` starts its own at some of its levels. The third is the project's own checks: the backend's and the frontend's suites, `ruff`, `pyright`, the frontend's lint and type check, and the two checks of the docs. The fix run's sandbox already has the checks.

A session uses other things that the fix run stays without. `gh`, the hosts' command lines, a browser and the web are kept from it by Decision 0059's points 6 and 7. It has no use for `actionlint`, since it may not change a workflow, for `gitleaks`, since `push` reads its work for a credential's shape, or for mdBook and `d2`, since CI's Docs job builds the site.

[A spike](spikes/can-the-fix-run-s-session-call-a-skill-and-start-sub-agents-through-the-key-proxy.md) found that the session can be given the two tools: the pinned version of Claude Code, the key proxy and the sandbox carry both skills and the sub-agents they start. It also found three things that shape the points below. Allowing two skills doesn't keep the model from the others. Sub-agents left in the background give the session's log more than one init message, and can leave its first result with a report made before they answered. And `/code-review` runs as a fork that is offered the session's report tool: in three real sessions of three, a review the session called itself put its findings there, where the session never saw them.

## Decision

1. **The session got the two tools it lacked.** `Skill` and the sub-agent tool were added to the six. Of Claude Code's skills it could call `simplify` and `code-review` alone, and its sub-agent types were the built-in ones. A rule denied each other skill that the pinned version bundles, and `push` refused a session whose init message named a skill that was neither one of the two nor one a rule denied. Sub-agents ran inside the session's turn and never in the background, so the log held one init message and one result. The session stayed restricted: it read no user, project or local settings, had no MCP server and no web tool, and held no GitHub token.
2. **The prompt ordered both skills.** After the suites passed, the agent ran `/simplify` on its change, fixed what it raised, ran the suites again and committed. Before it reported it started one sub-agent, which ran `/code-review`, at a level the prompt named, on everything the branch had changed since `main`, and gave the session what the review raised. The agent fixed what the review raised, with a failing test first where one could be written, and its report said what had been raised and what it had left, and why. `CLAUDE.md` gave the same rule to everyone who writes code here, in the words of the owner's rule with one sentence added: a change that touched no code needed neither skill.
3. **The run said which of the two had run, by reading the log.** `pack` read the session's log for the skills' calls, the session's own and its sub-agent's, and didn't take the agent's word for them. The comment on the issue and the pull request's body said whether the work had been simplified and reviewed, and gave the agent's account of the review under the AI notice. Where the log held no review, the work was still pushed, and both said it had not been reviewed.
4. **The proxy passed what such a session sends, and no more.** A session that called the skills and started their sub-agents was recorded sending the fields, the beta values and the model the proxy already passed, so its lists stayed as they were, and so did its count of requests. Whatever it refused, it still refused.
5. **A feature started with a plan PR**, as [Decision 0060](0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.md) asked. `main`'s script decided which runs wrote the plan, and not the agent, from two facts it could read. The issue carried the label `enhancement`, which the form for an idea adds and a maintainer can add or take off. And GitHub showed no merged pull request into `main` from the issue's plan branch in this repository, `claude/issue-N-plan`. The script read that answer once, before the session started, and the run was held to it. The brief told the agent it was a plan run. The run wrote the plan, plus a Proposed decision record where it made a choice. For a small feature the plan could be no more than an entry under `## Implementation status` in its area doc, and the agent judged whether a feature was small. The run then ran the two checks of the docs, committed and reported, with the outcome `plan`. It called neither skill, since it changed no code, and its comment and its PR's body left out point 3's lines on them. `push` pushed such a run to the plan branch alone and held everything pushed there to documents, whatever the run's outcome and however it ended. `plan` was the run's one finished outcome. `open` opened the plan PR, and its body said it was part of the issue and didn't close it.
6. **Landing the plan PR was the maintainer's approval.** A maintainer read the plan on its PR. To have it changed, the maintainer wrote on the issue what to change and added `agent:fix` again, and the next run, still a plan run, changed it on the same PR. When it was right the maintainer landed it, which needed the owner's approving review as every pull request of the agent's did. `agent:fix` after that started a run that built what the plan said, from `main`, on the branch `claude/issue-N`. Its code PR closed the issue, linked the plan, and recorded in it where the implementation had departed from it. Until the plan had landed, `push` refused the branch `claude/issue-N` for an issue labelled `enhancement`, so no code could be pushed for it.
7. **An agent that found that an issue without the label asked for new functionality, or for another change the rule lists, stopped and said so**, with the outcome `needs_answer`. A maintainer could then label the issue `enhancement`, and the next run wrote the plan.
8. **An enhancement's approach was agreed on its plan PR.** `agent:fix` on an enhancement no longer waited for the approach to be agreed in the issue first, since its first run wrote no code. This changed the last sentence of Decision 0059's point 10 and nothing else in that record. A look run stayed, for talking an idea over before anything is written.
9. **Sonnet 5.5 stayed the session's model**, for the work and for the review. The skills' own sub-agents and forks asked for the session's model too.
10. **The job's log gave the session's cost**, as Claude Code reports it at the end of a session.

## Alternatives considered

- **Tell the agent in its prompt to review its own work, with no new tool.** Rejected because one session reading its own diff isn't an independent read, and the owner asked for the skills themselves.
- **A reviewer of the project's own on Opus 5.5, started by the session.** Not taken, because the owner's rule names `/code-review`, a bundled skill needs no instructions of the project's to keep, and the proxy would have had to pass Opus to the whole session, since it can't tell a reviewer's requests from the rest. It stays as a walk-back.
- **The review as a second session, run by the workflow.** Rejected for now. It runs whatever the agent does, which a skill the agent calls doesn't. It also needs a second step that holds the key, a second proxy, schema and limit, and a record, a comment and a pull request body made from two sessions. A session working in the tree the first one left can be steered by it, so the guarantee is smaller than it looks. It stays as a walk-back.
- **The review as comments on the pull request after it opens**, as the issue agent's plan first meant. Rejected because each finding would cost a maintainer a round on the issue, and the maintainer would first read work with faults already known. A workflow started by the pull request couldn't hold the key either: the `agent` environment takes runs from `main` alone.
- **Allow rules for the two skills, and no deny rule.** Rejected because Claude Code lets the model call a skill that no allow rule names, and the spike saw it load one.
- **The session calls `/code-review` itself.** Rejected because of where the fork put its findings in the spike's real sessions. A sub-agent isn't offered the report tool, and neither is a fork it starts.
- **Sub-agents in the background, with `pack` telling the log's init messages apart.** Rejected because a session then reported before its sub-agents had answered, and a second report followed in a second result.
- **Every bundled skill within the session's reach.** Rejected because some of them start many agents or long work, and the rule names two.
- **A feature's code stacked on its plan, in one PR.** Rejected because the rule keeps the two separate, and because the script would have to tell from the comments on the issue whether a maintainer had read the plan.
- **One branch for both PRs.** Rejected because the branch would have to be deleted between the two, or the second run would build on the first one's old commits.
- **Have the maintainer take the label `enhancement` off once the plan has landed**, so that the scripts read labels alone. Rejected because it is a step to remember, and the issue is still an enhancement.
- **Telling whether an issue has a plan by searching for its number.** Rejected because issues are named in passing in many documents.
- **A label of its own for the plan run.** Rejected because the owner asked that the flow follow the rule, and a label leaves it to the maintainer to remember. It stays as a walk-back.
- **`/code-review` before a plan PR opens too.** Rejected by the owner: the review is needed only where code has changed.
- **Leave the flow as it was.** Rejected by the owner.

## Consequences

- A pull request from the agent has been simplified and reviewed before a maintainer opens it, and says so.
- The review is a check of quality and not a guard. The session calls the skills and reads what they raise, and a steered session can skip them or misreport them. What guards the repository is unchanged: `push`'s checks and a maintainer's reading.
- The review runs on the model that did the work, and not on a stronger one.
- A run costs more than it did: `/simplify` can start four reviewers, and `/code-review` adds a review of its own. On a change of 62 lines in a scratch repository the two together cost about 20 cents and took about a minute. What they cost on a real change hasn't been measured, nor how many requests a real session with them sends. The workspace's spending limit stays the one bound on the total.
- A run takes longer, inside the session's own limit.
- Each newly pinned version of Claude Code has more to be recorded for: what a session with the skills and their sub-agents sends, and the skills the version bundles, since the deny rules name them one by one. A version that bundles a skill the rules don't name is refused by `push` until they do.
- The session can run no command in the background. The setting that keeps sub-agents in the session's turn turns background commands off too.
- The review reaches the agent through a sub-agent, so it rests on the session passing the order on and reading what comes back. The log shows the sub-agent's call of the skill, and not what the review did after that.
- Whatever a sub-agent runs is a child of the session's unit, so the sandbox holds it as it holds the session's own commands. A sub-agent has the session's tools but for the report's, so it can call a skill and start sub-agents of its own. The deny rules hold in it, and the proxy's count of requests and the session's limit bound what it starts.
- A feature takes two runs, two PRs and two readings by a maintainer, and its plan is on `main` before its code is written.
- The plan counts as landed when GitHub shows its PR into `main` as merged. So it is landed with GitHub's button, or by moving `main` to the PR's own head. A rebase elsewhere that changes the commits leaves the PR open and the issue on plan runs.
- A plan PR has been through neither skill. A maintainer's reading is the review it gets.
- Whether a feature is small enough for one entry under `## Implementation status` in its area doc is the agent's judgement. A maintainer who wants a fuller plan says so on the issue, as for any change to a plan.
- An issue's label decides what its runs may do, and the form the reporter chose sets it first. The script reads the label and not the rest of the rule's list. A feature a maintainer leaves labelled as a bug gets code at once, unless the agent stops and says it needs a plan. A maintainer who takes the label off gets a run that writes code, whatever plan PR is open.
- A plan run can change no `CLAUDE.md`, which the path rule refuses, and can add no diagram, which isn't a document as `push` counts them. Those stay a maintainer's. Nor can it change Hosting's area doc, `infra/README.md`, so a plan for that area goes under `docs/plans/`.

## Walk-back options

- **If a version of Claude Code the run has to pin can't carry a skill or a sub-agent through the proxy in the sandbox** — the session keeps its six tools, and a second session on Sonnet is given the reviews as its prompt.
- **If the skill's reviews are weak** — a higher level of `/code-review`, then a reviewer of the project's own on Opus.
- **If sessions skip the review** — make the review a session of its own, run by the workflow.
- **If the label misleads too often** — give the plan run a label of its own.
- **If a run costs too much** — a lower level of `/code-review`.

## Links

- [Decision 0059](0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md) — the issue agent, which this adds to and whose point 10 it changes
- [Decision 0060](0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.md) — the rule that points 5 to 8 follow
- [Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md) — how the pull request is opened
- [Spike: can the fix run's session call a skill and start sub-agents through the key proxy](spikes/can-the-fix-run-s-session-call-a-skill-and-start-sub-agents-through-the-key-proxy.md) — what was seen, and what the first real run has still to show
- [Plan: issue agent](../../plans/issue-agent.md), WS5 — the order of the work
