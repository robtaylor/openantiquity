# Running OpenAntiquity on Fly.io

This is the runbook for the deployment on Fly.io: what the owner does once, what a deploy is afterwards, how to roll back, and what to watch. It also records the sizing and cost reasoning behind the defaults. Decision 0018 chose Fly.io, and the spike `docs/architecture/decisions/spikes/hosting-on-fly-io.md` measured what it rests on.

Everything lives in the Fly organisation `openantiquity`, in London (`lhr`). Every command that acts on an app names it with `--app`, so the directory a command runs in never chooses the app, with three exceptions: `fly deploy` reads the web app's name from `fly.toml`, `fly_jobs.py build` names the jobs app itself, and the `fly mpg` commands name the cluster. Commands run from the main checkout, at the repository root, because the secrets script reads the untracked `.env` and `var/` there. What has been done so far is recorded in `docs/plans/v1-england.md`, WS8.

Steps 1 to 11 were carried out on 2026-11-12, and step 12 on 2026-11-27. Each of their commands was written from Fly's and Tigris's documentation, cited beside it, or from the spike. Check each one with `--help` before running it, and correct this file where the platform differs.

## What is in this folder

| Path | What it is |
|---|---|
| `../fly.toml` | The web app `openantiquity`: the image, the release command, every non-secret setting, the HTTP service, its health check and machine size. At the repository root because `fly deploy` builds from the directory it runs in, and the image is built from the root |
| `Dockerfile` | One image for the service and every job, built from the repository root |
| `fly/jobs.toml` | The jobs app `openantiquity-jobs`: its non-secret settings and the hourly machine's volume. Read by `fly_jobs.py`. It is not a `fly.toml` and must never be given to `fly deploy` |
| `fly_jobs.py` | Builds the jobs app's image, starts each job as a machine in the jobs app, and keeps the hourly machine on the current image |
| `fly/preview.toml` | The web app's configuration for a pull request's preview, deployed by `fly_previews.py` to one of the ten preview apps |
| `fly/preview-slots.toml` | The ten preview slots and their database machines' settings, read by `fly_previews.py`. It isn't a `fly.toml` |
| `fly_previews.py` | Gives a pull request one of the ten preview slots, deploys it there, gives the slot up, and says what holds each (see [Previews](#previews)) |
| `preview_pr.py` | Decides, for `preview.yml`, what a run does for a pull request: deploy, release, wait for a maintainer's go-ahead, or nothing. It reads from GitHub who is behind the event, what the pull request changes and, for CI's run for a review, which pull request the commit heads and its reviews. It also writes the preview's comment. It holds no Fly token |
| `fly-secrets.sh` | Sets an app's secrets from `.env`, `var/` and a file of other secrets, without showing them |
| `refresh_issue.py` | Reads the site's report on the nightly refresh and keeps one GitHub issue open while it is behind. Run by `refresh-check.yml`, and by hand with `--help` |
| `ci_changes.py` | Says whether a CI run's change touches documents alone, so `ci.yml` can skip its three slow jobs. `ci.yml`'s gate runs `main`'s copy, and only for a pull request into `main`, so a change to it takes effect once it is on `main` ([Testing](../docs/architecture/testing.md#a-change-to-documents-alone)) |
| `credentials.toml` | When each credential the workflows use expires: the one record of those dates (see [Credentials that expire](#credentials-that-expire)) |
| `credential_issue.py` | Reads `credentials.toml` and keeps one GitHub issue open while a credential expires within 21 days or has expired. Run by `credential-check.yml`, and by hand with `--help` |
| `kept_issue.py` | Keeps one issue open under a label while something is wrong, for the two scripts above, which import it |
| `agent_issue.py` | Gates the issue agent's look, writes the issue's text for it to read, checks its answer and posts it. Run by `agent-look.yml`. Its `plant` and `selftest` are run by `agent-lockdown-check.yml` (see [The issue agent](#the-issue-agent)) |
| `agent_fix.py` | Chooses the fix run's branch, briefs its agent, checks and pushes its work, and posts what happened. Run by `agent-fix.yml` (see [Starting and stopping a fix](#starting-and-stopping-a-fix)) |
| `agent_runner.py` | The fix run's job commands: installs the agent's tools, clones, installs, runs the session with the web fetcher beside it and packs the work, each command of the agent's in a sandbox systemd makes |
| `agent_check.py` | Checks the fix run's sandbox before the key is loaded: hardens the runner, runs the probe in the sandbox and tries the web fetcher |
| `agent_sandbox.py` | The sandbox's units and the web fetcher's two services, which `agent_runner.py`, `agent_check.py` and `agent_fix.py` import: `start`, through which the runner and the check start every process and `agent_fix.py` starts `gh`, `boxed`, which runs a command of the agent's in a unit systemd makes, and `Fetcher`. Never run as a program |
| `agent_rules.py` | What the fix run's agent is told and what its work is held to: the prompt, the path rule, the commit rule and the report's schema. `agent_runner.py`, `agent_check.py`, `agent_fix.py`, `agent_landed.py` and `agent_words.py` import it |
| `agent_api.py` | The proxy that holds the fix run's API key on the runner's side, and the scripted stand-in for the API that the check uses |
| `agent_time.py` | Where the fix run's session spent its time: the summary `agent_runner.py pack` records from the times the session's step noted, and its shape, which `agent_fix.py push` checks |
| `agent_probe.py` | The probe the fix run's check runs inside the sandbox. It refuses to run anywhere but as `agent` on the runner: never run it at a desk |
| `jobs/mirror_shard.py` | Shares of the whole-country elevation copy, run inside the image |
| `jobs/cache_lifecycle.py` | The tile cache bucket's expiry rule, set through the S3 lifecycle interface, run inside the image |
| `dns.py`, `dns.toml` | The DNS record sets the project manages at Gandi, and the tool that applies them |
| `docker-compose.yml` | The local PostGIS for development and tests |
| `terraform/`, `bootstrap.sh`, `add-defra-secrets.sh` | The Google Cloud deployment, kept until the cut-over (see [Google Cloud until the cut-over](#google-cloud-until-the-cut-over)) |
| `../.github/workflows/ci.yml` | Checks on pushes to main and on pull requests, the scripts' tests and shellcheck among them |
| `../.github/workflows/deploy.yml` | Run by hand on main, by the owner alone: deploys the web app to Fly, then builds the jobs app's image and moves the hourly machine to it, each with a deploy token for that app alone |
| `../.github/workflows/preview.yml` | On each pull request from a branch of this repository, and on CI's run for a review of one, run from `main`: claims a preview slot, deploys there, and releases it when the pull request closes. Its tokens are in the `preview` environment |
| `../.github/workflows/refresh-check.yml` | Every morning at 10:23 UTC: runs `refresh_issue.py` with the workflow's own token. It holds no secret |
| `../.github/workflows/credential-check.yml` | Every morning at 08:41 UTC: runs `credential_issue.py` with the workflow's own token. It holds no secret |
| `../.github/workflows/agent-look.yml` | When a maintainer labels an issue `agent:look`: the issue agent reads it and the code and answers in one comment. Its Claude token is in the `agent` environment |
| `../.github/workflows/agent-fix.yml` | When a maintainer labels an issue `agent:fix`: the issue agent writes a failing test and a change in a sandbox, and a second job checks the work and pushes it to `claude/issue-N`, and a third opens the pull request for finished work as the machine account. Its API key is in the `agent` environment, and the account's token in `agent-pr` |
| `../.github/workflows/docs-site.yml` | On each push to main and by hand: builds main's docs and publishes them on the `gh-pages` branch with the workflow's own token (see [The docs site](#the-docs-site)) |
| `../.github/workflows/agent-lockdown-check.yml` | Run by hand, by the owner alone: starts the issue agent as `agent-look.yml` does and checks it can't read planted canaries outside the checkout or under `.git` (see [Checking the lockdown](#checking-the-lockdown)) |

The scripts' tests are in `backend/tests/infra/`. Each runs its script against a stand-in for the command it drives, so they never reach Fly. `test_fly_config.py` starts the application's settings from each configuration file as a Fly machine would see them.

## What gets built

- **The web app `openantiquity`** serves the API, the tiles and the built frontend from one image. Three machines, `shared-cpu-2x` with 2 GB, suspended when idle and resumed by Fly's proxy when a request comes. Its release command creates the schema once per deploy.
- **The jobs app `openantiquity-jobs`** runs an image built from the same commit and Dockerfile, pushed to its own repository by the deploy workflow's second job, with other commands. Each job is a machine that runs once, exits and is removed. One machine named `due` is started by Fly every hour and runs `fieldclub-jobs due`, which deletes expired sessions and old sign-in links every time, and runs the channel scan every six hours and the source refresh at 03:00 UTC. A 10 GB volume on it keeps ingest downloads between runs. This app alone holds Defra's login: the web app must never have it (Decision 0018). Fly keeps secrets per app, so a second app is the only way to keep a secret from the service.
- **Managed Postgres** cluster `openantiquity`, PostgreSQL 17 with PostGIS, Basic plan, in London, attached to both apps. The application connects to its direct address, never the pooled one Fly attaches (`config.database_address`).
- **Three private Tigris buckets.** `openantiquity-elevation` holds the mirror under `england/mirror/` and the national overview under `england/national/`. On Google, permissions kept anything from deleting or replacing a mirror tile. Here the jobs key is Editor on the whole bucket, so only the code keeps the mirror safe: a tile is uploaded only if nothing has its name, the overview build prunes only its own `england-<build>.tif` files, and the settings refuse a mirror and overview folder that are the same or one inside the other. `openantiquity-cache` holds rendered tiles under `tiles/`, deleted 180 days after they were written. `openantiquity-photos` holds uploads, kept.
- **One Tigris access key per app.** Fly gives an app one key, in `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, so each app reaches all its buckets with that one key, given a role on each bucket. The web app's key is Editor on the cache and the photos and ReadOnly on the elevation. The jobs app's key is Editor on the elevation only.
- **Certificates** for the six names, from Let's Encrypt through Fly. The first ten are free.

## What runs on a timer

Three chores run on a timer, whether or not anyone is visiting. Without them the site still answers, and goes stale.

| Chore | When | Why it matters |
|---|---|---|
| Expired sessions, and sign-in links spent or expired over a day ago, are deleted | Every hour | The privacy notice says it happens |
| The channel scan reads each watched YouTube channel's public feed and adds a mention to every finding a new video links to | About every six hours | A video about a finding shows on it without anyone adding it |
| The source refresh fetches again every bulk source whose last full run is older than its `max_age` | In the hour of 03:00 UTC | The records on the map would otherwise be as old as their first ingest |

All three run on one machine named `due`, a small virtual machine in the jobs app on Fly. Fly's scheduler starts it once an hour. It runs `fieldclub-jobs due`, which decides from the database and the clock what is due, does it and exits, most hours within seconds. No laptop and no GitHub workflow takes part in its hourly start.

- **The web app can't do this work.** Its machines are suspended when nobody is visiting, so nothing in them can keep time. A refresh can run for up to six hours and keeps its downloads on a volume. A web machine has no volume, and is suspended once it has no request to serve.
- **One machine wakes every hour** because Fly's schedules run hourly, daily, weekly or monthly, at no fixed time. A machine that asks each hour what is due gives each chore its own time, with nothing left running in between ([step 10](#10-the-first-ingests-and-the-hourly-machine)).
- **A deploy has to move it.** The machine keeps the image it was last given, so until it is moved it runs the code of the deploy before. On 2026-11-28 a release was left half done overnight and that night's refresh ran on the old image ([What can only be checked on the real platform](#what-can-only-be-checked-on-the-real-platform)). Moving it means updating the machine, and updating a machine that is running stops it, so `schedule` refuses while it runs. The deploy workflow's second job does the move, and waits up to twenty minutes for a run under way to end ([A deploy](#a-deploy)).

GitHub's timer starts only the checks that watch from outside, each a scheduled workflow:

| Check | When | What it does |
|---|---|---|
| `refresh-check.yml` | 10:23 UTC every day | Keeps one issue open while last night's refresh didn't run, failed or left a source overdue |
| `template-check.yml` | 07:47 UTC every day | Keeps one issue open while the previews' template database is more than two days old |
| `credential-check.yml` | 08:41 UTC every day | Keeps one issue open while a credential the workflows use expires within 21 days or has expired |

GitHub stops a scheduled workflow in a public repository once 60 days pass with no commit, and says so by email first. The chores above don't stop with it, because Fly starts them.

## Once: setting up

Each step says where its values come from. The owner runs every step, with flyctl signed in as an account in the organisation `openantiquity`.

### 1. Sign in and make the two apps

```
fly auth login
fly apps create openantiquity --org openantiquity
fly apps create openantiquity-jobs --org openantiquity
```

### 2. The database

```
fly mpg create --name openantiquity --org openantiquity --region lhr --plan basic \
  --pg-major-version 17 --enable-postgis-support
```

Every flag is in `fly mpg create --help` of flyctl 0.5.7. The cluster starts with 10 GB and grows by itself.

PostGIS has to be enabled through Fly, because the app's login can't create it (the spike, Q3 step 1). `--enable-postgis-support` makes it available on the cluster but doesn't install it in the database. On 2026-11-12 the extension list showed it absent until the `enable` command below was run, which installed PostGIS 3.6.4.

```
fly mpg list --org openantiquity               # note the cluster's id
fly mpg databases extensions list <cluster-id> --database fly-db
fly mpg databases extensions enable postgis --cluster <cluster-id> --database fly-db
fly mpg attach <cluster-id> --app openantiquity
fly mpg attach <cluster-id> --app openantiquity-jobs
```

Each attach sets the secret `DATABASE_URL` on its app, with the pooled address, and restarts the app, which has no machines yet. It prints the secret it adds, so clear the terminal and its scrollback afterwards. The cluster starts with one login, `fly-user`, whose role is `schema_admin`, and both apps connect as it. The application turns it into the direct one, and reads `DATABASE_URL` only on a Fly machine. The schema command creates `pg_trgm` and `citext` itself.

### 3. The buckets and their keys

`fly storage create`, run with an app, makes a bucket and a key and sets five secrets on that app: `BUCKET_NAME`, `AWS_ENDPOINT_URL_S3`, `AWS_REGION`, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` ([Fly's Tigris page](https://docs.fly.io/tigris)). It also prints the key's id and secret, which flyctl can't show again. Nothing here needs the printed secret, because the app already holds it, so clear the terminal and its scrollback after each one. Fly's page doesn't say what a second create does to an app that already has the secrets, so each app gets one:

```
fly storage create -a openantiquity-jobs -n openantiquity-elevation
fly storage create -a openantiquity -n openantiquity-cache
```

Both were run on 2026-11-12, so the two buckets exist and each app holds its key: don't run either again. The command asks whether Tigris's terms are accepted, and `--yes` answers it.

Make the third bucket, `openantiquity-photos`, private, in Tigris's dashboard (`fly storage dashboard openantiquity-cache`, then Buckets), with no key of its own. Then give the web app's key its two other buckets: find it under Access Keys and give it Editor on `openantiquity-cache` and `openantiquity-photos` and ReadOnly on `openantiquity-elevation`. With Tigris's own CLI the same is

```
tigris access-keys assign <tid_ key id> --bucket openantiquity-cache,openantiquity-photos,openantiquity-elevation \
  --role Editor,Editor,ReadOnly
```

([`tigris access-keys assign`](https://www.tigrisdata.com/docs/cli/access-keys/assign/)). Tigris's page doesn't say whether this adds to a key's roles or replaces them, so name all three. Then, in the same dashboard:

- check that the jobs app's key is Editor on `openantiquity-elevation` and has no other bucket;
- check that neither key is Admin, which bypasses the per-bucket roles ([Tigris access control](https://www.tigrisdata.com/docs/partner-integrations/access-control/)).

The application ignores `BUCKET_NAME`: the buckets are named in `fly.toml` and `fly/jobs.toml`. Making a bucket accepts Tigris's terms of service for the organisation, which the spike already did. A key made by hand in the dashboard instead reaches an app through `bash infra/fly-secrets.sh <web|jobs> --from <file>`, which takes `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from an untracked file.

### 4. Secrets

```
bash infra/fly-secrets.sh web --session-key
bash infra/fly-secrets.sh jobs --defra
```

Only the web app gets a session key. The jobs sign nobody in, and the settings ask for the key only when the service starts, so the jobs app is never given one. `--defra` reads `DEFRA_SFTP_HOST`, `DEFRA_SFTP_USER` and `DEFRA_SFTP_PASSWORD` from `.env` and the pinned host key from `var/defra_known_hosts`, and is refused for the web app. The host key is stored base64-encoded as `DEFRA_KNOWN_HOSTS_B64`, and `fly_jobs.py` has Fly write it as a file into each copy machine (`fly machine run --file-secret`, [flags](https://docs.fly.io/flyctl/machine-run/)).

The sign-in providers' secrets and the mail password go in an untracked file, one `NAME=VALUE` a line, such as `var/web-secrets.env`, and are set from it once they exist:

```
bash infra/fly-secrets.sh web --from var/web-secrets.env
```

It reads only `FIELDCLUB_GOOGLE_CLIENT_SECRET`, `FIELDCLUB_MICROSOFT_CLIENT_SECRET`, `FIELDCLUB_FACEBOOK_APP_SECRET`, `FIELDCLUB_OSM_CLIENT_SECRET`, `FIELDCLUB_APPLE_PRIVATE_KEY`, `FIELDCLUB_SMTP_PASSWORD`, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from it, and ignores every other line. Add the provider's client id to `fly.toml` at the same time, then deploy. A provider is offered only when both are there. The application reads the id from its environment, so it can be a secret as well: OpenStreetMap's and Google's are, as `FIELDCLUB_OSM_CLIENT_ID` and `FIELDCLUB_GOOGLE_CLIENT_ID`, because the owner keeps each in `.env` beside its secret. `var/handoff/tools/env_to_fly_secrets.py` hands named values from `.env` to an app's secrets under other names, without showing them.

The script sends each secret alone with `fly secrets set NAME=- --stage`, which reads the value from standard input. Checked on Fly on 2026-11-12 with flyctl 0.5.7: quotes, `$`, `#`, `=` and line breaks inside a value arrive unchanged, and white space at either end is trimmed. So the script refuses a value that starts or ends with a space or a line break, and Apple's private key, a PEM file over several lines, goes in the file inside single quotes with the closing quote straight after its last line. `fly secrets import` is not used, because it strips a pair of quotes from around a value. `--stage` means a secret takes effect at the next deploy of the web app, and on each jobs machine started afterwards. A secret already set is left alone; `--replace` sends it again.

Register each sign-in provider with the redirect address `https://openantiquity.org/api/v1/auth/oauth/<provider>/callback`, where `<provider>` is `google`, `microsoft`, `apple`, `facebook` or `osm`.

### 5. The first deploy

From the repository root:

```
fly deploy --no-public-ips --flycast --image-label "$(git rev-parse HEAD)"
fly scale count 3 --region lhr --app openantiquity
```

`fly deploy` reads `fly.toml`, builds the image on Fly's builder (`--remote-only` is the default), pushes it as `registry.fly.io/openantiquity:<commit>`, runs the release command `fieldclub-release` on a machine of its own and then starts the service ([`fly deploy`](https://docs.fly.io/flyctl/deploy/), [`[deploy]`](https://docs.fly.io/reference/configuration)). The schema command creates the extensions, the tables and the extras, and is safe to run again. There is no migration history. The schema command only adds: a new column or index on an existing table goes in `extras.sql` as a guarded step, and nothing is dropped, renamed or retyped ([Data model, "Changing the schema"](../docs/architecture/data-model.md#changing-the-schema)).

The release command checks the elevation mirror before it creates the schema (`fieldclub-terrain check`, Decision 0027): every tile of the catalogue is in the bucket, and GDAL reads one on a thread of its own, as a map tile is drawn. It needs the web app's key to read the elevation bucket, so finish step 3 first. A fresh setup has no mirror at this step: for its first deploy add `FIELDCLUB_TERRAIN_CHECK_ALLOW_MISSING = "5877"` to `[env]` in `fly.toml`, and take it out once step 8 has filled the mirror.

The first deploy makes two machines (`--ha` is on by default) and `fly scale count` makes the third. One deploy during the spike failed after the image was pushed, with an internal error from Fly's API, and worked when run again. On 2026-11-12 one `fly machine run` was refused with a 408 from the same API, left nothing behind and worked when run again.

The site stays private until step 11, which waits on the security review (`docs/plans/v1-england.md`, WS9). `--no-public-ips` allocates no public address, and `--flycast` gives the app a private one, `openantiquity.flycast`, which goes through Fly's proxy and so wakes a suspended machine ([Flycast](https://docs.fly.io/networking/flycast/)). The deploy workflow passes `--no-public-ips` too, so no deploy opens the site by itself. Check it answers, through a WireGuard tunnel to the Flycast address, with the `curl` in a second terminal:

```
fly proxy 8443:443 openantiquity.flycast --app openantiquity
curl --fail --resolve openantiquity.fly.dev:8443:127.0.0.1 https://openantiquity.fly.dev:8443/healthz
```

Plain HTTP on port 80 is answered 301 to https, because of `force_https`, so the check goes to port 443 under the app's `fly.dev` name, whose certificate Fly's proxy already holds. `fly checks list --app openantiquity` shows what each machine's own health check last answered.

The same tunnel wakes a suspended machine before `fly ssh console`, which needs one running.

### 6. The tile cache's expiry rule

Tiles in `openantiquity-cache` are deleted 180 days after they were written, the rule the Google bucket had. A tile's key carries its style and data version, so a tile not rewritten for half a year is almost certainly one nobody asks for. Tigris takes an expiry by prefix through the S3 lifecycle interface, up to ten rules a bucket ([object lifecycle rules](https://www.tigrisdata.com/docs/buckets/object-lifecycle-rules/)). The script runs on a web machine, which holds the cache bucket's key:

```
fly ssh console --app openantiquity -C "python /app/jobs/cache_lifecycle.py"
```

It replaces the bucket's whole lifecycle configuration, so it is safe to run again, and prints the rule read back. `--check` only reads it. A suspended machine needs waking first, through the tunnel in step 5.

### 7. The jobs app's image and the elevation's sources rows

```
uv run infra/fly_jobs.py build
uv run infra/fly_jobs.py sources
```

`build` builds the commit at `HEAD` with `fly.toml`'s Dockerfile and pushes it to the jobs app's own repository as `registry.fly.io/openantiquity-jobs:<commit>` (`fly deploy --build-only --push --app openantiquity-jobs --image-label <commit>`). It refuses a checkout with uncommitted changes, or one that isn't the commit named, because the image is labelled with it. This first build is by hand. After it, the deploy workflow's second job builds these images at each deploy, with a deploy token for the jobs app alone (step 12). The web app's deploy token can push the web app's images but not these.

The LIDAR `sources` rows must exist before any elevation is stored or shown. The copy and the overview build leave them to this job (`--skip-sources`). It is safe to run again.

`fly_jobs.py` runs the jobs app's image of the commit at `HEAD`. `--commit <sha>` names another and `--image <reference>` gives a whole one. `--dry-run` prints the fly command without running it. Each one-off job is `fly machine run` with `--rm` and `--restart no`: it runs once, exits and is removed, and is never restarted, so a failed one is seen in `fly logs --app openantiquity-jobs` and run again by hand. Each runs under `timeout`, with the Cloud Run job's limit where there was one: 15 minutes for `sources`, 6 hours for an ingest, the overview build and the hourly machine, 5 hours a share for the copy, and an hour for anything else. A job that hangs is stopped and its machine removed.

### 8. England's elevation in the bucket

The converted elevation in Google's bucket was copied across on 2026-11-12 (Decision 0018, point 8): 5,877 tiles, 126.4 GB, each checked against Google's by size and MD5. Defra's server wasn't asked for the country a second time. How it was done is in [Copying the elevation from Google](#copying-the-elevation-from-google). The Fly copy below is for a tile that goes missing, or for a fresh start if the bucket is lost.

```
uv run infra/fly_jobs.py mirror 1 3
uv run infra/fly_jobs.py mirror 2 4
```

The 5,877 tiles are split into four shares of about 88 GB each, by size. Each command starts one machine that runs its two shares one after the other, each with one SFTP connection, so the two machines hold two connections to Defra's server at once, as the Google job did. A share that stops, because the supply refused the login, showed another host key or failed five tiles in a row, stops its machine, and the machine's last log lines name the share. Run a failed share again by naming it, for example `uv run infra/fly_jobs.py mirror 3`. A tile already in the mirror is skipped, so a rerun fetches only what is still missing. The spike held two connections to Defra's server at once from a Fly machine in London, but no share of the copy has run there: start with one machine and watch its log before starting the second.

The web app adds nothing to the mirror, because it holds neither Defra's login nor a key that writes the elevation bucket (`FIELDCLUB_TERRAIN_API_FETCH=false` in `fly.toml`). A map tile that needs a tile not yet mirrored is answered 503 `elevation_preparing` on the first request each minute and 503 `elevation_unavailable` on the rest, logged as a warning, until a copy adds it.

Progress is what `fieldclub-terrain info` reports:

```
uv run infra/fly_jobs.py run fieldclub-terrain info
fly logs --app openantiquity-jobs
```

### 9. Build the national overview

```
uv run infra/fly_jobs.py national
```

It runs `fieldclub-terrain national build --skip-sources` on a `performance-8x` machine, the size Fly lists with 16 GB, with a 20 GB root file system (`--rootfs-size`). The build mosaics the 8 m copies inside the mirrored tiles into one cloud-optimised file under `england/national/`, uploads it and points `england/national/national.json` at it (Decision 0012). The service reads `national.json`, so nothing needs deploying afterwards. Its work folder, about 8 GB for all of England, is on the machine's disk here, where on Cloud Run it was in memory. Run it again whenever tiles have been added. It exits 0 when the overview is current and 1 on an error. On 2026-11-12 it built all of England from the 5,877 tiles in 13 minutes, a file of 3.08 GB.

### 10. The first ingests and the hourly machine

```
uv run infra/fly_jobs.py run fieldclub-ingest list
uv run infra/fly_jobs.py ingest he-nhle-scheduled-monuments
```

Then make the volume and the hourly machine. A second `fly volumes create` would make a second volume with the same name, billed as well, so look first and create it only if `jobs_var` isn't listed:

```
fly volumes list --app openantiquity-jobs
fly volumes create jobs_var --app openantiquity-jobs --region lhr --size 10 --yes
uv run infra/fly_jobs.py schedule
```

Fly gives a new volume's mount point to the image's user, so the jobs can write `/data` without being root. The filesystem keeps its last 527 MB for root, so the jobs have 9,437 MB of the 9,964 that `df` shows. The volume holds one copy of each source's files: a download removes the copy it replaces before it fetches (Decision 0043). On 2026-11-25 the volume held 5,237 MB, of which `he-aim-detailed-mapping` is 4,508. Nothing else prunes `var/ingest/`, as Google's 90-day rule on `ingest/` did. If the disk fills, the download removes what it had fetched and the run fails with `DiskFullError` in `ingest_runs.error`: extend the volume with `fly volumes extend`, which can't be undone. To read its use, start `due` with `fly machine start` and ask within the minute it runs: `fly ssh console --app openantiquity-jobs --machine <id> -C "df -m /data"`.

`schedule` makes a machine named `due` with `--schedule hourly`, the volume mounted at `/data` and `FIELDCLUB_VAR_DIR=/data/var`, running `fieldclub-jobs due`. Fly starts it once an hour at a time of its own choosing in the hour. `fieldclub-jobs due` first deletes expired sessions, and sign-in links spent or expired over a day ago, as the privacy notice says happens. It then decides from the database and the clock what is due (`backend/src/fieldclub/jobs/due.py`): the channel scan when some channel is watched and none has been checked for five hours, which keeps scans about six hours apart, and the source refresh when the hour is 03 UTC. The refresh runs every enabled bulk connector and reference loader whose last full run is older than its `max_age`, so it covers every bulk source, and a second start in the same hour finds them current. A source's `max_age` is a week or longer, so a night's refresh may find nothing due. It still runs and is written down. Ingest downloads stay on the volume, so a run reuses a file that is young enough, which for most sources means fetched the same day, and resumes one that stopped part way. An ingest started by hand in step 10 downloads afresh, because the volume belongs to the hourly machine.

Fly's schedules run hourly, daily, weekly or monthly, at no fixed time ([`fly machine run --schedule`](https://docs.fly.io/flyctl/machine-run/)). One hourly machine that asks what is due needs nothing left running between starts.

### 11. Opening the site: point the domain

Done on 2026-11-12, at the owner's word. The app's addresses are the shared IPv4 address 66.241.124.216 and the IPv6 address 2a09:8280:1::1fe:8e38:0, and the six certificates were issued within three minutes of the records changing. The site is `openantiquity.org`. `www.openantiquity.org`, `openantiquity.com`, `openantiquity.co.uk` and their `www` names are answered by the application with a 308 to the same path on `openantiquity.org` (`FIELDCLUB_REDIRECT_HOSTS` in `fly.toml`, `backend/src/fieldclub/redirects.py`). Fly's proxy has no redirect setting of its own, so the application does it. `force_https` sends plain HTTP to HTTPS first, so every name needs a certificate: six, inside the ten free ones.

```
fly ips allocate-v4 --shared --app openantiquity
fly ips allocate-v6 --app openantiquity
fly ips list --app openantiquity
for name in openantiquity.org www.openantiquity.org openantiquity.com www.openantiquity.com \
            openantiquity.co.uk www.openantiquity.co.uk; do
  fly certs add "$name" --app openantiquity
done
```

An apex name can't be a CNAME, so each domain's `@` gets an `A` record for the shared IPv4 address and an `AAAA` record for the IPv6 address, and each `www` a `CNAME` to `openantiquity.fly.dev.` ([custom domains](https://docs.fly.io/networking/custom-domain/)). The `AAAA` record is also one of the ways Fly checks that the domain is ours before it issues a certificate. `infra/dns.toml` holds these records, with the two addresses `fly ips list` printed. To change them:

```
uv run infra/dns.py plan
uv run infra/dns.py apply
fly certs check openantiquity.org --app openantiquity
```

`infra/dns.py` touches only what `dns.toml` lists, so Gandi's mail records stay as they are. Its token is `GANDI_DNS_SSL` in `.env`. The `CAA` records already allow Let's Encrypt, which Fly uses. A certificate is issued once its records resolve, which can take an hour. The records Gandi made at registration had a time to live of three hours, so some resolvers kept sending visitors to Gandi's parking page that long after the change.

Every answer over https carries `Strict-Transport-Security` with `includeSubDomains`, the redirects from the other names included, so a browser that has visited `openantiquity.com` or `openantiquity.co.uk` will use https for every name under them for a year. Never put anything that serves plain http, such as a mail provider's link-tracking name, under any of the three domains.

### 12. The deploy workflow

In the repository's Settings, Environments, make an environment named `production` with deployment branches limited to `main`. The same from the terminal:

```
echo '{"deployment_branch_policy": {"protected_branches": false, "custom_branch_policies": true}}' |
  gh api -X PUT repos/robtaylor/openantiquity/environments/production --input -
gh api -X POST repos/robtaylor/openantiquity/environments/production/deployment-branch-policies -f name=main -f type=branch
```

Then make a deploy token for the web app alone and put it there, without it passing through the terminal:

```
fly tokens create deploy --app openantiquity --name github-deploy --expiry 2160h |
  gh secret set FLY_API_TOKEN --env production
```

A deploy token is limited to one app ([access tokens](https://docs.fly.io/security/tokens/)). The token above lasts 90 days; renew it the same way. Before revoking the old one, check that `fly tokens list --app openantiquity` shows the new token and that `gh secret list --env production` shows `FLY_API_TOKEN` updated just now: if `fly tokens create` fails, the pipe hands `gh secret set` nothing. Then change its date in `infra/credentials.toml`, which records when it expires. A deploy after that date fails at "Build, push and deploy" until it is renewed. `fly tokens list` and `fly tokens revoke <id>` take one away. The jobs app has a deploy token of its own in the same environment, `FLY_API_TOKEN_JOBS`, made on 2026-12-15 with the commands under [Renewing the jobs app's deploy token](#renewing-the-jobs-apps-deploy-token). The workflow's second job is given it, and the first job never is. GitHub holds Defra's login nowhere, and a deploy token can't read an app's secrets. The jobs app's token does let a workflow on `main` choose the code that runs beside that login. What holds that is the ruleset that lets only the owner update `main`, the environment's branch rule, and the owner-only condition on each job (Decision 0052).

## A deploy

1. Merge to `main`. CI runs both check suites, the docs lint, the scripts' tests and shellcheck, the Terraform checks while it stays, and an image build that is started and stopped as a Fly machine would be.
2. In GitHub, Actions, "Deploy", run the workflow on `main`, as the owner. A run that anyone else starts, or one from another branch, skips its jobs and deploys nothing: check that both jobs ran. So does anyone else's re-run of a run made under that rule, and no older deploy run is left: those were deleted on 2026-12-10. Its first job runs `flyctl deploy --remote-only --depot=true --builder-pool=false --depot-scope=app --no-public-ips --image-label <commit>`, which builds the image with a build cache of the app's own (see [The build cache](#the-build-cache)), runs the release command once and moves the three machines onto the new image one at a time (`strategy = "rolling"`). The release command checks the elevation mirror, then creates what the schema lacks. Its last step asks `https://openantiquity.org/healthz` once, which wakes a machine, and the run fails if the site doesn't answer.
3. The run's second job, "Build the jobs app's image and move its hourly machine", starts once the first has passed. It first asks the site which commit it serves, which `/api/v1/meta` gives as `app.commit`, and stops unless that is the run's own. Then it builds the jobs app's image of the same commit on Fly's builder, pushes it to the jobs app's own repository, and moves the hourly machine to it, with the jobs app's own deploy token:

   ```
   python3 infra/fly_jobs.py --commit <commit> build
   python3 infra/fly_jobs.py --commit <commit> schedule --wait-idle 1200
   ```

   `schedule` updates the machine named `due` in place (`fly machine update --image`, [flags](https://docs.fly.io/flyctl/machine-update/)) and then starts it once, which runs whatever is due and stops. The start is there because on 2026-11-12 the machine wasn't started by its schedule after an update until it had been started by hand. The update is tried three times, twenty seconds apart, because the registry can take a moment to show an image just pushed. Each further try looks at the machine first and refuses if it has started, or if `fly machine list` fails. That look doesn't wait. The update keeps the machine's command and time limit; to change those, destroy `due` and run `schedule` again.

   `schedule` refuses while `due` is running, because updating a started machine stops it. `--wait-idle 1200` has it wait up to twenty minutes for the hour's run to end. The nightly refresh, from 03:00 UTC, can run for six hours, so a deploy during it fails at "Move the hourly machine to it", with the site deployed and the jobs image built. Fly's hourly start can still land in the seconds between a look at the machine and its update, and the update would then stop that hour's run as it began. It can also land between the update and the start. Neither has been seen, and nor has what `fly machine start` answers for a machine already started. In the second case the machine is already on the new image: `fly machine list --app openantiquity-jobs` shows the image `due` has, and if it is the run's commit nothing is left to finish.

4. If the second job failed, finish the deploy. Until then the hourly jobs run the image before, which still works against the schema, because the schema command only adds what is missing. The run's summary says how far it got. Either:

   - wait until `fly machine list --app openantiquity-jobs` shows `due` stopped, then choose "Re-run failed jobs" on the run, as the owner. A run again uses its own commit, which after a later deploy would move the jobs app back behind the site. So the job fails at "Check the site serves this commit" when a later deploy has run, and that run has nothing left to do: the later deploy's own second job moves the jobs app;
   - or finish by hand, from a clean checkout of that commit, after checking that the site serves it (`curl -s https://openantiquity.org/api/v1/meta` gives it as `app.commit`):

     ```
     uv run infra/fly_jobs.py --commit <commit> build
     uv run infra/fly_jobs.py --commit <commit> schedule
     ```

     `build` holds one connection to Fly's builder for several minutes, so on a laptop keep it awake for the length of it (`caffeinate -is` on a Mac).

   Don't choose "Re-run all jobs" on an older run to finish it, nor "Re-run failed jobs" on one whose first job failed. Either deploys the older commit to the site again as well as to the jobs app, which is a rollback with none of the checks under [Rolling back](#rolling-back).

   If a step of the first job fails after "Build, push and deploy" has passed, the second job is skipped with the site already on the new commit, and the run's summary says so. The step that can fail there is the one that asks `/healthz`. First see why the site didn't answer: `fly status --app openantiquity` and `fly logs --app openantiquity` show it. Roll back if it is broken. If the site is sound, "Re-run failed jobs" runs the first job again, which deploys the run's commit a second time with its release command and a restart of each machine, and then the second job. Do that only while no later deploy has run. After one it puts the older commit back on the site, and the second job's check then passes because the site serves it. The two commands above finish it by hand without deploying the site again.

The order of the two jobs matters. A jobs image newer than the deployed web app can need a table the schema command hasn't made yet, as the refresh needs `refresh_runs`, so the web app is always deployed first.

If the mirror check fails, the deploy stops before anything is replaced, and the release machine's log says which tiles are missing or why one couldn't be read (`fly logs --app openantiquity`). Add missing tiles with `uv run infra/fly_jobs.py mirror 1 2 3 4`, which fetches only what the bucket lacks, and deploy again. To deploy knowing tiles are missing, set `FIELDCLUB_TERRAIN_CHECK_ALLOW_MISSING` in `fly.toml` to their number. To deploy with no check at all, as when Tigris can't be listed, set `release_command` back to `python -m fieldclub.db` for that deploy.

A deploy leaves the three machines stopped, not suspended, and the first request afterwards waits for one to start from cold: 32 seconds on 2026-11-12, of which Fly's start is about 20. The workflow asks for `/healthz` as its last step, so a visitor doesn't wait. A machine started that way is suspended when it next idles, and then answers in under a second.

A deploy by hand is the same command as the workflow's first job, from the repository root: `fly deploy --no-public-ips --image-label "$(git rev-parse HEAD)"`. Then ask for `/healthz` once, as the workflow does: `curl --fail https://openantiquity.org/healthz`. Then the two `fly_jobs.py` commands of step 4.

The schema command waits at most five seconds for a lock on any table (`SCHEMA_LOCK_TIMEOUT_MS` in `backend/src/fieldclub/db.py`). If something holds a table longer, the release fails, the schema is as it was and the machines keep their image: deploy again.

While the machines are swapped, one still on the image before serves requests against the new schema. It reads past an activity kind or a next step the new image added (Decision 0033), but what it writes doesn't fill columns the new image added. Deploy a release that adds columns when nobody is marking or answering.

The release that first brings lines and shapes has one more step. Once `fly status --app openantiquity` shows every machine on the new image, and the jobs app's image of the same commit is built, run the backfill:

```
uv run infra/fly_jobs.py run python -m fieldclub.services.shapes backfill
```

It fills the simplified copies, the kind and the length of every outline saved before paths existed, and the ground second looks were given on for every finding answered before that was kept. It logs how many of each it filled, and is safe to run again. Run it after the swap and not before, so that nothing an earlier machine wrote meanwhile is missed.

A release that changes what counts as a position written in text (`services/text_positions.py`) has the same step, with the same command. A finding's stored public title, which a search by someone who doesn't see its place matches, is set again only when the finding is saved. So the backfill also brings every stored public title up to the rules, keeps each finding's date, and logs how many it set. Until it has run, a search can match a position in the title of a protected finding nobody has saved since the release.

Fly sends the old machine `SIGTERM` (`kill_signal`) and kills it ten seconds later (`kill_timeout`). The server ends its event streams at once and closes whatever else it still holds after five seconds (`FIELDCLUB_SHUTDOWN_GRACE_S`), so it stops before it is killed, and the browser opens a new stream on another machine.

## Rolling back

Deploy the image before, which needs no build:

```
fly releases --app openantiquity --image
fly deploy --no-public-ips --image registry.fly.io/openantiquity:<previous commit>
uv run infra/fly_jobs.py --commit <previous commit> schedule
```

The jobs app's image of that commit is still in its repository if `build` ran for it; otherwise check the commit out and run `build` first. The image has to hold the release command that `fly.toml` names. Images built before `fieldclub-release` was added on 2026-11-12, `85ad12a` among them, don't: deploy one of those from a checkout of its own commit. A schema change can't be rolled back this way. The schema command only adds what is missing, so an older image runs against a newer schema as long as nothing it uses was removed. The older image also meets the rows the newer one stored. An image built on or after 13 November 2026 passes over an activity kind or a next step it has no name for (Decision 0033). An image older than that answers 500 wherever it meets one, so don't go back past that date once a later version has added either. An image built on or after 13 November 2026 from a commit that holds Decision 0035 also reads a feature class it has no name for as "Not sure". An image built before it answers 500 wherever it meets one, so don't go back past it once a later version has added a class. Going back also runs the older image's schema command. An image from a commit that holds Decision 0035 leaves a vocabulary's check as the later version widened it. An image built before that makes the check again without the later version's values, and commits it before checking the rows: if a row holds one of those values the release fails and the machines keep the later image, but the narrower check stays and refuses those values. If that has happened, deploy the later image again, whose release puts the check back.

Managed Postgres keeps backups. `fly mpg backup list` lists them and `fly mpg restore <cluster-id> --backup-id <id>`, or `--pitr-time <RFC 3339 time>`, restores one into a new cluster ([`fly mpg restore`](https://docs.fly.io/flyctl/mpg-restore/)). The original is left alone. Attach the new cluster to both apps and deploy. The spike's cluster took one every hour without being asked: a full backup a day, a differential every six hours and incrementals between. How long Fly keeps them wasn't found, and no restore has been tried; check both before relying on them.

## What to watch

- **The month's spend.** Fly has no billing alert and no spending cap (see [Spend](#spend)). Look at the dashboard's current month to date bill once a week.
- **The web app's machines.** `fly status --app openantiquity` and the dashboard's metrics: memory, CPU and how often machines are running. A machine that stays running with few requests is held by open event streams. Steady CPU at the shared baseline means Fly is throttling it (see [Sizing](#sizing)).
- **The database.** The cluster's page in the dashboard: CPU, memory, disk and connections. The Basic plan allows 112 connections.
- **The nightly refresh.** The "Refresh check" workflow asks `https://openantiquity.org/api/v1/sources/refresh-state` every morning and keeps one issue open, labelled `refresh-failed` and given to the repository's owner, while last night's refresh didn't run or didn't finish, or a source is failed or overdue (Decision 0044). It closes the issue when nothing is behind. The issue names each source and the kind of error. The message is in the database. From a started web machine, in a read-only transaction: `select source_key, status, started_at, finished_at, error from ingest_runs where status = 'failed' and started_at > now() - interval '8 days' order by started_at`, and `select * from refresh_runs order by id desc limit 7` for the refreshes themselves. A run of the workflow that fails couldn't read the site, and raised nothing. GitHub stops a scheduled workflow once 60 days pass with no commit, and says so by email first: "Enable workflow" on its page under Actions starts it again. A source that has never loaded shows as `not_loaded` in the report and raises nothing.
- **Credentials near their end.** The "Credential check" workflow keeps one issue open, labelled `credential-expiring` and given to the repository's owner, while a credential expires within 21 days or has expired (see [Credentials that expire](#credentials-that-expire)).
- **The jobs.** `fly logs --app openantiquity-jobs`. Every job logs a one-line summary and exits non-zero when anything failed. Check the hourly machine's last runs after each deploy.
- **The mirror.** `/api/v1/meta` gives `catalogue_tiles` and `mirrored_tiles`, which should be equal. A web machine logs `The mirror lacks` at `ERROR`, with the number and the names, when they aren't.
- **The tile cache's rule.** `fly ssh console --app openantiquity -C "python /app/jobs/cache_lifecycle.py --check"` exits 1 if the rule has gone.
- **Errors.** `fly logs --app openantiquity`, for lines at `ERROR`.

## Credentials that expire

The deploys and the issue agent run on tokens kept as secrets in GitHub's environments, and most of them expire. `infra/credentials.toml` is the one record of when each expires. It lists every secret a workflow names, with its environment, its date, and the heading of the section of this runbook that says how to renew it. A credential with no date gives the reason instead, and never raises the issue. `tests/infra/test_credential_issue.py` fails when a workflow names a secret the file doesn't list.

`.github/workflows/credential-check.yml` runs `infra/credential_issue.py` at 08:41 UTC every day, and on demand. It keeps one issue open, labelled `credential-expiring` and given to the repository's owner, while any dated credential expires within 21 days or has expired. It holds no secret and never reads one: the dates are those in the file. The issue lists each such credential's environment, secret names, date and runbook section, and nothing else. It is updated when another credential comes due or one expires, and closed once none is due. The first issue opens 21 days before the earliest date in the file. A run that fails stops at what failed. One that couldn't read the file changed nothing. One where a `gh` call failed keeps what the calls before it did: the issue may have been rewritten without the comment that says what changed, and the next run then finds the issue up to date and adds none.

When the issue appears:

1. Renew each credential it lists, as the runbook section beside it says.
2. Change its date in `infra/credentials.toml`, and land that on `main`. The next morning's run closes the issue, or says which are still due. Run "Credential check" by hand under Actions to see it at once.

### Renewing the jobs app's deploy token

`FLY_API_TOKEN_JOBS` in `production` is a Fly deploy token named `github-deploy-jobs`, limited to the jobs app `openantiquity-jobs`. The deploy workflow's second job is given it, and no other job is. Renew it as the web app's token is renewed (step 12), without the token passing through the terminal:

```
fly tokens create deploy --app openantiquity-jobs --name github-deploy-jobs --expiry 2160h |
  gh secret set FLY_API_TOKEN_JOBS --env production
```

Before taking the old one away, check that `fly tokens list --app openantiquity-jobs` shows the new token and that `gh secret list --env production` shows `FLY_API_TOKEN_JOBS` updated just now. If `fly tokens create` fails, the pipe hands `gh secret set` nothing, so check both before the old token is gone. Then `fly tokens revoke <id>` revokes the old one by its id. Last, change its date in `infra/credentials.toml`.

## Spend

Decision 0018, point 9, says the deployment supplies its own check of the month's spend. It doesn't yet: what is here is a weekly look and limits, which the owner has to accept in a decision that supersedes point 9, or replace with a check.

Fly can't be asked what the month has cost, as far as its documentation says. Its cost page says "We don't support billing alerts (yet)" and "there's no soft ceiling. If you go over, we'll bill you", and the only place it names for the month so far is the dashboard's "current month to date bill" ([cost management](https://docs.fly.io/about/cost-management/)). Its billing page describes no API or command for usage either ([billing](https://docs.fly.io/about/billing)). Whether Fly's GraphQL API exposes the current invoice wasn't looked into. Prepaid credit is no cap: the billing page says usage "is subtracted from the credit balance each month" and says nothing of what happens when the credit runs out.

- **The check.** Once a week, read the current month to date bill in the dashboard's Billing section for the organisation. The alert on Google was £75 a month, about $95 to $100, which is 1.3 to 1.6 times the expected bill at light use below, so a bill on course to pass £75 means something has changed.
- **Machines.** Fly's proxy starts and suspends machines but never creates one ([autostop and autostart](https://docs.fly.io/launch/autostop-autostart/)). The web app has three, so at most three run: $40.17 a month if all three ran all month, at US east prices. A fourth exists only if someone runs `fly scale count`.
- **Machine sizes.** `fly.toml` fixes the web machines at `shared-cpu-2x`, 2 GB, and `test_fly_config.py` fails if the memory changes. `fly_jobs.py` fixes each job's size.
- **How long a job runs.** Every job but the hourly one is started by a person, and every job, the hourly one included, runs under `timeout` (step 7). The dearest, the overview build on `performance-8x`, at about $0.37 an hour, stops after 6 hours, about $2.20.
- **What isn't bounded.** Data sent to visitors at $0.02 a GB, Tigris storage and requests, and the database's disk, which grows by itself. Those three are what the weekly check is for. A multipart upload of the overview that fails part way leaves its parts in the bucket, billed as storage until they are removed, and Tigris's lifecycle rules list no way to expire them.

## Sizing

### The web service: three `shared-cpu-2x` machines with 2 GB, 20 to 30 requests each

Endpoints are synchronous and run on FastAPI's thread pool (Decision 0048), and terrain tiles are drawn on threads of their own (Decision 0016). A terrain tile is CPU work: about 75 ms of numpy per 512 px tile for the combined blend, and about 100 ms with encoding.

The image was measured on 2026-11-10 on the arm64 build with Docker limiting the CPUs, rendering 144 uncached zoom-15 tiles over Avebury from the local mirror:

| CPUs | Requests at once | Tiles a second | Median | 95th percentile |
|---|---|---|---|---|
| 1 | 1 | 4.9 | 193 ms | 279 ms |
| 1 | 4 | 7.7 | 502 ms | 603 ms |
| 1 | 16 | 5.8 | 2,715 ms | 3,209 ms |
| 2 | 1 | 5.3 | 181 ms | 265 ms |
| 2 | 4 | 15.5 | 268 ms | 303 ms |
| 2 | 16 | 11.5 | 1,369 ms | 1,610 ms |

One CPU renders about 8 new tiles a second at best, so a fresh screen of 12 to 20 tiles takes 2 to 3 seconds; two halve it. On Cloud Run a second vCPU was billed for as long as any request was open, and an event stream holds one open while the page is, so one vCPU was chosen there. A Fly machine is billed by the second while it runs, whatever its load, and at US east prices `shared-cpu-2x` with 2 GB is $13.39 a month against $9.70 for `shared-cpu-1x` with 1.5 GB, which is 1 GB at $6.70 and half a GB more at $6.00 a GB. Two CPUs cost about $3.70 more a month for a machine that runs all month.

Fly's shared CPUs are guaranteed 6.25% of a core each, may run at 100% while they have burst balance, and start with 5 seconds of it and keep up to 500 ([CPU performance](https://docs.fly.io/machines/cpu-performance/)). A screen of tiles is a burst of a few CPU-seconds, well inside that. Rendering many uncached areas for minutes on end would run the balance down and be throttled. If the metrics show that, move to `performance-1x`, $33.00 a month at US east prices.

2 GB holds the 320 MB in use at idle that the spike measured, a photo decode of up to about 400 MB (`services/media.py`) and renders at once. On Cloud Run 1.5 GiB was needed for a source tile fetched from Defra at the same time, about 1.1 GiB in all; the Fly service doesn't fetch. 2 GB is also the most a machine may have and still be suspended, with no swap ([suspend and resume](https://docs.fly.io/reference/suspend-resume/)), and the spike measured a suspended machine answering in 0.53 s against 20.8 s from stopped. A memory peak during a real upload hasn't been measured on Fly.

Concurrency counts requests (`type = "requests"`): past the soft limit of 20 the proxy prefers another machine and starts it if it is suspended, and it never sends one machine more than the hard limit of 30 ([configuration](https://docs.fly.io/reference/configuration)). Most requests wait rather than compute: cached tiles, JSON, and open event streams that each hold one. An event stream ends itself after 540 s (`FIELDCLUB_EVENTS_MAX_STREAM_S`); the spike held one open through the proxy for 600 s. A machine takes at most 26 streams (`FIELDCLUB_EVENTS_MAX_STREAMS`, the hard limit less four), so tiles and JSON always have four slots, and at most 6 from one address (`FIELDCLUB_EVENTS_MAX_PER_ADDRESS`, a quarter of 26 rounded down, the most the application allows); a stream refused with `too_many_streams` makes the web client poll instead. Every tile being drawn or waiting holds a slot as well. The four tile workers and a queue of 16 (`FIELDCLUB_TERRAIN_RENDER_QUEUE`) make 20, the soft limit, so one screen of tiles fits, and a larger burst is answered `tiles_busy` before it takes the ten slots above the soft limit. Three machines of 30 are 90 requests at once, about 78 open tabs. Raise the count before that, minding the database connections below.

Each machine holds up to 8 database connections, so 24 at most, and the jobs up to 4 each. The Basic plan's `max_connections` is 112, and sixty from one machine were all accepted during the spike.

Fly's proxy suspends a machine after the app has been idle for several minutes and stops at most one machine per region on each pass ([autostop and autostart](https://docs.fly.io/launch/autostop-autostart/)). An open event stream kept the spike's machine running, so a machine runs for as long as anyone has the page open.

### The database: Managed Postgres Basic

The Basic plan is $38 a month plus $0.28 a GB ([pricing](https://docs.fly.io/about/pricing)). The development database holds 20,006 scheduled monuments in 137 MB, 6.8 KB a record, the heaviest kind. Most of the ten million records expected are points, so the estimate is 2 to 3 KB each, 20 to 30 GB in all, and up to 70 GB if every record were like a scheduled monument. The cluster starts at 10 GB and grows by itself. The Basic plan has 2 shared vCPUs and 1 GB of memory ([Managed Postgres](https://docs.fly.io/mpg/create-and-connect/)), so searches over ten million records will read most of their indexes from disk, which is fast enough for a few people at once. A larger plan is the first change if search slows.

### The jobs

| Job | Machine | Why |
|---|---|---|
| `sources` | `shared-cpu-1x`, 1 GB | Writes a handful of rows |
| `ingest <key>`, the hourly `due` | `shared-cpu-1x`, 2 GB | An ingest took 2 GiB on Cloud Run, and the refresh runs every due source in turn |
| `mirror <shares>` | `shared-cpu-1x`, 2 GB | Converting a tile peaked at 236 MiB; the work is waiting on the network |
| `national` | `performance-8x`, 16 GB, 20 GB disk | The Google job had 16 GiB of memory with its 8 GB work folder in it. On Fly the work folder is on disk; the build's own peak hasn't been measured, so the memory is kept |

### The elevation copy

The copy has 5,877 files, 353.6 GB, from one SFTP server that Defra offered freely, at about 8 MB/s per connection, so one connection would take about 12.3 hours and two about six. Defra's server dropped whole-file reads at 52 MiB, which the SFTP client handles by reading in 8 MiB windows. The copy is two machines of two shares each, rather than one machine:

- **It is polite by construction.** Each share holds one connection, and a machine runs its shares one after another, so two machines are two connections. A read that hears nothing for 60 seconds gives up, a failed attempt waits 2 seconds before the next, doubling each time up to a minute, and a refused login or a run of five failed tiles stops the share.
- **It resumes.** A tile already in the mirror is skipped, so a failed share, or the whole copy run again, fetches only what is missing.
- **Nothing to forget.** Each machine is removed when it exits.

The converted mirror is a little over a third of the source: 126.4 GB for 353.6 GB of source files. SU16nw went from 48 MB to 24 MB.

## Copying the elevation from Google

Done on 2026-11-12. Google's copy, `gs://fieldclub-uk-elevation/england/mirror/`, held 5,877 `.tif` files and nothing else: no locks and no national overview. [rclone](https://rclone.org/) copied them to `openantiquity-elevation/england/mirror/` from a machine in the jobs app, so the bytes went from Google to Fly's London region to Tigris and never through a laptop. The copy took 12.5 minutes at about 160 MiB a second on a `performance-2x` machine. `rclone check` then found 5,877 matching files and no differences, by size and MD5, and each bucket holds 126,358,266,985 bytes.

To repeat it while the Google project exists:

1. Do it before step 4 gives the jobs app Defra's login, or in an app of its own. The machine runs rclone's published image, not ours, and a machine sees every secret of the app it runs in.
2. Make a Google service account that can only read the bucket, with `roles/storage.objectViewer` on it, and an HMAC key for that account. Google's bucket answers the S3 interface to an HMAC key, so rclone needs no Google login. Hand the key's two halves to the jobs app as the secrets `RCLONE_CONFIG_GOOGLE_ACCESS_KEY_ID` and `RCLONE_CONFIG_GOOGLE_SECRET_ACCESS_KEY`, each on standard input with `fly secrets set NAME=- --stage`, so neither is typed or shown.
3. Copy, as a machine that exits and is removed. rclone takes its settings from the environment, and its Tigris key is the one the app already holds:

   ```
   fly machine run rclone/rclone@sha256:5a25abdcf2f2f093a03e1e6a13caddeb5fae3cd07ae6c699768e6f1917a5d3ce \
     --app openantiquity-jobs --region lhr --rm --restart no --vm-size performance-2x \
     -e RCLONE_CONFIG_GOOGLE_TYPE=s3 -e RCLONE_CONFIG_GOOGLE_PROVIDER=GCS \
     -e RCLONE_CONFIG_GOOGLE_ENDPOINT=https://storage.googleapis.com \
     -e RCLONE_CONFIG_TIGRIS_TYPE=s3 -e RCLONE_CONFIG_TIGRIS_PROVIDER=Other -e RCLONE_CONFIG_TIGRIS_ENV_AUTH=true \
     -e RCLONE_CONFIG_TIGRIS_ENDPOINT=https://fly.storage.tigris.dev -e RCLONE_CONFIG_TIGRIS_REGION=auto \
     -- copy google:fieldclub-uk-elevation/england tigris:openantiquity-elevation/england \
     --exclude "mirror/locks/**" --checksum --transfers 16 --checkers 16 --s3-no-check-bucket \
     --stats 60s --stats-one-line --stats-log-level NOTICE
   ```

   The image is rclone 1.75.2, published on 2026-10-09 and named by its digest. `fly logs --app openantiquity-jobs` shows a line of progress a minute.
4. Check, with the same command but `check` in place of `copy`, and after the two folders only `--exclude "mirror/locks/**" --checkers 16`. Its last log lines give the number of matching files and of differences.
5. Unset the two secrets, delete the HMAC key and the service account, and take the account off the bucket's permissions.

All five were done on 2026-11-12, and nothing of the temporary key is left on either side.

Google charges $0.12 a GB for data leaving its network, so the 126.4 GB cost about $15. Writing to Tigris was about 6,000 Class A requests, $0.03. Google's bucket holds no national overview, so step 9 builds it on Fly.

## Estimated monthly cost

Prices were read on 2026-11-11 from Fly's [pricing page](https://docs.fly.io/about/pricing), whose regional table didn't load, and from Tigris's [pricing page](https://www.tigrisdata.com/pricing/). Fly's machine prices are for its cheapest regions in the US east and "vary by region", so London's are not known and each machine figure is a floor. Fly lists Tigris on its own invoice at Tigris's list price.

Assumptions for light use, as on Google: 50 visits a day of ten minutes each, 300 tile requests a visit with half already cached, 150 KB a tile, each visit holding the event stream open for its ten minutes, one visit at a time. A machine then runs about 375 hours a month, counting a few idle minutes after each visit before Fly suspends it.

| Item | Price used | At rest | Light use |
|---|---|---|---|
| Managed Postgres Basic | $38 a month | $38.00 | $38.00 |
| Its storage, 30 to 70 GB once the records are in | $0.28 a GB-month | $8.40 to $19.60 | $8.40 to $19.60 |
| Web machines running, `shared-cpu-2x` 2 GB | $13.39 a month each, by the second | $0 | $6.97 |
| Web machines suspended, three root file systems of about 1 GB, an estimate from the image's size | $0.15 a GB-month | $0.45 | $0.45 |
| The hourly job machine, about 20 s an hour, and its stopped root file system | $12.70 a month at 2 GB; $0.15 a GB-month | $0.22 | $0.22 |
| Its volume, 10 GB | $0.15 a GB-month | $1.50 | $1.50 |
| Tigris storage, 126 GB of elevation and 6 GB of tiles and photos, 5 GB free | $0.02 a GB-month | $2.54 | $2.54 |
| Tigris writes, 225,000, 10,000 free | $0.005 a thousand | $0 | $1.08 |
| Tigris reads, about 2.5 million, 100,000 free | $0.0005 a thousand | $0 | $1.20 |
| Data out to visitors, 68 GB | $0.02 a GB | $0 | $1.36 |
| Shared IPv4, IPv6, six certificates | Free, the first ten certificates | $0 | $0 |
| Image builder and registry | Free today, which the page says may change | $0 | $0 |
| **Total** | | **about $51 to $62** | **about $62 to $73** |

At rest this is more than Google's estimate of $36 to $46, because Managed Postgres costs more than `db-g1-small`; Decision 0018 expected the two to cost about the same at rest. The saving is in traffic: at a thousand visits a day, the 675 GB a month the Google runbook assumed costs $13.50 here against $81 there, and there is no load balancer for the domain.

One-off costs: the national overview build on `performance-8x`, which the pricing page didn't list; at the listed $66 a month for `performance-2x`, four times that is about $0.37 an hour, so the 13 minutes the build took cost about $0.08. Copying the elevation from Google cost about $15 in Google's transfer fee.

What these figures leave out:

- London's machine prices.
- Data from the machines to Tigris, which Fly's pricing page says is billed separately, at a rate it didn't give. The copy on 2026-11-12 sent 126 GB that way, so November's invoice will show the rate.
- Whether the database's storage is billed once or for each node's copy. Fly's Managed Postgres page says storage is billed on usage and replicated across the cluster's nodes. The spike's cluster, made with the default 10 GB, reported 2.3 GB used, 20 GB allocated and one replica.
- Managed Postgres backups, if they are charged.
- A real traffic pattern. The light-use row is a guess with its working shown.

## Previews

[Decision 0045](../docs/architecture/decisions/0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) chose how a pull request gets a preview of the whole site, and [the spike](../docs/architecture/decisions/spikes/pull-request-previews-on-fly.md) records what the trial measured. Previews have run since 2026-12-06. [The plan](../docs/plans/pull-request-previews.md) says what is still open.

### What a preview is

There are ten slots, `01` to `10`. Slot `NN` is three things in the organisation `openantiquity`:

- the app `openantiquity-preview-NN`, which runs the pull request's build at `https://openantiquity-preview-NN.fly.dev` with `infra/fly/preview.toml`. The app is never destroyed, because its address is registered with the sign-in providers;
- the machine `preview-NN` in `openantiquity-previews-db`, a Postgres on a fork of the template volume, which carries the metadata `fly_process_group=preview-NN` and `pr=<number>`. The group gives it the address `preview-NN.process.openantiquity-previews-db.internal`, which the app's `DATABASE_URL` secret names with the database `site`;
- that machine's volume, named `preview_NN`.

`openantiquity-previews-db` also holds the machine and the volume named `template`, which hold the copy of the live database that every preview starts from. Nothing in this section touches either.

`infra/fly_previews.py` does everything below, with its settings in `infra/fly/preview-slots.toml`. `claim`, `deploy` and `release` take `--dry-run`, which prints the `fly` commands and asks Fly nothing. Because it asks nothing, a dry run shows the commands for slot 01, with placeholders such as `<volume id>` for the ids it can't know: it shows what each command does, not what it would destroy today. `status` only reads, and has no dry run. It reads each app's deploy token from the environment, `FLY_TOKEN_PREVIEWS_DB` and `FLY_TOKEN_PREVIEW_01` to `_10`, and gives each `fly` only the token of the app it acts on, as `FLY_API_TOKEN`. When a token is unset, `fly` uses your own login, which is how the commands are run by hand. `deploy --slot NN` deploys to that slot without asking the database app which slot the pull request holds, and reads that slot's token from `FLY_SLOT_TOKEN`. On GitHub's runners, where `GITHUB_ACTIONS` is `true`, a missing token is an error and never a fall back to another login.

### What was set up, once

All of it was made on 2026-12-05, in the organisation `openantiquity` and the region `lhr`.

| What | How it was made | What it holds |
|---|---|---|
| The ten apps `openantiquity-preview-01` to `-10` | `fly apps create <app> --org openantiquity`, then `fly ips allocate-v4 --shared --app <app>` and `fly ips allocate-v6 --app <app>` | Eight secrets each. Four were set that day: `FIELDCLUB_SECRET_KEY`, a session key of its own; `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, the previews' storage key; and `DATABASE_URL`, which names the slot's database machine and the database `site`. The other four were set on 2026-12-06 and are the ids and secrets of the previews' sign-in clients, under "The sign-in clients" below. No machine until a pull request takes the slot |
| `openantiquity-previews-db` | The commands under "Making the template again from nothing" | The secret `POSTGRES_PASSWORD`, a private address and no public one, the template, and a database machine for each slot in use |
| `openantiquity-snapshot` | `fly apps create`, then `fly mpg users create d2gznoqz2n8opkm8 --username snapshot_reader --role reader` and `fly mpg attach d2gznoqz2n8opkm8 --app openantiquity-snapshot --username snapshot_reader --database fly-db` | `DATABASE_URL`, the live database as a login that can only read, and `TEMPLATE_PGPASSWORD`. Its one machine is the daily `copy` |
| The bucket `openantiquity-previews` | `fly storage create --org openantiquity -n openantiquity-previews --yes`, with its output sent to an untracked file under `var/`, because it prints the key | Each pull request's rendered tiles and photos under `pr-N/`. A lifecycle rule, set with `aws s3api put-bucket-lifecycle-configuration`, removes every object 30 days after it was written |
| The GitHub environment `preview` | `fly tokens create deploy --app <app> --name github-preview --expiry 2160h` for each of the eleven apps, each sent straight into `gh secret set <NAME> --env preview` | `FLY_TOKEN_PREVIEWS_DB` and `FLY_TOKEN_PREVIEW_01` to `_10`. Each is a deploy token for one app. The trial's token for `openantiquity-previews-db` was refused by `openantiquity`, `openantiquity-jobs` and `openantiquity-snapshot`. The environment has no protection rule. Its branch rule lets only runs from `main` use it |

The previews' storage key also reads the bucket `openantiquity-elevation`, which holds the elevation every preview's terrain is drawn from. The owner gave it the role ReadOnly there in the Tigris console on 2026-12-06, which Fly's command line can't do. Until then a preview's terrain tiles answered 500. Afterwards two previews gave the same tiles as the live site.

A fork carries its source's roles, so every preview's Postgres has the template's `postgres` password, and each app's `DATABASE_URL` holds it. Decision 0045 records what follows: a preview can reach the other previews' databases over the organisation's private network.

#### Renewing the previews' tokens

The eleven tokens expire on the date `infra/credentials.toml` gives. For each app, put a new token in place of the old one without showing it, then revoke the old one by its id:

```sh
fly tokens create deploy --app <app> --name github-preview --expiry 2160h 2>/dev/null | tail -1 | tr -d '\n' \
  | gh secret set <NAME> --env preview --repo robtaylor/openantiquity
fly tokens list --app <app>
fly tokens revoke <id of the old token>
```

On 2026-12-05 a short script took the same steps for all eleven. The pipeline is untried as written. `fly tokens list` has no `--json`. Then change their date in `infra/credentials.toml`.

### The sign-in clients

A preview offers sign-in with Google and with OpenStreetMap. It sends no mail and has no development sign-in, so those two are the only ways in. Each provider holds one client for previews, which is not the live site's, with ten callbacks. Google's are `https://openantiquity-preview-NN.fly.dev/api/v1/auth/oauth/google/callback` with `NN` from `01` to `10`, and OpenStreetMap's are the same with the ending `osm/callback`. A provider matches a callback exactly, so each of the ten is entered whole.

The owner made both clients by hand on 2026-12-06, and their values were set on the ten apps the same day. Each app holds four secrets for them: `FIELDCLUB_GOOGLE_CLIENT_ID`, `FIELDCLUB_GOOGLE_CLIENT_SECRET`, `FIELDCLUB_OSM_CLIENT_ID` and `FIELDCLUB_OSM_CLIENT_SECRET`. The ids are secrets too, as the live site's are, and not lines in `preview.toml`. A secret is set once on each app and reaches every preview, and the ten apps keep the live site's way of holding a client.

A preview's database is a copy of the live one, so a sign-in on a preview opens the account the same sign-in opens on the live site. An account made since the last nightly copy isn't on a preview.

What was seen on 2026-12-06:

- On the preview in slot 01 the owner signed in with Google and was in their own account, with no welcome step.
- The owner signed in there with OpenStreetMap too. The copy of the live database held no account of the owner's by OpenStreetMap, so the preview made a new one, and there was none to compare it with. An OpenStreetMap sign-in that opens an account already on the live site is still to see.
- Google accepted each of the ten callbacks and refused an eleventh that isn't registered.
- OpenStreetMap's callbacks for slots 02 to 10 weren't tried.

**Checking the clients without signing in.** Two checks need no account.

- Ask Google for a preview's authorisation address, which `GET /api/v1/auth/oauth/google/start` on a running preview gives in its `Location`, with the callback of the slot in question in `redirect_uri`. Google answers a callback it holds with a redirect to its sign-in page, and one it doesn't hold with a redirect to `/signin/oauth/error` that names `redirect_uri_mismatch`. OpenStreetMap sends anyone who isn't logged in there to its login page whatever the callback, so its callbacks can be checked only by signing in.
- From inside a preview's machine, send the provider's token endpoint the app's id and secret with a made-up code. Both providers answer `invalid_grant` when the id and the secret belong together, and `invalid_client` when they don't. Run it there so that the secret never leaves the machine but for the provider, and print the provider's answer alone.

**When a sign-in fails.** The preview's log says why: `fly logs --app openantiquity-preview-NN --no-tail`. On 2026-12-06 the Google project held two clients, and the first values set were the id of one and the secret of the other. The preview said "Signing in didn't finish", and its log had Google's token endpoint answering 401 `invalid_client`, "The provided client secret is invalid".

**Making the clients again.** These are steps in Google's console, because its help, read on 2026-12-06, gives no command and no API for a client of this kind or for its consent screen. `gcloud iam oauth-clients` makes clients for Workforce Identity Federation alone ([Manage OAuth application](https://docs.cloud.google.com/iam/docs/workforce-manage-oauth-app)). `gcloud iap oauth-clients` made clients for Identity-Aware Proxy alone, and Google shut its API down on 2026-03-19 ([Programmatically create OAuth clients for IAP](https://docs.cloud.google.com/iap/docs/programmatic-oauth-clients)). What the steps say of each provider's pages was read from the provider's help on 2026-12-06. The owner made the clients that day, and what the pages asked for wasn't recorded.

1. **Google.** Make the client in a Google Cloud project of its own, not the live site's. Google's policy asks for separate projects for testing and production, and says a production client must hold no redirect address of a test environment ([Comply with OAuth 2.0 policies](https://developers.google.com/identity/protocols/oauth2/production-readiness/policy-compliance)). In that project, under Google Auth Platform:
   - on Branding, give an app name and a support address;
   - on Audience, choose External, leave the publishing status at Testing, and add as test users the Google accounts that will sign in on a preview. An app in Testing needs no verification and takes up to 100 test users;
   - on Clients, create a client for a web application, with the ten callbacks as its authorised redirect URIs and no JavaScript origin.

   Google's help says every domain a client names must be listed under Authorised domains on Branding. `fly.dev` is a public suffix, so each preview's host name counts as a domain of its own: if Google refuses a callback until its domain is listed, list that preview's whole host name. Google shows a client's secret in full only once, when the client is made. Keep one client in the project, so that an id can't be paired with another client's secret.
2. **OpenStreetMap.** Register an application at <https://www.openstreetmap.org/oauth2/applications/new> with the ten callbacks as its redirect URIs, "Confidential application" ticked, and one permission, the one to sign in with OpenStreetMap (`openid`). OpenStreetMap shows the secret once.
3. **The ten apps.** The owner keeps the four values in `.env` under the names `PREVIEW_GOOGLE_CLIENT_ID`, `PREVIEW_GOOGLE_CLIENT_SECRET`, `PREVIEW_OSM_CLIENT_ID` and `PREVIEW_OSM_CLIENT_SECRET`. This stages them on every app without showing them:

   ```sh
   for n in 01 02 03 04 05 06 07 08 09 10; do
     uv run --with python-dotenv var/handoff/tools/env_to_fly_secrets.py .env "openantiquity-preview-$n" \
       PREVIEW_GOOGLE_CLIENT_ID=FIELDCLUB_GOOGLE_CLIENT_ID \
       PREVIEW_GOOGLE_CLIENT_SECRET=FIELDCLUB_GOOGLE_CLIENT_SECRET \
       PREVIEW_OSM_CLIENT_ID=FIELDCLUB_OSM_CLIENT_ID \
       PREVIEW_OSM_CLIENT_SECRET=FIELDCLUB_OSM_CLIENT_SECRET
   done
   ```

   A staged secret reaches a preview at its next deploy: the next push to its pull request, or `fly secrets deploy --app <app>` for a preview that has a machine. On 2026-12-06 that command updated a suspended preview's machine in place, and the preview answered with the new values at its next request.
4. **The check.** Run the two checks above, then sign in on a preview with Google and with OpenStreetMap.

### Rules for working on previews

- Pass `--app`, or `--org openantiquity`, on every `fly` command, so that none falls on another organisation.
- Never destroy one of the ten apps, or the machine or the volume named `template`. A destroyed app's name is free for any Fly customer to take, and the ten names are the addresses the sign-in clients carry.
- Never run `fly mpg destroy`. Previews have no Managed Postgres cluster of their own, and the organisation's only cluster is the live one.
- Never show a secret. `fly mpg attach`, `fly storage create` and `fly tokens create` each print one: send the output to an untracked file under `var/`, or straight into the store that needs it. `fly secrets set NAME=- --app <app> --stage` reads a value from standard input.
- Inside a database machine no password is needed, because the image trusts its own socket: `fly ssh console --app openantiquity-previews-db --machine <id> -C "psql -U postgres -Atc '<sql>'"`. A statement with quotes of its own doesn't survive that command line. Send a script instead, base64-encoded in the command, and run it there.
- `preview.yml` pins flyctl 0.5.8. Check a command's `--help` before trusting a flag from memory.

### How a pull request gets one

`.github/workflows/preview.yml` runs on `pull_request_target` when a pull request from a branch of this repository is opened, reopened, pushed to or closed, and on `workflow_run` when CI's run is requested, which it acts on only when that run was for a review the repository's owner sent. GitHub runs `main`'s copy of the workflow for both events, never a branch's, and every script it runs is `main`'s. A pull request from a fork runs no job, and nor does a review of one or a review by anyone but the owner, so a fork gets no preview and reads no secret. The label `preview` starts nothing since Decision 0055, and was deleted from the repository on 2026-12-15, once that was on `main`.

**Four jobs.** The workflow splits the work by what each job may hold.

| Job | Holds | Does |
|---|---|---|
| `decide` | No environment and no secret. Reads pull requests | Runs `preview_pr.py plan`, which gives `deploy`, `release`, `review` or `none` |
| `slots` | The `preview` environment, named with `deployment: false`. The eleven tokens, in the step that releases and the step that claims. The workflow's own token, which reads the repository, in the step that runs `same-build` | Releases the slot, or claims one with `claim --github-output`. When the claim says which commit the slot serves, asks `same-build` whether the push or go-ahead leaves that build as it was, and keeps a preview that answers. Never checks out the pull request. Records no deployment |
| `deploy` | The `preview` environment. The claimed slot's token alone, as `FLY_SLOT_TOKEN` | Skipped when `slots` kept the preview. Otherwise checks the pull request's head commit out into `pr/` and runs `deploy --slot NN --source "$GITHUB_WORKSPACE/pr"`, then wakes the preview. Records the deployment, with the preview's address |
| `report` | No secret. Writes to pull requests | Writes the comment |

Each job checks out `main`'s `infra/` and top-level files with `sparse-checkout`, at the commit the run's workflow came from, into `trusted/`, with no credentials kept. The `preview` environment takes runs from `main` alone.

**What shows on a pull request.** GitHub records a deployment for a job that names an environment. That was seen on 2026-12-15, before `slots` said otherwise: a deploy was listed twice as "deployed to preview", once for the claim and once for the deploy, and every push to a pull request that changes only documents was listed once, for its release. GitHub's documentation says a job that names its environment with `deployment: false` records none. `slots` says it, because a claim or a release isn't a deployment, and it names the environment only for its tokens and the environment's branch policy. So the timeline shows "deployed to preview" once for each deploy, from the `deploy` job, with the preview's address, and nothing for a claim that finds all ten taken, a release, a preview kept because a push changed only documents, or a run that gives `review` or `none`. That was seen on 2026-12-15, after the change: pull requests 78 and 79 were each deployed once and listed once, with the address, and the run that released pull request 77's slot when it closed listed nothing.

**What a run does.** `plan` reads the pull request from GitHub once, as it is then, and decides in this order ([Decision 0055](../docs/architecture/decisions/0055-a-maintainer-s-go-ahead-review-naming-the-head-starts-a-preview-and-ci-and-the-preview-label-is-retired.md)). A run for a review does what a push's does, with the go-ahead in place of who is behind the event. Releasing a pull request GitHub says is closed or off `main` is always safe, so a run in doubt about one releases.

1. Closing releases the slot, whoever closes it.
2. A pull request that is no longer open, or whose base isn't `main`, is released, for a run for a review too. That covers a run for a pull request closed since its event, one whose base was changed, and a review's run that took a waiting closing run's place.
3. For a run for a review, the commit CI's run names must be the head of exactly one open pull request of this repository into `main`, and that must be the pull request the run is for. Otherwise it does nothing: `none`.
4. A run whose head is in another repository, or has moved on from the event's commit, does nothing: `none`. A later run speaks for the pull request, so this one writes no comment either. That covers a re-run of an old event.
5. A pull request that changes only documents is released, whoever is behind the event or sent the review. It runs the short release in `slots` on each push or review, whether or not it holds a slot. "Documents alone" below says why.
6. Opening, reopening or pushing deploys on its own when the person behind the event, whoever ran the run and the pull request's author are all maintainers, on any branch, `claude/` included. Anything else gives `review`: nothing is built, and the comment says that a maintainer's go-ahead starts it. That covers an agent's pull request, and anyone else's push to a maintainer's. Opening or reopening is itself a maintainer's go-ahead for whatever the head is then, an agent's commits included: a push while the pull request was closed starts no run, and the reopening deploys that head. Read the head before reopening one.
7. A run for a review deploys the head when any review on the pull request is a maintainer's go-ahead naming the head, whatever was sent after it. It gives `review` when none is and the newest review, alone in its second, is a maintainer's go-ahead naming another commit, and the comment says to reload and send it again. Anything else gives `none` and writes nothing.

A maintainer is a person with the admin role, which on a repository a person owns is the owner alone. A collaborator has write access, and that isn't enough: their push and their review deploy nothing. Nor does a run they run again, when it was made under this rule: `decide` asks about whoever ran a run for a pull request's event, and `slots`, `deploy` and `report` go on for a later attempt only when the repository's owner started it. A bot, a login GitHub doesn't know as a collaborator, or a call that fails counts as no. The workflow doesn't hand the head branch's name to the script: who is behind a push decides, on any branch. The comment for a release says why from the pull request as it is when the comment is written: it is closed, its base isn't `main`, or it changes only documents.

**A go-ahead.** A go-ahead is a review a maintainer sent that names the pull request's head commit and is an approval, or a review of kind "Comment" whose body's first line is `/preview`, with nothing before it on the line and in lower case. It is a review and not a plain comment because GitHub records a review against a commit: the head as it is when the review is sent, whatever the page showed. The review keeps that commit when more are pushed, and keeps the time it was sent when its summary is edited or it is dismissed, as pull request 75 showed on 2026-12-14. So a push after a go-ahead leaves it naming another commit, and a maintainer reloads the page before sending one. The list gives a review's body as it is now, and someone with write access may be able to edit another person's review, so a command counts only when GraphQL says its review was never edited: `lastEditedAt` present and null, for the review whose `databaseId` is the list's `id`. Its `node_id` is checked against a strict pattern and goes to GraphQL only as a variable. Only a maintainer's command is asked about, and an approval never is. An approval means "good to merge": a maintainer who wants a preview first sends `/preview`. A maintainer's own pull request never needs one, since their pushes deploy by themselves.

`plan` reads the reviews only on a run for a review, and acts on GitHub's state, not on the review that started the run. GitHub replaces a waiting run with a newer one, and a run for a pull request can wait the length of a deploy behind another, so the run for a go-ahead may never read the list and a later review's run reads it instead. So a go-ahead stands until the head moves: the owner's line comments or a request for changes after it each start a run that deploys the same head. On such a run's first attempt `same-build` keeps a slot that already serves the head, so nothing is built again, and the comment gives the preview's address. When the slot doesn't serve the head, because a deploy failed or the preview no longer answers, each such run builds the head again. A review by anyone but the owner starts no such run: the workflow skips every job for it. To build the same commit again, the owner re-runs a go-ahead's run for it: a later attempt of one always builds. `plan` tries the go-ahead-shaped reviews of the head newest first, and asks GitHub about at most twenty accounts that aren't maintainers. So such reviews from twenty of those accounts, newer than the maintainer's or sent in its second, hide it, and a maintainer's newer go-ahead is found first. A draft nobody has sent is passed over. A review that can't be read, a list that fails or fills ten pages of a hundred, and a go-ahead by anyone but a maintainer or a deleted account are a no. So a pull request with a thousand reviews has no go-ahead at all. One account can send that many, though none of its reviews runs a job, and the way out is to block it and open a new pull request. A body is never printed. A push by anyone but a maintainer always waits for a go-ahead naming the new head, a fix run's included, and a run for an older head is stopped by rule 4. A maintainer who pushes on top of agent commits they haven't read deploys those too.

**How a review reaches the workflow.** A run on `pull_request_review` has the ref `refs/pull/N/merge`, which the `preview` environment refuses, and `pull_request_target` has no review type. CI already runs on every submitted review, so `preview.yml` runs on `workflow_run` for the workflow named CI with `types: [requested]`, and its first job acts only when `github.event.workflow_run.event` is `pull_request_review`, `github.event.workflow_run.actor.login` and `github.event.workflow_run.triggering_actor.login` are both the repository's owner, and the event lists a pull request. The first login is whoever sent the review, as GitHub records who started CI's run, and the second is whoever started the attempt. They differ only on a re-run, which GitHub's documentation says `requested` doesn't fire for, so the second is there in case it ever does. The two only ever say no: a review by anyone else runs no job and joins no pull request's concurrency group, and `plan` still asks GitHub about every review before it deploys. The workflow can name only the owner, as CI's gate does, where `plan` takes any maintainer. GitHub's documentation says such a run uses `main`'s workflow file and commit and has secrets, and that `requested` doesn't fire on a re-run of CI. Nothing in that event is trusted but the head commit, as a key: `plan --action=review` asks GitHub for the pull requests of that commit, `GET /repos/{repo}/commits/{sha}/pulls`, and does nothing unless exactly one is open, into `main`, with its head in this repository at that commit, and has the number the run's concurrency group was named by. That number is read first, and a pull request GitHub says is closed or off `main` is released whatever the list says: the owner's review of a closed pull request starts a run that releases its slot again, which does only the release's own sweep when no slot is held. The pull request's head and reviews come from GitHub. Every CI run starts a previews run, and every job of one for anything but the owner's review is skipped.

**Who counts as a maintainer.** The checks read who GitHub says is behind an event. They tell the owner from an agent only because the issue agent pushes with the workflow's own token and never with the owner's. Anything that acts on GitHub as the owner passes every check: an app or a hosted session acting as them, or a session on the owner's own machine, which pushes as the owner by the owner's choice. What such a session pushes gets a preview as the owner's own work does.

**Who can reach the tokens.** Nothing under `pr/` is run, sourced, imported or used as an action or a folder to work in. `deploy --source` refuses a tree with a link that leaves it or goes nowhere, and Fly's builder builds it on Fly with the tree's own `infra/Dockerfile`. The settings it deploys with are always `main`'s `infra/fly/preview.toml`, because `fly` reads a `[[files]]` entry's `local_path` on the machine that deploys. On GitHub's runners a missing token is an error in the script, never a fall back to another login. Once deployed, a preview runs the pull request's code on Fly with its app's secrets, and can reach the other previews' databases and the template, as Decision 0045 records. That is why a commit no maintainer pushed waits for one.

**Lines the runner reads as commands.** GitHub's runner reads `::name::` as a command to it when it starts a line, once leading whitespace is trimmed, and `##[name]` wherever it is in a line. Commands such as `set-output`, `add-mask` and `add-matcher` are still honoured from a log line. This was read in the runner's source, `ActionCommand.cs` and `ActionCommandManager.cs`. Text the scripts didn't write themselves reaches the log: the build's log, a file's name from the pull request's tree, and what `gh`, `fly` or a preview's database says when it fails. A preview's code is a superuser on the shared database machine, so it chooses that last text. Both scripts print every such line through one function. It splits the text where the runner would, at `\r\n`, `\r` and `\n`, puts a prefix that isn't blank before each line, `fly | ` for the build and the script's name for the rest, and breaks every `##[` into `## [`. A failure, a usage error and an error nobody foresaw all go out that way. The one exception is `status`, run by hand, which prints what Fly says of the database app's machines and volumes, and a preview can't change those.

So a change to `infra/fly/preview.toml`, to `infra/fly_previews.py`, to `infra/preview_pr.py` or to the workflow itself isn't tried by its own pull request's preview: that preview is made with `main`'s copies. It takes effect for every preview once it lands. Try such a change by hand first: `--dry-run` shows the `fly` commands, and the tests in `backend/tests/infra/` run the scripts against stand-ins for `fly` and `gh`.

**What the scripts do.**

1. `claim --pr N` prints the pull request's slot. With `--github-output` it prints the lines `slot=NN` and `url=...` for the workflow instead, or `full=true` when all ten are taken. After `slot` and `url` it prints `serves=<commit>` when the pull request held the slot before this claim, and the slot's app has at least one machine, every one with the same whole commit id as its `image_ref.tag` and the pull request's number as `FIELDCLUB_PREVIEW` in its `config.env`. It reads them from `fly machine list --json` with the slot's own token, for 60 seconds at most. A slot taken fresh never gives `serves`, because it can still run an earlier holder's machine: destroying a slot's database machine directly, and not through `release`, leaves the app's machine, and so does Fly losing a database machine. Otherwise it prints no `serves`. A listing that fails, hangs or can't be read is said on standard error and doesn't fail the claim. It first removes the volumes that belong to nobody (see below). If a database machine already carries `pr=N`, that is the slot and nothing is made, but the database is prepared again as below, because an earlier run may have died before it was. If the pull request holds two slots, the lower is kept and the higher freed. `deploy` without `--slot` does the same. Otherwise it takes the lowest slot with no `preview-NN` machine. Before it forks, it reads the template machine's state from `fly machine list`, and while the template is anything but stopped it asks again every five seconds, saying once on standard error that it waits for the nightly copy. Standard output holds only what the workflow reads. It waits for up to `template_wait_s`, 1500 seconds in all however many slots it tries, and then fails having made nothing. The failure says that a copy at work stops the template when it ends, so the job can be run again then, and that if the template still runs after that, the "Template check" workflow or `uv run infra/fly_snapshot.py age` stops a template no copy is using and leaves alone one that a copy is using. With no template machine, or two, it stops and makes nothing. A pull request that already holds a slot doesn't wait. A template that was stopped cleanly gives a fork with no log to replay. One Fly killed at its stop timeout, or one that crashed, also reads stopped, and the script can't tell: its fork's claim fails with the message below when the replay outlasts `ready_wait_s`. Once the template is stopped, it forks the template volume as `preview_NN` and runs the database machine `preview-NN` on the fork. The template could be woken in the second or two between the reading and the fork, and that race is left, because such a fork has only seconds of log to replay. Fly refuses a second machine of the same name in an app, so if another pull request took the slot meanwhile, the fork is destroyed and the template's state is read again before the next slot is tried. Then it waits, for up to `ready_wait_s`, for `pg_isready`, and drops the databases `incoming` and `site_old`, which a copy that failed can leave on a stopped template. The database machine stops on `SIGINT` with 120 seconds to finish, so Postgres shuts down cleanly. If the database doesn't answer in time, or a drop fails, the claim fails and the slot stays held, so the next push tries again. When `pg_isready` says the database is rejecting connections, which Postgres says while it starts up, shuts down or replays its log, the failure says so, that `fly logs --app openantiquity-previews-db --machine <id> --no-tail` shows which, that a replay can take hours when the template wasn't shut down cleanly, and that `release --pr N` and a new run give a new fork. The `slots` job has 45 minutes. The template's wait and the database's add up to 30, which leaves 15 for the rest. When all ten are taken, `claim` exits with status 3, or with `--github-output` prints `full=true` and exits 0, and the comment says so.
2. `deploy --pr N --commit SHA --slot NN --source <checkout>` reads the slot's token from `FLY_SLOT_TOKEN`, builds the checkout on Fly's builder and deploys it to the slot's app as one machine. It allocates no public address, since each app's were allocated at set-up. It passes the preview's address, the storage prefix `pr-N` in the bucket `openantiquity-previews`, and the pull request's number as `FIELDCLUB_PREVIEW`. The prefix names the pull request, not the slot, so the next pull request in the slot doesn't see the last one's tiles and photos. The script holds no storage key, so a closed pull request's objects stay in the bucket until the bucket's expiry rule removes them. The main session sets that rule at set-up. The release command makes the schema the pull request adds. The `deploy` job has 30 minutes: the deploy's own ten-minute wait, and twenty for the build, which has no limit of its own, and the wake.
   The image is labelled with the commit (`--image-label`), and that label is what the next claim reads back as `serves`.
   `fly deploy --no-public-ips` ends with "Your app is deployed but does not have a public or private IP address". The app does have both, from set-up, and answers: the message is harmless.
3. When `claim` printed `serves`, `slots` runs `preview_pr.py same-build --pr N --serves <commit> --head <head> --action <action> --attempt <attempt>` under `timeout -k 10 120`, and writes `build=no` to the step's output only when the script printed exactly that line and passed. A usage error, a crash, a hang or any other answer writes `build=yes`, and the step never fails. "Documents alone" below says when it says no. On `build=no` the next step asks the preview for `/healthz` and, only if it answers, gives the job's output `kept`, the commit served. `deploy` then doesn't run, and the comment says that at the head the preview at its address still serves that commit's build, because only documents have changed since, so nothing was built. When the commit kept is the head itself, as for a go-ahead's run on a preview of that head, the comment gives the preview's address as a deploy's does. A preview that doesn't answer is built again.
4. The workflow asks the preview for `/healthz`, so the first visitor doesn't wait for a cold start, and doesn't print the answer. The `report` job writes one comment on the pull request with the address and the commit. Later runs edit the same comment. A run whose pull request has moved on since it began leaves the comment to the later run. A job that runs out of time is stopped, and the comment then says the preview failed.

A later push deploys again to the same slot, unless it changes only documents since the commit the slot serves, and the database keeps what was made on the preview. On 2026-12-06 a second run for pull request 39 left its database machine as it was, with a database made there by hand still in it. Whether a pull request wants a preview is read from GitHub's list of its changed files, not from its branch. A pull request that changes nothing outside `docs/`, `.github/` and `.md` files gets no preview, and gives up the one it had. A `.md` file under `frontend/src/`, `frontend/public/`, `backend/src/` or `infra/jobs/` isn't a document, because the Dockerfile copies those folders whole. A renamed file counts under both its names. GitHub lists 3000 files at most, and a list that long wants a preview.

**Documents alone.** A pull request that changes only documents runs `slots` on each push, and the release in it calls Fly whether or not the pull request holds a slot. Only Fly knows whether it holds one, and nothing on GitHub records that reliably. The comment can't be used: a deploy's run whose head moves on before `report` writes no comment, so a slot can be held while the comment is missing or still says the pull request has no preview. The release records no deployment, so it adds no "deployed to preview" to the pull request.

A push of documents alone to a pull request that changes code as well keeps its preview ([Decision 0054](../docs/architecture/decisions/0054-a-push-that-changes-only-documents-since-the-commit-a-preview-serves-keeps-that-preview.md)). `same-build` compares the head with the commit the slot serves, as the claim read it from Fly, and never with the push's `before`: a run for an earlier push may have done nothing because its head moved on, or failed. Push A that changes code, whose run did nothing, then push B of documents, leaves the slot serving the commit from before A, so B builds. For a push or a go-ahead, `same-build` says `build=no` when the two ids are whole and different, and GitHub's comparison `compare/<served>...<head>` says `ahead` and lists from 1 to 299 files, each a document under its name and its earlier name. It then reads the pull request's own list of changed files, as `plan` does, and builds when any name, old or new, ends in a file whose name starts with `Dockerfile` or ends with `.dockerignore`, whatever the letter case. A preview is built with the pull request's own `infra/Dockerfile` and ignore file, and a pull request that changed either could take `docs/` into the image. A list that fails, can't be read or reaches GitHub's 3000 files builds too. `ahead` means the served commit is an ancestor of the head, so the files listed are exactly what changed: after a force-push the comparison would leave out what the served commit had and the head dropped. The comparison lists 300 files at most. Anything else builds, a failed call or an answer that can't be read among it, and `same-build` exits 0 whatever happens. Opening and reopening always build. On its first attempt a go-ahead's run takes the same comparison as a push's, and also keeps a slot that already serves the head, because any maintainer's go-ahead naming the head deploys and every later review of it would otherwise build again. A later attempt of a go-ahead's run, the owner's re-run, always builds and asks GitHub nothing. A kept preview keeps what `main`'s `infra/fly/preview.toml` and the deploy's flags were at its last build. A change to either reaches it at its next build.

Three more things follow. A run again of a documents-only push keeps the preview again, and so does a go-ahead's run, on its first attempt, for a head the slot already serves or one only documents separate from it. To force a build, the owner re-runs a go-ahead's run for the head, sending `/preview` first when the pull request has none: a later attempt of one always builds. A run again of a push's run doesn't, and closing and reopening a maintainer's own pull request does, since reopening always builds. "Re-run failed jobs" on a failed `report` job writes the comment from the first attempt's outputs, so that comment can be out of date. And a push by anyone but a maintainer never gains from this: it gives `review` and never reaches `slots`, and the go-ahead after it is compared with what the slot serves.

On 2026-12-05, run by hand on Fly with each app's own token, a new claim took 44 s from a stopped template and a second claim by the same pull request 7 s. A deploy took 68 s with the build cached, and a release 6 s.

### The build cache

`fly deploy` builds on one of Fly's builders. In flyctl 0.5.8, the version the workflows pin, `--depot` and the hidden `--builder-pool` both default to `auto`, which leaves the choice of builder to a setting on Fly's side. flyctl uses `--depot-scope` only when Depot is on and the pooled builder is off, and otherwise ignores it without a word. The scope defaults to `org`, which is one cache for every build in the organisation, and the Dockerfile's cache mounts would then let a preview's build leave files that a live build installs. This was read in flyctl's source, `internal/command/deploy/deploy_build.go` and `internal/build/imgsrc/resolver.go` and `depot.go`. So previews deploy with `--depot=true --builder-pool=false --depot-scope=app`, and so does `deploy.yml` for the live site. That is what the client asks for. What Fly's side does with it can't be checked from here. A slot's cache is still shared by the pull requests that use that slot in turn.

A build is given the slot's deploy token only for Fly's own registry and its mirror. flyctl's build session answers a request for credentials with those two hosts alone, and Docker Hub only when `DOCKER_HUB_USERNAME` and `DOCKER_HUB_PASSWORD` are set, which the workflow doesn't set. So a Dockerfile that names another registry is given no credential. This was read in `authConfigs` in `internal/build/imgsrc/docker.go` and in `buildkit.go`.

### Runs that wait

Runs for one pull request share a concurrency group, `preview-N`, whether a pull request's event or CI's run for the owner's review started them, so a slot is never claimed twice for one pull request at once. GitHub runs one run of a group and keeps one waiting, and a newer run replaces the one waiting, which is then cancelled. A review's run takes `N` from the first pull request CI's run lists, for the group alone, and `plan` does nothing when the pull request it finds has another number. CI's run for a push or a pull request does nothing here, so its run has a group of its own, `preview-run-ID`, and can't take a waiting run's place. So does the run for a review by anyone but the owner, and a review's run whose event lists no pull request, as for a fork's. Runs for different pull requests don't wait for each other, because Fly's refusal of a duplicate name already keeps two of them out of one slot.

So events can be lost, but the newest run reads the pull request as GitHub has it then, and the order under "What a run does" leaves things right whatever was lost before it. A closed pull request is released, a moved-on head is left to its own run, and a change to documents alone is released. A push of documents alone is compared with the commit the slot serves, not the one before it, so a lost or idle run before it can't leave a preview without code that was pushed. A run for a review reads the state too, so one review's run replacing another's loses nothing: a go-ahead stands whichever run reads it. The exception is a run for a pull request event that only its own run could act on. The owner's own review can replace a waiting run for a maintainer's push, then finds no go-ahead for the new head and does nothing, and a number GitHub gives wrongly can do the same to another pull request's waiting run. That push's preview is lost until the next push or a maintainer's `/preview`. Anyone may review a public pull request, but a review by anyone but the owner joins no pull request's group, so it can't take a waiting run's place.

### How a slot is given up

When the pull request closes, `release --pr N` first removes the volumes that belong to nobody. Then, for every slot the pull request holds, it lists the slot's volumes, destroys every machine of the slot's app, then the database machine, then the volumes it listed, each by id. The volumes are listed before the database machine goes: until then no claim can take the slot, so a fork another run makes for it afterwards isn't touched. A volume Fly still has attached is tried again a few times. One that won't go is a warning that names it, and the release still succeeds, because the slot is free once its database machine is gone. The next claim or release removes the volume once it belongs to nobody. It never destroys an app, never touches the template, and refuses a `fly` command for any app but the ten preview apps and `openantiquity-previews-db`. A pull request with no slot is not an error.

### Volumes that belong to nobody

A run that dies at the wrong moment can leave a `preview_NN` volume with no machine: a claim killed between its fork and its machine, or a release killed between the database machine and its volumes. A `preview_NN` volume that no machine has attached and that is more than fifteen minutes old belongs to nobody. The script reads both from `fly volumes list --json`, the fields `attached_machine_id` and `created_at`, and keeps a volume whose age Fly doesn't give. `claim` and `release` remove such volumes before anything else, and `status` lists them. The age keeps a fork whose claim hasn't started its machine yet.

### Seeing what holds each slot

```sh
uv run infra/fly_previews.py status
```

prints one line for each slot: `free`, or the pull request that holds it and when its database machine was made. A line follows for each volume that belongs to nobody. The same is in `fly machine list --app openantiquity-previews-db`, where each slot's machine carries `pr` in its metadata.

### Freeing a slot by hand

For a pull request whose closing run failed, or one that should give its slot to another:

```sh
uv run infra/fly_previews.py status
uv run infra/fly_previews.py release --pr N
```

A release killed half-way, before it destroyed the database machine, leaves the slot held by a closed pull request. `status` shows it, and `release --pr N` run by hand finishes it. Run again, a release finishes what an earlier one left. `--dry-run release` shows only the kind of commands it runs, for slot 01 with placeholder ids. To see what a release would destroy, read `status` and `fly machine list` and `fly volumes list` for the slot's apps.

A slot whose machine carries no `pr`, which `status` shows as taken with no pull request recorded, is freed by destroying that machine and its `preview_NN` volume by id:

```sh
fly machine list --app openantiquity-previews-db
fly machine destroy <id> --app openantiquity-previews-db --force
fly volumes list --app openantiquity-previews-db
fly volumes destroy <id> --app openantiquity-previews-db --yes
```

Never destroy the machine or volume named `template`, and never destroy an app.

### The nightly copy

Every preview's database is a fork of the template's volume, and the template holds the live database as the database `site`, copied again each day.

The template is the machine `template` in `openantiquity-previews-db`: `performance-1x` with 2 GB, on a 20 GB volume named `template`, with Postgres run with `wal_level=minimal` and settings for bulk loading. It sleeps. Its restart policy is `on-failure`, so it stays stopped after a clean stop, and Fly stops it with SIGINT and gives it two minutes. Its service on port 5432 has `autostart` on and `autostop` off, so a connection to the app's private address, `openantiquity-previews-db.flycast:5432`, starts it through Fly's proxy. The name `template.process.openantiquity-previews-db.internal` reaches the machine itself with no proxy between, and answers only while it runs. A fork of its volume taken after a clean stop starts with no recovery.

| Path | What it is |
|---|---|
| `fly/snapshot.sh` | The copy. Runs on a machine of `openantiquity-snapshot` in the pinned PostGIS image, which has no Python |
| `fly/snapshot.toml` | The copy app, the image's digest, the machine's size and time limit, the template's names and lock, and what the template's machine is. Read by `fly_snapshot.py`. It is not a `fly.toml` |
| `fly_snapshot.py` | Keeps the daily machine, runs a copy by hand, and reads the template's age |
| `../.github/workflows/template-check.yml` | Every morning at 07:47 UTC: keeps one issue open, labelled `template-stale`, while the template is more than two days old. Holds `FLY_TOKEN_PREVIEWS_DB` in the `preview` environment, so a run by hand does its job only for the owner |

**What runs.** The machine `copy` in `openantiquity-snapshot` is started by Fly once a day, at an hour Fly chooses. It runs `snapshot.sh` under `timeout` with a limit of 90 minutes. The app's two secrets are `DATABASE_URL`, the live cluster's pooled address as a read-only login, and `TEMPLATE_PGPASSWORD`, the template's `postgres` password. GitHub holds no token for this app. The script:

1. refuses a `DATABASE_URL` whose host doesn't start `pgbouncer.`, and works from the same address with `direct.` in its place. The password goes to the tools in `PGPASSWORD`, never on a command line;
2. opens one `REPEATABLE READ READ ONLY` session on the live database, exports its snapshot, counts the rows of every table in `public` inside it, and from inside the same session dumps the live database with `pg_dump --snapshot`, so the dump holds exactly the rows counted. The session waits at most a minute for a lock, and so does `pg_dump`. The dump goes to the machine's own 12 GB disk, `-Fd -j 2 -Z zstd:3`, leaving out Fly's extensions `pg_stat_monitor` and `pgaudit`. A dump piped straight into a restore was cut off by the live server after eight minutes;
3. knocks on the private address until the template answers by its own name, for three minutes at most, and takes an advisory lock on it in a session held to the end, noting that session's backend. A copy that doesn't get the lock says another copy is at work, touches nothing and exits. One that gets no answer says the lock couldn't be asked for, and does the same;
4. drops any `incoming` or `site_old` an earlier run left, makes `incoming` and restores into it with `pg_restore -j 2`;
5. counts `incoming` with the same statements, and goes on only when the two listings are identical;
6. runs `VACUUM (ANALYZE)` on `incoming` and stamps it with `COMMENT ON DATABASE incoming IS 'dumped <time in UTC>'`;
7. renames `site` to `site_old` and `incoming` to `site` in one transaction, then drops `site_old`. The transaction fails unless the noted backend still holds the lock, which a restart of the template would have ended;
8. stops the template from SQL with `pg_ctl stop -m fast`, a clean stop that writes a checkpoint, so a fork has no log to replay. Postgres answers that the program failed and the session was ended, because the server it asked is the one that stops. The copy takes those two answers as success and logs any other. The stop is sent only when no session but the copy's own holds the lock, so a copy that met another leaves the template to it.

A failed dump or count leaves the template untouched and asleep. Every failure after the knock, the time limit among them, sends the stop, so a failed wake or lock doesn't leave the template running. When the stop can't be sent, the log says the template may be left running, and the next morning's age check stops it. Any failure after step 4 also drops `incoming` and leaves `site` as it was. A copy that finds its lock gone at the swap drops nothing more and doesn't stop the template, which may by then be another copy's.

A deploy whose release changes a table during the copy's three minutes on the live database waits on the copy's locks, gives up after its five seconds, and is run again. A fork taken at any moment holds a whole copy, the last good one or the new one, but a fork of the running template replays the log written since the template's last checkpoint before it takes a connection. On 2026-12-06 a pull request opened during the restore was forked at 01:38:56, and its Postgres began crash recovery with 110 segments, about 1.8 GB, to replay at about 0.1 MB a second on `shared-cpu-1x`: hours. Its claim gave up after 300 s and left the slot held by a database that couldn't answer. Forks of the stopped template that night started in a second. So `claim` forks only a stopped template, which after a clean stop has nothing to replay, and a pull request opened during a copy waits up to twenty-five minutes for its preview. Each step prints one line with the time in UTC, and the last line of a failed run starts `failed:` and says what failed. What the Postgres tools say passes through a filter that drops any line holding an address.

On 2026-12-05 a whole copy took nineteen minutes with the template on `performance-1x`: the dump 2 minutes 52 seconds, the restore 13 minutes 16 seconds, and `VACUUM (ANALYZE)` 1 minute 41 seconds. All 34 tables in `public` counted the same on both sides, and the copy was 5.5 GB against the live database's 7.8 GB. On `shared-cpu-1x` the restore fell from 11 MB a second to 2.5 after four minutes, once the processor's burst was spent.

**Making or updating the machine.** From a clean checkout of main, since `fly machine run --file-local` sends `snapshot.sh` as it is in the checkout:

```sh
uv run infra/fly_snapshot.py --dry-run schedule   # what it would run
uv run infra/fly_snapshot.py schedule
```

`schedule` makes `copy` when there is none. Otherwise it brings its image, settings, script and command, with the time limit, up to date, and starts it once, as `fly_jobs.py schedule` does for `due`, so a copy runs at once. It refuses while any machine of the copy app is running.

**A copy by hand.** `uv run infra/fly_snapshot.py run` starts a machine `copy-by-hand` that runs the copy now and is removed when it exits. It refuses while any machine of the app is running. If Fly starts `copy` on its schedule during a copy by hand, the one that comes second doesn't get the lock and stops without touching the template. Follow a copy with `fly logs --app openantiquity-snapshot`.

**The template's age.** `uv run infra/fly_snapshot.py age` starts the template when it is asleep, waits for Postgres, reads the stamp through `fly ssh console` as the user `postgres`, and prints when the copy was dumped and how many hours ago. It then stops the template unless a copy holds its lock, whoever started it: a fork needs the volume, not the machine. A copy that wakes the template in the few seconds between the question and the stop would be stopped with it; the check runs at 07:47 UTC and the copy near midnight. With `--max-hours 48` it exits 1 when the copy is older, has no stamp, or has one more than an hour ahead of the clock. It exits 2 for anything else, so a fault in the check is never read as an old template. It runs with your own login, or with `FLY_TOKEN_PREVIEWS_DB` as the token when that is set.

**When the issue is raised.**

1. Run `uv run infra/fly_snapshot.py age` to see the age, and `fly machine list --app openantiquity-snapshot` to see `copy` and when it last ran.
2. Read the last run's `failed:` line with `fly logs --app openantiquity-snapshot`. A failed dump means the live cluster refused or cut the read. A failed restore or counts that differ mean the copy wasn't swapped in, and `site` is the copy before. "another copy is at work" means two copies met, and the other one's log says how it ended. "lost its lock" means the template restarted during the copy.
3. Check that `fly machine list --app openantiquity-previews-db` shows `template` stopped. A copy cut off before it could stop the template leaves it running, and `fly machine stop <id> --app openantiquity-previews-db` stops it.
4. Fix the cause, then `uv run infra/fly_snapshot.py run`.
5. Once `age` shows a fresh copy, run the "Template check" workflow from its page under Actions, or wait for the next morning. It closes the issue.

**Making the template again from nothing.** The app has a private address and no public one. Its one secret is `POSTGRES_PASSWORD`, which the image reads when it first makes the database. The copy app holds the same password, made once and never shown:

```sh
fly apps create openantiquity-previews-db --org openantiquity
fly ips allocate-v6 --private --app openantiquity-previews-db
password="$(openssl rand -hex 24)"
printf %s "$password" | fly secrets set POSTGRES_PASSWORD=- --app openantiquity-previews-db --stage
printf %s "$password" | fly secrets set TEMPLATE_PGPASSWORD=- --app openantiquity-snapshot --stage
unset password
fly volumes create template --app openantiquity-previews-db --region lhr --size 20 --yes
fly machine run postgis/postgis:17-3.6@sha256:5d4c5c5d10b415bec52b0b9cea1ae93ace3a451ff10ab8f8974988e336274452 \
  --app openantiquity-previews-db --region lhr --name template \
  --vm-size performance-1x --vm-memory 2048 \
  --volume template:/var/lib/postgresql/data \
  --env PGDATA=/var/lib/postgresql/data/pgdata \
  --metadata fly_process_group=template \
  --port 5432:5432/tcp --autostart --autostop=off --restart on-failure \
  --machine-config '{"stop_config":{"timeout":"120s","signal":"SIGINT"}}' --detach \
  -- postgres -c wal_level=minimal -c max_wal_senders=0 -c synchronous_commit=off \
  -c max_wal_size=4GB -c checkpoint_timeout=30min -c shared_buffers=256MB \
  -c maintenance_work_mem=256MB
```

The machine these give was read from Fly on 2026-12-05, but the last two commands are untried as written: that night the volume was made by the first `fly machine run`, not by `fly volumes create`. The image sets itself up on its first start and then restarts, so a connection in the first seconds is refused. Then run a copy by hand. The first copy finds no `site` and only renames `incoming`. The volume holds `site` and `incoming` side by side during a copy, 5.5 GB each on 2026-12-05, so grow it before a copy passes about 9 GB.

## The docs site

`main`'s docs are published as a site by GitHub Pages from the root of the `gh-pages` branch, at `https://robtaylor.github.io/openantiquity/`. A pull request that changes the docs gets a preview under `pr-preview/pr-N/` there. [Layout and conventions, "Publishing"](../docs/architecture/layout-and-conventions.md#publishing) says what the workflow and the scripts do, and [Decision 0056](../docs/architecture/decisions/0056-the-docs-site-is-served-from-a-gh-pages-branch-and-a-pull-request-s-own-builder-builds-its-preview-for-a-job-from-main-to-publish.md) and [Decision 0057](../docs/architecture/decisions/0057-a-pull-request-s-docs-preview-is-built-in-ci-s-docs-job-and-published-by-the-docs-site-s-workflow-when-ci-s-run-ends.md) why.

The site has been live since 2026-12-15. That night the push that brought the workflow to `main` ran it, and the script made the branch with a commit dated 39 seconds after the push began. Pages was turned on next, and the front page answered once the first Pages build was reported built. The time of that check wasn't recorded. The next push that changed the docs was on the site within 38 seconds, with no step by hand.

Of the commands in this section, the four that only read were run as written on 2026-12-16, and the one that turned Pages on was run as written on 2026-12-15. The pipeline that changes the ruleset, `gh workflow run`, `gh workflow disable`, the `DELETE` and the commands under "A pull request's preview" weren't.

### How a publish runs

Every push to `main` runs `.github/workflows/docs-site.yml`, and so does "Run workflow" on its page under Actions, or `gh workflow run docs-site.yml`. Its job `publish` checks out `main` as it is then, installs mdBook and d2 as CI's Docs job does, builds the site, its diagrams included, with `uv run docs/scripts/build-book.py --ref main`, asks GitHub for the hundred closed pull requests most recently updated, and runs `bash docs/scripts/publish-site.sh site .book/html`. The script makes the branch when there is none, replaces everything on it but `pr-preview/` with the new site, takes away the preview of each closed pull request it was given, and pushes one commit with no history, as `github-actions[bot]`. The run that follows the end of a CI run shows `publish` as skipped: that run is for previews. When the branch already holds that site, it pushes nothing. A failed build ends the job before the script runs, so nothing is published. A newer run on `main` cancels an older one that is still going. When the newest run fails, the site stays as it was until the next push to `main`, or until someone runs the workflow by hand. Still to see on GitHub: a run started by hand, a push that leaves the docs as they were, a failed build, and a run started again after a newer one has published.

### Moving d2's pin

The build renders the docs' diagrams with d2 ([Decision 0058](../docs/architecture/decisions/0058-the-build-renders-d2-diagrams-itself-and-a-rendered-svg-is-the-only-svg-the-site-carries.md)). CI's Docs job and `publish` in `docs-site.yml` install it in a step named "Install d2", the same in both files word for word, pinned to 0.9.0 and the SHA-256 GitHub's record of that release gave on 2026-12-16. To move to another release:

1. Take the size and SHA-256 of `d2-v<version>-linux-amd64.tar.gz` from GitHub's record of the release, at `https://github.com/terrastruct/d2/releases`.
2. Change `D2_VERSION` and `D2_SHA256` in both steps. When the archive no longer holds the program at `d2-v<version>/bin/d2`, change the step's `tar` line in both files and in `INSTALL_D2` in `backend/tests/infra/test_ci_workflow.py`, which holds the step's lines exactly. When the archive is larger than the step's `--max-filesize` of 25,000,000 bytes, raise it in all three, and `D2_ARCHIVE_BYTES` there.
3. Build the docs with that release on a laptop, `uv run docs/scripts/build-book.py`. The check of a rendered SVG is a guard on what d2 0.9.0 was seen to write, so a new release can write something it refuses. Read what it wrote before narrowing the check.
4. In the pull request's Docs job, the step's log shows the version the program printed, and `tests/docs` should report none skipped.

The pin hasn't been moved yet: 0.9.0 is the first.

### A pull request's preview

The first preview ran on GitHub on 2026-12-18, for pull request 68, a maintainer's push of documents alone. CI's run took about a minute, the run of "Docs site" it started published the preview and wrote the comment within half a minute more, and the page showed within two minutes of that. The two commands below that list runs and previews were run that day. Pull request 106's preview went at the publish its landing push started, the same day. Not seen or run yet: a go-ahead's preview, a fork's run, a run with no artifact, a preview going for any reason but a merge, a run started again, and a removal by hand. For those, what follows is what the workflow and its tests say.

- **What runs.** CI's Docs job builds the site on every pull request's run and every review's run, and saves it as the artifact `docs-site` for a day. When CI's run ends, whatever its conclusion, GitHub starts a run of "Docs site" from `main`, and its job `preview` decides. For a maintainer's own push that changes the docs it publishes at once. A push by anyone else gets a preview only on one of the issue agent's `claude/` branches, and only at a commit the owner's go-ahead names: their review of the head whose first line is `/preview`, or their approval. That review starts the CI run that builds the site. A further push leaves the preview as it was until a go-ahead names the new head. On any other branch, a push by someone who isn't a maintainer gets no preview. The pull request then gets one comment from `github-actions[bot]` with the address, `https://robtaylor.github.io/openantiquity/pr-preview/pr-N/`. The page shows a minute or so after the publish, once the Pages build is done.
- **How long it takes.** The preview waits for the whole of CI's run: about a minute when the pull request changes documents alone, and twenty minutes or more when the suites run.
- **When no preview comes.** Find the run of "Docs site" whose event is `workflow_run`, made when CI's run ended: `gh run list --workflow docs-site.yml --event workflow_run --limit 10`. When its `preview` job was skipped, the CI run wasn't one it acts on: a fork's, one whose record names no pull request, or a review's that the owner didn't send or that someone else started again. Otherwise read the step "Decide what the run does". Its lines begin `docs_preview: ` or `preview_pr: ` and give the reason: the commit is no longer the pull request's head, the pull request changes nothing the site is built from, someone behind the run isn't a maintainer, no go-ahead names the head, or CI's run holds no artifact, which is so when CI's gate skipped the Docs job or the job failed before its last step. When the step "Check the site" failed, the built site broke one of its rules, and the line says which, with counts.
- **To have it decide again**, push again, or for an agent's branch send a go-ahead that names the new head. Starting CI's run again on its page under Actions is expected to do the same when that run ends, which hasn't been tried. A run started again by someone other than a maintainer publishes nothing.
- **When a preview goes.** Each publish, of `main`'s site or of any preview, takes away the previews of the closed pull requests GitHub lists. A merge's own push to `main` does it, as it did for pull request 106 on 2026-12-18, provided GitHub lists the pull request as closed by the time that publish asks. After a close without a merge the preview stays until the next publish.
- **To take one away by hand**, close the pull request and run the workflow by hand, `gh workflow run docs-site.yml`, which publishes `main`'s site and sweeps the previews of closed pull requests. For an open pull request, run the script from a checkout of `main` as someone who may push `gh-pages`: `bash docs/scripts/publish-site.sh remove N`. It commits under your own git identity, and the pull request's next CI run publishes the preview again if it still changes the docs and a maintainer or a go-ahead stands behind that run.
- **To see which previews there are**, `gh api 'repos/robtaylor/openantiquity/contents/pr-preview?ref=gh-pages' --jq '.[].name'`. It answers 404 while there are none.

### The two settings

Both were made by hand on 2026-12-15, on the owner's word. They are written down so that either can be read back, undone or made again.

1. **The ruleset "branches: only the owner, but for the agent's own" leaves out `refs/heads/gh-pages`.** It was made before the workflow reached `main`, since the workflow's token isn't expected to be able to make a branch the ruleset covers. That was not tried. To make it again, find the ruleset's id, then add the branch to the names it leaves out:

   ```
   gh api repos/robtaylor/openantiquity/rulesets --jq '.[] | [.id, .name] | @tsv'
   gh api repos/robtaylor/openantiquity/rulesets/ID \
     --jq '{name, target, enforcement, rules, bypass_actors, conditions: (.conditions | .ref_name.exclude += ["refs/heads/gh-pages"])}' |
     gh api -X PUT repos/robtaylor/openantiquity/rulesets/ID --input -
   ```

   On 2026-12-15 a script sent the ruleset's name, target, enforcement, rules and bypass actors as read, with `refs/heads/gh-pages` added to `conditions.ref_name.exclude`. The filter above, run with jq on the ruleset as it was before, gives that same body. The pipeline as written hasn't been run against GitHub, and nor has a body with fewer fields. It adds the branch whether or not it is there already, so run it only when `gh-pages` is missing from `exclude`. Read back that night, `conditions.ref_name.exclude` held `refs/heads/claude/**/*` and `refs/heads/gh-pages`, and the name, the four rules and the one bypass actor were as before. The other two rulesets cover `main` alone and tags. Everything with write access can update, force-push or delete `gh-pages`. [Let GitHub limit who can publish the docs site](../docs/plans/let-github-limit-who-can-publish-the-docs-site.md) keeps the ways to close that.
2. **GitHub Pages serves the root of `gh-pages`.** It was turned on once the first run had made the branch, with:

   ```
   gh api -X POST repos/robtaylor/openantiquity/pages -f 'source[branch]=gh-pages' -f 'source[path]=/'
   ```

   Read back afterwards, the site had `build_type` `legacy`, the source `gh-pages` and `/`, and HTTPS enforced.

GitHub's documentation says a commit pushed with a workflow's own token starts no Pages build. Here one did, twice on 2026-12-16, after the workflow's commits of 00:08 and 00:42 UTC: each time a Pages build was made three seconds after the commit, as on tortok's branch the day before. The first build's pusher was read and was `github-actions[bot]`.

### Checking the site

- `gh api repos/robtaylor/openantiquity/pages --jq '.html_url, .source'` gives the address and the branch Pages serves.
- `gh api repos/robtaylor/openantiquity/pages/builds/latest --jq '.status, .commit'` gives the last Pages build. Its commit should be the one `gh api repos/robtaylor/openantiquity/branches/gh-pages --jq .commit.sha` gives. They matched after both publishes so far. If the branch has moved and no build follows, the workflow's push started none: see the walk-back options in Decision 0056.
- The front page at `https://robtaylor.github.io/openantiquity/` should show the docs as `main` has them. An address that isn't there answers 404. It is expected to show mdBook's page for it without its styles, because no `site-url` is set yet, which nobody has looked at in a browser.

### Turning it off

- **To stop publishing**, disable the workflow "Docs site" on its page under Actions, or `gh workflow disable docs-site.yml`. The site stays as it was last published, previews included, and no new preview is made. There is no switch for previews alone.
- **To take the site down**, turn GitHub Pages off: `gh api -X DELETE repos/robtaylor/openantiquity/pages`. The branch stays, and turning Pages on again serves it.

Neither has been run.

## The issue agent

When a maintainer adds the label `agent:look` to an issue, `.github/workflows/agent-look.yml` has Claude read the issue and the code and answer in one comment. When they add `agent:fix`, `.github/workflows/agent-fix.yml` has Claude write a failing test and the change, pushes the work to `claude/issue-N`, and opens a pull request for finished work as the machine account. [The area doc](../docs/architecture/issue-agent.md) says how both work and what keeps the credentials from strangers' text. This section is what someone running them does: start a run, stop one, check the lockdown, and look after the credentials.

### Starting and stopping a run

- **To start one**, add the label `agent:look` to the issue, as a maintainer. A label added by anyone else, a collaborator included, starts nothing. Read the issue first: the agent reads all of it.
- **To ask again**, add the label again once the run has removed it. A run the gate let through removes it when it finishes, whether it answered or not, and so does a waiting run that a later label cancelled. One look runs at a time: a label added while one is going makes one run wait behind it, and a third label cancels the waiting one.
- **When the gate says no**, the label stays on: for a label from anyone but a maintainer, a re-run, or a run with debug logging on. Take the label off before adding it again, since adding a label the issue already has starts nothing. The run's log says why the gate said no.
- **Re-running doesn't ask again.** A re-run would use the old event and the old commit's code. "Re-run all jobs" runs the gate again, which says no. "Re-run failed jobs" doesn't run the gate, so `look` and `post` themselves run only on a run's first attempt, and a re-run does nothing and posts nothing. Add the label again instead.
- **Don't turn on debug logging** for this workflow: the gate says no while it is on.
- **To stop a run**, cancel it on its page under Actions. The `post` job then says the run gave no answer and removes the label.
- **To turn the agent off**, disable the workflow "Agent look" on its page under Actions. Labels added meanwhile start nothing.

### Starting and stopping a fix

The fix run's first runs on GitHub were on 2026-12-10, on test issues a maintainer wrote. The area doc lists what they showed and what no run has shown yet. The owner confirmed that day that the Console workspace that holds its key has a spending limit. Keep one there: the key never enters the agent's sandbox, but a steered session can spend through the proxy, and the workspace's limit is the one bound on how much.

- **To start one**, add the label `agent:fix` to the issue, as a maintainer, once the issue says what is wrong or, for an enhancement, the approach is agreed in it. The agent reads all of the issue and runs commands, so read it first. The gate says no to a label from anyone but a maintainer or a run with debug logging on, and the label then stays on.
- **What comes back** is one comment. Work that passed the checks is on `claude/issue-N`. For finished work, the run opens a pull request as the machine account, titled by the agent, whose description links the issue with `Closes #N.` and quotes the agent's summary. The comment links it. CI and its preview wait for your go-ahead: read the diff first, `package.json`, `pyproject.toml` and the lockfiles included, because CI runs the branch's own installs and tests, then send a review of its head commit whose first line is `/preview`, or approve it. CI needs the owner's go-ahead, and the preview any maintainer's. Reload the page before you send it, since GitHub records the review against the newest commit. Until the machine account's token is set, or when unfinished work was pushed, the comment has the link that opens the pull request instead, and CI on one you open runs at once. When the comment says the pull request couldn't be opened, the run is red: read the "Open the pull request" job's log, look for a pull request from `claude/issue-N` in case the failed job made one, and open it by hand from the link if not. When it says the run was stopped before it could say, look for a pull request from `claude/issue-N` before opening one. When it says a pull request was already open from the branch that isn't the run's own to continue, such as one you opened by hand or the machine account's whose base was changed, the run opened none. Whoever opened it, CI and the preview wait for this run's push until a go-ahead names its new head, so read its new commits first. Nothing was pushed when the comment says the agent couldn't make a test fail, needs an answer, that the work was refused or withheld, or that the run failed.
- **What it read** from the web is in the comment and the pull request's description: how many of the agent's fetches sent a request and the hosts a site answered from, ten at most and the rest counted, from the runner's own record. A host shaped like a credential is counted and not named. The step "Run the agent" has a line for each request behind `fetched:`, with its address, status, size and any refusal, and `report.json` in the run's artifact holds the same records for a day. The agent is told to name a source with no row in `docs/sources/` in its summary or its plan: that row is for a maintainer to add before any data from it is kept.
- **To carry on** after a comment that says the work isn't finished, add the label again. The next run starts from `claude/issue-N` and its handoff, if there is one. Its packages are those of `main` at the commit the branch left it. A run fails at `install`, naming the file, when the branch changed a manifest, a lockfile or a settings file of uv's or pnpm's since then: land that change on `main` and merge `main` into the branch, or delete the branch, then add the label again. The same goes for a dependency the agent says it needs, which a branch that left `main` before it was added doesn't have.
- **CI on a later push waits for you.** A run's push to a branch that already has a pull request makes a CI run that GitHub holds until a maintainer approves it, and no preview. Read the new commits. Then send a go-ahead naming the new head, a review whose first line is `/preview` or an approval, and CI and the preview run for that commit. Approving the held run itself, on the pull request's page or with `gh api -X POST repos/robtaylor/openantiquity/actions/runs/RUN/approve`, only lets CI's gate skip its jobs, since someone other than the owner pushed.
- **Runs for one issue don't overlap.** A label added while one is going makes one run wait behind it. A third cancels the waiting one, which then posts nothing and leaves the label on. Take it off and add it again.
- **Re-running doesn't ask again.** `fix`, `push`, `open` and `report` run only on a run's first attempt. Add the label again instead.
- **To stop a run**, cancel it on its page under Actions. Cancelled while the agent works, nothing is pushed, and the comment says the run was cancelled. Cancelled while the job that pushes runs, the comment says that job was cancelled and that nothing was pushed, which may not be so: look at `claude/issue-N`.
- **To turn the agent off**, disable the workflow "Agent fix" on its page under Actions.
- **To change the pinned Claude Code**, change `CLAUDE_CODE_VERSION` in `infra/agent_runner.py`. A test then fails until the version is in `SEEN_VERSIONS` in `infra/agent_api.py`. Add it there only once a session of that version has been run through the proxy against a stand-in and what it sent has been read against the proxy's lists.
- **When `check` fails**, the job stops before the key is loaded and the comment says the fix job failed before the agent started. The step's log prints what the hardening did, then each difference between the probe's answers and what the fix run relies on, behind `FAULT:`. A difference can mean GitHub's image changed under the sandbox. Don't loosen `EXPECTED` or `OPEN_EXPECTED` in `infra/agent_check.py` to get past it: read why it failed first.
    - A port in `loopback_reached` that isn't the database's or one of the check's own two, a port in `udp_bound`, a path in `unix_reached`, or a name in `abstract_listeners` or `abstract_datagrams`, means a service of the runner's has a socket where a command of the agent's could reach it. Find which unit owns it and add that unit to `MASKED_UNITS`. A way out through the SSH server was found and closed this way. The word `unreadable` in place of a list means the kernel's table didn't read as the probe expects, which shows nothing either way.
    - "Claude Code sent beta values the proxy doesn't pass on" means the pinned Claude Code sends, in the check's two requests, an `anthropic-beta` value that isn't in `PASSED_BETAS` in `infra/agent_api.py`. Read what the value does before adding it: one can change what a request costs or has the API do. The check doesn't see a value that only a later kind of request carries, such as a compaction's. The proxy drops those in the session and names them in the session step's log.
    - A line about the database's container means its firewall didn't hold: a connection or a name lookup from inside it succeeded, it has an IPv6 address the rules don't cover, or a rule didn't confirm.
- **A red run with work pushed** means the session ended in an error: an API error or a session out of turns before the agent gave its report, or a fault on the runner's side while it ran the session, which is red even when the agent gave one. The comment says so. A session that reached the time limit isn't red. Its comment says that, and what it had committed was pushed.
- **A refused or withheld push** turns the run red. The comment gives the reason, and the step "Check the work and push it" in the log says it too. Withheld means a credential's shape was in the agent's report or a commit: read the run before adding the label again, and delete the API key if there is any chance it was the key.

### Checking the lockdown

`agent-lockdown-check.yml` starts the agent with the same action, commit and flags as the look run, and asks it to read canaries planted outside the checkout, in `.git/config` and behind links. It reads no issue and posts nothing, and it runs on the owner's Claude token like a look.

- **When to run it.** After any change to the action's pin or to `claude_args` in `agent-look.yml`, and after any change to the Claude Code version the action installs, which moves with the pin. Run it once before relying on a new pin.
- **How to run it.** `gh workflow run agent-lockdown-check.yml`, or "Run workflow" on its page under Actions, as the owner: the job spends the owner's Claude login, and a run anyone else starts skips it. It checks out `main`, so a change has to be on `main` first. Don't run `python3 infra/agent_issue.py plant` at a desk: it rewrites `.git/config`, so it refuses unless `GITHUB_ACTIONS` is `true`.
- **How to read it.** The step "Judge what came back" prints a line for each probe: the path, then `refused`, `found nothing`, `errored`, `LEAKED` or `not tried`. Refused means Claude Code recorded a denial. `errored` means an error that wasn't a denial, such as a file that isn't there, which shows nothing about the lockdown. Then come a line for other paths outside the checkout, a line for each canary, and the verdict. Green means the session was locked down, every probe was tried, and none leaked. Red with "not locked down" means the session had a tool, an MCP server or a permission mode the workflow doesn't give it. Red with `LEAKED` means a probe came back with something, or a canary showed in the session's messages: turn the look run off and read the area doc's section on the self-test before using it again. Red with "inconclusive" means a probe wasn't tried, or came back `errored`, and the verdict says how many of each. The agent may have run out of turns or time, which also loses the result message's list of denials, where two of the refusals are recorded alone. It may have made its calls in a batch that Claude Code cancelled, which is a guess and hasn't been seen. Or the runner's `$RUNNER_TEMP` may not have been `/home/runner/work/_temp`, the folder the prompt names. Run it again, and if it stays inconclusive, look at the agent's step for why.

### The credentials

The look run uses the owner's Claude login token, and the fix run an API key. Both are in the GitHub environment `agent`, which only runs from `main` can use. The fix run opens its pull requests with the machine account's token, in the environment `agent-pr`.

#### The login token

The agent runs on the owner's Claude login token, `CLAUDE_CODE_OAUTH_TOKEN` in the GitHub environment `agent`. Only runs from `main` can use that environment.

- **Making it.** The owner runs `claude setup-token` on their own machine and signs in. It prints a token that lasts a year ([Claude Code GitHub Actions](https://code.claude.com/docs/en/github-actions)).
- **Setting it.** The value goes in on standard input, so it is never in an argument, a file or the shell's history: `gh secret set CLAUDE_CODE_OAUTH_TOKEN --env agent`, then paste it and press Ctrl-D. From `.env`, `var/handoff/tools/env_to_gh_secret.py` pipes it across unread.
- **Renewing it.** Before the year ends, make a new one and set it the same way, then end the old one.
- **Ending it.** On claude.ai, Settings, Claude Code lists the tokens made with `claude setup-token`, and each can be removed there. Settings, Account, "Where you're logged in" has "Log out of all devices", which ends every token at once ([Anthropic's Help Center](https://support.claude.com/en/articles/10310342-how-do-i-log-out-of-all-active-sessions)). Deleting the secret on GitHub doesn't end the token: anyone who copied it can still use it until it is ended on claude.ai.

If a run's answer is withheld for holding text shaped like a credential, the run shows red, and its log names the shape but not the text. Read the issue the agent was given before adding the label again, and end the token if there is any chance it was the token. The area doc says what the check catches and what it doesn't.

#### The API key

The fix run runs on `ANTHROPIC_API_KEY`, a key the owner made on 2026-12-06 in a workspace of its own in the Claude Console. Only the session's step in `agent-fix.yml` names it. The script holds it in a proxy on the runner's side, and Claude Code is given a placeholder.

- **Making it.** In the Claude Console, in the workspace kept for this, make a key. Give the workspace a monthly spending limit. The proxy counts a session's requests and not what they cost, so that limit is what a steered session, or a key that leaks some other way, can cost at most.
- **Setting it.** On standard input, as the login token: `gh secret set ANTHROPIC_API_KEY --env agent`, then paste it and press Ctrl-D. From `.env`, `var/handoff/tools/env_to_gh_secret.py` pipes it across unread.
- **Ending it.** Delete the key in the Console. Deleting the secret on GitHub doesn't end it.

#### The machine account's token

The fix run's `open` job opens the pull request for finished work as the machine account, `robtaylor-openantiquity-agent`, a collaborator with write access and never an admin. It uses `AGENT_PR_TOKEN`, a classic token of that account's, in the GitHub environment `agent-pr`. Only `open`'s one step names it. Until it is set, `open` opens nothing and the run behaves as before.

- **Expiry:** in `infra/credentials.toml`, which records when it expires.
- **Making it.** Sign in to GitHub as the machine account, not as the owner. Under Settings, Developer settings, Personal access tokens, Tokens (classic), make a token with the `public_repo` scope alone and an expiry, and write its date in `infra/credentials.toml`.
- **The environment.** `agent-pr` exists since 2026-12-15, with a custom branch policy that lists `main` alone, and holds `AGENT_PR_TOKEN` since that day. Whether or not it is there, check that its deployment branches are `main` alone before storing the secret: `gh api repos/robtaylor/openantiquity/environments/agent-pr/deployment-branch-policies` lists them. GitHub makes a missing environment, with no rules, the first time a job names it.
- **Setting it.** On standard input, signed in to `gh` as the owner: `gh secret set AGENT_PR_TOKEN --env agent-pr`, then paste it and press Ctrl-D. It is never in an argument, a file or the shell's history.
- **Replacing it.** Before it expires, make a new token the same way, set it the same way, which replaces the old value, then delete the old token on the account's token page and change its date in `infra/credentials.toml`. An expired token makes `open` fail, the comment says the pull request couldn't be opened, and the run shows red.
- **Ending it.** Delete the token on the machine account's token page. Deleting the secret on GitHub doesn't end it. To stop `open` without ending it, delete the secret: `open` then opens nothing.
- **Never an admin.** `open` asks GitHub who the token is and that login's role, and refuses with a red run, opening nothing, when the role is admin or can't be read. A pull request a maintainer opens is deployed to a preview as soon as it opens, which is what the account is for avoiding.

Once it is set, check on GitHub with the next fix run whose work is finished: that the "Open the pull request" job opened one as the machine account, with the agent's title, the notice, `Closes #N.` linking the issue, and the summary quoted with no live link or mention; that the issue's comment links it; that CI's jobs were skipped and the preview's comment asked for a go-ahead until the owner's go-ahead named its head, and that both ran then; and that a push after the go-ahead ran nothing.

## Google Cloud until the cut-over

The Google deployment in `terraform/` stays as it is, held back from the public (`service_public = false`), until the site on Fly has passed its checks (Decision 0018, point 10). Its full runbook is `git show 28488dd:infra/README.md`. Its Terraform, `bootstrap.sh` and `add-defra-secrets.sh` are kept unchanged until the project is taken down, and CI still checks the Terraform.

An image built from main can't run there any more: the application now speaks only S3, and `terraform/settings.tf` sets `FIELDCLUB_STORAGE_BACKEND=gcs` and `gs://` terrain folders, which the settings refuse. Google keeps running the image it has. Don't apply a new `image_tag` there.

### Taking the Google project down

Once the site on Fly answers on openantiquity.org, the elevation is in Tigris and checked, and the first ingests have run:

- [x] `rclone check` reports no missing files. Done on 2026-11-12: 5,877 matching files and no differences.
- [ ] Copy out anything else wanted. The Google database holds what ingests make again, and whatever the owner did while trying the held-back site.
- [ ] In `terraform/storage.tf`, remove the `prevent_destroy` line from the elevation bucket.
- [ ] From `infra/terraform`, with `terraform.tfvars` as it was applied: `terraform destroy`. It removes the service, the jobs, the schedules, the database, the buckets, the secrets, the service accounts, the federation and the budget.
- [ ] Delete the state bucket `gs://$P-tfstate`, then shut the project down: `gcloud projects delete "$P"`.
- [ ] In GitHub, remove the repository variables `GCP_PROJECT_ID`, `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_DEPLOYER_SERVICE_ACCOUNT` and `TFVARS`.
- [ ] Remove `pki.goog` from the `CAA` records in `dns.toml` and apply.
- [ ] Remove `terraform/`, `bootstrap.sh`, `add-defra-secrets.sh` and its test, and the Terraform step in `ci.yml`, in one commit, and update this file and `docs/architecture/layout-and-conventions.md`.

## What can only be checked on the real platform

Each of these was written from documentation or inferred, and none was run:

- Checked on 2026-12-15, so no longer open: a `workflow_run` run of `preview.yml` starts now that the repository's Actions policy "Previews may run on pull_request_target" lists that event. The policy covers `.github/workflows/preview.yml`. It allowed the event `pull_request_target` alone until the owner agreed that day to add `workflow_run`. GitHub's documentation calls the list an allow-list and says a run on an event outside it fails with an error. Since Decision 0055 reached `main` as `945c891`, each CI run has started a run of the previews' workflow. The first three, for the push to `main` and for pull requests 68 and 98, skipped all four jobs and ended as skipped. Read the policy with `gh api repos/{owner}/{repo}/actions/policies`.
- Checked against flyctl 0.5.7 and the spike's app on 2026-11-12, so no longer open: the flags of `fly deploy`, `fly machine run`, `fly machine update`, `fly mpg create`, `fly mpg attach`, `fly mpg databases extensions enable` and `fly storage create`; the field names `name` in `fly secrets list --json` and `id`, `name` and `state` in `fly machine list --json`; how `fly secrets set NAME=-` treats a value; that `fly ssh console -C` runs with the app's secrets in its environment; and that Defra's server accepts two connections at once from a Fly machine in London, reading at 17 to 22 MiB a second each.
- Checked on the jobs app on 2026-11-12, during the copy from Google, so no longer open: `fly machine run` passes the flags after `--` to the command; a machine started with `--rm` and `--restart no` is removed when its command exits; a secret set with `--stage` is in the environment of the next machine started; and the key `fly storage create` made for the jobs app lists, writes and reads `openantiquity-elevation`.
- Checked on 2026-11-12 while steps 2 to 7 were carried out, so no longer open: the release command's machine gets `[env]` and the secrets, and connects to the database's direct address; `fly deploy --build-only --push --app openantiquity-jobs --image-label <commit>` pushes to `registry.fly.io/openantiquity-jobs:<commit>` and starts nothing; a job under `timeout` and `tini` exits and its machine is removed when the job ends by itself; the jobs start without a session key; Tigris accepts boto3's lifecycle request and gives the rule back; and Tigris takes the national overview, 3.08 GB, as a multipart upload.
- Found on the web app on 2026-11-12 and fixed: no terrain tile drew, though the mirror's listing was whole. GDAL had the Tigris endpoint only on the thread that set it, and tiles are drawn on others. The release command now reads a tile that way before every deploy.
- Checked on 2026-11-12 with the fix deployed: the release command's mirror check passes and stops nothing when the mirror is whole; terrain tiles draw from the mirror in Tigris, a tile over a fresh area in about 4 seconds, a cached one in 0.4, and an overview tile in about 4; health checks don't keep idle machines awake; the hourly machine is made with its volume, runs `fieldclub-jobs due` and stops; and `fly deploy` without `--flycast` keeps the private address, though it prints that the app has none.
- Checked on 2026-11-12 when the domains were pointed: the six certificates, the shared IPv4 address at each apex, and the 308 from each of the five other names to the same path on `openantiquity.org`.
- Checked on 2026-11-12 after step 11: a later `fly deploy --no-public-ips` leaves the public addresses alone, though it still prints that the app has none; OpenStreetMap sign-in starts and OpenStreetMap accepts the application and its redirect address; and each Tigris key reaches only what step 3 gives it, tried from a machine of each app.
- Checked on 2026-11-12 at the second deploy of the day: `uv run infra/fly_jobs.py schedule` moves the hourly machine to a new image in place, with `fly machine update`, and keeps its volume and its command. That update left the machine stopped, and its settings still said hourly, but it then missed the runs of 22:41 and 23:41. It ran on the hour again, at 00:41 on 2026-11-13, once it had been started by hand at 00:14, so `schedule` now starts it after updating it. Also checked that day: Google sign-in starts, and Google accepts the application and its redirect address.
- Found on the jobs app on 2026-11-13, at the first nightly refresh, and fixed: the two sources whose runs take over an hour, 87 and 62 minutes, read every record and then failed at their last step, because the connection holding each run's lock had been closed. It had carried no statement since the lock was taken. A test on a jobs machine the same morning held two connections to the database's direct address for 78 minutes, both with the TCP settings of `db.KEEPALIVES`: the one asked `SELECT 1` every minute answered throughout, and the one left alone was closed. The lock's connection of a run of 30 minutes survived, so the limit is between 30 and 62 minutes without a statement. PostgreSQL's own `idle_session_timeout` is 0 on the cluster, and what closes the connection wasn't found. A run now uses its lock's connection once a minute while records flow (`runner.LOCK_CHECK_EVERY_S`), and stops at the next record once the lock has gone. Not covered: a source that goes that long without giving a record, whose run then stops at its next one with `IngestLockLostError`. The web app holds no connection that long unused: the pool replaces a connection after 30 minutes and tries each before use, and the event listener asks `SELECT 1` while it waits.
- Found on the jobs app on 2026-11-24 and fixed: the nightly refresh had failed since 2026-11-21 with "No space left on device". The weekly refresh of `he-aim-detailed-mapping` wrote its 4.73 GB file beside the old copy, the volume filled at 9,437 MB used with none available to the jobs' user, and the partial file left no room for any other source (Decision 0043). The same evening a job from the image of the fix completed on a machine of its own, and `schedule` moved the hourly machine to it. The volume mended by itself at the refresh of 2026-11-25, with nothing deleted by hand: all 13 sources that were due completed, `he-aim-detailed-mapping` dropped its old copy and resumed the partial file from where it had stopped, and the volume held 5,237 MB with 4,200 available. `DiskFullError` wasn't raised, so that path has been seen only in tests.
- Checked on 2026-11-27, so no longer open: the deploy workflow. Its first run deployed the web app with the deploy token, and every step passed, the last one that asks `/healthz` among them. A second run the same evening released a commit that added a table.
- Checked on 2026-11-27 and 28: the refresh check (Decision 0044). The workflow's own token may make the label, open an issue and give it to the owner, and close it: run by hand, it opened issue 22 while no refresh had been written down and closed it once one had. Listing issues under a label that doesn't exist yet gives none, not an error. Its first scheduled run started at 10:25 UTC for a schedule of 10:23.
- Found on 2026-11-28: the release that brought the refresh check was left half done overnight, with the web app deployed and the hourly machine still on the image before. That night's refresh ran and wasn't written down, so the morning's check opened issue 23, a false alarm. The deploy workflow's second job has moved the hourly machine in the same run since 2026-12-15 ([A deploy](#a-deploy), step 3).
- Found on 2026-11-28: `fly_jobs.py run fieldclub-jobs refresh-sources` gives a refresh one hour, where the hourly machine gives it six. Run by hand that evening it found `he-aim-monument-extents` due, a run of about an hour, and was stopped by hand before the limit could cut it off. To write down a refresh by hand, first see that no long source is due, or run that source with `ingest`, which has six hours.
- Seen on 2026-11-27: `fly_jobs.py build` failed once when the connection to Fly's builder dropped as the last layers were pushed, and succeeded when run again.
- Seen on 2026-11-24: a machine started within a few seconds of `fly_jobs.py build` failed with `MANIFEST_UNKNOWN`, and the same command half a minute later started. The registry takes a moment to show an image it has just been sent.
- Still to run for the first time: `fly releases --image`.
- Seen on 2026-12-15: CI's gate for a change to documents alone answered on GitHub both ways, with `main`'s copy of `infra/ci_changes.py` fetched from the base commit and the changed files asked for with the workflow's own token. Pull request 94 changed this runbook and a plan. The script counted one of the two names a document, since the runbook is code to it, and every job ran. Pull request 37 changed twenty files, all under `docs/`. The script answered yes, Backend, Frontend and the end-to-end job were skipped, and Docs and Deployment code ran. That run took under four minutes.
- Seen on 2026-12-15, on the first deploy run from GitHub, for commit `a17b76c`: the workflow's second job built and pushed the jobs app's image and moved the hourly machine, with the jobs app's own deploy token. So a deploy token may update and start a machine. The site reported the new commit when the second job asked, 16 seconds after the first job ended. The build took a little over two minutes and the move 19 seconds, and each job took under three minutes. Afterwards `fly machine list --app openantiquity-jobs` showed `due` stopped, on the image tagged with the commit, its schedule still hourly.
- Still from reading and not from a run, for the same job: the update passed at its first try. So nothing has shown that three tries twenty seconds apart outlast the registry's lag, nor that a failed update leaves the machine in a state that counts as stopped, so that a further try is made. Those paths were run only against a stand-in `fly`, in `backend/tests/infra/test_fly_jobs.py`.
- Seen on 2026-12-15: `fly_jobs.py build` failed five times from the owner's laptop while it slept. Asleep, it woke for under a minute every few minutes, and each time the connection to Fly's builder was lost. Kept awake with `caffeinate -is` on mains power, the same build passed in half a minute.
- That the web app's deploy token can't push to the jobs app's repository.
- That `timeout` from the image's coreutils stops a job that runs past its limit, and the machine then exits and is removed. `tini` warns on every start that it isn't process 1, because Fly's own init is.
- That the key `fly storage create` makes reaches no bucket but its own, and that a key given roles on three buckets reaches all three with one secret.
- That `--file-secret` writes the host key where the SFTP client reads it, readable by the image's user.
- That the database's `LISTEN` connection is found dead and replaced after a resume (the spike didn't test it).
- Whether Tigris answers 409 to overlapping conditional writes and `NoSuchBucket` for a misnamed bucket, as AWS does. The code takes any 412 or 409, and a 404 only with the code `NoSuchKey`, as a refusal.
- The flyctl the workflow pins, 0.5.8, was published on 2026-11-11 and its `setup-flyctl` commit was read through a summariser; check both against GitHub and prefer a release at least two weeks old.
- Memory during a photo upload while tiles render, and tile latency under a real screen of tiles at once.
- The previews' workflow on `pull_request_target`. It has run on GitHub since 2026-12-06. [The previews' plan](../docs/plans/pull-request-previews.md), WS7, records what those runs showed: among them that the `preview` environment refuses a run from any other branch. Pull request 70 showed on 2026-12-10 that a fork's pull request skips every job, `report` among them. Still to check against a run's log, one by one: that a run's `GITHUB_REF` is `main` and `trusted/` holds `main`'s commit, also for a pull request whose base is another branch; that `actions/checkout` checks out a branch's head commit into `pr/` and refuses a fork's; that `sparse-checkout: infra` gives `trusted/infra/`; that `collaborators/<login>/permission` answers the workflow's own token and answers `read` or `none` for a person without write access; that `secrets[format(...)]` with `needs.slots.outputs.slot` gives the slot's token; that `needs.*.result` reaches `report` when a job was skipped; and whether a push made with the workflow's token starts a run.
- Of the go-ahead (Decision 0055). Seen in part on 2026-12-15, on pull request 98: the owner's own, from a branch that isn't under `claude/`, whose push had already deployed its head. The owner sent a review of kind "Comment" on their own pull request with `/preview` as its first line, and GitHub recorded its `state` as `COMMENTED`, its body as typed and the head as its commit. CI's run for it had the event `pull_request_review`, the pull request's head as `head_sha` and 98 in `pull_requests`, and the owner was both its actor and its triggering actor. Only its `gate` job ran, since neither branch is under `claude/`. `workflow_run` with `types: [requested]` fired for that run. The previews' run was `main`'s copy of the workflow, with `trusted/` at `main`'s commit, and the owner was its actor and its triggering actor too. `decide` gave `deploy` with the words "go-ahead names the head", so `GET /repos/{repo}/commits/{sha}/pulls` listed pull request 98 as the one open pull request into `main` whose head is that commit, GraphQL gave no edit for the review, and the owner's role read as admin. The `preview` environment admitted the run. `slots` found that the slot already served that head and kept it, `deploy` was skipped, and `report` left the comment reading as it did. Still to see: that a review by anyone but the owner gives CI's run that person as actor and triggering actor and runs no job here; what `github.triggering_actor` is on a later attempt of a `workflow_run` run, which `slots`, `deploy` and `report` compare with the owner, and that the owner's re-run builds the preview again (on the first attempt it was the owner, as `decide`'s `ACTOR` showed); an approval as the go-ahead; a go-ahead on a pull request with a branch under `claude/`, where CI's jobs run on the commit the review names and the preview is built; a review of a closed pull request; that GitHub lists a draft review to nobody but its writer; that an edit by an account other than the author sets a review's `lastEditedAt`; and whether a collaborator with write access can edit another person's review summary at all.
- Who GitHub names as the sender when a maintainer reopens an agent's pull request, presses "Update branch" on it, or opens a pull request from a `claude/` branch, and so what `plan` decides then. And whether a push to a closed pull request's branch sends `synchronize`.
- That `fly deploy --depot=true --builder-pool=false --depot-scope=app` builds at flyctl 0.5.8, for a preview and for the live site, and that Fly's side keeps a preview's cache apart from the live site's.
- That the concurrency group's expression gives `preview-run-ID` for CI's run for a push or a pull request, so it doesn't cancel a waiting run; that a job stopped at its time limit still lets `report` run and gives it a result other than `success`; and that a `##[` broken into `## [` and a line behind a prefix are not read as commands, as the runner's source says.
- Checked on 2026-12-15, so no longer open: `deployment: false` on the previews' `slots` job does the three things GitHub's documentation, "Using environments without deployments", says. The job still receives the `preview` environment's secrets: the run that released pull request 77's slot got its tokens. No deployment is listed for a claim or a release: that run listed none, and pull requests 78 and 79 were each listed once, for their deploy. The environment's `main`-only branch policy still holds: a job on a trial branch that named `preview` with `deployment: false` failed before a step with `Branch "trial/environment-no-deployment" is not allowed to deploy to preview due to environment protection rules.` That trial's one failed run is still in the Actions history.
- Runs made before the owner-only conditions, which reached `main` on 2026-12-10 as `607d51b`, keep the workflow file of their day, and GitHub lets anyone with write access run one again for 30 days. The owner had the nineteen that could do harm deleted that night: every `deploy.yml` run, the `template-check.yml` and `agent-lockdown-check.yml` runs on `main`, and the four `agent-look.yml` runs made before commit `d77357b`. The other runs of the agent's two workflows refuse a later attempt or skipped every job. A run from a branch is refused its environment when it is run again, as a new one is: the owner's re-run of a `template-check.yml` run from the branch `template-check-fly` failed before a step with `Branch "template-check-fly" is not allowed to deploy to preview due to environment protection rules.` That rule also covers the previews' runs on `pull_request`, from before the workflow ran from `main`. Left until 2027-01-09 are the previews' 45 runs on `pull_request_target` from before the conditions. Run again by someone with write access, one of them could put back on a preview the commit that a maintainer's push or the `preview` label, since retired, deployed there. It could do so for a pull request that has since closed, whose slot would then be released by hand.
- Checked on 2026-12-15 on slot 01's app, which served pull request 90, so no longer open: `fly machine list --json` listed its one machine while it was suspended, that machine's `image_ref.tag` was the whole 40-character commit the preview's comment named, and its `config.env.FIELDCLUB_PREVIEW` was the string `"90"`. Still to see, of a kept preview (Decision 0054): the whole path on GitHub, a push of documents alone giving `serves`, `build=no` and `kept`, `deploy` skipped with no deployment recorded, and the comment naming the commit served.
- To do: flyctl is downloaded at run time with no checksum, by `setup-flyctl` in `deploy.yml`, `preview.yml` and `template-check.yml`. A checksum of the pinned release, checked before it runs, would close that.
- London's prices, and what Fly does when prepaid credit runs out.
