# Plan — Faster backend tests in CI: run them on every core, and quiet the database's log

**Status:** Active.

## Goal

CI's Backend job spends about 22 minutes in pytest. This plan brings that under ten by running the tests on every core of the runner, and takes the tests' expected database errors out of the job's log, where they cost a reader of either kind their time.

## Prerequisites

- None. The owner approved the plan's approach on 2026-12-20, before it was written down.

## What was measured

From the log of one Backend job on 2026-12-20 (run 50686288196): pytest took 21.8 minutes for 9,995 tests, on one process.

| Folder or file | Minutes |
|---|---|
| `tests/findings` | 5.3 |
| `tests/infra` | 4.1 |
| `tests/moderation` | 2.3 |
| `tests/terrain` | 2.0 |
| `tests/activity` | 1.3 |
| `tests/test_security.py` | 0.8 |
| the rest | 6.0 |

The slowest file is `tests/findings/test_leaks.py` at 166 seconds. No other passes a minute.

On the laptop, `tests/moderation` and `tests/activity` together took 120 seconds on one process and 42 on four, with every test passing.

The job's "Stop containers" step prints the database's log: 606 of the job's 1,475 lines. It held 155 errors, each with its statement and detail, and each is a refusal a test provoked: a constraint, a statement timeout or a lock timeout.

## What was looked at and set aside

- **Choosing tests from the architecture documents.** `fieldclub.main` reaches 148 of the application's 200 modules, so a change to almost any of them would still choose almost every test.
- **The frontend job.** It ran Vitest, the type check, the linter, the build and every browser test in turn, and the browser tests took 22 of its 25 minutes on one runner. They are dealt out to four runners since 2026-12-21, outside this plan, and [the testing doc](../architecture/testing.md) says how.

## Where things stand (2026-12-21)

- WS1: on `main`, as pull request 140. Its three runs in CI took the pytest step from about 18 minutes to 9 min 43 s, 6 min 39 s and 7 min 38 s, and passed the same tests. Every exit criterion is met.
- WS2: on `main`, in the same pull request. Its second run printed no `ERROR` line where `main` printed 155.
- WS3 and WS4: not started. WS1's numbers are in, and whether either is still worth building is not decided.

## Workstreams

### WS1 — Run the tests on every core

**Status:** On `main` since 2026-12-21, as pull request 140. On the laptop, on four processes, the whole suite took about seven minutes. Its three exit criteria are met.

The build added two things the plan didn't name. A `--dist` given on the command line that would split the leak tests' group is refused. And a worker hands the documents it read outside any test to the process that started it, since a worker's own exit status reaches nobody. The scheduling script's tests also moved to a clock of their own, after one failed on a busy machine.

`pytest-xdist` joins the backend's `dev` group, and the Backend job runs `uv run pytest -n auto --dist loadgroup`. `uv run pytest` alone stays one process, as now.

Each process already has a database and a runtime folder of its own: `tests/conftest.py` names the database after its process, and retries `CREATE DATABASE` when another session is copying the template. One thing is shared by a session and must not be split. `tests/test_routes.py::test_every_leak_test_includes_a_line_finding` reads what each leak test recorded in the same process (`tests/leak_record.py`), and runs last. So the leak tests and that test go to one process, as an `xdist_group` given during collection from the `ROUTES` table the test already reads. A new leak test then joins the group without a second list to keep.

Anything else that turns out to share state between processes is fixed where it shares it, not by pinning more tests to one process.

**Deliverables:**

- `pytest-xdist` in `backend/pyproject.toml` and `uv.lock`
- the group for the leak tests in `tests/conftest.py`, with a test that a leak test and the last test carry it
- the Backend job's pytest step in `.github/workflows/ci.yml`
- `docs/architecture/layout-and-conventions.md` and `CLAUDE.md` say how to run the tests on several processes

**Exit criteria:**

- [x] The Backend job's pytest step takes under ten minutes on a pull request. Met on 2026-12-21: 9 min 43 s on pull request 140, on the runner's four cores, against 17 min 52 s for one process on `main` the day before. The second run took 6 min 39 s, so the time moves by minutes from one runner to the next.
- [x] It passes as many tests as the one-process run of the same commit. Met on 2026-12-21: 10,078 passed on pull request 140, which is the 10,075 that passed in one process on `main` and the three tests the change adds.
- [x] Three runs in a row of the job pass, on `main` or a pull request. Met on 2026-12-21, on three runs of pull request 140.

### WS2 — Quiet the database's log

**Status:** On `main` since 2026-12-21, in the same pull request as WS1. Its exit criterion is met.

The test session sets `log_min_messages` to `fatal` on the database it creates. A refusal the tests provoke is then not logged, and a crash still is. The setting belongs to the test database alone, so the development database on the same server logs as before, and CI and the laptop get the same quiet from one line.

A failing test still shows its error: pytest prints the exception the driver raised, with the statement.

**Deliverables:**

- the setting, where `tests/conftest.py` creates the database, with a test that reads it back

**Exit criteria:**

- [x] The "Stop containers" step of a Backend job prints no `ERROR` line. Met on 2026-12-21, on the second run of pull request 140: no `ERROR` line and 108 lines in all, where `main` printed 155 and 606. The first run printed one, from a scratch database of `test_db.py`, which then took the setting too.

### WS3 — The slowest file

**Status:** Waits on WS1. Its numbers say whether this is worth doing.

On several processes the run can be no shorter than its longest group. If the leak tests' group is what holds the job over its target, look at what `tests/findings/test_leaks.py` builds again for each test and could build once.

**Exit criteria:**

- [ ] Either the leak tests' group takes under four minutes in CI, or this workstream is dropped with the number that made it unnecessary.

### WS4 — Run the scripts' tests only when a script changes

**Status:** Waits on WS1. Its numbers say whether this is worth doing.

The tests in `tests/infra` took 4.1 minutes, and all but four of its files import nothing from the application. A second answer from `infra/ci_changes.py` could skip them on a pull request that touches no script, workflow or test of theirs. A push to `main` would still run everything, as it does for the documents-only answer.

On four processes those tests are about a minute of the job, and a gate is one more way for a failing test to go unrun. So this is built only if WS1 leaves them worth more than that.

**Exit criteria:**

- [ ] Either the gate is on `main` with its tests, or this workstream is dropped with the number that made it unnecessary.

## Phase exit criteria

When all of these are true, this plan closes:

- [x] WS1 and WS2 are on `main` and their exit criteria met. Met on 2026-12-21, when pull request 140 landed.
- [ ] WS3 and WS4 are each built or dropped.

## References

- `architecture/layout-and-conventions.md` — where the tests and the checks are described
- `.github/workflows/ci.yml` — the Backend job
