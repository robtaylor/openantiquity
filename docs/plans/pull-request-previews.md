# Plan — Pull-request previews: a maintainer's pull request deploys a preview of the whole site

**Status:** Active. Previews have run since 2026-12-06. A maintainer's own pull request that changes code gets one, another's from a branch of the repository waits for a maintainer's go-ahead, and one from a fork gets none. Sign-in has worked on a preview since that evening, and the workflow has run from `main` since that night. The nightly copy has run by itself each night since 2026-12-07. WS7's exit criteria have all been seen on GitHub, the last on 2026-12-09. Three things are open. No OpenStreetMap sign-in on a preview has yet opened an account that was already on the live site. The morning check has never found a stale template, so its warning to the owner hasn't been seen on GitHub. And WS8, the go-ahead review in place of the `preview` label, has been on `main` since 2026-12-15 with none of its exit criteria met yet.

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

A pull request from a branch of the repository gets a preview of the whole site at a fixed address, with its own copy of the live database, and gives it up when it closes. [Decision 0045](../architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) says what was chosen and why.

## Prerequisites

- Decision 0045 is accepted. The owner agreed to its design on 2026-12-05 and approved the record on 2026-12-06, after the trial had changed parts of it. Sign-in on a preview was the last part to work, on the evening of 2026-12-06.
- [The spike](../architecture/decisions/spikes/pull-request-previews-on-fly.md) is resolved, with every question answered.
- Every step on Fly, Tigris, GitHub's secrets and the sign-in providers is taken in the main session, never by a sub-agent, and each step that touches production waits for the owner's word (WS5).

## Where things stand (2026-12-18)

- WS1 The rest of the trial: done, except one check. Terrain and sign-in were each seen on a preview on 2026-12-06, and the spike is resolved. No OpenStreetMap sign-in has yet opened an account that was already on the live site. One thing wasn't measured: what the template's turned-down write-ahead logging saves on the restore.
- WS2 The template and the nightly copy: built, landed and scheduled. Three whole copies ran on 2026-12-05 and 2026-12-06, two started by hand and one by `schedule`, and the daily machine `copy` exists. The morning check ran on its own schedule for the first time on 2026-12-06 and found the template 6.5 hours old. The copy it found was the one `schedule` started at 01:20 UTC when it made the machine: Fly had not then started `copy` by itself. It has since, on three nights running. The morning checks of 2026-12-07, 2026-12-08 and 2026-12-09 each found a template copied at 01:20 UTC that day, and the machine's events show the last two starts, each ending about 19 minutes later.
- WS3 The previews script and the workflow: built, landed and running. Its four exit criteria are met, the fourth on 2026-12-10 by pull request 70, from a fork. One fault found on 2026-12-06 was fixed the same day: a claim made while the nightly copy ran forked the template in the middle of a restore, and its database then needed hours to replay the log. A claim now waits for the template to stop. The workflow has run from `main` since the night of 2026-12-06, and treats the pull request's tree as data (WS7).
- WS4 A preview says that it is one: done. It landed as pull request 35 and has been live since 2026-12-06.
- WS5 Set-up: done. On 2026-12-06 the owner confirmed the three grants, gave the storage key its role on the elevation bucket and made the two sign-in clients, whose values went on the ten apps the same day.
- WS6 Documents: done.
- WS7 Previews that commits nobody with write access pushed can't start: live since the night of 2026-12-06. All seven of its exit criteria have been seen on GitHub, the last on 2026-12-09, so Decision 0045's condition about who can push a branch is met.
- WS8 A maintainer's go-ahead review in place of the label: in flight. On `main` since the night of 2026-12-15, and seen on GitHub then on the owner's own pull request 98. None of its four exit criteria has been seen on GitHub yet.

## Workstreams

### WS1 — The rest of the trial

**Status:** Done on 2026-12-06, except one check and one thing that wasn't measured. No OpenStreetMap sign-in on a preview has yet opened an account that was already on the live site: the owner's made a new one, because the copy held none of theirs. What the template's turned-down write-ahead logging saves on the restore isn't known: every copy ran with it turned down. The spike's Findings hold each answer, and Decision 0045 holds what they changed.

