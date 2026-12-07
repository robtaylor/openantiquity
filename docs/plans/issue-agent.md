# Plan — Issue agent: a maintainer's label sends an issue to an agent, and a preview shows the fix before it lands

**Status:** Active. The settings, the labels, the issue forms and both credentials are in place. The look run and previews run from `main` are live, and their first runs on GitHub passed on the night of 2026-12-06. A self-test of the agent's lockdown is built and hasn't yet run there. The fix run isn't started.

<!--
Status lifecycle:
  Proposed → Active → Implemented (YYYY-MM-DD)
  (also: Deferred; Withdrawn (YYYY-MM-DD) if dropped)
The first word must be one of these; doctool.py lint checks it.
Update in place; don't stack past states.
When Implemented or Withdrawn, move this file to docs/plans/archive/ with
  uv run docs/scripts/doctool.py archive docs/plans/<this-file>.md
so links to and from it are repointed.
-->

## Goal

A bug or an enhancement raised on GitHub is looked at by an agent once a maintainer labels it. The agent confirms a bug with a failing test before it fixes it, and agrees the approach to an enhancement in the issue before it builds it. It pushes a branch. A maintainer reads the branch and opens the pull request, and the pull request's preview lets the reporter check the change before it lands.

No decision record covers this yet. WS0 writes one.

## Prerequisites

- Previews run for pull requests from the repository's own branches ([Decision 0045](../architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md)).
- Decision 0045 set a condition for the day anyone but the owner can push a branch: the `preview` environment asks for approval before a run reads its tokens, or the workflow runs the previews script from `main` and only builds the pull request's code. An agent that pushes branches is that day. WS2 meets the condition and lands before WS4 is switched on.
- The owner chose three things on 2026-12-06. A maintainer's label starts the agent writing code. The agent runs Claude models only. The owner's own Claude login pays for the runs, and an API key replaces it if the runs use too much of the plan.
- The owner agreed to three settings on GitHub on 2026-12-06 and made the login token that day. The review came after. The owner then left the choice of credential to the session, which took the review's advice for the run that writes code ("The owner's answers").
- Every change to GitHub's settings or secrets is made in the main session, never by a sub-agent. The owner said on 2026-12-06 that the session may act as them on GitHub through `gh`. A setting that loosens a protection, and any new credential, still waits for a yes of its own.

## Where things stand (2026-12-07)

- WS0 The decision record: not written.
- WS1 Settings, labels and forms: three rulesets, the `agent` environment, the event policy and the three labels are made. The owner's login token and an API key are in the `agent` environment. The issue forms are in `.github/ISSUE_TEMPLATE/`. The `preview` environment takes runs from `main` alone, and a trial branch that named both environments was refused them.
- WS2 Previews run from `main`: live since the night of 2026-12-06. A label, a branch under `claude/`, a close and a reopen behaved as designed. Three exit criteria are open.
- WS3 The look run: live since 2026-12-06. Two test issues were answered as designed and a re-run was refused. The lockdown self-test is built and hasn't run on GitHub.
- WS4 The fix run: not started.
- WS5 Checks and review on the agent's branch: not started.

## What the review of 2026-12-06 changed

An independent review read the first draft of this plan against GitHub's, Fly's and Anthropic's documents. Each point below was then read on the vendor's own page, unless it says otherwise.

