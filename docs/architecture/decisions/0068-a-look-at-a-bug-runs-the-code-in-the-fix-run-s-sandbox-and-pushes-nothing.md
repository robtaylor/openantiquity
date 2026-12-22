# Decision 0068 — A look at a bug runs the code in the fix run's sandbox and pushes nothing

**Status:** Proposed.

**Current architecture:** [The issue agent](../issue-agent.md).

**TL;DR.** In the context of a look run that answers an issue from reading alone, facing bugs that can only be confirmed by running the code, we chose to send a look at an issue labelled `bug` through the fix run's sandbox as a run of its own kind that pushes nothing, to achieve an answer that says what was run and what it showed, accepting that such a look takes longer and spends the API key.

## Context

Today the label `agent:look` starts the look run on any issue. Its session has three tools, `Read`, `Grep` and `Glob`, and runs in a job with no sandbox, where the owner's Claude login token is in the process's environment and the job's GitHub token is in the checkout. It can run nothing, and its answer is only as good as what it read. The fix run is the only run that executes anything. Every command of its agent runs in a sandbox, its API key stays in a proxy on the runner's side, and it writes a failing test before it fixes a bug. The forces:

- **A bug is confirmed by running it.** The flow is meant to confirm a bug with its reporter before fixing it. That conversation happens on looks, and a look can only guess whether the code does what the report says.
- **The look's job can't be given a shell.** A command there could read the login token and the GitHub token, and the issue's text is written by anyone.
- **The sandbox exists.** The fix run's job already installs the tools, starts the database, checks the sandbox, runs a session with a shell and the suites, records what the session did and how long it took, and gives it a guarded way to read the web.
- **A run that executes pays with the API key.** The fix run's key is from a Console workspace with a spending limit. The three runs whose cost was logged came to between 7 and 42 cents each.
- **A reading look is quick and costs nothing more.** It has ten minutes and runs on the owner's plan. An idea, or a question, needs nothing run.
- **A maintainer starts every run.** Both labels are a maintainer's to add, and the fix run already reads an issue's text with a shell in reach.

## Decision

1. **A look at a bug is a confirm run.** When a maintainer adds `agent:look` to an issue that carries the label `bug`, the fix run's workflow takes the event, and the look run's workflow leaves it. Both read the issue's labels from the event that started them, so exactly one of the two takes it. The gate writes the kind `confirm`. A look at any other issue is the look run as it is. This changes Decision 0059's points 5 and 8 for a look at an issue labelled `bug`, and nothing else in that record.
2. **It runs as a fix run's session runs, from `main`.** The same job, sandbox, key proxy, check, fetcher and tools, and the same record of what it fetched and where its time went. It always works on `main`'s code, never on the issue's branch, which may hold an earlier run's unreviewed work. A confirm run and a fix run on one issue share a queue, so neither runs beside the other.
3. **Its task is to find out, not to fix.** The brief tells the agent to reproduce what the issue reports: to run the code, to add logging or a test where that shows the fault, and to say what it ran and what it saw. It is told to fix nothing and to call neither skill.
4. **It pushes nothing.** `push` sends no commit of a confirm run's to GitHub, whatever the run reports and however its session ended, and a run that committed is not failed for it. No pull request is opened. What the agent wrote is in the run's artifact for a day, as a fix run's is, and nowhere else.
5. **It reports one of three outcomes.** `confirmed`, with the steps or the test that show the fault; `cannot_reproduce`, with what was tried; or `needs_answer`, with the question for the reporter. No other kind of run can report `confirmed`, and a confirm run can report nothing else.
6. **The comment gives the agent's account.** It says the run was a look that ran the code, gives the outcome and the agent's summary under the checks a fix run's summary gets, and names the hosts the session fetched from. For `confirmed` it says how a maintainer has the bug fixed. The label comes off.
7. **The agent is told it has 45 minutes.** The brief gives a confirm run that deadline. The limits that stop a session, on its time, its turns and its requests, are the fix run's.
8. **The fix still waits for a maintainer.** A confirmed bug is fixed when a maintainer adds `agent:fix`. That run is a fix run as it is today, and it reads the issue with the confirm run's comment in it.

## Alternatives considered

- **Give the look run's session a shell** — rejected because its job has no sandbox, and a command could read the owner's login token and the job's GitHub token.
- **Every look runs in the sandbox** — rejected for now because a look at an idea or a question needs nothing run, and would wait minutes and spend the key for it.
- **A workflow of its own for the confirm run** — rejected because it would copy the fix run's gate and its sandbox steps, several hundred pinned lines, to change a brief and drop a push.
- **A third label for a run that reproduces** — rejected because each label is one more step for a maintainer, and the issue's own `bug` label already says which looks need it.
- **Use `agent:fix` whenever a bug must be run to confirm it** — rejected because a fix run goes on to change code and open a pull request, which is too much to ask before the reporter has been heard.
- **Keep the confirming test on the issue's branch for the fix run to start from** — rejected for now because it makes a look a run that pushes, and ties it to the issue's branch, its handoff and the check for a branch older than a landed plan. A fix run writes its own failing test.
- **Limits of its own on a confirm run's session** — rejected for now because the limits on time, turns and requests are set in three modules that know nothing of a run's kind, and the deadline in the brief is the one the agent works to.
- **A sandbox built for the look alone** — rejected because the fix run's is already reviewed, checked on every run and seen on GitHub's runner.

## Consequences

- A look at a bug can say "I ran this and saw that".
- Such a look takes the fix job's setup before its session starts, about two minutes in trials, and is told to finish within 45 minutes. A reading look has ten minutes in all.
- Each one spends the API key, within the workspace's limit. The reading look still runs on the owner's plan, so the login token stays in the `agent` environment.
- The form a reporter picks sets the `bug` label, so the reporter's choice decides which of the two looks a maintainer's label starts. Both are built for text a stranger wrote, and only the costlier one spends the key.
- A steered confirm run can do less than a steered fix run, since nothing of it is pushed. It can spend as much, since the session's limits are the same.
- A confirm run waits behind a fix run on the same issue, for hours if that run is long. GitHub keeps one run waiting for an issue and drops an older one that was waiting, which then posts nothing and leaves its label on.
- Confirm runs on different issues run at the same time. Reading looks run one at a time.
- A confirm run reads the web through the fetcher, as every session of the fix run's does. The reading look still can't.
- The fix run's workflow gains a kind, and each of its jobs has one more case to handle.
- An issue with the wrong label gets the wrong look until a maintainer changes the label and adds `agent:look` again.

## Walk-back options

- **If confirm runs cost or take too much** — take `bug` out of the gate's rule, and every look is a reading look again.
- **If reading looks prove too weak everywhere** — send every look through the sandbox, and retire the look run's workflow, its login token and its lockdown self-test.
- **If fix runs keep rewriting a test a confirm run already wrote** — have the confirm run push its test to the issue's branch with a handoff, as an unfinished fix run does.

## Links

- [Decision 0059](0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md) — the issue agent's design. Its points 5 and 8 say the look run executes nothing and uses the owner's login token, which this record changes for a look at a bug.
- [Decision 0061](0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) — the session's tools, and how a run's kind is decided in the gate.
- [Decision 0062](0062-the-fix-run-reads-the-public-web-through-a-guarded-fetcher-on-the-runner-s-side.md) — the fetcher.
- [Decision 0066](0066-a-fix-run-s-session-has-two-hours-and-its-record-says-where-the-time-went.md) — the session's limits and the record of its time.
- [Plan: issue agent](../../plans/issue-agent.md), WS9 — the order of the work.