Each answer goes in the spike's Findings as it is found. Decision 0045 has been accepted since 2026-12-06, so a finding that changes the design now needs a new record.

**Deliverables:**

- **The nightly copy, by hand once.** An app `openantiquity-snapshot`, attached to the live cluster, runs the PostGIS image and pipes `pg_dump` of the live database into `pg_restore` on the template machine over Fly's private network. Find out:
  - how long it takes at the volume's 16 MB a second, and what it does to the live database while it runs;
  - what a dump of a Managed Postgres database needs to restore on a plain one: who owns what, which extensions need a superuser, anything Fly's own;
  - that `fieldclub-release` finds nothing to add to the restored schema, and the application runs on it.
- **The template's settings.** It has no replica and can be made again from the live database, so its write-ahead logging can be turned down. Measure what that saves on the restore.
- **The template's size.** A fork keeps its source's size and a volume can't be made smaller. Make the template's volume about twice the database.
- **A clean fork.** Find out whether a fork has to be taken with the template's machine stopped for the fork's database to start without replaying its log.
- **A preview by hand, end to end.** Fork the template, start a Postgres machine on the fork, deploy the web app's image to `openantiquity-preview-01` against it, and check the release command, terrain from the live elevation bucket, and sign-in at the fixed address once a preview sign-in client exists.
- **How a preview finds its database.** Either a name that stays the same for each app's database machine, or the machine's own address set as a secret when the app is taken.
- **What a deploy token can do.** Check that a token for `openantiquity-previews-db` alone can fork a volume and start and destroy a machine there, and that a token for a preview app alone can deploy to it, destroy its machines and set a secret on it.

**Exit criteria:**

- The spike is Resolved, with its Outcome written.
- Decision 0045 says what was found, where a finding changed it.

### WS2 — The template and the nightly copy

**Status:** Built and running. `infra/fly/snapshot.sh` makes the copy, `infra/fly_snapshot.py` keeps its daily machine and reads the template's age, and `template-check.yml` raises an issue when the template is more than two days old. The runbook is `infra/README.md`, "The nightly copy". The check failed on its first run on GitHub, by hand on 2026-12-06, because the runner had `flyctl` and no `fly`. It has passed since the workflow links the two. The machine `copy` was made on 2026-12-06 and its first copy ran at once. The second exit criterion was met that day: pull request 36's preview answered with the live site's 30 findings. The first was met on 2026-12-08: Fly started the copy by itself at 01:20 UTC on 2026-12-07, 2026-12-08 and 2026-12-09, and each morning's check found a template 6.5 hours old.

**Deliverables:**

- The nightly copy as a scheduled machine in `openantiquity-snapshot`, made and kept up to date by a script in `infra/`, in the manner of `infra/fly_jobs.py`: settings in a file under `infra/fly/`, `--dry-run`, and no secret read by the script.
- The image pinned by its digest. The trial ran `postgis/postgis:17-3.6`, which Fly's mirror gave as `sha256:5d4c5c5d10b415bec52b0b9cea1ae93ace3a451ff10ab8f8974988e336274452`.
- A copy that either replaces the template whole or leaves the last good one in place. A fork taken while a copy runs has the copy's log to replay, which was on course to take hours when it happened on 2026-12-06. So a claim waits for the template to stop (WS3).
- A way to see the template's age, and something that tells the owner when it is more than two days old, as `refresh-check.yml` does for the source refresh.
- Tests in `backend/tests/infra/`, each against a stand-in for the command it drives.

**Exit criteria:**

- The template is refreshed on two nights running with nobody's help. Seen on the three nights from 2026-12-07.
- A fork of it starts a database with the live site's findings in it.

### WS3 — The previews script and the workflow

**Status:** Built and running since 2026-12-06. `infra/fly_previews.py`, `infra/fly/preview-slots.toml`, `infra/fly/preview.toml` and `.github/workflows/preview.yml`, with `backend/tests/infra/test_fly_previews.py`. Pull request 36 got its address in a comment and answered there with its own build and the template's data. A second run for pull request 39 kept a database made on its preview. Closing pull requests 36 and 38 left ten apps and nothing of theirs. Pull requests 38 and 39 held two slots at once. Pull request 70, opened on 2026-12-10 from a fork by an account with no access, got nothing: its run skipped every job by the first job's condition, that the head branch is in this repository.

