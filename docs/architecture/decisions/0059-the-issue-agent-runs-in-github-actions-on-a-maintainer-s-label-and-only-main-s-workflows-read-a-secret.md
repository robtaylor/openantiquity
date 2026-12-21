# Decision 0059 — The issue agent runs in GitHub Actions on a maintainer's label, and only main's workflows read a secret

**Status:** Accepted (2026-12-18). The owner accepted it that day. The look run and the fix run on `main` work as its points say, but for what commit `607d51b` and Decisions 0050, 0055 and 0056 moved, which the Context's first paragraph lists, and for its point 10, the session's tools, which Decision 0061 moved. The handoff of point 11 is built and hasn't been seen on a run.

**Current architecture:** [Issue agent](../issue-agent.md), and for the previews of point 3 [infra/README.md, "Previews"](../../../infra/README.md#previews).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of a public repository whose owner wanted an agent to look at bugs and enhancements, facing issue text that anyone can write and credentials that spend and deploy, we chose runs that only a maintainer's label starts, in GitHub Actions, with every secret read by `main`'s workflows alone and the agent's commands held in a sandbox, to achieve an agent that writes code with no credential within its reach, accepting that a maintainer labelled each issue and read each change before its preview.

## Context

Today the look run and the fix run are on `main` and work as the points below say, but for what four later changes moved. Since 2026-12-10 a maintainer is a person with the admin role alone, and each job that is given an environment names who may start it, or refuses a re-run (commit `607d51b`); no record covers that change yet, and [the machine-account plan](../../plans/ai-written-work-under-a-machine-account.md) is to write one, as its WS5. The fix run opens its own pull request as the machine account ([Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md)). A maintainer's go-ahead review has taken the place of the `preview` label, a maintainer's own push deploys on any branch, and the previews' policy allows `workflow_run` too ([Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)). The second ruleset of point 4 leaves out `gh-pages`, the branch the docs site is published on ([Decision 0056](0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md)). The handoff of point 11 is built and hasn't been seen on a run.

On 2026-12-06 the owner asked the session for the repository to be set up "so that bugs and enhancements get looked at by an agent". A bug was to be confirmed and then fixed, an enhancement's approach agreed in its issue, and a preview was to let the reporter check a change before it landed.

The repository was public, so anyone could write the text of an issue, and the agent would read it. Previews already ran for the owner's own branches ([Decision 0045](0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md)). Their workflow ran the pull request's own script with every preview token, and that decision set a condition for the day anyone but the owner could push a branch. An agent that pushes branches was that day.

The same day the owner chose three things. A maintainer's label was to start the agent writing code. The agent was to run Claude models only. The owner's own Claude login was to pay for the runs, with an API key in its place if the runs used too much of the plan.

An independent review read the first draft of the plan that day against GitHub's, Fly's and Anthropic's documents. Four of its findings shaped what follows:

- GitHub blocked `pull_request_target` in public repositories unless a policy allowed it, and the draft had built the previews on that event without knowing.
- Fly's tool read a file that a `preview.toml` named from the machine that ran the deploy, which was the runner. So a pull request's own `preview.toml` wasn't inert.
- A push with the workflow's own token to a branch with an open pull request left that pull request's workflows waiting for someone with write access to approve them. The draft had said such a push started nothing, and had the fix run start CI itself.
- A list of allowed commands wasn't a wall. The test commands ran code the agent wrote, and the action's security notes said of its own protections: "It is not a sandbox".

The review left three questions. The owner answered yes to a policy allowing `pull_request_target` for the previews' workflow, yes to rulesets keeping the agent's token to its own branches, and of the fix run's credential said: "whichever you consider correct". The owner also asked where the agent would run, and on hearing that it was GitHub Actions said: "I guess that does make quite a lot of sense - we will definitely have the right development environment".

The fix run was built over the next four days and reached `main` on 2026-12-10. Its first build ran the agent as a Unix user of its own, and two reviews found that this couldn't hold, for the reasons given under the alternatives.

## Decision

1. **Every run started with a maintainer.** A maintainer put `agent:look` on an issue to have the agent read it and answer in one comment, and `agent:fix` to have it write code. Nothing ran because someone opened an issue or left a comment. A maintainer was anyone with write access to the repository, who on 2026-12-06 was the owner alone.
2. **Only `main`'s workflows read a secret.** The `agent` and `preview` environments took runs from `main` alone. A run of a pull request's own workflow could read neither, whatever its branch held and whoever approved it.
3. **Previews ran from `main`.** The previews' workflow started on `pull_request_target`, under a policy that allowed that event for `preview.yml` and for no other workflow. It ran `main`'s copies of the previews' scripts with `main`'s `preview.toml`, and handed Fly the pull request's tree only as a folder to build. Nothing from the tree ran on the runner. A push deployed on its own only when everyone behind it was a maintainer and the branch wasn't under `claude/`. An agent's branch waited for a maintainer to put the `preview` label on its pull request once they had read the change. This met Decision 0045's condition.
4. **The agent's GitHub token was the workflow's own.** No GitHub App was installed and no personal token made. Three rulesets held the token: `main: only the owner updates`, `branches: only the owner, but for the agent's own`, which kept it to branches under `claude/`, and `tags: only the owner`. The repository's setting that lets Actions create pull requests stayed off, so the run's comment carried a link and a maintainer opened the pull request.
5. **The look run kept the issue's text away from anything that could act.** A script from `main` wrote the agent's brief: GitHub's rendering of the issue as it stood at the time GitHub recorded for the label, so that the agent read what a reader of the page saw then, with hidden text and later edits left out. The session had three tools, which read and searched the code. The answer was checked and shaped before it left the job that ran the agent, and a second job, which held no Claude credential, posted it.
6. **The fix run kept the write away from the agent.** The session got no GitHub token, and the job that ran it could only read. A second job, on a fresh runner where the agent never ran, checked the agent's commits as a stranger's data with `main`'s script, refused any change under `.github/`, and pushed to `claude/issue-N` alone. A third wrote the comment. No job could start or re-run a workflow.
7. **Every command of the fix run's agent ran in a sandbox, and the key stayed outside it.** Each command ran as a user of the agent's own in a transient systemd unit, and `main`'s script started Claude Code itself in one, where the look run used Anthropic's action. The API key stayed in a proxy in the runner's own process, so no process of the agent's held it. A probe checked the sandbox before the key was loaded, and the session's network reached the runner alone: the proxy and the database.
8. **Two credentials paid.** The look run, which executed nothing, used the owner's Claude login token. The fix run used an API key from a Console workspace of its own, with a spending limit. The owner left the fix run's credential to the session, which chose the key on the review's advice.
9. **The agent ran in GitHub Actions**, on GitHub's hosted runners, and not on the owner's laptop or in Claude Code on the web. A runner gave the fix run PostGIS, `uv` and `pnpm`, set up as CI set them up.
10. **A bug was confirmed by a failing test before it was fixed.** The agent wrote a test that failed for the reason the issue gave. When it couldn't make one fail, it said so and pushed nothing. For an enhancement, `agent:fix` waited until the reporter and a maintainer had agreed the approach in the issue.
11. **The session had about an hour.** GitHub ended a job on its hosted runners after six hours, and the owner asked that the design take care over that limit. The session stopped itself at 50 minutes and its step at 55. A run was told its deadline when it started. One that couldn't finish was to commit a handoff on its branch, as the owner suggested, and the next run was to read it as notes to check and not as instructions, because a run steered by an issue's text could have written it.
12. **The agent used Claude models only**, Sonnet 5.5 for the look and the fix. Every comment it wrote said that an AI wrote it, which Anthropic's Usage Policy required of an agent that talks to people outside.

## Alternatives considered

- **A run that anyone's issue or comment starts** — rejected for three reasons. Anthropic's documents gave the plan's login token for CI and for the GitHub Action's own set-up, and nothing in them covered a run a stranger starts. The nearest sentences pointed against it: plan limits "assume ordinary, individual usage", and the Usage Policy barred services that "route requests through consumer subscriptions". That was a reading of the documents on 2026-12-06 and not legal advice. The action marked the input that lets people without write access start a run as risky. And nobody but a maintainer was to spend the owner's plan.
- **Claude Code on the web** — rejected from Anthropic's documents, without a trial. There the agent would have acted as the owner on GitHub, an admin whom every ruleset lets through. Its triggers needed the Claude GitHub App, its issue triggers had no documented filter by label, and nothing woke a session when a reporter replied. Its advantage was that it kept long-lived credentials off the machine that ran the agent's code. The fix run answered that risk with a key the owner could delete, in a workspace of its own.
- **Two workflows joined by `workflow_run`** — the other way to run the previews from `main`. It needed a comment in place of the label and a sweep to free the slots of closed pull requests, and the owner agreed to the policy for `pull_request_target` instead.
- **An approval on the `preview` environment before a run reads its tokens** — the other way Decision 0045 gave to meet its condition. The plan took the way from `main`, and nobody wrote down why this one was passed over.
- **The fix run starting CI itself with `workflow_dispatch`** — rejected because CI had no such trigger, and the permission to dispatch would also have let the agent start a production deploy. A maintainer approved the waiting runs instead.
- **A list of allowed commands as the fix run's wall** — rejected because the test commands ran code the agent wrote.
- **A token that could write, in the job that ran the agent** — the plan's draft. Rejected in the build, because whatever the agent started was taken as possibly steered by the issue's text.
- **The agent as a Unix user of its own, with no unit round its commands** — built first, and rejected after two reviews. GitHub's image left system folders writable by every user, a command the agent started could read the key from Claude Code's environment, files were written into the agent's home as root, and the runner's side couldn't signal a `sudo` it had started.
- **The owner's login token for the fix run** — rejected because the fix run executed code the agent wrote while it held the credential. A leaked key would cost at most the workspace's limit, where a leaked login token would give its holder the owner's plan until the owner removed it.

## Consequences

- A maintainer labelled every issue, and labelled it again once a reporter had replied, since nothing woke the agent.
- Write access was what made someone a maintainer, which came to the same as the owner while nobody else had it.
- A maintainer read each change before its preview. A preview ran the branch's code at a public address, beside a copy of the live database, and the workflow couldn't judge the code.
- The agent's push to a branch with an open pull request left that pull request's CI waiting for a maintainer's approval.
- The agent could change no workflow file. A change to `preview.toml` couldn't be tried on a preview, and a fork's pull request got none.
- What was left to a steered agent was spending on the account while its session lasted. The workspace's spending limit was the one bound on the amount, and it couldn't be seen from the repository.
- The look run still held the owner's login token, in a job whose agent had no tool that could reach it. A leak of it would have given its holder the owner's plan.
- `pull_request_target` stayed blocked for every workflow but the previews'.

## Walk-back options

- **If labelling each issue becomes a chore** — give a first look without a maintainer, with an API key and a job that can only read, comment and label.
- **If the look runs use too much of the owner's plan** — put an API key in the login token's place, as the owner chose on 2026-12-06.
- **If the repository moves to an organisation** — read again every test of who a maintainer is, since each was written for a repository a person owns.
- **If a credential leaks** — remove the login token in Settings on claude.ai, or delete the API key in the Console. Deleting the secret on GitHub ends neither.

## Links

- [Decision 0045](0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — previews for the owner's branches, and the condition point 3 met
- [Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md) — the machine account opening the fix run's pull request, in place of the link in point 4
- [Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md) — the go-ahead review, in place of the `preview` label in point 3
- [The issue agent's plan](../../plans/issue-agent.md) — the reviews, the trials on GitHub's runner and the first runs
- [`infra/README.md`](../../../infra/README.md), "The issue agent" — how each credential is set, renewed and ended
