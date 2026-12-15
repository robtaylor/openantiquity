# Decision 0054 — A push that changes only documents since the commit a preview serves keeps that preview

**Status:** Accepted (2026-12-15).

**Current architecture:** [infra/README.md, "Previews"](../../../infra/README.md#previews).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of pull-request previews that rebuilt the image and restarted the preview on every push, facing pushes to a pull request with code that changed only documents and so gave a build identical to the one served, we chose to compare the head with the commit the slot's app serves, as Fly reports it, and to keep the preview when only documents changed since, deciding in the `slots` job, to achieve no build and no restart for such a push, accepting one more call to Fly on a claim of a slot the pull request already held, one or two calls to GitHub on a push to a preview that serves a commit, and that a kept preview keeps the settings `main` had at its last build.

## Context

A pull request that changed only documents in all already got no preview: `more_than_documents` in `infra/preview_pr.py` gave `release`. What was left was a pull request with code and a preview, to which someone pushed a commit that touched documents alone. Its run built the image on Fly's builder, deployed it and restarted the preview, for a build identical to the one it served. The owner asked on 2026-12-15 that such a push not rebuild the preview.

Five things about the workflow shaped where the check could go.

- A run for an earlier push could have done nothing or failed. `plan` gave `none` when the head had moved on by the time `decide` read it, and a deploy could fail. So the commit before a push said nothing about what the slot served. Push A changing code, whose run did nothing because push B had already landed, and push B changing documents, left the slot serving the commit from before A. Compared with B's `before`, which was A, B looked like documents alone.
- A deploy labelled its image with the commit (`--image-label` in `deploy_command` of `infra/fly_previews.py`) and set `FIELDCLUB_PREVIEW` to the pull request's number. On the live web app that day, `fly machine list --json` gave each machine an `image_ref` whose `tag` was the 40-character commit. On 2026-12-15 the same was read on slot 01's app, which served pull request 90: its one machine was listed while suspended, its `image_ref.tag` was the whole commit the preview's comment named, and its `config.env.FIELDCLUB_PREVIEW` was the string `"90"`.
- A slot that was free could still run an earlier holder's machine. Destroying a slot's database machine directly, and not through `release`, left the app's machine, and so did Fly losing a database machine.
- A preview was built with the pull request's own `infra/Dockerfile` and ignore file. A pull request that changed either could take `docs/` into the image, so that a later push of documents alone changed the build.
- Since commit `0bef215` the `deploy` job was the only one that recorded a deployment on GitHub, whenever it ran. The `slots` job held the slots' tokens and named the environment with `deployment: false`, so it recorded none.

## Decision

1. `fly_previews.py claim --github-output` printed `serves=<commit>` only when the pull request had held the slot before that claim, and the slot's app had at least one machine, every one with the same whole commit id as its `image_ref.tag` and the pull request's number as `FIELDCLUB_PREVIEW` in its `config.env`. It listed them with the slot's own token, for 60 seconds at most. Anything else, a slot taken fresh and a listing that failed or hung among it, printed no `serves` and didn't fail the claim. A dry run asked Fly nothing.
2. A new subcommand, `preview_pr.py same-build --pr N --serves SHA --head SHA --action A`, printed `build=no` only when the action was `synchronize`, both ids were whole and different, GitHub's comparison `compare/{serves}...{head}` said `ahead`, and its `files` list held from 1 to 299 entries whose every `filename` and `previous_filename` was a document by `is_document`. It then read the pull request's own list of changed files, with `plan`'s reader and its cap, and built when any name's last part started with `Dockerfile` or ended with `.dockerignore`, whatever the letter case, or when that list failed, couldn't be read or reached its cap. Anything else printed `build=yes` and exited 0. `opened`, `reopened` and `labeled` always built: a maintainer who added the label asked for a deploy.
3. In the `slots` job, when `serves` wasn't empty, a step ran `same-build` with the workflow's token, under `timeout -k 10 120`, and wrote `build=no` itself only when the script had printed exactly that and passed, so the step could neither fail nor hang. When it said `build=no`, a second step asked the preview's `/healthz`, and set `kept=<serves>` only if it answered. A preview that didn't answer was built again.
4. The `deploy` job ran only when `kept` was empty, so a kept preview recorded no deployment for the new head.
5. The `report` job passed `kept` to `comment`, which said that the preview at its address still served that commit's build, because only documents had changed since, so nothing was built.

## Alternatives considered

- **Comparing with the push's `before`** — rejected because a run for an earlier push may have done nothing or failed, so `before` could be a commit the slot never served. The case of push A whose run did nothing, followed by push B of documents, would have kept a preview without A's code.
- **Deciding in the `deploy` job** — rejected because GitHub records a deployment for that job as soon as it starts, so a kept preview would have been listed as "deployed to preview" for a build that didn't happen. The `slots` job records none and already holds what it needed.
- **Keeping on a label too** — rejected because a maintainer who adds the `preview` label is asking for a deploy, for instance after `main`'s settings changed or a preview misbehaved.
- **Keeping no record and always rebuilding, as the code did** — rejected because the owner asked for it, and each rebuild cost a build on Fly's builder and a restart of the preview for nothing.

## Consequences

- A push that changed only documents since the served commit was to build nothing, restart nothing, and add no "deployed to preview" to the pull request. The comment was to say which commit's build the preview still served.
- A run again of such a push kept the preview again, so the `preview` label was the way to force a build. "Re-run failed jobs" on a failed `report` wrote the comment from the first attempt's outputs, which could be out of date. A branch under `claude/` gained nothing: its pushes gave `ask` or `review` and never reached `slots`.
- A claim for the workflow of a slot the pull request already held listed the slot's app's machines once more. A `synchronize` with a served commit asked GitHub for one comparison, and for the pull request's list of files when the comparison said documents alone.
- A kept preview kept what `main`'s `infra/fly/preview.toml` and `deploy_command` had been at its last build. A change to either on `main` reached it at its next build, or when a maintainer added the label.
- Any doubt built: a slot taken fresh, a listing Fly refused, a tag that wasn't a commit, a machine deployed for another pull request, a force-push, 300 files or more, a changed Dockerfile, a failed call, or a preview that didn't answer. A wrong `build=yes` cost one rebuild, as before.
- The workflow's token sat in one step of the `slots` job, beside the steps that held the eleven Fly tokens. It read the repository's contents and nothing more.
- The whole path on GitHub had not been seen when this was written: a kept preview, a skipped deploy and the comment. The scripts and the workflow were tested against stand-ins for `fly`, `gh`, `timeout` and the script.

## Walk-back options

- **If Fly stops giving the commit as `image_ref.tag`, or the number in `config.env`** — no `serves` is printed and every push builds, as before. Read them from another field Fly gives, or from metadata set at deploy, in `serves` in `infra/fly_previews.py`.
- **If kept previews lag behind changes to `main`'s settings** — compare `main`'s `infra/` with what the last build used as well, or have a change to `infra/fly/` release every slot.
- **If the owner wants every push rebuilt again** — drop the two steps from `slots` and the `kept` test from `deploy`'s condition. `same-build` and `serves` can stay unused.

## Links

- [Decision 0045](0045-a-maintainer-s-pull-request-gets-a-preview-at-one-of-ten-fixed-addresses-with-a-database-forked-from-a-nightly-copy-of-the-live-one.md) — what a preview is, and the four jobs this changes
- [Decision 0046](archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md) — the approval rule, which a `review` or `ask` plan keeps away from `slots`
- [`../../plans/pull-request-previews.md`](../../plans/pull-request-previews.md) — how the previews were built
