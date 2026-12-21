# Handoff — Atlas of known Roman roads (WS2 built, the rest of the plan open)

**Created:** 2026-12-21
**Working tree:** clean
**Branch:** agent-fix

## Goal & next-up

**Goal of this session:** build [the plan](../plans/atlas-of-known-roman-roads.md) for issue 30.

**Next session should pick up:** simplify and review what is on the branch (`git diff origin/main...HEAD`), then WS3 (road tiles and `/meta`), then WS4, WS5 and WS6 of the plan. WS1, the name spike, still needs the cached export, which was not here.

**Verification command:**

```sh
cd backend && uv run pytest tests/roads tests/test_db.py tests/ingest -q && uv run ruff check . && uv run pyright
# Expect: all pass
```

## Done this session

| Commit | Subject | Notes |
|---|---|---|
| see `git log origin/main..HEAD` | Test, then `Road` and `RoadSegment` models, `services/roads.py`, runner hook | WS2 |
| see `git log origin/main..HEAD` | Data model rows and plan WS2 status | docs |

## Open follow-ups (priority-ordered)

### 1. Simplify and code review (small)

Neither ran, for lack of time. Run both on the branch diff.

### 2. WS3 to WS6 (large)

As the plan says. Frontend work wants `pnpm e2e`, which can't run in the build environment.

### 3. WS1 spike (small)

Count the names in the real export and settle normalisation.

## Critical context

- The full backend suite passed except `tests/infra/test_agent_probe.py::test_main_refuses_here_without_reading_anything`, which probes the run environment and has nothing to do with roads.
- Roads are rebuilt only for keys in `services.roads.ROAD_SOURCE_KEYS`.

## References

- [`atlas-of-known-roman-roads`](../plans/atlas-of-known-roman-roads.md) — plan and workstream state

## Migration note

- Fold the open follow-ups into the plan's workstream statuses, then `git rm` this file.
