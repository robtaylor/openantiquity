# Decision 0052 — GitHub deploys the jobs app with a deploy token of its own, after the site

**Status:** Accepted (2026-12-15).

**Current architecture:** [infra/README.md, "A deploy"](../../../infra/README.md#a-deploy).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of two Fly apps that had to run the same commit, facing a jobs image that the owner built from a laptop after every deploy and that fell behind whenever that was put off, we chose to have the deploy workflow build the jobs app's image and move its hourly machine too, with a deploy token for that app alone kept in GitHub's `production` environment, accepting that a workflow on `main` could from then on choose the code that ran beside Defra's login.

## Context

The site ran as two apps on Fly. The web app `openantiquity` was deployed by `.github/workflows/deploy.yml` from 2026-11-27, started by hand by the owner, with a deploy token for that app alone in the `production` environment. The jobs app `openantiquity-jobs` held Defra's login and the key that writes the elevation bucket, and one machine in it, started hourly by Fly's scheduler, did the site's upkeep ([Decision 0018](0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md)).

GitHub was kept away from the jobs app. After each deploy the owner built the jobs image of the same commit from a laptop and moved the hourly machine to it, with `infra/fly_jobs.py build` and `schedule`. That caution was written into the runbook on 2026-11-11 and 12, when hosting moved to Fly, and into no decision record.

It had costs:

- The two apps ran different commits whenever the second step was put off. On 2026-11-28 a release was left half done overnight, the night's refresh ran on the old image and wasn't written down, and the morning's check raised a false alarm.
- The build held one connection open for several minutes. On 2026-12-15 it failed five times while the laptop slept.
- Every deploy needed someone at that laptop.

On 2026-12-15 the owner asked why Defra's login couldn't be a secret on GitHub. By then a ruleset let only the owner update `main`, the `production` environment took runs from `main` alone, and a deploy job ran only when the owner had started that attempt.

## Decision

1. GitHub held `FLY_API_TOKEN_JOBS`, a Fly deploy token for `openantiquity-jobs` alone, good for 90 days, in the `production` environment. The owner made it on 2026-12-15.
2. `deploy.yml` gained a second job, which ran after the site's had passed. It built the jobs image of the same commit on Fly's builder and moved the hourly machine to it, with `infra/fly_jobs.py`. It carried the same owner-only condition as the site's job.
3. Each job was given one token. The site's job never named the jobs app's, and the jobs app's never named the site's.
4. Defra's login stayed in the jobs app and nowhere else. Decision 0018 stood.
5. The hourly machine stayed on Fly's scheduler. The job waited up to twenty minutes for a run under way to end, and otherwise failed, to be run again once the machine had stopped.
6. A run again used its own commit, so the job first asked the site which commit it served, and stopped unless it was the run's own. The site had reported that commit in `/api/v1/meta` since 2026-11-14.
7. The laptop commands stayed as the way to finish a deploy by hand.
8. The token's expiry was listed in `infra/credentials.toml`, where the scheduled check raised an issue 21 days before it.

## Alternatives considered

- **Defra's login as a secret on GitHub, with the jobs run from there** — rejected because it would have put the login itself in a second store, where any step given it could send it anywhere. A deploy token couldn't read the login, though code deployed with it could, and it could be revoked with one command. As GitHub documented it, a scheduled workflow in a public repository also stopped after 60 days with no commit, and a job on GitHub's own runners ended at six hours, which was the refresh's own limit. The refresh kept its downloads on a volume, which a runner didn't have.
- **Keep building from the laptop** — rejected because of the costs above.
- **GitHub's timer starting the hourly machine on Fly** — rejected because it gained nothing over Fly's own scheduler and added the 60-day stop.
- **A second environment for the jobs app's token** — not taken. Both jobs ran the same pinned actions and the same flyctl download, so something hostile in either would have seen that job's token either way, and it needed a new environment and a new token from the owner.
- **One wider token for both apps** — rejected because it was more than either job needed.

## Consequences

- A deploy became one act. The two apps moved to a commit together, or the run's summary said how to finish.
- From then on a workflow file on `main` could choose the code that ran beside Defra's login and the bucket's key, and code that ran there could read both. What held that was the ruleset on `main`, the environment's branch rule, the owner-only condition on the job, and the tests on the workflow in `backend/tests/infra/test_workflows.py`.
- A pinned action or the flyctl download, had it turned hostile, could have deployed to the jobs app from inside the job. The web app's token already carried that risk for the site.
- A deploy during the nightly refresh failed at the move, with the site deployed and the jobs image built and unused. The hourly machine ran the commit before until the job was run again.
- Running the whole of an old run again deployed that run's commit to the site as well as to the jobs app. That was a rollback, and nothing stopped the owner from making one that way.
- The move followed the build within seconds, so the update of the machine was tried three times, twenty seconds apart, for a registry that didn't show the image yet. Each further try checked first that the machine hadn't started.
- A second token had to be renewed every 90 days.

## Walk-back options

- **If the token is thought to be exposed** — revoke it (`fly tokens list --app openantiquity-jobs`, `fly tokens revoke <id>`) and delete the secret. The site's deploy still works, and the laptop commands finish it.
- **If the two jobs come to run different actions** — give the jobs app's token an environment of its own, so the site's job can't be handed it.
- **If a rollback by running an old run again does harm** — have the site's job refuse a commit older than the one the site serves, unless the owner says so in the run's input.

## Links

- [Decision 0018](0018-hosting-moves-to-fly-io-with-managed-postgres-and-tigris.md) — the two apps, and Defra's login in the jobs app alone.
- [Decision 0044](0044-the-refresh-writes-down-each-of-its-runs-and-a-scheduled-workflow-raises-an-issue-when-it-is-behind.md) — the pattern the expiry reminder follows.
- `infra/README.md`, "What runs on a timer" — why the hourly machine is on Fly.