**Deliverables:**

- `infra/fly_previews.py`: take the lowest free app for a pull request, fork the template and start its database, deploy, and give the app up. Which pull request holds an app is read from Fly, from what its machines carry, and kept nowhere else.
- `infra/fly/preview.toml`: the web app's settings for a preview. One machine, suspended when idle. `backend/tests/infra/test_fly_config.py` starts the application's settings from it, as it does from `fly.toml`.
- `.github/workflows/preview.yml`:
  - on `pull_request_target`, for `opened`, `reopened`, `synchronize` and `closed`, and on `workflow_run` for CI's run for a review, so that `main`'s copy runs (WS7). It ran on `labeled` too until the `preview` label was retired on 2026-12-15;
  - only when the pull request's branch is in this repository;
  - in a `preview` environment that holds the tokens;
  - one run at a time for each pull request. Different pull requests run at once, and two can't take the same app because Fly refuses a second database machine of the same name. One group for all pull requests would lose events, because GitHub cancels a waiting run when another joins the group;
  - the preview's address as a comment on the pull request, written once and kept up to date;
  - third-party actions pinned by commit, and `actionlint` clean.
- A push to a pull request deploys again and keeps its database. Closing removes the preview's machines, its database machine and its volume.
- When all ten are taken, a comment says so and the run doesn't fail the pull request's checks.

**Exit criteria:**

- A pull request from a branch gets its address in a comment, and the site answers there with the pull request's build and the template's data.
- A push to it redeploys with what was made on the preview still there.
- Closing it leaves ten apps and no machine or volume of its own.
- A pull request from a fork gets nothing, and reads no secret. Seen on pull request 70: no job ran, so none was given an environment, nothing was deployed and no comment was written. Its CI waited for a maintainer's approval, which wasn't given.

### WS4 — A preview says that it is one

**Status:** Done. It landed as pull request 35 on 2026-12-05 and went live with the deploy of 2026-12-06. The setting is `FIELDCLUB_PREVIEW`, the pull request's number as digits.

A change to the application, test first. One setting marks a deployment as a preview.

**Deliverables:**

- A banner on every page that says this is a test copy of a pull request and that what is made here is thrown away. `docs/UI.md` fixes its place and words.
- `X-Robots-Tag: noindex` on every answer.
- No mail sent, whatever the mail settings say.
- The setting in `/meta`, optional to the interface's parser, and in `backend/.env.example`.
- The area docs that describe what changed: [The API](../architecture/api.md), [The interface](../architecture/interface.md) and the settings table in [Layout and conventions](../architecture/layout-and-conventions.md).

**Exit criteria:**

- Both check suites and the browser tests pass, with a test for each deliverable that fails without it.
- With the setting off, nothing a visitor to the live site is sent changes.

### WS5 — Set-up, with the owner's word at each step that touches production

**Status:** Done on 2026-12-06. The apps, the bucket, the logins and the tokens were made on 2026-12-05, and the owner's two steps followed on 2026-12-06: the storage key's role and the sign-in clients. [`infra/README.md`](../../infra/README.md), "Previews", records what was made and how.

This plan had held three new grants for the owner's word at each step: the read-only login on the live database for `openantiquity-snapshot`, the previews' storage key, and the eleven deploy tokens at GitHub. All three were made on the night of 2026-12-05, after the owner had agreed the design and had said, on leaving the session, not to stop for questions about deploying to production. That reading of the owner's word was the session's own. The owner confirmed all three on 2026-12-06.

One step turned up that the plan hadn't listed, and it was the owner's: the previews' storage key couldn't read `openantiquity-elevation` until it was given the role ReadOnly there in the Tigris console. The owner gave it on 2026-12-06, and terrain then drew on two previews.

The sign-in clients were the last step, and only the owner could take it. On 2026-12-06 the owner made one at Google and one at OpenStreetMap and put their ids and secrets in `.env`. The session set them on the ten apps and deployed them to the four previews that had a machine, and the owner then signed in on a preview with each provider.

