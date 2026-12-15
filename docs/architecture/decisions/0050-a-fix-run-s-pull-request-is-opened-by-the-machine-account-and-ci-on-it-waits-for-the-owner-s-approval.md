# Decision 0050 — A fix run's pull request is opened by the machine account, and CI on it waits for the owner's approval

**Status:** Accepted (2026-12-15).

**Current architecture:** [Issue agent, "Opening the pull request"](../issue-agent.md#opening-the-pull-request) and [Testing, "CI"](../testing.md#ci), whose gate [Decision 0055](0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md) changed.

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of the fix run's finished work, facing pull requests the owner opened under their own login, which nobody could approve, we chose to have the run open them as the machine account and CI wait for the owner's approval of the head, to achieve a reviewable author and no code run unread, accepting a green pull request before CI runs.

## Context

Before this decision a fix run pushed finished work to `claude/issue-N` and its comment carried a compare link. The owner opened each pull request under their own login, so none could carry an approval, and under [Decision 0046](archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md) the `preview` label alone deployed them. CI ran on them at once, on code nobody had read.

The machine account had been a collaborator with write access since 2026-12-14.

On 2026-12-15, after two such runs on issue 27, the owner asked for a title that says what the change does and a description that links the issue and says what was done, then asked why the run couldn't open the pull request itself, and approved building it: "yes, build the fix run opening its own pull request". The same day they agreed to an environment of its own for the token.

## Decision

1. The fix run opened the pull request for finished work itself, as the machine account, with a classic token of that account's with the `public_repo` scope.
2. The token was named in one step of one job, `open`, which ran `main`'s `infra/agent_fix.py` and nothing the agent wrote. It lived in an environment of its own, `agent-pr`, which took runs from `main` alone, and not in `agent`, the environment of the job that runs the agent.
3. `open` refused to open anything when the token's login had the admin role, or when its role couldn't be read, since a pull request a maintainer opens deploys on the label alone.
4. The agent's report gained a title, one line under 70 characters. The description opened with a notice that an AI wrote it, closed the issue with `Closes #N.`, and quoted the agent's summary and first test as the issue comment does.
5. A pull request whose head or base branch starts `claude/` and whose author isn't the repository's owner got CI only once the owner's approving review named its head. A first job in `ci.yml`, `gate`, decided that from the event alone, and every other job needed its yes. The rule lived in the pull request's own copy of `ci.yml`.
6. With no token stored, `open` read nothing and opened nothing, and the run behaved as before.

## Alternatives considered

- **The workflow's own token** — rejected because it needs "Allow GitHub Actions to create and approve pull requests" on for every workflow, and GitHub starts no workflow from an event its own token made, so no CI or previews run would start.
- **An app of the owner's** — rejected as a second identity for AI-written work.
- **The token in the `agent` environment** — rejected because a mistake in the workflow could then hand it to the job that runs the agent.
- **An environment with a required reviewer to hold CI** — rejected because every CI job would need it, and it approves a run, not a commit.
- **Letting CI run at once** — rejected because CI's runners have the open network, and the code is one nobody has read.
- **A gate that calls a script from `main`** — rejected because the pull request's copy of the workflow decides whether to call it, so it adds nothing for the agent, whose work can't touch `.github/`.

## Consequences

- A review was recorded against the head as sent, so an approval from a page opened before a push approved the pushed commit. The owner was to reload first.
- A job the gate skipped reported as passed, and a skipped job counted as a success even for a required check. So CI's jobs were never to be required checks.
- A pull request the owner opened from a `claude/` branch still ran CI at once, on every push.
- On a review CI tested the approved head alone, not its merge with `main`. Anyone with write access could re-run that run, which replayed the approved commit with no secrets.
- The rule held for the agent, not for a collaborator who edited `ci.yml` on their own branch, nor for a fork's author who edited their pull request's copy, held only by GitHub's approval of an outside contributor's runs. The base clause held against a stranger who left `ci.yml` alone.
- The owner stood for "maintainer" in the gate. In an organisation no reviewer would have matched, which failed safe.

## Walk-back options

- **If the token leaks** — delete the secret, and `open` opens nothing.
- **If the repository moves to an organisation** — replace the owner comparison with a team or role the gate can read.

## Links

- [Decision 0046](archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md) — the approval rule for previews this one mirrors for CI
- `docs/plans/ai-written-work-under-a-machine-account.md` — the machine-account plan, not yet on `main`
