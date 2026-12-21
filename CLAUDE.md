# OpenAntiquity

A collaborative map for finding and checking archaeological earthworks in UK LIDAR data.

Read these before changing code:

- `docs/architecture/README.md` maps each area to its reference doc and the decisions behind it.
- `docs/architecture/layout-and-conventions.md` gives the file layout and the conventions every module follows. The tables are in `data-model.md` beside it, the routes in `api.md` and the confidence rules in `confidence.md`.
- `docs/DESIGN.md` says what the product does and why.
- `docs/UI.md` fixes the interface rules and design tokens.
- `docs/sources/` catalogues every external source with its licence and attribution. Start at `docs/sources/README.md`.

## Commands

Database, from the repo root:

```
docker compose -f infra/docker-compose.yml up -d db     # PostGIS on localhost:54329
```

Backend, from `backend/`:

```
uv sync
uv run pytest                     # each session creates and drops its own database
uv run pytest -n 4                # the same on four processes
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run fieldclub-api              # serves on :8000, or on FIELDCLUB_PORT
uv run fieldclub-ingest list
```

Frontend, from `frontend/`:

```
pnpm install
pnpm dev                          # :5173, proxies /api and /tiles to :8000, or to FIELDCLUB_API_URL
pnpm test && pnpm typecheck && pnpm lint
pnpm build
pnpm gen:api                      # regenerate API types from the backend's OpenAPI schema
pnpm e2e
```

## Rules

- Write the test first. Backend tests run against real PostGIS, never a mock database.
- New functionality, and the other changes listed under "Plan before code" below, get a plan PR before a code PR.
- Run `/simplify` before committing a change, and `/code-review` before opening a PR. Fix the fragility they raise rather than noting it. A change that touches no code needs neither.
- Routers stay thin. Logic lives in `services/` and is tested without HTTP where it can be.
- Keep to the file layout in `docs/architecture/layout-and-conventions.md`. A new top-level module needs a line there.
- Every external dataset needs a `sources` row with licence and attribution before any of its data is stored or shown.
- Be polite to upstream services. Cache what you fetch, limit concurrency, send the project `User-Agent`, and never loop over a public API without a delay and a cap.
- Tests must not depend on live third-party services. Record a small fixture and replay it. Live checks carry the `live` pytest marker and are off by default.
- UI copy and docs use British English. Docs follow `docs/prose-style.md`.
- Runtime data (tile cache, uploads) goes under `var/`, which is ignored by git.
- Never commit secrets. Settings come from `FIELDCLUB_*` environment variables. `backend/.env.example` documents them.

## Project docs discipline

This project uses the docs discipline from
<https://robtaylor.github.io/claude-project-discipline/>. Five kinds of
document, each with a clear home and a clear lifecycle:

| Kind | Lives in | Lifetime | Answers |
|---|---|---|---|
| **Architecture reference** | `docs/architecture/<area>.md` | Living; edited in place as the code moves | *What* does the code do now? |
| **Decision** | `docs/architecture/decisions/NNNN-*.md` | Forever; immutable; superseded ones move to `archive/` | *Why* did we choose this? |
| **Spike** | `docs/architecture/decisions/spikes/<topic>.md` | Forever, marked Resolved | *Did this idea work?* |
| **Plan** | `docs/plans/<topic>.md` | Updated as work lands; finished ones move to `plans/archive/` | *What's next, in what order?* |
| **Handoff** | `docs/handoffs/<topic>-handoff.md` | Ephemeral; folded into the others, then deleted | *What's in flight right now?* |

The load-bearing rule: **information has exactly one home, and the
handoff is the only doc that gets deleted.** Everything that survives a
session migrates from the handoff into an area doc / decision / spike /
plan / `CHANGELOG.md` *before* the handoff file is removed.

Start at `docs/architecture/README.md`: it maps each area to its
reference doc and the decisions behind it.

### Where things go

