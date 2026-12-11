---
name: work-ledger
description: Check and update the Git-backed work ledger (company > pillar > project > task, plus a document library and capped daily Desk). Use at session start ("what's open", "what's due"), at end of a session that changed state ("log today", "update the ledger", "wrap up"), whenever new work starts or finishes, when a KPI is read, when verifying uncertain facts ("verify"), or to find current budgets, plans, and strategy docs.
---

# Work Ledger

Your ledger folder holds the **state** of all work: `company > pillar > project > task`, plus a
document pointer index (`_library.yaml`) per company. Memory files hold durable **knowledge**; the
ledger links to them rather than copying them.

Tool: `work-ledger <cmd>` (or `python3 -m work_ledger.ledger --root <path> <cmd>`):
- `brief [company|keywords] [--all]` — overdue + next 2 days (max 10 lines)
- `show <ref|keywords>` — open tasks, KPI, and result for matching projects
- `check` — validate schema, dates, stale items, and duplicate current docs
- `find <text>` — search ids, titles, and tasks
- `verify [N]` — ranked queue of items flagged `verify: true`
- `docs [company] [type]` — current pointers from `<company>/_library.yaml`
- `desk [--all]` — capped daily action list (`send / review / decide / reply`)
- `inbox` — captured asks in `inbox/pending.yaml` waiting to be filed
- `render` — regenerate `BOARD.md`
- `log <ref...> -m "<msg>"` — stamp `updated:`, append `log/YYYY-MM-DD.md`, render `BOARD.md`, git commit

## Pick the mode

| Trigger | Mode |
|---|---|
| Session start, "what's open/due" | **Brief** |
| New work requested or discovered | **File** |
| Work progressed, finished, KPI read, end of day | **Record** |
| "verify", items flagged `verify: true` | **Verify** |
| "where is the budget / targets / strategy deck" | **Docs** |
| "review inbox", "what did I ask people" | **Inbox** |

### Brief
- Session start: run `brief` (company inferred from `cwd` via `ledger.yaml`). Surface only OVERDUE items and items directly related to the current request. Never paste the entire board.
- Task start: pull 2-3 keywords from the request and run `show <keywords>`.

### File
1. Run `find <keywords>`. If an existing project covers the work, add a task to it instead of creating a duplicate project.
2. Otherwise add a project to the matching `<company>/<pillar>.yaml`. Pillars are fixed in `_company.yaml` — never invent one without approval.
3. Required on creation: `id`, `title`, `status`, `owner`, `started`, `next_check` or `deadline`, `measure.kpi` (or `kpi: null` + `verify: true`), `updated`.
4. Durable facts or gotchas belong in memory/docs, not the ledger.

### Record (end of day / after a change)
1. Update statuses, task `done:` dates, numeric `result`, `next_check`, and `measure` fields. Never delete a project or task — close it (`done`, `dropped` with why in `result`, or task `dropped: true` with a `note`).
2. Run `work-ledger log <company>/<pillar>/<id> -m "<what changed, with numbers>"`.
3. Run `work-ledger check` and fix every `ERROR`.

### Verify (ask, never guess)
Anything inferred, contradictory, or unknown gets `verify: true` and is asked rather than assumed:
1. Run `work-ledger verify 8` (open work first).
2. Present a short table: plain-language item, what the notes currently say, and the source link. Ask up to 4 concrete multiple-choice questions.
3. Apply answers, remove `verify: true`, and `log` the verification.

### Docs
`work-ledger docs <company> [type]` lists current document pointers (`budget`, `targets`, `forecast`, `plan`, `strategy`, `research`, `reference`). When a doc is replaced, mark the old entry `status: superseded` and link `supersedes: <old-id>` on the new one. Never copy decks or spreadsheets into the ledger.

### Inbox
`work-ledger inbox` lists asks in `inbox/pending.yaml`. Present them numbered and grouped by company with owner, ask, due date, and proposed `file_to`. Accept shorthand (`ok 1 3`, `drop 2`, `2 due thu`), file approved tasks with a `due:` or `check:` date, and update `state`.

## Rules
- Owner, date, status, and result come from evidence or the user. If unsure: set `verify: true` and ask.
- Customer-visible changes stay `awaiting-approval` until explicitly approved.
- No credentials in YAML. ISO dates (`YYYY-MM-DD`). Numbers with units.
