# Spike — Can the fix run's session call a skill and start sub-agents through the key proxy

**Status:** Resolved (2026-12-20) — YES; the session calls both skills through the key proxy in the sandbox, and the first real fix run cost 42 cents.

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
  - Step 1: on a small change in a scratch repository, run `/simplify` and then `/code-review` at its two lowest levels, and note what each starts, which models its requests name, and the cost and time Claude Code reports.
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

The findings of 2026-12-19 are from the owner's laptop, with the binary of the pinned Claude Code 2.1.337, unless one says otherwise. A scripted session is one whose every answer comes from a stand-in for the API, so no model runs and nothing is spent.

The spike's code is on the branch `trial/fix-run-skills`, which is never merged. `infra/spike_record_session.py` is the recorder behind Q2 and Q3. `infra/trial_skills.py` and `.github/workflows/trial-fix-run-skills.yml` are Q4's trial. `infra/spike_real_session.py` ran Q5's real sessions.

### Q1: the pinned version gives both tools and both skills

- 2026-12-19: a restricted headless session at 2.1.337, in an empty folder, with the fix run's flags and `Skill` and `Agent` added to `--tools` and `--allowedTools`, gave an init message naming the tools `Task`, `Bash`, `Edit`, `Glob`, `Grep`, `Read`, `Skill`, `StructuredOutput` and `Write`. The init message alone names the sub-agent tool `Task`. Requests, and the tool calls in the log, name it `Agent`.
- 2026-12-19: the message listed seventeen skills: `deep-research`, `dataviz`, `update-config`, `verify`, `debug`, `code-review`, `simplify`, `batch`, `fewer-permission-prompts`, `doctor`, `loop`, `schedule`, `claude-api`, `workflow-authoring`, `run`, `run-skill-generator` and `plugin-authoring`. A session given an API key, as the fix run's is, listed sixteen: it had no `schedule`. The agent types were `claude`, `Explore`, `general-purpose`, `Plan` and `statusline-setup`.
- 2026-12-19: a sub-agent is offered `Agent`, `Bash`, `Edit`, `Glob`, `Grep`, `Read`, `Skill` and `Write`. Those are the session's tools without the report's, so a sub-agent can call a skill and start sub-agents of its own. Its requests name the session's model, and it has no web tool. The session's requests and a sub-agent's each list one tool more, `DeferredToolPlaceholder`, which no init message names. A fork's don't.

### Q2: deny rules hold the session to the two skills, and an allow list doesn't

