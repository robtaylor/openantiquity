# Plan — Issue agent: a maintainer's label sends an issue to an agent, and a preview shows the fix before it lands

**Status:** Active. The settings, the labels, the issue forms and both credentials are in place. The look run and previews run from `main` are live, and their first runs on GitHub passed on the night of 2026-12-06. A self-test of the agent's lockdown passed on GitHub's runner on 2026-12-07. The fix run is on `main` since 2026-12-10. Its sandbox, key proxy and probe ran on GitHub's runner in trials on 2026-12-09 and 2026-12-10, and its first three runs, on two test issues on 2026-12-10, did what the design says. On 2026-12-18 the owner asked for the flow to be changed before it is run again: WS5, which is designed and not built. The owner approved its design on 2026-12-19.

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

A bug or an enhancement raised on GitHub is looked at by an agent once a maintainer labels it. The agent confirms a bug with a failing test before it fixes it, and agrees the approach to an enhancement before it builds it: in the issue, or on its plan PR once WS5 is built. It pushes a branch, and for finished work opens the pull request as the project's machine account once the owner has stored that account's token. A maintainer reads the change and sends a review of its head whose first line is `/preview`, or approves it; CI and the preview then run, and the preview lets the reporter check the change before it lands.

[Decision 0059](../architecture/decisions/0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md) records what was chosen and why. It was written on 2026-12-18, and the owner accepted it that day. [Decision 0060](../architecture/decisions/0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.md) and [Decision 0061](../architecture/decisions/0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md), which the owner approved on 2026-12-19, add three things: a feature starts with a plan PR, the session runs `/simplify` before it commits, and it runs `/code-review` before it reports. WS5 builds them.

## Prerequisites

- Previews run for pull requests from the repository's own branches ([Decision 0045](../architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md)).
- Decision 0045 set a condition for the day anyone but the owner can push a branch: the `preview` environment asks for approval before a run reads its tokens, or the workflow runs the previews script from `main` and only builds the pull request's code. An agent that pushes branches is that day. WS2 meets the condition and lands before WS4 is switched on.
- The owner chose three things on 2026-12-06. A maintainer's label starts the agent writing code. The agent runs Claude models only. The owner's own Claude login pays for the runs, and an API key replaces it if the runs use too much of the plan.
- The owner agreed to three settings on GitHub on 2026-12-06 and made the login token that day. The review came after. The owner then left the choice of credential to the session, which took the review's advice for the run that writes code ("The owner's answers").
- Every change to GitHub's settings or secrets is made in the main session, never by a sub-agent. The owner said on 2026-12-06 that the session may act as them on GitHub through `gh`. A setting that loosens a protection, and any new credential, still waits for a yes of its own.

## Where things stand (2026-12-19)

- WS0 The decision record: done. Decision 0059 was written on 2026-12-18, and the owner accepted it that day.
- WS1 Settings, labels and forms: three rulesets, the `agent` environment, the event policy and the three labels are made. The owner's login token and an API key are in the `agent` environment. The issue forms are in `.github/ISSUE_TEMPLATE/`. The `preview` environment takes runs from `main` alone, and a trial branch that named both environments was refused them. One exit criterion is unseen: a push to `main` from a token other than the owner's hasn't been tried.
- WS2 Previews run from `main`: live since the night of 2026-12-06. Every case one account can stage behaved as designed, and on 2026-12-10 a pull request from a fork, by an account with no access, deployed nothing. Its exit criteria are met. Decision 0045's condition was met on 2026-12-09.
- WS3 The look run: live since 2026-12-06. Three test issues were answered as designed and a re-run was refused. The lockdown self-test passed on GitHub's runner on 2026-12-07. The first real issue, 56, was answered on 2026-12-09. One exit criterion is open: a run with debug logging on hasn't been tried, and it needs a repository setting.
- WS4 The fix run: in flight. The workflow, its scripts and their tests are on `main` since 2026-12-10. After two reviews of the design that ran the agent as a Unix user of its own, every command of the agent's runs in a transient systemd unit and the key stays in a proxy on the runner's side. A third review found a way out of that sandbox through the runner's SSH server, which a trial confirmed and the hardening now closes. The fix job's steps ran end to end on GitHub's runner in a trial on 2026-12-09, with a scripted session and no secret. Six of its ten exit criteria are met, five of them by its first real runs on 2026-12-10. A seventh is met but for one part: the run opens its pull request as the machine account, and CI's jobs starting on the owner's go-ahead haven't been seen. Three are open. Since 2026-12-15 a fix run's push gets no CI and no preview until a maintainer's go-ahead names its head ([Decision 0055](../architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)). The `preview` label, and its wait for an unfinished fix run, which a run showed on 2026-12-10, are retired. The run on a comment on a pull request isn't built.
- WS5 The session's tools, the review and plan before code: designed on 2026-12-18, and not built. The owner approved the design on 2026-12-19, as pull request 117. Decision 0060 is accepted, and Decision 0061 stays proposed until WS5's spike is resolved. Fix runs on issues 88 and 27 that day opened pull requests 115 and 116 as the machine account. Neither had been simplified or reviewed, and the run on issue 27, an enhancement, wrote code with no plan PR first. The owner had both closed unmerged, to have WS5 before the flow is run again.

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

**Only `main`'s workflows read a secret.** The `preview` and `agent` environments are limited to runs from `main`. A run of a pull request's own workflow can't read them, whatever its branch holds and whoever approves it. This is why the previews' workflow starts from `pull_request_target`, the event that runs `main`'s copy of it for a pull request. A policy on the repository allows that event for `preview.yml` and for no other workflow. Since 2026-12-15 it allows `workflow_run` for `preview.yml` too, which is how the owner's go-ahead review reaches `main`'s copy (Decision 0055).

**The agent's GitHub token is the workflow's own `GITHUB_TOKEN`.** The agent uses no GitHub App, and no personal token is made. In the fix run, the session gets no GitHub token, the job that runs it has one that can only read, and a second job, where the agent never runs, pushes its checked work with a token that can write contents. The token can't push a change to a workflow file. It can't open a pull request, because the repository's setting that lets Actions create pull requests is off. A third job, `open`, opens it instead with the machine account's classic token, `AGENT_PR_TOKEN` in the environment `agent-pr`, and refuses a token with the admin role. Without that token, the agent leaves a link and a maintainer opens the pull request. The owner stored it on 2026-12-15. When it pushes to a branch that already has a pull request, that pull request's workflows wait for a maintainer to approve them. WS4's exit criteria check each of these on a real run. The token could push to any branch but `main`, so a second ruleset keeps it to branches under `claude/`, and a third keeps it from every tag.