**Deliverables:**

- The ten apps, `openantiquity-preview-01` to `-10`, made once and never destroyed.
- `openantiquity-previews-db`, which holds the template's machine and volume and each preview's database machine. The spike's last finding gives the commands the trial made it with.
- `openantiquity-snapshot`, attached to the live cluster. `fly mpg attach` prints the secret it sets: send its output through a filter.
- A bucket for previews' rendered tiles and photos, and one storage key that can write it and can only read `openantiquity-elevation`, set on the ten apps. `fly storage create` prints the key: capture it to an untracked file without showing it.
- On each preview app: a session key of its own, and the database's password.
- A deploy token for each of the ten apps and for `openantiquity-previews-db`, piped into the GitHub environment `preview` without being shown, each with an expiry.
- Sign-in clients for previews, which only the owner can make: one at Google and one at OpenStreetMap, each with the ten callbacks `https://openantiquity-preview-NN.fly.dev/api/v1/auth/oauth/<provider>/callback`, where `<provider>` is `google` or `osm`. Their ids and secrets are then set on the ten apps as secrets. The runbook gives the steps.

**Exit criteria:**

- Each of the ten apps holds every secret a preview needs and no machine.
- GitHub's `preview` environment holds eleven tokens, and none for the organisation, `openantiquity`, `openantiquity-jobs` or `openantiquity-snapshot`.

### WS6 — Documents

**Status:** Done on 2026-12-06. Decision 0045 changed during the trial, and the owner approved it as changed on 2026-12-06. Its status went from Accepted (partial) to Accepted when sign-in was seen to work on a preview, and the row for previews under Implementation status in Layout and conventions went the same day.

**Deliverables:**

- `infra/README.md`, "Previews", as the runbook: what exists, what each set-up step was, how to see what holds each app, how to free one by hand, and how to make the template again.
- [Testing](../architecture/testing.md): how to try a pull request on a preview.
- [Layout and conventions](../architecture/layout-and-conventions.md): the new files under `infra/`, and its row for previews under Implementation status gone.
- Decision 0045's status set from what the code does, and its forward-link checked.
- `CHANGELOG.md`.
- [Owner actions](owner-actions.md), WS16, already says what has to be settled before anyone but the owner has an account: either the privacy notice says copies are made for testing, or the nightly copy is narrowed. Check it is settled before the site opens to others.
- The handoff folded into these and removed.

**Exit criteria:**

- `uv run docs/scripts/doctool.py lint` reports no errors and no warnings.

### WS7 — Previews that commits nobody with write access pushed can't start

**Status:** Done. It landed on `main` on 2026-12-06 as `819af49`, and the limit on the `preview` environment was made in the same step. The policy for `preview.yml` was narrowed to `pull_request_target` alone that night, once the workflow had run on it. All seven exit criteria below have been seen on GitHub, the last on 2026-12-09, and Decision 0045's condition about who can push a branch is met.

Seen on GitHub that night, and the last on 2026-12-09:

- The `preview` label on pull request 39 deployed its head commit to slot 02 and came off, and the comment named the whole commit.
- Pull request 53 was a trial from the branch `claude/trial/preview-from-main`, opened by the owner. It got the comment that asks for the label, and its run skipped `slots` and `deploy`. Its branch changed what `infra/fly_previews.py` prints when it deploys and added a variable to `infra/fly/preview.toml`. The label then deployed it to slot 05 with `main`'s copies of both. The log holds `main`'s line and not the branch's, Fly validated `trusted/infra/fly/preview.toml`, and the machine has no such variable. Closing the pull request emptied the slot, and reopening it asked for the label again. It was closed unmerged.
- A workflow on the trial branch `trial/environment-refused` named the `preview` and `agent` environments on a push. GitHub refused both jobs before a step ran. Its message for the first was `Branch "trial/environment-refused" is not allowed to deploy to preview due to environment protection rules.`
- Both deploys built with Fly's Depot builder. Neither had a cached step, each being the first build in its app's own cache.
- Pull request 54, pushed by the owner to a branch outside `claude/`, got its preview on slot 05 without a label, and the comment named the whole commit. It was the second build in that app's cache, and 20 of its steps came from the cache.
- Pull request 53 was reopened and given the label, and its branch was brought up to `main` with "Update branch" while that run was deploying. The new run waited two and a half minutes for the deploy to end, then asked for the label for the new head.
- On 2026-12-09 pull request 53 was closed while the label's run was deploying, and the label `invalid` was added while the closing run waited. The run for `invalid` skipped every job. The closing run stayed waiting, and released the slot once the deploy had ended.