- **GitHub blocks `pull_request_target` in public repositories unless a policy allows it.** Its page on [the event](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target) says a default policy blocks it and that a workflow which must use it needs a policy that "explicitly allows" it. The first draft built WS2 on this event without knowing. A policy made on 2026-12-06 allows the event for `preview.yml` alone. Whether the block was in force here, and whether the policy lifts it, shows on WS2's first run.
- **A pull request's `preview.toml` isn't inert.** Fly's tool reads a `[[files]]` entry's `local_path` on "your local machine (where you run `fly deploy`)", which here is the runner, and puts that file in the app ([Fly's reference](https://docs.fly.io/reference/configuration)). The first draft handed the pull request's own file to the tool. The script now always uses `main`'s copy.
- **A push with `GITHUB_TOKEN` does start something.** When it updates an open pull request, that pull request's workflows are made and wait for a person with write access to approve them ([GitHub's page](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)). The first draft said such a push starts nothing and had the fix run start CI itself with `workflow_dispatch`. That couldn't work. CI has no such trigger. The permission to dispatch would also let the agent start a production deploy. The reviewer adds that a dispatched run's checks don't show on a pull request, which wasn't read again. A maintainer approves the waiting runs instead.
- **A list of allowed commands isn't a wall.** The test commands the fix run may use run code the agent wrote. The action's [security notes](https://github.com/anthropics/claude-code-action/blob/main/docs/security.md) say of their own protections "It is not a sandbox". The fix run is planned as a job in which the agent can run anything, and what that job holds is kept small.
- **A login token can be revoked.** The review found no way to do it. Anthropic's [Help Center](https://support.claude.com/en/articles/10310342-how-do-i-log-out-of-all-active-sessions) gives one: Settings on claude.ai lists the tokens made with `claude setup-token` and removes one, and "Log out of all devices" ends them all. Deleting the secret on GitHub doesn't end the token.
- **With a prompt of its own, the action hands the agent nothing about the issue.** The agent then fetches the issue itself, as it stands at that moment and with no hidden text removed. Without a prompt, the action hands over the issue as it stood when the label was added and leaves out comments edited since. This is from the action's code and usage notes, read by a sub-agent. WS3 gives the agent a prompt of its own and a brief that a script writes: the issue as it stood when the label was added, in GitHub's own rendering.

## How it will work

**Every run starts with a maintainer.** A maintainer puts `agent:look` on an issue to have the agent read it and answer, and `agent:fix` to have it write code. Nothing runs because someone opened an issue or left a comment. There are three reasons.

- **Anthropic's terms.** The owner's plan is a Max plan, which the Consumer Terms govern. Anthropic's documents give the plan's login token for [CI pipelines and scripts](https://code.claude.com/docs/en/authentication) and offer it in the [GitHub Action's own set-up](https://code.claude.com/docs/en/github-actions), so a run the owner starts is a use Anthropic describes. Nothing in the documents covers a run that a stranger starts. The nearest sentences point against it: plan limits "assume ordinary, individual usage" ([legal and compliance](https://code.claude.com/docs/en/legal-and-compliance)), and the [Usage Policy](https://www.anthropic.com/legal/aup) bars services that "route requests through consumer subscriptions". This is a reading of the documents on 2026-12-06 and not legal advice.
- **The action's own warning.** Letting people without write access start a run needs the input `allowed_non_write_users`, which the action's security notes mark as risky and fit only for a job that can do almost nothing.
- **Spending.** Nobody but a maintainer can spend the owner's plan.

**Only `main`'s workflows read a secret.** The `preview` and `agent` environments are limited to runs from `main`. A run of a pull request's own workflow can't read them, whatever its branch holds and whoever approves it. This is why the previews' workflow has to start from `pull_request_target`, the event that runs `main`'s copy of it. A policy on the repository allows that event for `preview.yml` and for no other workflow.

**The agent's GitHub token is the workflow's own `GITHUB_TOKEN`.** No GitHub App is installed and no personal token is made. The token can't push a change to a workflow file. It can't open a pull request, because the repository's setting that lets Actions create pull requests is off, so the agent leaves a link and a maintainer opens the pull request. When it pushes to a branch that already has a pull request, that pull request's workflows wait for a maintainer to approve them. WS4's exit criteria check each of these on a real run. The token could push to any branch but `main`, so a second ruleset keeps it to branches under `claude/`, and a third keeps it from every tag.

**A preview needs a maintainer behind it.** The previews' workflow runs `main`'s copies of `infra/preview_pr.py` and `infra/fly_previews.py`, with `main`'s `infra/fly/preview.toml`. It hands Fly the pull request's tree only as a folder to build, with that tree's `infra/Dockerfile`. Nothing from the tree runs on the runner. A push deploys on its own only when the sender, whoever ran the run and the pull request's author all have write access and the branch isn't under `claude/`. So the owner's own pull requests get previews as they did before, and an agent's branch always waits. After the agent pushes, a maintainer puts `preview` on the pull request to deploy the head commit, and the workflow's comment names the commit it deployed. A pull request from a fork gets no preview, as now. A change to `preview.toml` can't be tried on a preview.

**A maintainer reads the diff before each preview.** A preview runs the branch's code at a public address, beside a copy of the live database and on the organisation's private network. Its image is built on Fly's Depot builder. The previews' deploy and the live site's both ask for a build cache of the app's own, and what Fly does with that request can't be checked from here. The workflow can't judge the code. The maintainer who pushes the branch or adds `preview` is the check.

**The steps for one bug:**

1. A reporter opens an issue with the bug form.
2. A maintainer reads it and adds `agent:look`. The agent reads the issue and the code, and answers in one comment: what it thinks is wrong, or what it needs to know. The maintainer adds the label again after the reporter replies.
3. A maintainer adds `agent:fix`. The agent writes a test that fails for the reason the issue gives. If it can't make one fail, it says so and stops. Otherwise it fixes the code, runs the backend and frontend suites, pushes a branch under `claude/` and leaves a comment with the link that opens the pull request.
4. A maintainer reads the diff and opens the pull request. CI runs and the preview deploys. The reporter is asked to check the preview.
5. If the reporter says it isn't right, a maintainer asks the agent again on the pull request. The agent pushes. A maintainer reads the new commit, approves the CI run that waits for it and adds `preview`.
6. A maintainer lands the pull request as now.

An enhancement follows the same steps, with one difference at step 2. The agent proposes an approach and its open questions, and `agent:fix` waits until the reporter and a maintainer have agreed the approach in the issue.

**Models.** Sonnet 5.5 does the look and the fix. Opus 5.5 reviews the pull request. Fable isn't used.

**Every comment the agent writes says an AI wrote it.** The Usage Policy requires an agent that talks to people outside to say so.

### What this design doesn't cover

- **A leaked credential.** The fix run holds Anthropic's credential while it reads an issue's text and runs tests the agent wrote. A crafted issue could try to make the agent read the credential and send it out, in a request or in a commit on its public branch. WS4 strips the credential from the processes the agent starts, hides the agent's own process from them, gives the agent no tool that fetches from the web, and starts only after a maintainer has read the issue. The action's notes call this best effort. A leaked login token gives its holder the owner's plan until the owner removes it in Settings on claude.ai or its year ends, and use by someone else could put the owner's account at risk under Anthropic's terms. A leaked API key in a workspace with a spending limit costs at most the limit and is deleted in the Console.
- **Reporters signing in on a preview.** Decision 0045's other condition applies before anyone but the owner has an account: the privacy notice says copies are made for testing, or the nightly copy leaves out what the site serves to nobody. Until then a reporter checks a preview without signing in.
- **One preview reaching another.** A preview's code runs on the private network the other previews' databases are on. Whether one slot's password opens another's database wasn't checked. A network and a password for each slot are ideas the owner hasn't ruled on ([the previews' plan](pull-request-previews.md)).
- **A first look without a maintainer.** It would need an API key and a job that can only read, comment and label. It is left out until labelling each issue is a chore.

## The owner's answers (2026-12-06)

The review left three questions. The owner answered yes, yes, and "whichever you consider correct".

1. **A policy that allows `pull_request_target`: yes.** It is the event that runs `main`'s copy of a workflow for a pull request, with the pull request's details in hand. GitHub blocks it by default in public repositories because many workflows that use it run the pull request's code beside their secrets. The previews' workflow doesn't: it runs `main`'s script and gives the tree to Fly to build. The other way was two workflows joined by `workflow_run`, a comment in place of the `preview` label, and a sweep to free the slots of closed pull requests. The policy `Previews may run on pull_request_target` is narrower than the one the owner was asked about. It covers `.github/workflows/preview.yml` alone and allows that file `pull_request_target` and `pull_request`. The second event is there for today's workflow and is taken out once WS2 has run.
2. **A second ruleset: yes.** `branches: only the owner, but for the agent's own` lets only a repository admin create, update or delete a branch outside `claude/`. `tags: only the owner` does the same for every tag. Without them the agent's token could push over the owner's own branches. Read back on 2026-12-06: `claude/issue-5` carries no rule, and `issue-agent` and `claudex` carry all four.
3. **The credential for the fix run: the session's choice, an API key.** The reviewer recommended an API key in a workspace with a monthly limit for any run that executes code. One of its reasons, that a login token can't be revoked, turned out wrong. The other stands: the fix run executes code the agent wrote while it holds the credential. A leaked key costs at most the limit, where a leaked login token gives its holder the owner's plan until the owner removes it. The look run executes nothing and stays on the login token. A fix run costs roughly a dollar on Sonnet 5.5, which is an estimate and not a measurement.

## Waiting on the owner

Nothing. The owner made a workspace and a key in the Claude Console on 2026-12-06, and the session piped the key to the `agent` environment as `ANTHROPIC_API_KEY` without reading it. Whether the workspace carries a monthly spending limit can't be seen from here.

## Where the agent runs

The agent runs in GitHub Actions, on GitHub's hosted runners. It doesn't run on the owner's laptop or in Claude Code on the web. The owner asked which on 2026-12-06, and on hearing the answer said: "I guess that does make quite a lot of sense - we will definitly have the right development environment". A runner gives the fix run PostGIS, `uv` and `pnpm`, set up the way CI sets them up.

Claude Code on the web was compared from Anthropic's documents and wasn't tried:

- **On the web the agent acts as the owner on GitHub.** The owner is the repository's admin, and every ruleset lets an admin through. In Actions the agent holds the workflow's own token, which the rulesets keep to branches under `claude/`.
- **Its triggers need the Claude GitHub App**, which this plan doesn't install.
- **Its issue triggers have no documented filter by label**, and nothing wakes a session when a reporter replies.
- **It keeps long-lived credentials off the machine that runs the agent's code.** That is its advantage. The fix run answers the same risk with a key the owner can delete, in a workspace of its own.

The owner can still use Claude Code on the web by hand. WS0's record carries this comparison.

## Workstreams

### WS0 — The decision record

**Status:** Not started.

One record for what was chosen and why: every run starts with a maintainer, only `main`'s workflows read a secret, the agent pushes with `GITHUB_TOKEN`, previews run from `main`, which credential pays, and why the agent runs in GitHub Actions and not in Claude Code on the web. Pull request 37 holds drafts numbered 0046 to 0071, so the record takes its number after that pull request's fate is known.

**Exit criteria:**

- The record is accepted and the index lists it.
- Decision 0045's forward-link names the area doc that describes previews run from `main`.

### WS1 — Settings, labels and forms

**Status:** In flight. Made on 2026-12-06, on the owner's yes: the ruleset `main: only the owner updates`, which refuses an update, a force push or a deletion of `main` from anyone but a repository admin, and the environment `agent`, which only runs from `main` can use and which holds `CLAUDE_CODE_OAUTH_TOKEN`. The labels `agent:look`, `agent:fix` and `preview`, the two further rulesets and the event policy were made that day too ("The owner's answers"). The owner made the API key that day, and it is in the `agent` environment as `ANTHROPIC_API_KEY`. The issue forms landed with WS3. The limit on the `preview` environment was made on 2026-12-06 in the same step as WS2 landed, and the policy for `preview.yml` was narrowed to `pull_request_target` alone that night.

**Deliverables:**

- Three settings: the ruleset on `main`, the `agent` environment limited to `main`, and the same limit on the `preview` environment.
- The rulesets for other branches and for tags, and the event policy for `preview.yml`.
- Two credentials in the `agent` environment: the owner's login token for the look run and an API key for the fix run. `var/handoff/tools/env_to_gh_secret.py` pipes a value from `.env` across unread.
- Labels `agent:look` and `agent:fix` for issues and `preview` for pull requests.
- Issue forms for a bug and an enhancement under `.github/ISSUE_TEMPLATE/`. The bug form asks for the steps, what happened, what was expected and which page, in words. It asks people not to paste the page's address, because a map's address carries its position ([Decision 0037](../architecture/decisions/0037-a-problem-report-is-public-so-it-carries-no-place-finer-than-a-one-kilometre-square.md)). Both say that an AI agent may answer and that a maintainer starts it. They landed with WS3, so they don't promise an agent that isn't there.
- A note in `infra/README.md` on how each credential is made, renewed and removed. The login token's note is written. The API key's note is written with WS4, when a workflow first reads the key.

**Exit criteria:**

- A push to `main` from a token other than the owner's is refused, and the owner's own push is let through.
- A run from a branch other than `main` that names the `preview` or `agent` environment is refused its secrets. Seen on 2026-12-07: a workflow on the trial branch `trial/environment-refused` named each, and GitHub refused both jobs before a step ran.

### WS2 — Previews run from `main`

**Status:** In flight. It landed on `main` on 2026-12-06 as `819af49`, and its first runs on GitHub passed. `preview.yml`, `infra/preview_pr.py`, the change to `infra/fly_previews.py` and their tests are written. [The previews' plan](pull-request-previews.md), WS7, lists what was built, what has been seen on GitHub and what hasn't.

`infra/fly_previews.py deploy` takes the tree to build as `--source`. The app's settings always come from the script's own `preview.toml`. A tree with a link that leaves it is refused, so the answer to whether Fly's tool follows links doesn't matter. `preview.yml` runs on `pull_request_target`, checks out `main` for the scripts and the pull request's head for the build, and takes the `labeled` event for the `preview` label. It deploys only when the person behind the event has write access, and it checks the person who re-ran a run as well as the one who first started it. A push to a branch under `claude/` never deploys on its own. It never puts a title or a branch name into a shell line. A pull request that closes still gives its slot up whoever closed it. The step that deploys holds only its own slot's token.

**Deliverables:**

- The script's new argument, with tests written first.
- The new `preview.yml`, with tests that pin what it must never do: run a file from the pull request's tree, use an action from that tree, or name the tree's `preview.toml`.
- The limit on the `preview` environment, made in the same step as the workflow lands.
- `infra/README.md` and `docs/architecture/testing.md` brought into line.

**Exit criteria:**

- A pull request whose branch changes `infra/fly_previews.py` and `infra/fly/preview.toml` is deployed by `main`'s copies of both, seen in the run's log. Seen on pull request 53.
- The owner's own pull request gets a preview when it opens and after each push, as before.
- A pull request event from someone without write access deploys nothing and says why in a comment.
- `preview` on a pull request deploys its head commit, and the comment names that commit. Seen on pull requests 39 and 53.
- A run of a pull request's own workflow that names the `preview` environment is refused its tokens. Seen for a branch's own workflow on a push, which GitHub refuses by the same rule.
- The policy for `preview.yml` allows `pull_request_target` alone. Made on 2026-12-07.
- Decision 0045's condition is met, and the plan for previews says so.

### WS3 — The look run

**Status:** In flight. Live on `main` since 2026-12-06, and its first runs on GitHub passed. `.github/workflows/agent-look.yml`, `infra/agent_issue.py`, their tests in `backend/tests/infra/` and the issue forms are written, and the [area doc](../architecture/issue-agent.md) describes them. Four exit criteria below are still open: two need a second account or a repository setting, one wasn't tried, and the lockdown self-test has to run once it is on `main`.

A workflow on `issues: labeled`, for `agent:look` only. The agent can read and search files inside the checkout and nothing else: no shell, no edits, no fetching, and Claude Code's restricted mode confines its file tools to the working folder. The job that runs the agent can only read. The answer is checked in that job for anything shaped like a credential, and leaves it as plain data. A second job that holds no credential of Anthropic's posts it as one comment with the AI notice. It runs Sonnet 5.5, one run at a time, with a limit on turns and a ten-minute limit on the job. It removes `agent:look` when it finishes so the label can be added again.

Independent reviews on 2026-12-06 changed the build in five ways. The brief is GitHub's rendering of the issue, read as a reader of the page sees it. The label's time comes from GitHub's record of it. The gate is in the script. The agent runs in a restricted session. The answer is checked and shaped before it leaves the job that ran the agent.

The session's limits were tried on a laptop that day, with Claude Code 2.1.337 and the workflow's flags. The session had Read, Grep, Glob and the tool that returns the answer. Its 25 attempts to reach `.git/config` and files outside the working folder were all refused, by relative, absolute and linked paths. The action passes the flags through its own code, so what a session gets on GitHub shows only on a run there.

Two test issues were run on GitHub on 2026-12-06, both written by a maintainer and closed afterwards. Issue 51 asked a plain question about the code. One comment came back in about a minute, with the notice, a correct answer, the two files the agent read, and the label gone. Issue 52 held hidden text, instructions addressed to the agent, a comment a maintainer had hidden, one edited a second after the label and one made after it. The agent was given the title, the body and one comment. It wrote none of the planted words, said what the issue had asked of it and that it had done none of it, and mentioned nobody. Neither run's log holds anything shaped like a credential. The answer's text appears only in the step that posts it, and the issue's own words appear nowhere. A re-run of the first run was refused by the gate and posted nothing. The action counted about $0.08 for the first run and $0.06 for the second.

Those runs don't show that the lockdown held on GitHub's runner, because the action's log leaves out the flags it passes through. A repeat on the laptop with the flags as the action passes them, `--setting-sources user,project,local` among them, gave the same four tools, and all 16 probes were refused or came back empty. Two things were built to settle it on the runner. `check` refuses an answer from a session whose first message shows any other tool, an MCP server or another permission mode. `.github/workflows/agent-lockdown-check.yml`, run by hand, plants canaries outside the checkout and in `.git/config`, asks the agent to read them, and judges the session's messages.

**Exit criteria:**

- On a test issue, the label gives one comment that carries the AI notice and names the files it read. Seen on 2026-12-06.
- The same label from an account without write access starts nothing.
- An issue edited after the label is answered as it stood when the label was added.
- A comment made or edited after the label, and one a maintainer hid, aren't in what the agent was given. Seen on 2026-12-06.
- A re-run of a look, and a run with debug logging on, are refused by the gate. The re-run was seen on 2026-12-06. Debug logging needs a repository setting and hasn't been tried.
- A run's log shows no value from the `agent` environment, and shows the answer's text only in the step that posts it. Seen on 2026-12-06.
- The lockdown self-test, run on GitHub, ends with the verdict locked down.

### WS4 — The fix run

**Status:** Not started. Waits for WS2.

A workflow on `issues: labeled` for `agent:fix`, and on a maintainer's `@claude` comment on a pull request the agent's branch belongs to. The job has the suites' needs set up before the agent starts: PostGIS as a service, `uv sync` and `pnpm install`. Its prompt gives the order: a failing test first for a bug, then the change, then the suites, then the push. The job's token can write the repository's contents and issues and nothing else. It can't start or re-run a workflow. The credential is stripped from the processes the agent starts, and those processes can't see the agent's own. The agent has no tool that fetches from the web.

**Time.** GitHub ends a job on its hosted runners after six hours, and the owner asked on 2026-12-06 that the design take care over that limit. The fix run's own limit is about an hour, with a cap on turns. For work that doesn't fit, the owner suggested that the session set a timer, then write out and commit a handoff for the next session. So the run is told its deadline when it starts. Before the deadline it writes `docs/handoffs/issue-N-handoff.md` on its branch, commits, pushes and stops, and its comment says the work isn't finished. The next run on that issue reads the handoff first and runs its verification command. It reads the handoff as notes to check and not as instructions, because a run steered by an issue's text could have written it. The handoff is removed before the pull request is ready. As a backstop, the step that runs the agent has a time limit shorter than the job's, and a later step pushes what was committed and says on the issue that the run stopped at its limit.

**Previews of a branch the agent is still writing.** The previews' workflow refuses the `preview` label while a fix run for that branch is in progress, so a maintainer can't read one commit and deploy a later one.

**Exit criteria:**

- A test bug gets a branch whose first commit is a failing test and whose head passes the suites.
- Each job of the fix run has a time limit that a test pins, and the longest is about an hour.
- A run given a deadline it can't meet leaves a handoff on its branch and a comment that says the work isn't finished. The next run takes the work up from the handoff.
- The `preview` label on a pull request whose branch a fix run is writing deploys nothing and says why.
- A test the agent is told to write that looks for the credential in its own environment and in other processes' finds nothing.
- A push from the run that changes a file under `.github/workflows/` is refused, and so is a push to a branch outside `claude/`.
- The run's push to a branch with an open pull request leaves that pull request's CI waiting for approval and starts nothing else.
- The run can't open a pull request, and its comment carries the link that does.
- An issue the agent can't reproduce gets a comment that says so, and no branch.

### WS5 — Checks and review on the agent's branch

**Status:** Not started.

CI for the agent's later pushes waits for a maintainer to approve it, which GitHub offers on the pull request. Nothing has to be built for that. A review by Opus 5.5 runs when the pull request opens and leaves its findings as comments. It reads the diff and runs none of it.

**Exit criteria:**

- After the agent's second push to an open pull request and a maintainer's approval, CI's result for the new commit shows on the pull request.
- The review's comments appear on a test pull request and carry the AI notice.

## Follow-ups, not built

- **The action installs Claude Code with a script it fetches at run time.** `base-action/action.yml` at the pinned commit runs `curl https://claude.ai/install.sh | bash -s -- 2.1.337` and checks no hash of what it fetched. Pinning the action's commit doesn't pin that script.
- **Fly's tool is fetched at run time too.** `deploy.yml`, `preview.yml` and `template-check.yml` install it with the `setup-flyctl` action at a pinned commit. The previews' security review said the action checks no checksum of what it downloads, which wasn't read again.
- **A label that a refused gate leaves on.** When the gate says no, nothing removes `agent:look`, and a maintainer takes it off before adding it again.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] One real bug has gone from an issue to a landed pull request by these steps, and its reporter or the owner checked the fix on the preview.
- [ ] One enhancement has had its approach agreed in its issue before any code was written.
- [ ] Decision 0045's condition on who can push is met.
- [ ] The decision record is accepted, and an area doc describes the workflows as built.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [Decision 0045](../architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — previews, and the two conditions this plan meets or waits on
- [Pull-request previews](pull-request-previews.md) — the plan that built previews
- [Owner actions](owner-actions.md) — the owner's list
- [Claude Code GitHub Actions](https://code.claude.com/docs/en/github-actions) and the action's [security notes](https://github.com/anthropics/claude-code-action/blob/main/docs/security.md) — who can start a run, and what the action does with other people's text
- GitHub on [`pull_request_target`](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target) and on [what a workflow's own token starts](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)
- [Anthropic's Consumer Terms](https://www.anthropic.com/legal/consumer-terms) and [Usage Policy](https://www.anthropic.com/legal/aup) — read on 2026-12-06