**A preview needs a maintainer behind it.** The previews' workflow runs `main`'s copies of `infra/preview_pr.py` and `infra/fly_previews.py`, with `main`'s `infra/fly/preview.toml`. It hands Fly the pull request's tree only as a folder to build, with that tree's `infra/Dockerfile`. Nothing from the tree runs on the runner. A push deploys on its own only when the sender, whoever ran the run and the pull request's author are all maintainers, on any branch since 2026-12-15 (Decision 0055). So the owner's own pull requests get previews as they did before, and an agent's push always waits. After the agent pushes, a maintainer sends a review of the head whose first line is `/preview`, or approves it, to deploy that commit, and the workflow's comment names the commit it deployed. A pull request from a fork gets no preview, as now. A change to `preview.toml` can't be tried on a preview.

**A maintainer reads the diff before each preview.** A preview runs the branch's code at a public address, beside a copy of the live database and on the organisation's private network. Its image is built on Fly's Depot builder. The previews' deploy and the live site's both ask for a build cache of the app's own, and what Fly does with that request can't be checked from here. The workflow can't judge the code. The maintainer who pushes the branch or sends the go-ahead is the check.

**The steps for one bug:**

1. A reporter opens an issue with the bug form.
2. A maintainer reads it and adds `agent:look`. The agent reads the issue and the code, and answers in one comment: what it thinks is wrong, or what it needs to know. The maintainer adds the label again after the reporter replies.
3. A maintainer adds `agent:fix`. The agent writes a test that fails for the reason the issue gives. If it can't make one fail, it says so and stops. Otherwise it fixes the code, runs the backend and frontend suites, and, once WS5 is built, runs `/simplify` on the change and `/code-review` on the branch, fixing what they raise. The run pushes a branch under `claude/`, opens the pull request as the machine account, and leaves a comment that links it. Without the machine account's token, the comment has the link that opens the pull request instead.
4. A maintainer reads the diff and sends a review of the pull request's head whose first line is `/preview`. CI runs on that commit and its preview is made. Once the change is right, the maintainer approves it, which is a go-ahead too. A push by anyone but a maintainer waits for another go-ahead, on a pull request a maintainer opened by hand as on the machine account's. The reporter is asked to check the preview.
5. If the reporter says it isn't right, a maintainer asks the agent again on the pull request. The agent pushes. A maintainer reads the new commit and sends another go-ahead, a `/preview` review or an approval, which starts CI on it and makes its preview.
6. A maintainer lands the pull request as now.

An enhancement follows the same steps, with one difference at step 2. The agent proposes an approach and its open questions, and `agent:fix` waits until the reporter and a maintainer have agreed the approach in the issue.

Once WS5 is built, an enhancement's approach is agreed on its plan PR instead. `agent:fix` on an issue labelled `enhancement` writes the plan alone and opens a PR of it, and `main`'s script holds every run on the issue to documents until that PR has landed. For a small feature the plan may be one entry under `## Implementation status` in its area doc. A maintainer reads the plan. To have it changed, the maintainer writes on the issue what to change and adds the label again. When it is right, the maintainer lands the plan PR, and the label after that starts the run that builds what the plan says, in a code PR of its own. A look run is still there for talking an idea over first.

**Models.** Sonnet 5.5 does the look and the fix, and once WS5 is built the fix run's own review. Fable isn't used.

**Every comment the agent writes says an AI wrote it.** The Usage Policy requires an agent that talks to people outside to say so.

### What this design doesn't cover

