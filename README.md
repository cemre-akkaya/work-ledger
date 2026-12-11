# work-ledger

AI coding agents are great at doing work inside a session and terrible at remembering the *state* of your work across 20 projects, 3 teams, and 6 weeks. Task trackers drift because nobody updates them; memory markdown files drift because facts and open tasks get mixed into one soup.

`work-ledger` separates **state** from **knowledge** with a Git-backed YAML hierarchy, a capped daily Desk, a Claude Code skill, and an honest agent health checker.

## Try it in 60 seconds (no credentials required)

```bash
pip install -e ".[dev]"

# Validate the example multi-company workspace
work-ledger --root examples/workspace check

# Show what is overdue or due in the next 7 days
work-ledger --root examples/workspace brief all --all

# Inspect the lead's daily Desk (capped at 8 items, due first)
work-ledger --root examples/workspace desk

# Render a clean Markdown board (BOARD.md) from the YAML files
work-ledger --root examples/workspace render
```

## Structure: nothing floats on its own

```text
company          northbound | kestrel               (<company>/_company.yaml)
  pillar         a fixed area of the business       (<company>/<pillar>.yaml)
    project      a bounded piece of work + KPI      (entry in the pillar file)
      task       one action with owner + due|check  (list inside the project)
```

Five structural rules enforced by `work-ledger check`:

1. **No orphan tasks or invented pillars.** A task lives inside a project; a project lives inside a fixed pillar declared in `_company.yaml`.
2. **Nothing open is undated.** Tasks with a real deadline take `due: YYYY-MM-DD`; tasks without one take `check: YYYY-MM-DD` (the next date someone must look at it).
3. **Verify, don't guess.** Anything inferred or contradictory gets `verify: true` and enters the `work-ledger verify` queue (ranked active work first) instead of being silently treated as truth.
4. **Comment-preserving updates.** `work-ledger log <ref> -m "..."` stamps `updated:` by editing text in place rather than round-tripping YAML, so human comments survive every commit.
5. **The Desk caps attention.** `desk.yaml` holds only four item types (`send`, `review`, `decide`, `reply`) and shows at most 8 open items at a time. See [`SYSTEM.md`](SYSTEM.md) for the full 3-lane operating rhythm (Team / Agent / Lead).

## Honest agent health (`work-ledger-health`)

Scheduled workflows fail silently far more often than they exit non-zero. `work_ledger/health.py` checks GitHub Actions workflows, Claude Code scheduled tasks, local log directories, macOS `launchd` agents, and HTTP endpoints from a single `agents.yaml` register:

- **Green is not enough:** a run still fails if it is late (`max_age_hours`) or if its log matches any configured `bad:` regex (stripping CI echoed script lines so patterns in source don't self-trigger).
- **Uncheckable is `UNKNOWN`, never `OK`.**

## Claude Code skill

Copy [`skill/`](skill/SKILL.md) into `~/.claude/skills/work-ledger/` to give Claude Code five explicit modes (`Brief`, `File`, `Record`, `Verify`, `Docs`, `Inbox`) over your ledger repo.

## Non-goals

- **Not a Jira/Linear replacement for a 50-person org.** Built for an executive or small leadership team running a portfolio of projects alongside AI agents.
- **No built-in Slack, Gmail, or Notion connector.** Keep your notification wiring in thin scheduled jobs that read/write `desk.yaml` and `inbox/pending.yaml`.
- **No database server.** Plain YAML + `git log -p` is the audit trail.

MIT License.
