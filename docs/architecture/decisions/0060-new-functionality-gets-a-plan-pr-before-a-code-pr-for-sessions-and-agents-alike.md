# Decision 0060 — New functionality gets a plan PR before a code PR, for sessions and agents alike

**Status:** Accepted (partial) (2026-12-19).

**Current architecture:** [`CLAUDE.md`, "Plan before code"](../../../CLAUDE.md#plan-before-code), and for the fix run [Issue agent](../issue-agent.md).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of a project whose code is written by AI sessions and agents, facing designs that moved away from what the owner had agreed while they were being built, we chose that new functionality or architecture changes, new dependencies, API or stable-contract changes, and changes that touch more than one subsystem get a plan PR before a code PR, approved before the code is written, so that the owner reads a design while changing it still costs a paragraph, accepting one more round before any feature's first line of code.

## Context

Today the rule is in no file of the repository. A session follows it from its own notes, and the issue agent's fix run writes a test and a change in one run, whatever the issue asks for.

Designs have moved away from what the owner agreed while they were being built. The rule of the `/preview` go-ahead did, with [Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md) written beside its code. A fix run built an enhancement with no design agreed. And one design was built before anyone asked whether it was heavier than what it guarded.

Another of the owner's projects already has a rule for this, in its `CLAUDE.md`. The owner asked for the same wording here, because the process of both projects, and this project's agent flow, are to be merged into `claude-project-discipline`. The owner also asked for this project's additions to it to be worded so that they can be made in the other project's rule too.

## Decision

1. **These changes got a plan PR before a code PR:** new functionality or architecture changes, new dependencies, API or stable-contract changes, and changes that touch more than one subsystem. Bug fixes, and refactors contained in one module, went straight to a code PR.
2. **The author wrote the plan, plus a Proposed decision record if it made a choice, then stopped** and asked the user to approve it before writing implementation code. For a small feature the plan could be no more than an entry under `## Implementation status` in its area doc.
3. **The plan's author and its reviewers each asked whether the design was the simplest that met the need.**
4. **A spike to answer an open question was fine before approval.** Its results went in the plan PR. Its code went beside the spike doc or on a branch, never in the source directories.
5. **The plan PR and the code PR were kept separate.** The code PR linked the plan and recorded in it where the implementation departed from it.
6. **The plan PR landed once it was approved, before its code PR opened.** No plan was kept on a draft PR while its work landed.
7. **The rule held for sub-agents and for the issue agent.** A sub-agent stopped after the plan commit and reported to its session. The fix run opened the plan PR and wrote no code until a maintainer had landed it, as [Decision 0061](0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) says.
8. **The rule was written in `CLAUDE.md` in the other project's words, with three additions and one change.** The additions were the small feature's plan in point 2, the question in point 3 and the landing in point 6. The change was "the source directories" where the other project's rule names its own, `src/`. Each was worded so that it could be made in the other project's rule too.

## Alternatives considered

- **Leave the rule in the session's notes.** Rejected because the issue agent never reads them, a session on another machine has none, and the owner expected the repository to hold the rule.
- **A plan PR only where a decision record is needed.** Rejected by the owner: new functionality counts.
- **The rule in this project's own words**, with an area for a subsystem and code allowed to stack on its plan in one PR. Rejected by the owner: the same wording in both projects is what lets their process be merged.
- **The other project's words with nothing added.** Rejected by the owner, who kept what this project had learned: a small feature doesn't need a full plan, a design is asked whether it is the simplest, and a plan left on a draft PR while its work lands misleads its readers.
- **Review the design with the code, as before.** Rejected because that is what let designs move during their build.

## Consequences

- The owner reads a design before anything is built on it.
- A feature takes two rounds, a plan PR and then a code PR. For the issue agent that is two runs and two readings by a maintainer.
- A small feature takes the two rounds too, with a plan PR of one entry.
- Someone has to judge which changes meet the bar. For the issue agent the issue's label says which, and a maintainer changes the label where it is wrong.
- Nothing here says what a subsystem is, which features are small, or which directories are the source ones. Each is read in its plain sense until the merged rule says more.
- The rule here differs from the other project's by its additions until they are made there.

## Walk-back options

- **If small features are still slowed for little gain** — let them go straight to a code PR, in a new record and in the rule the projects share.
- **If an issue's label often says the wrong thing** — give the plan run a label of its own, so a maintainer chooses each time.

## Links

- [Decision 0061](0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) — how the fix run follows this rule
- [Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md) — the record that was written beside its code
- [Decision 0059](0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md) — the issue agent, whose point 10 has an enhancement's approach agreed in its issue, which Decision 0061 changes
