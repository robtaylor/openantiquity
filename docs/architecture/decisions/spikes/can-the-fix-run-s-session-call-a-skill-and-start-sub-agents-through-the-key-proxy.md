# Spike — Can the fix run's session call a skill and start sub-agents through the key proxy

**Status:** Open. Time-box: one day of work. Stop if Q1 hasn't passed by the end of it.

<!--
At resolution, update Status to one of:
  Resolved (YYYY-MM-DD) — YES; <one-line outcome>
  Resolved (YYYY-MM-DD) — NO; <one-line outcome>
  Resolved (YYYY-MM-DD) — PARTIAL; <one-line outcome>
And fill in the Outcome section below. A resolved spike is never deleted
or archived; the decision that follows from it cites it.
-->

## Question

Can the fix run's session, at a version of Claude Code the run can pin, call the `simplify` and `code-review` skills and start the sub-agents they need, in the sandbox and through the key proxy?

## Why this is in question

[Decision 0061](../0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) gives the session both tools and has it call two skills. Four things about that are unknown.

- The run pins Claude Code 2.1.337. The two tools and the bundled skill were seen on 2.1.352 alone, on the owner's laptop on 2026-12-18, in a session that called neither.
- The key proxy passes only the fields, beta values and models that a session with no skill and no sub-agent was recorded sending ([Issue agent, "The key"](../../issue-agent.md#the-key)). What a sub-agent's requests carry hasn't been recorded.
- `pack` and `push` expect one init message in the session's log, and hold the session to the tools that message names. What the log holds when sub-agents run hasn't been seen.
- What `/code-review` starts at each of its levels, which models its requests name, and what it costs aren't known.

## Approach

Sub-questions, cheapest first. A later one is tried only if the one before passes.

- **Q1.** Does a pinned version give a restricted headless session the two tools and the two skills?
  - Step 1: start a session at 2.1.337 with the fix run's flags and the two tools added, and read its init message. If it lacks them, find the oldest later version that has them.
  - Step 2: read the names the init message gives the tools, since `push` compares those names.
- **Q2.** Can the session be held to what the decision gives it?
  - Step 1: try a permission rule that allows the `simplify` and `code-review` skills and no other, with nobody to answer a prompt.
- **Q3.** What does such a session send, and what does its log hold?
  - Step 1: teach the scripted stand-in for the API to answer with a call of each skill and a call of the sub-agent tool, and to answer the sub-agents' own requests.
  - Step 2: run the session against it and record each request's fields, beta values and model, and the count of requests. List what the proxy refuses today.
  - Step 3: count the init messages in the log, and note how a skill's call shows there, for `pack` to read.
- **Q4.** Does it hold in the sandbox on GitHub's runner?
  - Step 1: a trial run of the fix job with the scripted sessions and no secret, as the trials of 2026-12-09 were.
- **Q5.** What does a real session with both skills cost, and how long does it take?
  - Step 1: on a small change in a scratch repository, run `/simplify` and then `/code-review` at its two lowest levels, and note what each starts, which models its requests name, and the cost and time Claude Code reports. Run `/code-review` once more on a change to documents alone, as a plan PR is.
  - Step 2: after the build, read the same for the first real run.

## Decision matrix

| Outcome | Means | Action |
|---|---|---|
| Q1 fails at every version | Claude Code gives a restricted headless session no skill or no sub-agent | Decision 0061's first walk-back: the session keeps its six tools, and a second session is given the reviews as its prompt. The decision is rewritten before it is accepted |
| Q1 passes, Q2 fails | The tools work and can't be narrowed | The owner chooses: every bundled skill and built-in sub-agent type within the session's reach, or the walk-back |
| Q1 and Q2 pass, Q3 or Q4 fails | The proxy or the sandbox can't carry what sub-agents send | The same walk-back, unless what is refused can be passed without loosening what the proxy guards |
| Q1 to Q4 pass | The design can be built | Build the plan's WS5, with the level of `/code-review` that Q5's first step points to. The spike resolves YES once Q5 is written down |

## Findings

- 2026-12-18: a restricted headless session of Claude Code 2.1.352 on the owner's laptop, in an empty folder, with the fix run's flags and `Skill` and `Agent` added to `--tools` and `--allowedTools`, gave an init message naming the tools `Task`, `Bash`, `Edit`, `Glob`, `Grep`, `Read`, `Skill` and `Write`. The sub-agent tool is asked for as `Agent` and named `Task` there.
- 2026-12-18: the same message listed twenty skills, `simplify` and `code-review` among them, and the sub-agent types `claude`, `Explore`, `general-purpose`, `Plan`, `statusline-setup` and `web-fetch`. It listed none of the laptop's own skills or agents. The session called no skill and started no sub-agent.
- 2026-12-18: the `simplify` skill's own instructions, read in a session on the laptop, have it start four review agents at once.

## Outcome

