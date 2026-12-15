# Decision 0053 — A change to documents alone skips the slow suites, and the tests that read documents run with the docs

**Status:** Accepted (2026-12-15).

**Current architecture:** [Testing, "CI"](../testing.md#ci).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of CI on pushes and pull requests, facing about 24 minutes of waiting and 45 minutes of runner time for each push to a pull request that changed only documents, we chose to skip the Backend, Frontend and End to end jobs on a pull request into `main` when `main`'s copy of a script was certain every changed file was a document, and to move every test that read a document into `backend/tests/docs/`, which the Docs job ran on every change, to achieve fast documents-only pull requests that could still not hide a broken test, accepting a guard in the backend's tests that fails any other test that opens a document.

## Context

On 2026-12-15 two pull requests that changed only documents, 37 and 68, were waiting to land, and each push to them ran CI's three slow jobs. On pull request 87's run that day, Frontend took 24 minutes, Backend 16 and End to end 5. The jobs ran side by side, so that was about 24 minutes of waiting and 45 of runner time. On the same run Deployment code took 1 minute, and Docs, which ran the docs linter and the docs site's check, under one. The owner asked for a pull request or push that changed only documents to skip the three slow jobs and still run Docs and Deployment code.

Some tests read the repository's documents. `backend/tests/test_vocab.py` read the colour tokens in `docs/UI.md` to check that a record's colours stood apart from the interface's. `backend/tests/docs/test_build_book.py` read the real docs tree. So a change to a document could break a test, and a skip that hid that break would leave `main` red for the next code change to find.

CI's first job, `gate`, decided from the event alone whether the other jobs ran at all, so that an agent's pull request waited for the owner's approval ([Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md)). It checked nothing out and held no permission. Its jobs could be re-run because it read nothing a re-run could change. The fix run's agent could change any file but those whose names started with a dot, such as `.github/`, the files that steer an agent, such as `CLAUDE.md`, and other issues' handoffs. A script under `infra/` was within its reach.

`infra/preview_pr.py` already had an `is_document`, for a different question: whether a change could alter the image a preview served. It counted all of `.github/` and `docs/` as documents.

## Decision

1. A document was a `.md` file under `docs/` or directly at the top of the repository. Every other file was code, Markdown elsewhere included, and so were `docs/nav.toml`, the JSON worklists, `curve-vectors.json`, the docs scripts and `book.toml`. A name with a control character, or an empty, `.` or `..` part, was code too.
2. A new script, `infra/ci_changes.py`, decided. It asked GitHub once to compare the two commits the event named, counted a renamed file under both its names, and wrote `only_documents=yes` only when it was certain every name was a document. Any doubt was a no: a variable missing or of the wrong shape, `gh` failing, an answer it couldn't read, an empty list, or 300 files or more, the most the comparison listed. It always exited 0 and never printed a file name.
3. Only a pull request or review whose base was `main` ran the script. `gate` checked out `main`'s copy alone, at the base's commit, without credentials, and set a second output, `only_documents`, from it, `no` when the steps were skipped or wrote nothing. A push never skipped and checked nothing out. A base without the script answered no. The checkout had one minute and the script 90 seconds, a hang of either answered no, and the gate's limit rose from 2 minutes to 4. Backend, Frontend and End to end ran unless that output was `yes`, so an empty or odd value ran them. Docs and Deployment code ran as before.
4. Every test that read a document lived in `backend/tests/docs/`, and the Docs job ran that folder on every change, with no database. The `docs/UI.md` tests moved there from `test_vocab.py` unchanged.
5. An audit hook in the backend's tests failed any test outside `tests/docs/` that opened a document, and any module whose import did, and the run for a read outside any test. It used `ci_changes.py`'s own `is_document`, so the gate and the guard kept one rule.
6. A check in `tests/docs/` held the interface to the rule: no file of it named a path to a document outside `frontend/`. The image needed none, since `.dockerignore` left `docs/` out, a change to the Dockerfile was itself code, and the Deployment code job built and started the image on every change.

## Alternatives considered

- **Path filters on the workflow (`paths-ignore`)** — rejected because they skip the whole workflow, so the Docs job would not have run on the very changes it checks.
- **A list of the Markdown files tests read, kept by hand** — rejected because it would rot. A new test that read a document would pass on every code change and break unseen on the first change to that document, and nothing would say the list was short.
- **The pull request's own copy of the script** — rejected because a pull request could then decide how it was itself classified. The agent's push was refused only for `.github/`, dot names, steering files and other handoffs, so an agent's pull request could have edited `infra/ci_changes.py` to call itself documents and skip the suites.
- **Skipping on pull requests and running everything on `main` afterwards as the backstop** — rejected because it would have found a break only after it landed, when `main` was already red, and it would have cost `main` the same 45 minutes of runner time the change saved.
- **Skipping on a push to `main` too, comparing it with the push before** — rejected because a code commit whose run was cancelled or failed, followed by a push of documents alone, would have left `main` green with the code never tested. The pull request had already had the fast path.
- **Running the base's copy for a pull request into any branch** — rejected because a `claude/` base was a branch the agent could push `infra/ci_changes.py` to, so code nobody had read would have run in `gate` and could have chosen to skip the suites.
- **Sharing `preview_pr.py`'s `is_document`** — rejected because it answered what changes the served image, so it counted `.github/` and all of `docs/` as documents. A workflow or a worklist change would then have skipped the suites that test it.

## Consequences

- A push to a pull request into `main` that changed only documents ran Docs and Deployment code, which had taken under a minute and 1 minute on pull request 87's run, in place of about 24 minutes of waiting and 45 of runner time. Docs grew by the backend's sync and `tests/docs`.
- The skipped jobs reported as passed, as the gate's other skips did, so the rule against making CI's jobs required checks still held.
- `gate` now ran a step, held `contents: read`, and made one call to GitHub. It still gave a re-run the same answer: the two commits came from the event, and a comparison of two fixed commits by `main`'s script at a fixed commit didn't change. `main`'s copy protected only against a change to the script in a pull request into `main`: anyone who could edit `.github/` on their branch could always change `ci.yml` itself.
- A test that read a document had to live in `tests/docs/`, and the guard said so by name when one didn't. The guard couldn't see a file a subprocess opened, a link to a document whose own name didn't end `.md`, a path given to `os.open` with `dir_fd`, or a listing or stat of documents that opened none, so a test could still escape it those ways.
- A change to `infra/ci_changes.py` took effect only once it was on `main`, as `preview.yml`'s scripts did.
- A push to `main` of documents alone still ran everything.
- The Docs job now synced the backend's environment, which made it slower than before, and its time limit rose from 5 minutes to 10.

## Walk-back options

- **If a documents-only change is seen to break `main`** — find the reader the guard missed, most likely through a subprocess, and move it under `tests/docs/`. To stop skipping at once, make the three jobs' condition `needs.gate.outputs.run == 'yes'` again.
- **If the comparison proves unreliable** — the script already answers no on any doubt. Removing the checkout and the step from `gate`, and the second clause from the three jobs, restores the gate as it was.

## Links

- [Decision 0050](0050-a-fix-run-s-pull-request-is-opened-by-the-machine-account-and-ci-on-it-waits-for-the-owner-s-approval.md) — the gate this extends
- [Decision 0046](archive/0046-a-preview-of-an-agent-s-branch-that-someone-other-than-a-maintainer-opened-needs-a-maintainer-s-approval-naming-its-head.md) — the previews' rule, whose `is_document` answers another question