| If you're about to write… | It belongs in… |
|---|---|
| "X does Y" (present tense, true today) | The area doc in `docs/architecture/` |
| "We chose X over Y because Z" | A new decision record (past tense) |
| "X is decided but not built yet" | The area doc's `## Implementation status`, plus a plan or issue |
| "What needs to happen next, in what order, with exit criteria" | The relevant plan doc |
| "I want to validate `<assumption>` before accepting Decision NNNN" | A new spike, time-boxed |
| "Here's what's in flight on thread T and what the next session should pick up" | `docs/handoffs/<t>-handoff.md` |
| "Here's what shipped in this version" | `CHANGELOG.md` `[Unreleased]`, led by "What this means for you" |

### Decisions are immutable

A decision record is written in past tense, as the state at decision
time, and its body is never edited after acceptance. Only the
`**Status:**` line and the `**Current architecture:**` forward-link
change. When the code moves, edit the area doc. When a decision changes,
write a new record that supersedes it and archive the old one. Don't add
dated `## Amendment` blocks.

Status is a claim about the code: verify it against the implementation
before setting it.

### Plan before code

These changes get a plan PR before a code PR: new functionality or architecture changes, new dependencies, API or stable-contract changes, and changes that touch more than one subsystem. Bug fixes, and refactors contained in one module, go straight to a code PR. When a task meets that bar:

- Write the plan, plus a Proposed decision record if it makes a choice, then stop and ask the user to approve it before writing implementation code. For a small feature the plan may be no more than an entry under `## Implementation status` in its area doc.
- The plan's author and its reviewers each ask whether the design is the simplest that meets the need.
- A spike to answer an open question is fine before approval. Its results go in the plan PR; its code goes beside the spike doc or on a branch, never in the source directories.
- Keep the plan PR and the code PR separate. The code PR links the plan and records in it where the implementation departed from it.
- Land the plan PR once it is approved, before its code PR opens. Don't keep a plan on a draft PR while its work lands.

A sub-agent whose task meets the bar stops after the plan commit and reports to its session. The issue agent opens the plan PR and stops there, as [Decision 0061](docs/architecture/decisions/0061-the-fix-run-s-session-has-a-session-s-tools-and-skills-and-a-feature-starts-with-a-plan-pr.md) says. [Decision 0060](docs/architecture/decisions/0060-new-functionality-gets-a-plan-pr-before-a-code-pr-for-sessions-and-agents-alike.md) has the reasons.

### Plans stay true

A plan's status lines are claims, as a decision's status is. When work
lands, or something a plan tracks changes, update the plan in the same
change:

- the workstream's `**Status:**`. Mark each exit criterion the change
  meets as met, with the date and how it was seen, and tick each phase
  box it meets;
- the plan's top `**Status:**` line and its "Where things stand". They
  summarise the workstreams and must agree with them. Set the date in
  that heading to the day you change the section;
- every other plan that says how far the same work has got, or waits on
  it. Search `docs/plans/` for the workstream, the pull request's number
  and the thing itself before calling the work done.

Some things can only be seen once a change is live, such as a deploy.
They go into the plan as soon as they are seen.

A plan that depends on another plan's work links to that workstream and
says what it waits for. Each sentence that also says how far the other
has got is one more place to update, so write few of them.

When every phase exit criterion is met, set the plan Implemented and
archive it. If the plan has to wait for something more, that is an exit
criterion: add it.

### Tooling

`docs/scripts/doctool.py` (stdlib only, run with `uv run`):

- `uv run docs/scripts/doctool.py lint` checks links, the decision index,
  archive placement, forward-links, spike/plan statuses, and handoff
  count. Run it before committing doc changes.