Decision 0045 accepted that the workflow ran the pull request's own copy of the previews script with all eleven tokens, while the owner was the only person who could push a branch. Its walk-back options name two ways to end that before anyone else can push: an approval on the `preview` environment, or a workflow that runs the script from `main` and only builds the pull request's code. This workstream takes the second. Agents are to push branches under `claude/`, and the repository's rulesets let only the owner push anywhere else.

**Deliverables:**

- `preview.yml` on `pull_request_target`, in four jobs. `decide` holds no secret and runs `infra/preview_pr.py plan`. `slots` holds the eleven tokens in the two steps that release and claim, and never checks out the pull request. `deploy` holds the claimed slot's token alone, checks the head commit out into `pr/` with no credentials, and hands that folder to Fly's builder. `report` holds no secret, takes the label off and writes the comment. Every job runs only `main`'s scripts.
- `plan` releases a pull request that is closed, has a base other than `main`, or changes only documents. It deploys on its own only when the sender, whoever ran the run and the author are maintainers, on any branch. Anything else waits for a maintainer's go-ahead: since 2026-12-15 a review of the head that approves it or whose first line is `/preview`, which reaches the workflow through CI's run for it ([Decision 0055](../architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)). Until then it waited for the `preview` label. A run whose head has moved on does nothing, and writes no comment. CI's runs for anything but a review have a concurrency group of their own, so they can't cancel a waiting run.
- The comment names the commit by all 40 characters, as a link.
- Both scripts print every line of text they didn't write through one function, so no line of the build's log, a file's name or another program's error can be a command to the runner. `deploy` reads its one token from `FLY_SLOT_TOKEN` and treats a missing token on GitHub as an error.
- Previews and the live site's deploy both ask for Fly's Depot builder with a cache of the app's own: `--depot=true --builder-pool=false --depot-scope=app`.
- The `preview` environment takes runs from `main` alone, set when this lands.
- `backend/tests/infra/test_preview_workflow.py` pins the workflow as allow-lists, and `test_fly_previews.py` and `test_preview_pr.py` test the two scripts.

**Exit criteria, each seen on GitHub:**

- A push by the owner to a branch outside `claude/` deploys its preview, and the comment names the whole commit. Seen on pull request 54.
- A pull request from a `claude/` branch gets the comment that asks for the label, and its run names no token: `slots` and `deploy` are skipped. Seen on pull request 53.
- The label then deploys it and comes off. Closing the pull request releases the slot. Seen on pull request 53.
- A reopen, an "Update branch" and a maintainer-opened pull request from a `claude/` branch each ask for the label. All three were seen on pull request 53.
- A run started from a branch other than `main` is refused the `preview` environment. Seen on the branch `trial/environment-refused`.
- A preview's deploy and the live site's build with `--depot=true --builder-pool=false --depot-scope=app`. The previews' logs show Depot's builder and don't print the flags, and a second build on slot 05 took 20 steps from that app's cache. The live site's deploy of `73f27d7` on 2026-12-09 ran `flyctl deploy` with the three flags, and its log shows Depot's builder. No step came from a cache. It was the live app's first build with these flags.
- Adding a label other than `preview` to a pull request with a waiting run leaves that run waiting. Seen on pull request 53 on 2026-12-09.

Follow-ups, not part of this workstream and not built:

- flyctl is downloaded at run time with no checksum, in `deploy.yml`, `preview.yml` and `template-check.yml`.
- A scheduled sweep that releases a slot whose pull request is closed. Events can be lost while runs wait, and the newest run puts things right only when one comes. A slot also stays held when a closing run's `slots` job fails, or when the run that takes a waiting closing run's place fails in `decide`.
- "Re-run failed jobs" on an old run keeps the plan `decide` gave and skips its reading of the pull request as it is now. It can deploy that run's commit to a pull request closed since, or release the preview of one reopened since. The jobs after `decide` go on for a later attempt only when the repository's owner started it, so this is left to the owner alone, and it deploys nothing a maintainer wasn't behind. Passing the run's attempt number out of `decide`, and comparing it in `slots` and `deploy`, would refuse it for the owner too and leave "Re-run all jobs" working.
- An old run that is run again can put an older comment back for the same commit. It misleads and changes nothing else.

### WS8 — A maintainer's go-ahead review in place of the label

**Status:** In flight. Built and tested against stand-ins on 2026-12-15 ([Decision 0055](../architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)), on `main` since that night as `945c891`, and first seen on GitHub then, on the owner's own pull request 98. A maintainer's review naming the head, an approval or an unedited comment whose first line is `/preview`, starts CI and the preview, and reaches the previews' workflow through CI's run for it on `workflow_run`.

**Steps, in order:**

1. The owner decides whether the Actions policy "Previews may run on pull_request_target" is widened for `workflow_run`. GitHub's documentation calls its list of events an allow-list, so the review path doesn't run until then. Done on 2026-12-15: the owner agreed, and the policy lists both events.
2. Land it on `main`. Done on 2026-12-15, as `945c891`, through pull request 95.
3. Delete the label `preview` from the repository: it starts nothing once this is on `main`. Done the same night.
4. See on GitHub what [`infra/README.md`](../../infra/README.md), "What can only be checked on the real platform", lists for the go-ahead. Begun on 2026-12-15: a `/preview` review on pull request 98 reached the previews' workflow, which kept the preview that already served the head. That list says what is still to see, and none of the exit criteria below is met yet.

**Exit criteria:** a `/preview` review on an agent's pull request deploys its head and runs CI; an approval does too; a review by anyone but the owner runs no job of the previews' workflow; a review of a closed pull request releases nothing it doesn't hold.

## Choices the trial left for the owner

None blocks the plan.

- **Keeping previews from each other, and off the organisation's private network.** Decision 0045 records how, under what could be walked back: a password for each preview's database, and a Fly network of their own for the preview apps. The second means making the ten apps again, and between an app's destruction and its making its name is free for anyone to take. The sign-in providers have held the ten addresses since 2026-12-06, so the addresses would have to come out of both clients first and go back in after.
- **Fly's scheduled snapshots on each preview's volume.** A fork inherits them from the template: `fly volumes list` shows them on, with five kept, on the template and on a fork alike. A preview's volume is thrown away with its pull request, so they could be turned off for forks.

## Phase exit criteria

When all of these are true, this plan closes:

- [x] A pull request from a branch of the repository gets a preview's address as a comment, and the preview has the pull request's build and yesterday's live data.
- [ ] Signing in on a preview with Google or OpenStreetMap works, and lands the owner in their own account. Seen on 2026-12-06 for Google. OpenStreetMap signed the owner in to a new account, because the copy of the live database held none of theirs by OpenStreetMap. Still to see: an OpenStreetMap sign-in that opens an account already on the live site.
- [x] Closing the pull request removes the preview's machines and database and leaves its app.
- [ ] The template is refreshed each night, and the owner is told when it isn't. Fly has started the copy by itself on three nights running, from 2026-12-07. Still to see: the morning check raising its issue. No issue has carried its label `template-stale`, checked on 2026-12-18.
- [x] GitHub's `preview` environment holds no token that can deploy to production. The criterion first said that GitHub held none at all. It names the environment because the `production` environment has held the live site's deploy token since 2026-11-27.
- [x] Decision 0045's condition about who can push a branch is met: each of WS7's exit criteria has been seen on GitHub, the last on 2026-12-09.
- [ ] All workstreams shipped or explicitly deferred to a successor plan.

## References

- [Decision 0045](../architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — what was chosen, and what was turned down
- [`architecture/decisions/spikes/pull-request-previews-on-fly.md`](../architecture/decisions/spikes/pull-request-previews-on-fly.md) — what the trial measured
- [`infra/README.md`](../../infra/README.md) — the hosting runbook