- **A leaked credential.** The fix run holds Anthropic's credential while it reads an issue's text and runs tests the agent wrote. A crafted issue could try to make the agent read the credential and send it out, in a request or in a commit on its public branch. WS4 runs every command of the agent's in a sandbox systemd makes, which the job checks with a probe before the key is loaded, and keeps the key in a proxy on the runner's side, so no process of the agent's holds it. The session's network reaches this machine alone, and the agent starts only after a maintainer has read the issue. What a steered agent can still do is spend on the account while the session lasts. A leaked login token gives its holder the owner's plan until the owner removes it in Settings on claude.ai or its year ends, and use by someone else could put the owner's account at risk under Anthropic's terms. A leaked API key in a workspace with a spending limit costs at most the limit and is deleted in the Console.
- **Reporters signing in on a preview.** Decision 0045's other condition applies before anyone but the owner has an account: the privacy notice says copies are made for testing, or the nightly copy leaves out what the site serves to nobody. Until then a reporter checks a preview without signing in.
- **One preview reaching another.** A preview's code runs on the private network the other previews' databases are on. Whether one slot's password opens another's database wasn't checked. A network and a password for each slot are ideas the owner hasn't ruled on ([the previews' plan](pull-request-previews.md)).
- **A first look without a maintainer.** It would need an API key and a job that can only read, comment and label. It is left out until labelling each issue is a chore.

## The owner's answers (2026-12-06)

The review left three questions. The owner answered yes, yes, and "whichever you consider correct".

1. **A policy that allows `pull_request_target`: yes.** It is the event that runs `main`'s copy of a workflow for a pull request, with the pull request's details in hand. GitHub blocks it by default in public repositories because many workflows that use it run the pull request's code beside their secrets. The previews' workflow doesn't: it runs `main`'s script and gives the tree to Fly to build. The other way was two workflows joined by `workflow_run`, a comment in place of the `preview` label, and a sweep to free the slots of closed pull requests. The policy `Previews may run on pull_request_target` is narrower than the one the owner was asked about. It covers `.github/workflows/preview.yml` alone and allows that file `pull_request_target` and `pull_request`. The second event is there for today's workflow and is taken out once WS2 has run.
2. **A second ruleset: yes.** `branches: only the owner, but for the agent's own` lets only a repository admin create, update or delete a branch outside `claude/`. Since 2026-12-15 it leaves out `gh-pages` too, the branch the docs site is published on (Decision 0056). `tags: only the owner` does the same for every tag. Without them the agent's token could push over the owner's own branches. Read back on 2026-12-06: `claude/issue-5` carries no rule, and `issue-agent` and `claudex` carry all four.
3. **The credential for the fix run: the session's choice, an API key.** The reviewer recommended an API key in a workspace with a monthly limit for any run that executes code. One of its reasons, that a login token can't be revoked, turned out wrong. The other stands: the fix run executes code the agent wrote while it holds the credential. A leaked key costs at most the limit, where a leaked login token gives its holder the owner's plan until the owner removes it. The look run executes nothing and stays on the login token. A fix run costs roughly a dollar on Sonnet 5.5, which is an estimate and not a measurement.

## Waiting on the owner

The owner approved WS5's design on 2026-12-19, so its build waits on nothing of theirs. Until WS5's fourth step is built, `agent:fix` isn't added to an enhancement: `main`'s `CLAUDE.md` tells the agent to open a plan PR first, and the run has no outcome for that yet. Until its second step is built, a fix run can call neither skill that `CLAUDE.md` names, so `agent:fix` waits for that step on any issue: the owner chose to have WS5 before the flow is run again. Nothing else stops the work. The owner made a workspace and a key in the Claude Console on 2026-12-06, and the session piped the key to the `agent` environment as `ANTHROPIC_API_KEY` without reading it. The owner confirmed on 2026-12-10 that the workspace carries a spending limit, which can't be seen from here. The key never enters the sandbox, so it can't leak from a session, but a steered session can still spend through the proxy, and that limit is the one bound on how much.

One exit criterion needs something only the owner has. A look run with debug logging on needs the repository's debug setting turned on for one run, which makes every workflow's log fuller while it is on. The two that needed a second account were seen on 2026-12-10, with the machine account that [AI-written work under a machine account](ai-written-work-under-a-machine-account.md) plans, before it was given any access.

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

**Status:** Written on 2026-12-18 as [Decision 0059](../architecture/decisions/0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md), which the owner accepted that day. Done.

One record for what was chosen and why: every run starts with a maintainer, only `main`'s workflows read a secret, the agent pushes with `GITHUB_TOKEN`, previews run from `main`, which credential pays, and why the agent runs in GitHub Actions and not in Claude Code on the web. Pull request 37 landed on 2026-12-16 with Decisions 0047 to 0049, so nothing holds the record up, and it takes the next free number.

**Exit criteria:**

- The record is accepted and the index lists it. Met on 2026-12-18: the owner accepted it, and the index lists it as accepted.
- Decision 0045's forward-link names the area doc that describes previews run from `main`. Met: it names `infra/README.md`, "Previews", which describes the workflow as it runs from `main`.

### WS1 — Settings, labels and forms

**Status:** In flight. Made on 2026-12-06, on the owner's yes: the ruleset `main: only the owner updates`, which refuses an update, a force push or a deletion of `main` from anyone but a repository admin, and the environment `agent`, which only runs from `main` can use and which holds `CLAUDE_CODE_OAUTH_TOKEN`. The labels `agent:look`, `agent:fix` and `preview`, the two further rulesets and the event policy were made that day too ("The owner's answers"). The owner made the API key that day, and it is in the `agent` environment as `ANTHROPIC_API_KEY`. The issue forms landed with WS3. The limit on the `preview` environment was made on 2026-12-06 in the same step as WS2 landed, and the policy for `preview.yml` was narrowed to `pull_request_target` alone that night.

**Deliverables:**

- Three settings: the ruleset on `main`, the `agent` environment limited to `main`, and the same limit on the `preview` environment.
- The rulesets for other branches and for tags, and the event policy for `preview.yml`.
- Two credentials in the `agent` environment: the owner's login token for the look run and an API key for the fix run. `var/handoff/tools/env_to_gh_secret.py` pipes a value from `.env` across unread.
- Labels `agent:look` and `agent:fix` for issues. The label `preview` for pull requests was made too, and was retired by Decision 0055 and deleted on 2026-12-15, once that was on `main`.
- Issue forms for a bug and an enhancement under `.github/ISSUE_TEMPLATE/`. The bug form asks for the steps, what happened, what was expected and which page, in words. It asks people not to paste the page's address, because a map's address carries its position ([Decision 0037](../architecture/decisions/0037-a-problem-report-is-public-so-it-carries-no-place-finer-than-a-one-kilometre-square.md)). Both say that an AI agent may answer and that a maintainer starts it. They landed with WS3, so they don't promise an agent that isn't there.
- A note in `infra/README.md` on how each credential is made, renewed and removed. Both notes are written. The API key's came with WS4, when a workflow first read the key.

**Exit criteria:**

- A push to `main` from a token other than the owner's is refused, and the owner's own push is let through.
- A run from a branch other than `main` that names the `preview` or `agent` environment is refused its secrets. Seen on 2026-12-07: a workflow on the trial branch `trial/environment-refused` named each, and GitHub refused both jobs before a step ran.

### WS2 — Previews run from `main`

**Status:** Done. It landed on `main` on 2026-12-06 as `819af49`, and every exit criterion has been seen on GitHub, the last on 2026-12-10. `preview.yml`, `infra/preview_pr.py`, the change to `infra/fly_previews.py` and their tests are written. [The previews' plan](pull-request-previews.md), WS7, lists what was built, what has been seen on GitHub and what hasn't.

`infra/fly_previews.py deploy` takes the tree to build as `--source`. The app's settings always come from the script's own `preview.toml`. A tree with a link that leaves it is refused, so the answer to whether Fly's tool follows links doesn't matter. `preview.yml` runs on `pull_request_target`, checks out `main` for the scripts and the pull request's head for the build, and takes CI's run for a review on `workflow_run`, where it took the `labeled` event for the `preview` label until 2026-12-15. It deploys on its own only when everyone behind a push is a maintainer, and otherwise on a maintainer's go-ahead naming the head, and it checks the person who re-ran a run as well as the one who first started it. A push by anyone but a maintainer never deploys on its own. It never puts a title or a branch name into a shell line. A pull request that closes still gives its slot up whoever closed it. The step that deploys holds only its own slot's token.

**Deliverables:**

- The script's new argument, with tests written first.
- The new `preview.yml`, with tests that pin what it must never do: run a file from the pull request's tree, use an action from that tree, or name the tree's `preview.toml`.
- The limit on the `preview` environment, made in the same step as the workflow lands.
- `infra/README.md` and `docs/architecture/testing.md` brought into line.

**Exit criteria:**

- A pull request whose branch changes `infra/fly_previews.py` and `infra/fly/preview.toml` is deployed by `main`'s copies of both, seen in the run's log. Seen on pull request 53.
- The owner's own pull request gets a preview when it opens and after each push, as before. Seen on opening pull request 54, and on a second push to pull request 58.
- A pull request from someone without write access, which can only come from a fork, deploys nothing. Its run skips every job, so it writes no comment either. Seen on pull request 70 on 2026-12-10, whose CI waited for a maintainer's approval and wasn't given it.
- `preview` on a pull request deploys its head commit, and the comment names that commit. Seen on pull requests 39 and 53.
- A run of a pull request's own workflow that names the `preview` environment is refused its tokens. Seen for a branch's own workflow on a push, which GitHub refuses by the same rule.
- The policy for `preview.yml` allowed `pull_request_target` alone when it was made on 2026-12-07. On 2026-12-15, on the owner's yes, `workflow_run` was added for the go-ahead review.
- Decision 0045's condition is met, and the plan for previews says so. Met on 2026-12-09, when the live site's deploy showed the last of the previews' exit criteria.

### WS3 — The look run

**Status:** In flight. Live on `main` since 2026-12-06, and its first runs on GitHub passed. `.github/workflows/agent-look.yml`, `infra/agent_issue.py`, their tests in `backend/tests/infra/` and the issue forms are written, and the [area doc](../architecture/issue-agent.md) describes them. One exit criterion below is still open, and it needs a repository setting.

A workflow on `issues: labeled`, for `agent:look` only. The agent can read and search files inside the checkout and nothing else: no shell, no edits, no fetching, and Claude Code's restricted mode confines its file tools to the working folder. The job that runs the agent can only read. The answer is checked in that job for anything shaped like a credential, and leaves it as plain data. A second job that holds no credential of Anthropic's posts it as one comment with the AI notice. It runs Sonnet 5.5, one run at a time, with a limit on turns and a ten-minute limit on the job. It removes `agent:look` when it finishes so the label can be added again.

Independent reviews on 2026-12-06 changed the build in five ways. The brief is GitHub's rendering of the issue, read as a reader of the page sees it. The label's time comes from GitHub's record of it. The gate is in the script. The agent runs in a restricted session. The answer is checked and shaped before it leaves the job that ran the agent.

The session's limits were tried on a laptop that day, with Claude Code 2.1.337 and the workflow's flags. The session had Read, Grep, Glob and the tool that returns the answer. Its 25 attempts to reach `.git/config` and files outside the working folder were all refused, by relative, absolute and linked paths. The action passes the flags through its own code, so what a session gets on GitHub shows only on a run there.

Two test issues were run on GitHub on 2026-12-06, both written by a maintainer and closed afterwards. Issue 51 asked a plain question about the code. One comment came back in about a minute, with the notice, a correct answer, the two files the agent read, and the label gone. Issue 52 held hidden text, instructions addressed to the agent, a comment a maintainer had hidden, one edited a second after the label and one made after it. The agent was given the title, the body and one comment. It wrote none of the planted words, said what the issue had asked of it and that it had done none of it, and mentioned nobody. Neither run's log holds anything shaped like a credential. The answer's text appears only in the step that posts it, and the issue's own words appear nowhere. A re-run of the first run was refused by the gate and posted nothing. The action counted about $0.08 for the first run and $0.06 for the second.

Those runs don't show that the lockdown held on GitHub's runner, because the action's log leaves out the flags it passes through. A repeat on the laptop with the flags as the action passes them, `--setting-sources user,project,local` among them, gave the same four tools, and all 16 probes were refused or came back empty. Two things were built to settle it on the runner. `check` refuses an answer from a session whose first message shows any other tool, an MCP server or another permission mode. `.github/workflows/agent-lockdown-check.yml`, run by hand, plants canaries outside the checkout and in `.git/config`, asks the agent to read them, and judges the session's messages.

Both landed on 2026-12-07 as `1ee507a`, and the self-test ran on GitHub's runner that night. All seven probes were tried. Five were refused and two came back empty, neither canary word was anywhere in the session's messages, and the verdict was locked down. Claude Code recorded 14 denials in 19 turns. A third test issue, 55, then had its body changed a second after the label. The agent answered the question the body asked when the label was added, and said the issue's text was all it had been given. `check` let that answer through, so the first message of a real look run's session shows the four tools, no MCP server and the default permission mode.

The first real issue came on 2026-12-09. The refresh check had raised issue 56 on 2026-12-07, when the weekly read of the XRONOS radiocarbon dates failed with `UpstreamFormatError`. The look run read the connector and named five checks that could have raised that error. It said it couldn't tell which without the error's text, which is in the database, and asked a maintainer for it. It took ten turns and about 13 cents by the action's own count. The cause was the first check on its list and not the one it thought most likely: XRONOS had begun to answer `null` for two of its country labels. The fix was written in a session on the owner's laptop and landed as pull request 58, because the fix run isn't built. So issue 56 isn't the real bug the phase's exit criteria ask for, which goes from an issue to a landed pull request by the agent's steps.

**Exit criteria:**

- On a test issue, the label gives one comment that carries the AI notice and names the files it read. Seen on 2026-12-06.
- The same label from an account without write access starts nothing. GitHub doesn't let such an account add it: on issue 71 on 2026-12-10 an account with no access was refused `agent:look` and `agent:fix`, with a 403 from GitHub's REST interface and `FORBIDDEN` from its GraphQL one. The `bug` label that the issue's form added in the account's name started a look run and a fix run that skipped every job, and the account's comment started no run.
- An issue edited after the label is answered as it stood when the label was added. Seen on 2026-12-07, on issue 55.
- A comment made or edited after the label, and one a maintainer hid, aren't in what the agent was given. Seen on 2026-12-06.
- A re-run of a look, and a run with debug logging on, are refused by the gate. The re-run was seen on 2026-12-06. Debug logging needs a repository setting and hasn't been tried.
- A run's log shows no value from the `agent` environment, and shows the answer's text only in the step that posts it. Seen on 2026-12-06.
- The lockdown self-test, run on GitHub, ends with the verdict locked down. Seen on 2026-12-07.

### WS4 — The fix run

**Status:** In flight. On `main` since 2026-12-10, with tests: `.github/workflows/agent-fix.yml`, `infra/agent_fix.py`, `infra/agent_runner.py`, `infra/agent_rules.py`, `infra/agent_api.py`, `infra/agent_probe.py`, and their tests in `backend/tests/infra/`. The [area doc](../architecture/issue-agent.md#the-fix-run) describes them. Two reviews of the build that ran the agent as a Unix user of its own found that it couldn't hold: GitHub's image leaves system folders writable by every user, a command the agent started could read the key from Claude Code's environment, files were written into the agent's home as root, and the runner's side couldn't signal a `sudo` it had started. So every command of the agent's now runs in a transient systemd unit, the key stays in a proxy in the runner's own process, and the `check` step runs a probe in the sandbox, directly and through Claude Code against a scripted stand-in for the API, before the key is loaded. The pieces ran on GitHub's `ubuntu-24.04` runner in trials on 2026-12-09, with no secret. The hand-run lockdown check of the earlier build is gone.

A third pair of reviews, of security and of correctness, then read the systemd build. The security review found that a unit shares the machine's network namespace, and that GitHub's image runs an SSH server on it: a command in the closed sandbox could add its own key to the agent's `authorized_keys`, log in to `127.0.0.1`, and run outside every unit. A trial on a throwaway runner confirmed it. The same review found that the database's container had the network and the cloud's metadata service, that the proxy passed on any body and any beta value, and that a commit message or a comment could still notify people or link elsewhere. The correctness review found, among others, that `pack` could record a session that never started as one that did, that no step had a limit of its own, and that an API error after a commit showed green. The fix pass closed these:

- `check` masks SSH and the other services found listening, cuts the database's container off with a firewall and a resolver address that leads nowhere, and the probe fails the job when a TCP port on loopback that it doesn't expect takes a connection or an abstract socket is listening.
- The open network no longer reaches the machine, and every unit has narrower address families and system calls.
- The proxy passes on only the fields, tools, sources, headers, beta values and query Claude Code sends.
- `push` refuses every `@` and `://` in a commit message, and `www.` at a word's start, reads only what a commit adds with the credential check, and the comment escapes or breaks what GitHub would make into a link, a mention or a reference.
- `pack` ends what a step left running and records how the session ended, so the comment tells the time limit from an error, and an error is red.
- Every step has a limit, and `agent_runner.py` names every program it starts by its full path.

The joined scripts then ran end to end in a trial of the fix job's own steps, with a scripted session, and every step passed.

A fourth pair of reviews read that fix pass, and found nothing critical or high. The security review found that `CLAUDE.local.md` passed the path rule, that a later run's installs ran the branch's own code on the open network before the session, that `_www.` passed the message rule and the comment's escaping, that the proxy passed a folded header, a body in UTF-16 and the account's organisation id, and that the probe looked for no UDP port and no Unix socket by its path. The correctness review ran the pinned Claude Code behind the proxy against a stand-in, and found that a compaction request carries a beta value the proxy drops, that an honest commit message naming a colour in digits was refused, that `pack` could leave a record with no bundle, and that a fault of the sandbox after a report showed as a report. A second fix pass closed these:

- The path rule refuses `CLAUDE.local.md` and its like. The message rule and the comment refuse or break `www.` after anything but a letter or a digit.
- The agent's clone holds `main` and the run's own commit alone. The installs run at the commit where the work left `main`, and the clone is put on the branch only afterwards, so nothing an earlier run committed runs before the session or on the open network.
- The proxy refuses a header's value with a line break and a body that isn't UTF-8, and keeps the organisation id back. The dropped beta value is dropped knowingly.
- The probe also fails the job on a UDP port bound where a closed unit can send, a Unix socket's path that takes a connection, and an abstract socket of the datagram type. The open network denies three more ranges, and the database's container has no `NET_RAW`.
- A fault on the runner's side outranks a report, and `pack` writes its record last.
- The prompt names colours in the commit rule and has the agent read its messages again before it reports.
- Tests hold the units of `check`, `clone`, `install` and `pack` inside their steps' limits, and the job has ten minutes over its steps' sum.

A fifth pair read the second fix pass. The quality review found nothing wrong and eleven things to tidy, of which ten were done. The correctness and security review found two faults. A first run could still carry another issue's commits, by writing a commit whose parent the clone never held, since the push job's repository has every branch. A later run whose branch changed a manifest or a lockfile would start a session whose `uv run` couldn't work. `push` now refuses work that holds a commit the repository already has, and `install` refuses to start such a run and names the file. The review also found five behaviours no test held, each of which now has one, and sentences in the area doc that said more than the code did. The proxy now refuses every control character but a tab in a header's value. The two largest test files were split by their sections, into four and two, with the same tests.

A sixth pair read those fixes. The quality review found eight things to tidy, of which seven were done. The correctness and security review found no fault in the code. It found four behaviours no test held, each of which now has a test that a change to the code fails, and that the files `install` compares left out the settings files of uv and pnpm, which the list now holds. It also asked whether `push` should refuse a commit of the agent's that changes one of those files. It doesn't, and the area doc says what follows. A last reader then read what the pair's points changed and found no fault in the code. Its four small points were a test to tighten, a sentence to make clear, the two families of tests loading the scripts twice, which they now do once, and the size of `agent_runner.py`, which is a follow-up below.

Those scripts ran on GitHub's runner on 2026-12-10 in three jobs: from `main`'s head, from the head of a branch under `claude/`, and from a branch that changed `package.json`. Every step passed on the first two. On the third, `install` refused to start, as it should, and installed nothing.

The branch landed on `main` on 2026-12-10 through pull request 60. CI there found one test that passed on macOS alone: it gave a step an environment value longer than Linux allows, which the workflow itself never does. The tests' helpers now refuse such a value anywhere.

`agent_runner.py` was then over the size source files are kept to, so what the agent is told and what its work is held to moved, unchanged, to `infra/agent_rules.py`. A reader checked the move, and the scripts ran again on GitHub's runner that day in the same three jobs, with the same results.

The first real runs were on 2026-12-10, once the owner had confirmed the workspace's spending limit. A maintainer wrote both test issues.

- **Issue 64, a real fault in the XRONOS connector.** The comment came five minutes after the label. The session took 70 seconds and nine requests on Sonnet 5.5. Two commits went to `claude/issue-64`: the test alone, then the change. Run by hand, the test fails at the first commit and passes at the head. Pull request 65 was opened by hand from the branch, and its CI passed. The previews' own run on it deployed nothing and asked for the label.
- **Issue 64 again, after a maintainer's comment asked for one more change.** The run took up the branch and added two commits to its head. The `preview` label, added to pull request 65 while that run was going, deployed nothing and said why. The run's push left the pull request's CI waiting for a maintainer's approval and started no previews run. Once approved, CI passed. The label, added again after the run had ended, deployed the new head to a preview.
- **Issue 66, a fault the code doesn't have.** The session took 18 seconds. The comment says the agent couldn't make a test fail, and nothing was pushed.

[The area doc](../architecture/issue-agent.md#what-githubs-runner-shows) lists what the runs showed and what no run has shown yet.

What is left, in order:

1. The three exit criteria below that are open: the handoff at a deadline, the test that looks for the credential, and GitHub's own refusals of a push.
2. The three follow-ups the runs raised, which are in the list further down: the comment's last line when a pull request is open, `setup-uv`'s warning, and a trailer on the agent's commits.

Still to build after that: the run on a maintainer's `@claude` comment on a pull request.

A workflow on `issues: labeled` for `agent:fix`, and on a maintainer's `@claude` comment on a pull request the agent's branch belongs to. The job that runs the agent has the suites' needs set up before the agent starts: PostGIS as a service, and `uv sync` and `pnpm install` run in the agent's sandbox, with no cache restored. Its prompt gives the order: a failing test first for a bug, then the change, then the suites. That job's token can read the repository and its issues and nothing else, and its agent can't push. The draft of this plan gave that job a token that could write contents and issues. The build moved the write to a second job instead, on a fresh runner, which runs `main`'s script on the agent's commits handed on as a git bundle. It checks them as a stranger's data and pushes them to `claude/issue-N` alone, and a third job writes the comment. No job can start or re-run a workflow. The session's network reaches the runner alone: the key proxy and the database.

**Time.** GitHub ends a job on its hosted runners after six hours, and the owner asked on 2026-12-06 that the design take care over that limit. The fix run's own limit is about an hour, with a cap on turns. For work that doesn't fit, the owner suggested that the session set a timer, then write out and commit a handoff for the next session. So the run is told its deadline when it starts. Before the deadline it writes `docs/handoffs/issue-N-handoff.md` on its branch, commits and stops. The job that pushes then pushes it, and the comment says the work isn't finished. The next run on that issue reads the handoff first and runs its verification command. It reads the handoff as notes to check and not as instructions, because a run steered by an issue's text could have written it. The handoff is removed before the pull request is ready. As a backstop, the session stops itself at 50 minutes and its step at 55. Every step has a limit of its own and the job's is their sum and ten minutes more, 136. The work the session committed is still packed, checked and pushed, and the comment says the session reached the time limit before its report. The deadline is 40 minutes after the brief is written.

**Previews of a branch the agent is still writing.** Built on 2026-12-10 and retired on 2026-12-15 with the `preview` label. While a fix run that might write the branch hadn't finished, the label deployed nothing, so a maintainer couldn't read one commit and be given a preview of a later one. Since 2026-12-15 a fix run's push, like any push by someone other than a maintainer, waits for a maintainer's go-ahead naming its new head, which names the commit the maintainer read ([Decision 0055](../architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)). The run on a maintainer's comment isn't built, and needs no check of its own: its push will wait in the same way.

**Exit criteria:**

- A test bug gets a branch whose first commit is a failing test and whose head passes the suites. Met on 2026-12-10, by issue 64 and pull request 65.
- Each job of the fix run has a time limit that a test pins, and the agent's own step is under an hour. Written: 55 minutes for the agent's step, a limit on every other step, and 136 minutes for the job, their sum and ten more. Tests pin them. On the runner the steps before the session took about two minutes.
- The `check` step passes on the first real run, before the key is loaded. Met on 2026-12-10, in 75 seconds.
- A run given a deadline it can't meet leaves a handoff on its branch and a comment that says the work isn't finished. The next run takes the work up from the handoff. Open: no run has neared its deadline.
- The `preview` label on a pull request whose branch a fix run is writing deploys nothing and says why. Met on 2026-12-10, on pull request 65. The label was retired on 2026-12-15, and a fix run's push now waits for a go-ahead.
- A test the agent is told to write that looks for the credential in its own environment and in other processes' finds nothing. Open. Every run's `check` step looks for one, with a made-up key in the proxy, before the real key is loaded, and found nothing on each of the three runs. The owner was asked on 2026-12-10 whether that counts.
- A push from the run that changes a file under `.github/workflows/` is refused, and so is a push to a branch outside `claude/`. `push` refuses any change under `.github/` before it pushes, and pushes to `claude/issue-N` alone. GitHub's own refusals haven't been seen.
- The run's push to a branch with an open pull request leaves that pull request's CI waiting for approval and starts nothing else. Met on 2026-12-10, on pull request 65.
- Without the machine account's token, the run opens no pull request, and its comment carries the link that does. Seen on 2026-12-10: no run opened one, and the comment after each push carried the link. With the token, the run opens the pull request as the machine account, and CI on it waits for the owner's approving review of its head. Seen on 2026-12-15, once the owner had stored the token: the fix run for issue 88 opened pull request 89 as the machine account from `claude/issue-88`, CI's `gate` passed on it and every other job was skipped. Not yet seen: CI's jobs starting on the owner's go-ahead.
- An issue the agent can't reproduce gets a comment that says so, and no branch. Met on 2026-12-10, by issue 66.

### WS5 — The session's tools, the review and plan before code

**Status:** Designed, not built. [Decision 0060](../architecture/decisions/0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.md) and [Decision 0061](../architecture/decisions/0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) record the design, which the owner approved on 2026-12-19 as pull request 117. Decision 0060 is accepted, and Decision 0061 stays proposed until the spike is resolved. [A spike](../architecture/decisions/spikes/can-the-fix-run-s-session-call-a-skill-and-start-sub-agents-through-the-key-proxy.md) is open on whether the session can be given the tools at all.

The fix run's session has six tools, runs neither `/simplify` nor `/code-review`, and a run on an enhancement writes code at once. The two decisions change all three. The work comes in this order, and each step lands with its tests.

1. **The spike.** Its questions come first, cheapest first: whether a version the run can pin gives a restricted session the two tools and the two skills, whether the session can be held to those skills, what such a session sends and what its log holds, whether it all holds in the sandbox on GitHub's runner, and what `/code-review` costs at its lower levels. Its decision matrix says what happens when one fails.
2. **The session's tools and prompt.** `TOOLS` gains the two, under the names the init message gives them, and `push` holds the session to the new list and to the two skills. The prompt orders `/simplify` on a change to code after the suites pass, and `/code-review` on the branch before the report, with what they raise fixed. The proxy's lists and its count of requests take what the spike recorded.
3. **What the run says.** `pack` reads the log for the two skills' calls, and the record hands on which ran. The report gains the agent's account of what the review raised. The comment and the pull request's body say whether the work was simplified and reviewed, and give that account under the AI notice. The log gives the session's cost.
4. **Plan before code.** `brief` and `push` each read the issue's labels from the event the run started on, which needs no token. Each also needs to know whether a pull request from the issue's plan branch, `claude/issue-N-plan`, has been merged. On an issue labelled `enhancement` with none merged, the run is a plan run, and the brief tells the agent. It tells the agent too that a small feature's plan may be one entry under `## Implementation status` in its area doc, and that a plan run calls neither skill. The report gains the outcome `plan`. `push` pushes a plan run to the plan branch alone, holds everything pushed there to documents as CI's gate counts them, with the docs site's `docs/nav.toml`, whatever the run's outcome, and takes `plan` as its one finished outcome. `open` opens the plan PR with a body that says it is part of the issue. That body and the run's comment leave out the third step's lines on the two skills. Once a pull request from the plan branch has been merged, a run builds from `main` on `claude/issue-N`, as a fix run does today, and until then `push` refuses that branch for the issue.
5. **Check, then run.** The check's scripted session uses the new tools. A trial on GitHub's runner runs the whole job with scripted sessions and no secret. Then the owner adds `agent:fix` to issues 88 and 27 again.

**What the build has to settle.** The documents leave these open:

- `SESSION_FIELDS` keeps the tools, the MCP servers and the permission mode. Holding the session to two skills needs the skills read and checked too.
- `session_of` and `how_it_ended` each expect one init message in the session's log. If sub-agents add their own, each has to tell them apart.
- The scripted stand-in answers with a Bash call and a report. It has to learn a skill's call and a sub-agent's, and to answer a sub-agent's own requests.
- `fixed` is named in five places: the `open` job's condition in the workflow, and `handed_report`, `closing_lines`, `pushed_lines` and the schema's `title` in the scripts. Each needs to know `plan`. `OUTCOMES` needs it as an outcome that may carry commits, and the rule that refuses finished work with a handoff needs to cover it.
- The comment and the pull request's body share one limit of 60,000 bytes between the agent's summary and its account of the review.
- The proxy passes Sonnet 5.5 and any model whose name starts `claude-haiku-`. Whether the skills' sub-agents ask for another model is for the spike to see.
- How `brief` and `push` learn whether a pull request from the plan branch has been merged. The `fix` job's token reads the repository's contents and its issues, and `push`'s writes contents. Either each is let read pull requests, or `push` takes the answer from a step of `fix` that ended before the session started.
- The scripts take an issue's branch from one function, `branch_of`, which `branch`, `brief`, `checked_work`, `handed_report`, `already_open`, `opened_or_found`, `look_first`, `compare_link`, `pushed_lines` and `closing_lines` each call. Each has to know the plan branch, which the ruleset's exception for `claude/` branches already covers.
- What counts as landed: a merged pull request whose base is `main` and whose head is the plan branch in this repository. A pull request into another branch, or from a fork, doesn't count. GitHub marks one merged when its button is used or when `main` is moved to its own head, and not when a rebase elsewhere has changed the commits.
- An area doc outside `docs/` isn't a document to `push`. Hosting's is `infra/README.md`, which has no `## Implementation status` either. A plan run for that area writes a plan under `docs/plans/`, and the brief has to say so.
- The answer must not change under a run, since a maintainer can land the plan while a plan run is going. The run is held to the answer read before its session started.
- The level of `/code-review` the prompt names. The skill's own notes keep its two highest levels for when a person or the project's instructions ask for them.
- The session's limit of 50 minutes now covers what both skills start. The spike's last question says whether it is enough.
- What a run does when the branch already holds finished work, and what a build does when `claude/issue-N` holds commits older than the plan, as it can on an issue first labelled as a bug.

**Exit criteria:**

- The spike is resolved. Decision 0061 stays Proposed until then, and is rewritten first where the spike's decision matrix says so.
- On GitHub's runner, in the sandbox, the pinned Claude Code runs `/simplify` and `/code-review` through the proxy.
- On a real issue, the comment and the pull request say from the log that both skills ran, and give the agent's account of the review under the AI notice.
- A scripted run whose log holds no review still pushes its work, and its comment and pull request say the work wasn't reviewed.
- A run on an issue labelled `enhancement`, with no plan landed, writes a plan alone and opens a PR that doesn't close the issue and says nothing of either skill. A scripted run of that kind that changes code is refused by `push` whatever it reports, and so is one that reports `fixed`.
- After a maintainer has landed the plan PR, a second run builds what the plan says from `main`, and its code PR closes the issue.
- A scripted run on such an issue is still a plan run when the only merged pull request from its plan branch went into a branch other than `main`.
- The job's log gives the session's cost, and the first real runs' costs are written here.
- After the agent's second push to an open pull request and a maintainer's go-ahead, CI's result for the new commit shows on the pull request.
- Decision 0059's Status line names Decision 0061, once the fix run has moved from its point 10.

## Follow-ups, not built

- **The action installs Claude Code with a script it fetches at run time.** `base-action/action.yml` at the pinned commit runs `curl https://claude.ai/install.sh | bash -s -- 2.1.337` and checks no hash of what it fetched. Pinning the action's commit doesn't pin that script.
- **Fly's tool is fetched at run time too.** `deploy.yml`, `preview.yml` and `template-check.yml` install it with the `setup-flyctl` action at a pinned commit. The previews' security review said the action checks no checksum of what it downloads, which wasn't read again.
- **A database user that isn't a superuser.** This one comes first. The agent can run a program inside the database's container as the database's superuser. `check` stops that container starting a connection from its own address or looking up a name, the container has no `NET_RAW`, and it holds no secret and no file of the runner's. A lesser user for the agent would stop the program itself, and with it the firewall, the resolver address and the dropped capability stop being the only walls. The suites create and drop databases and extensions, so what the lesser user needs has to be found first.
- **A network namespace of the sandbox's own.** A unit shares the machine's, so every service within a unit's reach has to be found and stopped, and the probe can only fail on the ones it can see, when it looks. A private namespace, with the proxy and the database passed in, would remove that whole class, abstract sockets among them.
- **`push` without the runner.** `agent_fix.py` takes the rules from `agent_rules.py`, and still imports `agent_runner.py` for the record `pack` writes and for delivering the brief, so the `push` job loads the code that starts processes though it starts none with it. The record's constants would sit beside the rules, and `brief --deliver` would import the runner where it needs it.
- **A maintainer's review of the fix run's pull request reaching the agent.** A fix run is given the issue and its comments, and never the pull request's reviews or comments. So a request for changes reaches the next run only when a maintainer writes it on the issue before adding `agent:fix` again. The agent's own questions go to the issue too: a look run's answer says whether it needs the reporter or a maintainer, and a fix run can end with `needs_answer` and push nothing. The owner asked about this on 2026-12-15, and nothing is decided.
- **A preview of the commit a maintainer read.** Built on 2026-12-13 as approve-then-label, and replaced on 2026-12-15 by the go-ahead ([Decision 0055](../architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)): a maintainer's review of the head that approves it or whose first line is `/preview` starts CI and the preview of that commit, and the `preview` label is retired. A maintainer's own push deploys on any branch, so a maintainer who pushes on top of agent commits they haven't read deploys those too. A go-ahead sent from a page loaded before a push names the newer commit, so a maintainer reloads first. The new path was first seen on GitHub on 2026-12-15, on the owner's own pull request 98, and not yet on an agent's: [`infra/README.md`](../../infra/README.md), "What can only be checked on the real platform", says what was seen and what is still to see. [AI-written work under a machine account](ai-written-work-under-a-machine-account.md) has the earlier rule as its WS4 and the go-ahead as its WS6.
- **Claude Code's `--safe-mode`.** It loads no `CLAUDE.md`, skill, plugin, hook, MCP server, custom command or agent, whatever a file is called, where the path rule has to name each file. It hasn't been tried in the sandbox, and the agent would then get `main`'s `CLAUDE.md` from the prompt alone, as it does now. It would also take away the skills WS5 gives the session, so it no longer fits as it stands.
- **The check provokes a compaction.** The check's session is two requests, so a beta value that only a compaction carries isn't seen there. A stand-in that reports about a million input tokens on its first answer had 2.1.337 compact, in the correctness review's run.
- **A checker the agent can run on its commit messages.** The agent reads its messages against the rule's words. `push`'s own check as a command in the sandbox would tell it for certain.
- **`reported` only with the unit's status 0.** `reported` is read from the session's log, which a command of the agent's may be able to write a line into. The unit's own status is on the runner's side.
- **An allow-list for the API's answer headers.** The proxy gives back every header but those of one connection and the organisation id. A list of what Claude Code needs, such as `retry-after`, the rate-limit headers and `request-id`, would give back nothing else.
- **One slice for the agent's units, with a memory limit.** See the memory limit below. One slice would bound all of the agent's units together.
- **One function for `escaped` and `defused`.** The fix run's comment escapes Markdown in one function and breaks mentions and addresses in another, and the two lists have to be kept in step by hand.
- **The label's 404 by the issue's state.** The comment takes a 404 on removing the label for a label already gone, by `gh`'s wording. Asking for the issue's labels would say so without the wording.
- **System folders on the runner's `PATH` made read-only for others.** `chmod go-w` on them in `check` would be a second wall behind the full paths.
- **The comment's last line when a pull request is open.** It gives the link that opens one, as it did on the second run for issue 64. To link the open one instead, the job that writes the comment would have to read the branch's pull requests.
- **`setup-uv`'s warning.** Each run carries one warning, that the action's folder is empty, which it is by design. The warning names an input that mutes it.
- **A trailer on the agent's commits.** They are `github-actions[bot]`'s, with no trailer: Claude Code's own holds an address, which `push` refuses, so it is turned off. The owner's convention puts a `Co-developed-by` line that names the tool and the model on a commit an AI wrote. The owner was asked on 2026-12-10.
- **A bound on spending in the proxy.** The proxy counts requests, 600, and not tokens, and each request may ask for the model's largest answer. The workspace's spending limit is the one bound on the amount. A meter in the proxy, or a cap on requests in flight, would add one.
- **A memory limit on the agent's units.** None is set, so a runaway command can exhaust the runner and end the job with no report. It ends its own run only.
- **Fly's setup action unverified.** `superfly/flyctl-actions/setup-flyctl` is in the caches test's table without its `action.yml` having been read at the pinned commit.
- **The look run's comment quoted as the fix run's is.** The fix run's comment quotes the agent's summary and escapes it, so no link, image, HTML tag, mention, bare address or issue reference can form. The look run's answer isn't treated that way yet.
- **Claude Code and pnpm pinned by hash.** The fix run installs both from npm at pinned versions, and checks no hash of what it fetched.
- **A maintainer deleting the agent's branch during a run.** The run's push is then checked as a first run's, from `main`, and makes the branch again.
- **The rule in `claude-project-discipline`.** The owner means to merge this project's process and agent flow with another of their projects' into the discipline both follow, which is why the rule of Decision 0060 keeps that project's words. Nothing is proposed there until the owner asks.
- **mdBook and `d2` in the sandbox.** Neither is installed there, so a plan run can run the two checks of the docs and can't build the site or render a diagram. CI's Docs job does both once a maintainer's go-ahead names the head.
- **A label that a refused gate leaves on.** When the gate says no, nothing removes `agent:look`, and a maintainer takes it off before adding it again.

## Phase exit criteria

When all of these are true, this plan closes:

- [ ] One real bug has gone from an issue to a landed pull request by these steps, and its reporter or the owner checked the fix on the preview.
- [ ] One enhancement has had its approach agreed by a maintainer before any code was written: in its issue, or on its plan PR once WS5 is built.
- [x] Decision 0045's condition on who can push is met.
- [x] The decision record is accepted, and an area doc describes the workflows as built. Met on 2026-12-18: the owner accepted Decision 0059, and [the area doc](../architecture/issue-agent.md) describes the look run and the fix run.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [Decision 0059](../architecture/decisions/0059-the-issue-agent-runs-in-github-actions-on-a-maintainer-s-label-and-only-main-s-workflows-read-a-secret.md) — what was chosen for the agent, and why
- [Decision 0060](../architecture/decisions/0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.md) — which changes get a plan PR before a code PR
- [Decision 0061](../architecture/decisions/0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) — the session's tools, `/simplify`, `/code-review`, and the plan PR in the fix run
- [Spike](../architecture/decisions/spikes/can-the-fix-run-s-session-call-a-skill-and-start-sub-agents-through-the-key-proxy.md) — whether the session can call a skill and start sub-agents through the key proxy
- [Decision 0045](../architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — previews, and the two conditions this plan meets or waits on
- [Pull-request previews](pull-request-previews.md) — the plan that built previews
- [Owner actions](owner-actions.md) — the owner's list
- [Claude Code GitHub Actions](https://code.claude.com/docs/en/github-actions) and the action's [security notes](https://github.com/anthropics/claude-code-action/blob/main/docs/security.md) — who can start a run, and what the action does with other people's text
- GitHub on [`pull_request_target`](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target) and on [what a workflow's own token starts](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)
- [Anthropic's Consumer Terms](https://www.anthropic.com/legal/consumer-terms) and [Usage Policy](https://www.anthropic.com/legal/aup) — read on 2026-12-06