- `uv run docs/scripts/doctool.py archive <file.md>` moves a finished plan
  or superseded decision to `archive/` and repoints every reference to it
  (and the moved file's own links). Never move these files by hand.
- `uv run docs/scripts/doctool.py renumber <file.md>` gives a decision
  record that hasn't landed the next free number, when another branch has
  landed its number first. It moves the file, its index row and every
  link to it, and leaves the words "Decision NNNN" in prose for you.
- `uv run docs/scripts/doctool.py new decision "<title>"` creates the next
  numbered record and its index row. Also `new spike|plan|handoff|area`.
- `uv run docs/scripts/build-book.py --check` checks that `docs/nav.toml`,
  the docs site's sidebar, places every page once, and that no page holds
  raw HTML outside code. A new page outside the directories it lists needs
  an entry there.

### Smell tests

If you notice these, the discipline has been broken. Fix it before
proceeding:

- **More live handoffs than ~2× the people actively working** → too many
  threads in flight. Resolve, consolidate, or drop some; don't open more.
- **A decision record describes what the code does today** → that's the
  area doc's job. Move the present-tense claim there.
- **A decision record contains "first do X, then do Y"** → that's a plan.
- **A handoff contains "we chose X over Y because Z"** → that's a
  decision. Write the record.
- **A plan says Implemented but sits in `docs/plans/`** → archive it.
- **A plan hasn't been updated in months but the work has evolved** →
  update it in place; past states live in `git log`.
- **A plan's top status line or "Where things stand" disagrees with one
  of its own workstreams, or an entry under "Where things stand" is dated
  later than its heading** → the summary is stale. Correct it from the
  workstreams and date it.
- **A workstream's status says an exit criterion is met, and the
  criterion or its phase box still reads as open** → mark it, with the
  date.
- **Two plans disagree about the same piece of work** → one is stale.
  Correct it from the plan whose workstream did the work, and link to
  that plan.
- **A plan waits on something that has already happened** → say what
  happened, and move the plan on.
- **Every phase exit criterion is met but the plan is still Active** →
  archive it, or add the criterion it is waiting on.

### Handoff write/read protocol

Keep **one handoff per active thread of work**, not one globally.

**At session end (work in progress, partial state):**

1. **Decision sweep first.** Before writing the handoff, scan this
   session's diffs and discussion for any architectural decision not yet
   recorded. Write the record *now*, while the rationale is fresh. If it
   changes an existing decision, write a superseding record. Then check
   that the area docs describe what the code now does, and that each
   plan the session's work touched says what is now true.
2. **Then write the handoff** at `docs/handoffs/<topic>-handoff.md`
   using `docs/handoffs/_template.md`: goal, next-up,
   done-this-session, open follow-ups, critical context, verification
   command. Skip it if the session ended at a clean stopping point.

**At session start (resuming work):** read the handoff for the thread
you're resuming. Run its verification command first to confirm the
claimed state matches reality, then proceed with its next-up item.

**At resolution:** migrate every load-bearing piece of the handoff into
its proper home, then `git rm docs/handoffs/<topic>-handoff.md` in the
same commit as the migration. Commit message:
`docs: resolve <topic> handoff — fold into <where-it-went>`.

The migration table is in `docs/handoff-discipline.md`.

### Override for skill toolkit defaults

Various Claude Code skill toolkits (`create_handoff`, `resume_handoff`,
etc.) default to YAML format under `thoughts/shared/handoffs/` with
database indexing. **That doesn't apply here.** Override:

- Format: markdown.
- Location: `docs/handoffs/<topic>-handoff.md`.
- No database indexing.

The skill activation is informational; this project's convention takes
precedence.

### When NOT to write a handoff

- Session ended at a clean stopping point (everything merged, decisions
  recorded, area docs current, nothing surprising left over).
- Work was a single small commit with no follow-ups.
- The plan doc already captures what's next at sufficient detail.

### When NOT to write a decision

- Mechanical changes (renames, typo fixes, dependency bumps).
- Choices the code itself makes self-evident.
- Things adequately captured by a commit message.

Test: *if someone asked "why is it like this?" six months from now,
would the answer be in the code, the commit, or a decision record?* Only
write the record if the answer is "a decision record".

### Writing docs

Prose in the docs follows `docs/prose-style.md`: direct voice, no
AI-marker words, no mid-sentence interjections, and present-tense claims
that track the code. Read it before writing or editing a doc.