- 2026-12-19: with `Skill(simplify)` and `Skill(code-review)` the only skill rules in `--allowedTools`, a call of `dataviz` still loaded that skill. [Claude Code's documentation](https://code.claude.com/docs/en/skills) says as much: allow rules don't limit the model to the skills they name.
- 2026-12-19: with `Skill(<name>)` in `--disallowedTools` for each of the fifteen other skills, calls of `dataviz`, `update-config` and `loop` each came back "Skill execution blocked by permission rules". That held with arguments and without, in the session and in a sub-agent. `simplify` and `code-review` still ran. `verify` and `debug` are refused whatever the rules say, because their own settings keep the model from calling them.
- 2026-12-19: the documentation gives `Skill(<name>)` as a match for the bare call and `Skill(<name> *)` as the match for a call with arguments. In scripted sessions at 2.1.337 a deny rule in either form blocked `dataviz` called both ways, and the two forms were accepted together.
- 2026-12-19: the init message lists every skill, denied or not, and 2.1.337 has no flag that chooses skills. `--disable-slash-commands` turns all of them off. A skill that a later version adds would have no deny rule. So `push` has to refuse a session whose init message names a skill that is neither one of the two nor one the deny rules name.

### Q3: what the session sends, and what its log holds

- 2026-12-19: a scripted session called `simplify`, started four sub-agents in one message, called `code-review` and reported. It and its sub-agents sent 14 requests when every sub-agent answered inside the session's turn, and 16 or 18 when one that hadn't woke the session. A first run, whose script was longer, sent 27. Each was a `POST` to `/v1/messages?beta=true` that named `claude-sonnet-5-5`. Each held the same ten body fields, `context_management`, `max_tokens`, `messages`, `metadata`, `model`, `output_config`, `stream`, `system`, `thinking` and `tools`, and the same eight beta values. The proxy passes all of them today. No request held a tool with a `type`, or a header the proxy doesn't pass on. Sent through the real `KeyProxy`, every request was answered 200 and nothing was dropped. The proxy's lists need no change for this version.
- 2026-12-19: the same scripted session at 2.1.339, 2.1.346 and 2.1.352, which were on the laptop, sent nothing the proxy refuses or drops either.
- 2026-12-19: sub-agents run in the background unless told otherwise, and the log then doesn't always hold one init message. A sub-agent that ends after the session's turn wakes the session, and each wake writes another init message and another result. Two of four scripted runs held five of each. In a real session that started two sub-agents, the session reported before either had answered, was woken, and reported again. Its first result held a report that said the work was unfinished.
- 2026-12-19: with `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` in the session's environment, sub-agents ran inside the session's turn. The log then held one init message and one result in every run that had the setting: twelve scripted, two of them Q4's on GitHub's runner, and nine real. [Claude Code's documentation](https://code.claude.com/docs/en/sub-agents) gives the variable for this. It turns background commands off too, and the fix run's prompt asks for none.
- 2026-12-19: a skill's call shows in the log as a `tool_use` block named `Skill`, whose input holds `skill` and, when the call gave them, `args`. `simplify` runs in the session's own conversation: its call's result is "Launching skill: simplify", and its instructions follow as a user message. `code-review` runs as a fork, a conversation of its own whose messages carry `parent_tool_use_id` as a sub-agent's do. The result of its call says that it completed as a forked execution, and then gives the fork's last words. `system` messages of the subtypes `task_started`, `task_progress`, `task_updated` and `task_notification` mark each sub-agent and each fork. Of a conversation two levels down, such as a fork that a sub-agent starts, the log holds the `task_started` message and nothing else.
- 2026-12-19: a session that ends its turn without its report is asked for it again in the same turn. With background tasks off, the log of a scripted session that never reported held one init message and one result, whose report was null.

### Q4: the same holds in the sandbox on GitHub's runner

- 2026-12-19: a trial workflow on the spike's branch ran the fix job's own steps as far as `check` on GitHub's `ubuntu-24.04` runner. It named no secret and no environment. It then ran one scripted session in the same sandbox, through the real `KeyProxy` with a made-up key. The session called `simplify`, started four sub-agents in one message, called `code-review`, called `dataviz`, started one sub-agent that called `code-review` itself, and reported. The trial fails unless all of that happens as the design needs.
- 2026-12-19: the trial passed, as run 50524861910 at the commit `d07d501`. The init message named the same nine tools, and sixteen skills. `dataviz` was refused and both skills ran. Seven sub-agents and forks started, none of them in the background, and the five whose commands the log holds each ran theirs. The log held one init message and one result, and the result held the session's own report. All 20 requests named `claude-sonnet-5-5` and held the fields and beta values seen on the laptop. The proxy refused none and dropped nothing. The session took one second.
- 2026-12-19: a second run of the same trial passed too: run 50525211114, at the commit `1249608`.

### What each skill starts on Sonnet 5.5

- 2026-12-19: read from the instructions each skill gave a scripted session. `simplify` asks for four review agents at once. `code-review` at `low` is one pass over the diff by the fork itself, which skips test files and gives at most four findings. With no level, at `medium` and at `high` it is one recipe: four angles read in the fork's own context, three for correctness and one for the rules in `CLAUDE.md`, and at most ten findings. `xhigh` adds two angles and a sweep. `max` alone starts sub-agents.

### Q5, first step: real sessions on a small change

The change was 62 lines in two files of a scratch repository: a small library with a `CLAUDE.md` of three rules. It repeated code the library already had, broke two of the rules, and held two wrong calculations. Each session had the fix run's flags, the two tools and the deny rules. All but the first three, which were `/simplify` and the first of each review called by the session, had background tasks off too. The laptop has no sandbox, so each was also held to its scratch folder and to a short list of git and test commands. A first session checked that: a write, a read and two commands outside the list were each refused.

- 2026-12-19: `/simplify`, one session: 27 seconds, 10 cents as Claude Code reports it, 9 requests. It started no sub-agent: it judged the diff small and read it against the four angles itself. It found the repeated code and both broken rules, mended them, ran the tests and committed.
- 2026-12-19: `/code-review low`, called by the session, three sessions: 10 or 11 seconds, 6 cents and 3 requests each. Each gave two or three findings, with both wrong calculations among them. None raised the broken rules, as the recipe says.
- 2026-12-19: `/code-review medium`, called by the session, three sessions: about 20 seconds, 7 or 8 cents and 5 requests each. In none of the three did the findings reach the session. The fork is offered the session's report tool, `StructuredOutput`, and it put its findings in a call of that tool. The session's call of the skill returned "Skill execution completed" and no more, and each session reported that it had been given no findings. A scripted session showed that a report the fork makes doesn't become the session's. At `low` the fork answered in words all three times, and nothing in Claude Code makes it.
- 2026-12-19: `/code-review medium`, called by one sub-agent that the session starts for it, four sessions: 29 to 37 seconds and 10 to 12 cents each. The findings reached the session every time, five to eight of them, with the broken rules among them. A sub-agent isn't offered the report tool, and neither is a fork it starts, which a scripted session showed. The log holds the sub-agent's `Skill` call and its result.
- 2026-12-19: every request of every real session named `claude-sonnet-5-5`. None named a smaller model.
- 2026-12-19: on that change the two skills together cost about 20 cents and took about a minute, so the session's limit of 50 minutes isn't in question there. What they cost on a real change is for the first real run to say. The spike's twenty real sessions, those of Q1 and Q2 among them, cost about 1.50 dollars between them, as Claude Code reports it at the end of each.

### Q5, second step: the first real runs

On 2026-12-20, on GitHub's runner, from `main`. The cost is what Claude Code reports at the end of the session, and the requests are the key proxy's count less the nine of the sandbox check.

- Issue 88, a bug, run 50667330564: a fix run. The session took 5 minutes 32 seconds, 26 requests and 42 cents, and wrote 90 messages to its log. The log shows both skills ran, `/code-review` at `medium` by a sub-agent. The agent's account names four findings from the review, one of them mended with a test written first. It pushed four commits and the run opened pull request 130.
- Issue 30, an enhancement, run 50657113798: a plan run, which calls neither skill. 1 minute 41 seconds, 11 requests, 35 cents and 57 messages. It wrote a plan and a decision record, and the run opened pull request 128.
- Issue 27, an enhancement, run 50667577677: a plan run. 25 seconds, 7 requests, 7 cents and 25 messages. It judged the feature small and wrote its plan as an entry in an area doc. The run opened pull request 129.

Every session ended inside a tenth of its 50 minutes, and the proxy refused no request.

## Outcome

YES. A restricted session of the pinned Claude Code calls `/simplify` and, through one sub-agent, `/code-review` in the sandbox and through the key proxy, is held to those two skills by deny rules, and its log says which ran. Decision 0061 was written from Q1 to Q4 and accepted on 2026-12-20, once the first real runs had gone as it says. A real fix run with both skills cost 42 cents and took under six minutes, so neither the review's level nor the session's limit needed changing.

