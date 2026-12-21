# Decision 0066 — A fix run's session has two hours, and its record says where the time went

**Status:** Proposed.

**Current architecture:** [The issue agent](../issue-agent.md).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of the fix run building a plan of several workstreams, facing sessions that end after one cycle of work because the suites take most of their time, we chose a deadline of two hours with the session stopped at two and a quarter, and a record of where each session's time went, to let a run do more than one cycle and to show what it spent, accepting a higher bound on what a steered session can spend.

## Context

Today a fix run's session is told a deadline 40 minutes after its brief is written, and is stopped at 50. Its step has 55. The key proxy passes 600 requests in a run, and the session may take 150 turns. [Decision 0059](0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md), point 11, set these: the session had about an hour.

The first build of a landed plan, for issue 30 on 2026-12-21, ended after 21 minutes of its 50 with one workstream of six built, no `/simplify` and no `/code-review`. Its report said the deadline came first. It had run the whole backend suite once, which took about 18 minutes in one process at the time. Claude Code reported a cost of 0.44 US dollars.

Nothing kept shows how those 21 minutes were spent. The session's log stays on the runner. The uploaded record holds the report, the session's tools, how it ended and which skills ran.

The owner was content to give a session much more time, the more so where the time goes on tests.

Each unfinished run needs a maintainer to add the label again. A plan of six workstreams at one a run is six labels.

## Decision

1. **A session has two hours.** The deadline in the brief is 120 minutes after the brief is written. The session is stopped at 135 minutes, and its step's limit follows from that as it does today. The job's limit stays the sum of its steps' limits and ten minutes. This changes point 11 of Decision 0059 and nothing else in it.
2. **The requests and the turns rise in step.** The key proxy passes 1,600 requests in a run, and the session may take 400 turns, each about the same share for a minute as before. A session out of turns ends in an error with no handoff, so the turns must not run out before the time does.
3. **A command still has 30 minutes at most.** No test suite needs more.
4. **The record says where the time went.** The runner notes the time each line of the session's log arrives. `pack` writes, in the step's log and in the record, the session's length, the time spent inside tool calls, and its ten longest tool calls, each as a length, the tool's name and, for a command, one word from a fixed list, or "other": the first of its words that names a test suite or a check, and failing that its first word. It also writes the turns the session took. No text the session wrote is printed.
5. **The comment says what happened.** A comment on unfinished work says the agent stopped before it finished. It says the deadline or the limit was reached only when the runner's record shows it.

## Alternatives considered

- **Keep 50 minutes and rely on the faster suite alone** — rejected because the suite at 7 to 10 minutes on four processes still leaves room for two or three cycles, and the plans the agent now builds have more workstreams than that.
- **Six hours, GitHub's own limit for a job** — rejected because the bound on what a steered session can spend rises with the session's length, and nothing yet shows a session using two hours well.
- **Upload the session's whole log** — rejected because any signed-in GitHub user can download a run's artifacts for a day, and the log holds every file and page the session read. Lengths and tool names answer the question asked.
- **Print each long command's own text** — rejected because the text is the session's, and a line of it in the step's log is one more thing to defuse.
- **Have an unfinished run start its own continuation** — rejected for now. It removes the labels a long plan needs, and it wants a cap and a design of its own.

## Consequences

- A steered session can spend for 135 minutes, 1,600 requests and 400 turns where it could for 50, 600 and 150. The spending limit on the key's workspace still bounds the whole.
- A run that uses its time costs of the order of a few dollars where one cost less than one.
- A run can hold a GitHub runner for well over two hours. The repository is public, so the minutes cost nothing.
- The first run after this shows from its record whether the time goes on tests.

## Walk-back options

- The four numbers are constants: `DEADLINE_MINUTES`, `SESSION_LIMIT_SECONDS`, `REQUESTS_MAX` and `SESSION_TURNS`. Putting them back is one change, with the tests that pin them.
- If the record shows sessions ending early with time in hand, the time was not the limit, and the prompt or the size of a plan's workstreams is the thing to change.
