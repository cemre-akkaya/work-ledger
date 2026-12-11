#!/usr/bin/env python3
"""Work ledger: one place for every company > pillar > project > task.

Commands
  check            validate files, list errors and stale items (exit 1 on errors)
  brief [company|keywords] [--all]
                   overdue + next 2 days, max 10 lines; company guessed from cwd
  show REF|keywords
                   one project: status, KPI, result, open tasks
  render           rewrite BOARD.md from the YAML files
  find TEXT        search ids, titles and tasks
  verify [N]       the N most important items flagged `verify: true` (default 12)
  docs [company] [type]
                   current documents from <company>/_library.yaml
  log REF... -m MSG
                   append MSG to log/YYYY-MM-DD.md, stamp `updated:` on each REF
                   (REF = company/pillar/project-id), re-render, git commit
  inbox            asks captured from chat/email waiting for review (inbox/pending.yaml)
  desk [--all]     what needs the lead (desk.yaml): open items, due first, max 8

Tasks: `due` is a real deadline. A task with no deadline gets `check` instead — the date
someone must look at it again, so nothing open sits undated.
"""

from __future__ import annotations

import datetime as dt
import os
import pathlib
import re
import subprocess
import sys
from typing import Any

import yaml

STATUSES = [
    "idea",
    "planned",
    "active",
    "blocked",
    "awaiting-approval",
    "measuring",
    "parked",
    "done",
    "dropped",
]
OPEN = {"planned", "active", "blocked", "awaiting-approval", "measuring"}
CLOSED = {"done", "dropped"}
VERIFY_RANK = {
    "active": 0,
    "measuring": 0,
    "awaiting-approval": 1,
    "blocked": 1,
    "planned": 2,
    "parked": 3,
    "done": 4,
    "idea": 5,
    "dropped": 6,
}


def resolve_root(root: pathlib.Path | str | None = None) -> pathlib.Path:
    if root is not None:
        return pathlib.Path(root).expanduser().resolve()
    env = os.environ.get("WORK_LEDGER_ROOT")
    if env:
        return pathlib.Path(env).expanduser().resolve()
    return pathlib.Path.cwd().resolve()


def load_config(root: pathlib.Path) -> dict[str, Any]:
    """Load ledger.yaml if present, or infer companies from subdirs containing _company.yaml."""
    cfg_path = root / "ledger.yaml"
    if cfg_path.exists():
        cfg = yaml.safe_load(cfg_path.read_text()) or {}
    else:
        cfg = {}
    if not cfg.get("companies"):
        cfg["companies"] = sorted(
            p.name
            for p in root.iterdir()
            if p.is_dir() and not p.name.startswith(".") and (p / "_company.yaml").exists()
        )
    cfg.setdefault("stale_days", 14)
    cfg.setdefault("desk_limit", 8)
    cfg.setdefault("cwd_hints", {})
    return cfg


def as_date(value: Any) -> dt.date | None:
    if value in (None, "", "tbd"):
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value))


def load(root: pathlib.Path, cfg: dict[str, Any] | None = None) -> dict[str, tuple[dict, list[dict]]]:
    """Return {company: (company_doc, [pillar_doc, ...])}."""
    cfg = cfg or load_config(root)
    data: dict[str, tuple[dict, list[dict]]] = {}
    for company in cfg["companies"]:
        folder = root / company
        meta = yaml.safe_load((folder / "_company.yaml").read_text()) or {}
        pillars = []
        for path in sorted(folder.glob("*.yaml")):
            if path.name.startswith("_"):
                continue
            doc = yaml.safe_load(path.read_text()) or {}
            doc["_file"] = path
            pillars.append(doc)
        order = meta.get("pillars") or []
        pillars.sort(key=lambda p: order.index(p.get("pillar")) if p.get("pillar") in order else 99)
        data[company] = (meta, pillars)
    return data


def walk(data: dict[str, tuple[dict, list[dict]]]):
    for company, (_, pillars) in data.items():
        for pillar in pillars:
            for project in pillar.get("projects") or []:
                yield company, pillar, project


def ref(company: str, pillar: dict, project: dict) -> str:
    return f"{company}/{pillar.get('pillar')}/{project.get('id')}"


def load_library(root: pathlib.Path, company: str) -> list[dict]:
    path = root / company / "_library.yaml"
    return ((yaml.safe_load(path.read_text()) or {}).get("docs") or []) if path.exists() else []


def check(
    data: dict[str, tuple[dict, list[dict]]],
    root: pathlib.Path,
    *,
    today: dt.date | None = None,
    stale_days: int = 14,
) -> tuple[list[str], list[str]]:
    today = today or dt.date.today()
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[str] = set()

    for company, (meta, pillars) in data.items():
        listed = meta.get("pillars") or []
        for pillar in pillars:
            name = pillar.get("pillar")
            if name not in listed:
                errors.append(
                    f"{pillar['_file'].name}: pillar '{name}' not listed in {company}/_company.yaml"
                )
            if pillar["_file"].stem != name:
                errors.append(f"{pillar['_file'].name}: file name must equal pillar id '{name}'")

    for company, pillar, p in walk(data):
        r = ref(company, pillar, p)
        if r in seen:
            errors.append(f"{r}: duplicate id")
        seen.add(r)
        for field in ("id", "title", "status", "owner", "updated"):
            if not p.get(field):
                errors.append(f"{r}: missing {field}")
        status = p.get("status")
        if status not in STATUSES:
            errors.append(f"{r}: unknown status '{status}'")
        try:
            dates = {k: as_date(p.get(k)) for k in ("started", "deadline", "next_check", "updated")}
            read_on = as_date((p.get("measure") or {}).get("read_on"))
            task_dates = [
                (t, as_date(t.get("due") or t.get("check")), as_date(t.get("done")))
                for t in p.get("tasks") or []
            ]
        except ValueError as exc:
            errors.append(f"{r}: bad date ({exc})")
            continue

        if status in OPEN:
            if dates["updated"] and (today - dates["updated"]).days > stale_days:
                warnings.append(f"STALE      {r}: not updated since {dates['updated']}")
            if dates["deadline"] and dates["deadline"] < today:
                warnings.append(f"DEADLINE   {r}: deadline {dates['deadline']} passed")
            if dates["next_check"] and dates["next_check"] < today:
                warnings.append(f"CHECK-IN   {r}: check-in was due {dates['next_check']}")
            if not dates["next_check"] and not dates["deadline"]:
                warnings.append(f"NO-DATE    {r}: open with no next_check or deadline")
        if status in ("active", "measuring") and not (p.get("measure") or {}).get("kpi"):
            warnings.append(f"NO-KPI     {r}: {status} with no measure.kpi")
        if status == "measuring" and read_on and read_on < today and not p.get("result"):
            warnings.append(f"READ-DUE   {r}: KPI read was due {read_on}, no result")
        if status == "done" and not p.get("result"):
            warnings.append(f"NO-RESULT  {r}: done but result is empty")
        for task, due, done in task_dates:
            if not task.get("task"):
                errors.append(f"{r}: task without text")
            if due and not done and not task.get("dropped") and due < today and status not in CLOSED:
                kind = "due" if task.get("due") else "check-in"
                warnings.append(f"TASK-LATE  {r}: '{task.get('task')}' {kind} {due}")

    for company in data:
        docs = load_library(root, company)
        current: dict[tuple, str] = {}
        for d in docs:
            where = f"{company}/_library.yaml:{d.get('id')}"
            for field in ("id", "type", "title", "status", "location"):
                if not d.get(field):
                    errors.append(f"{where}: missing {field}")
            for r in d.get("projects") or []:
                if r not in seen:
                    errors.append(f"{where}: unknown project {r}")
            if d.get("status") == "current":
                key = (d.get("type"), str(d.get("period")), d.get("topic") or d.get("id"))
                if key in current:
                    warnings.append(f"DOC-DUP    {where}: also current: {current[key]}")
                current[key] = str(d.get("id"))
    return errors, warnings


def verify_queue(data: dict, root: pathlib.Path, limit: int = 12) -> list[tuple]:
    """Open work first, then the most recently touched: those answers change decisions."""
    items = [
        (
            VERIFY_RANK.get(p.get("status"), 9),
            -(as_date(p.get("updated")) or dt.date.min).toordinal(),
            ref(c, pl, p),
            p,
        )
        for c, pl, p in walk(data)
        if p.get("verify")
    ]
    for company in data:
        for d in load_library(root, company):
            if d.get("verify"):
                items.append((7, 0, f"{company}/_library/{d.get('id')}", d))
    items.sort(key=lambda x: x[:2])
    print(f"{len(items)} items need confirmation; top {min(limit, len(items))}:\n")
    for _, _, r, p in items[:limit]:
        print(f"{r}  [{p.get('status')}]  {p.get('title')}")
        if p.get("result"):
            print(f"    result: {str(p['result'])[:160]}")
    return items[:limit]


def guess_company(cfg: dict[str, Any], cwd: str | None = None) -> str | None:
    """Map the shell's working folder to a company, so a brief only shows that company."""
    current = (cwd or str(pathlib.Path.cwd())).lower()
    for company, hints in (cfg.get("cwd_hints") or {}).items():
        if any(str(h).lower() in current for h in hints):
            return company
    for company in cfg.get("companies") or []:
        if company.lower() in current:
            return company
    return None


def matches(company: str, pillar: dict, p: dict, focus: str | None, companies: list[str]) -> bool:
    if not focus:
        return True
    if focus in companies:
        return company == focus
    words = focus.lower().split()
    text = (ref(company, pillar, p) + " " + yaml.safe_dump(p)).lower()
    return all(w in text for w in words)


def show(data: dict, needle: str, companies: list[str]) -> int:
    """Print everything open on the projects matching NEEDLE (a ref or keywords)."""
    count = 0
    for company, pillar, p in walk(data):
        r = ref(company, pillar, p)
        if r != needle and not matches(company, pillar, p, needle, companies):
            continue
        count += 1
        m = p.get("measure") or {}
        nxt = p.get("next_check") or p.get("deadline") or "-"
        print(f"{r}  [{p.get('status')}]  owner {p.get('owner')}  next {nxt}")
        print(f"  {p.get('title')}")
        if m.get("kpi"):
            print(
                f"  KPI: {m.get('kpi')} | baseline {m.get('baseline')} "
                f"| target {m.get('target')} | read {m.get('read_on')}"
            )
        if p.get("result"):
            print(f"  Result: {p['result']}")
        for t in p.get("tasks") or []:
            if not t.get("done") and not t.get("dropped"):
                when = f"due {t['due']}" if t.get("due") else f"check {t.get('check') or '-'}"
                print(f"  - [ ] {t.get('task')} ({t.get('owner')}, {when})")
        print()
    return count


def brief(
    data: dict,
    cfg: dict[str, Any],
    focus: str | None = None,
    *,
    days: int = 2,
    limit: int = 10,
    today: dt.date | None = None,
) -> list[tuple[dt.date, str]]:
    """Overdue and next-N-days items for one company or topic, capped so it stays short."""
    today = today or dt.date.today()
    focus = focus if focus is not None else guess_company(cfg)
    horizon = today + dt.timedelta(days=days)
    companies = cfg["companies"]
    rows: list[tuple[dt.date, str]] = []

    for company, pillar, p in walk(data):
        if not matches(company, pillar, p, focus, companies) or p.get("status") not in OPEN:
            continue
        r = ref(company, pillar, p)
        for key in ("next_check", "deadline"):
            day = as_date(p.get(key))
            if day and day <= horizon:
                rows.append((day, f"{key:<10} {r}  {p.get('title')}"))
        read_on = as_date((p.get("measure") or {}).get("read_on"))
        if read_on and read_on <= horizon and not p.get("result"):
            rows.append((read_on, f"{'kpi read':<10} {r}  {(p.get('measure') or {}).get('kpi')}"))
        for t in p.get("tasks") or []:
            due = as_date(t.get("due") or t.get("check"))
            if due and due <= horizon and not t.get("done") and not t.get("dropped"):
                kind = "task" if t.get("due") else "task check"
                rows.append((due, f"{kind:<10} {r}  {t.get('task')} ({t.get('owner', '?')})"))

    rows.sort()
    print(f"Brief for {focus or 'all companies'} (overdue + next {days} days)")
    for day, line in rows[:limit]:
        flag = "OVERDUE " if day < today else "        "
        print(f"{flag}{day}  {line}")
    if len(rows) > limit:
        print(f"... {len(rows) - limit} more: work-ledger brief {focus or 'all'} --all")
    if not rows:
        print("Nothing overdue or due soon.")
    return rows


def render(data: dict, root: pathlib.Path, *, today: dt.date | None = None) -> pathlib.Path:
    today = today or dt.date.today()
    out = [
        f"# Work Ledger Board\n\nGenerated {today} by `work-ledger render`. Do not edit by hand.\n"
    ]
    for company, (meta, pillars) in data.items():
        out.append(f"\n## {meta.get('name', company)}\n\n{(meta.get('what') or '').strip()}\n")
        for pillar in pillars:
            projects = pillar.get("projects") or []
            open_n = sum(p.get("status") in OPEN for p in projects)
            out.append(
                f"\n### {pillar.get('name')} (`{company}/{pillar.get('pillar')}`) "
                f"· {open_n} open / {len(projects)}\n"
            )
            if pillar.get("goal"):
                out.append(f"Goal: {pillar['goal']}\n")
            out.append(
                "\n| Project | Status | Owner | Next | KPI | Result |\n|---|---|---|---|---|---|"
            )

            def status_key(proj: dict) -> int:
                st = proj.get("status")
                return STATUSES.index(st) if st in STATUSES else 99

            for p in sorted(projects, key=status_key):
                m = p.get("measure") or {}
                kpi = " -> ".join(
                    str(x) for x in (m.get("kpi"), m.get("baseline"), m.get("target")) if x
                )
                nxt = p.get("next_check") or p.get("deadline") or ""
                tasks = p.get("tasks") or []
                done = sum(1 for t in tasks if t.get("done"))
                suffix = f" ({done}/{len(tasks)} tasks)" if tasks else ""
                title = f"**{p.get('id')}** {p.get('title')}{suffix}"
                cells = [title, p.get("status"), p.get("owner"), nxt, kpi, p.get("result") or ""]
                out.append(
                    "| "
                    + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cells)
                    + " |"
                )
    board = root / "BOARD.md"
    board.write_text("\n".join(out) + "\n")
    print(f"wrote {board}")
    return board


def stamp(refs: list[str], root: pathlib.Path, *, today: dt.date | None = None) -> None:
    """Set `updated: TODAY` on each referenced project, editing text so YAML comments survive."""
    today = today or dt.date.today()
    for r in refs:
        company, pillar, pid = r.split("/")
        path = root / company / f"{pillar}.yaml"
        lines = path.read_text().splitlines(keepends=True)
        start = next(
            (i for i, line in enumerate(lines) if re.match(rf"\s*- id:\s*{re.escape(pid)}\s*$", line)),
            None,
        )
        if start is None:
            raise ValueError(f"unknown project {r}")
        indent = len(lines[start]) - len(lines[start].lstrip()) + 2
        for i in range(start + 1, len(lines)):
            line = lines[i]
            if re.match(r"\s*- id:", line) and len(line) - len(line.lstrip()) <= indent - 2:
                break
            if re.match(rf"\s{{{indent}}}updated:", line):
                lines[i] = f"{' ' * indent}updated: {today}\n"
                break
        path.write_text("".join(lines))


def log_entry(
    args: list[str],
    root: pathlib.Path,
    cfg: dict[str, Any],
    *,
    today: dt.date | None = None,
    commit: bool = True,
) -> pathlib.Path:
    today = today or dt.date.today()
    if "-m" not in args:
        sys.exit("usage: work-ledger log REF... -m MESSAGE")
    i = args.index("-m")
    refs, message = args[:i], " ".join(args[i + 1 :])
    if refs:
        stamp(refs, root, today=today)
    log_dir = root / "log"
    log_dir.mkdir(exist_ok=True)
    path = log_dir / f"{today}.md"
    if not path.exists():
        path.write_text(f"# {today}\n")
    with path.open("a") as fh:
        fh.write(f"\n- [{', '.join(refs) or 'general'}] {message}\n")
    render(load(root, cfg), root, today=today)
    if commit and (root / ".git").exists():
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
        subprocess.run(
            ["git", "-C", str(root), "commit", "-qm", f"log: {message[:70]}"], check=False
        )
    return path


def inbox(root: pathlib.Path) -> list[dict]:
    """Pending asks captured from chat and email, numbered for review."""
    path = root / "inbox" / "pending.yaml"
    items = (yaml.safe_load(path.read_text()) or {}).get("items") or [] if path.exists() else []
    pending = [i for i in items if i.get("state") == "pending"]
    print(f"{len(pending)} asks waiting for review")
    for i in pending:
        when = f"due {i['due']}" if i.get("due") else "no deadline"
        print(f"{str(i.get('n', '?')):>3}. {i.get('owner')}: {i.get('ask')} ({when}) -> {i.get('file_to') or '?'}")
        print(f"     {i.get('source')} {i.get('found')}: {i.get('link') or '-'}")
    return pending


def desk(root: pathlib.Path, *, show_all: bool = False, limit: int = 8) -> list[dict]:
    """The Desk: open send/review/decide/reply items, due first, capped so nothing floods."""
    items: list[dict] = []
    desk_files = []
    if (root / "desk.yaml").exists():
        desk_files.append(root / "desk.yaml")
    if (root / "desk.d").is_dir():
        desk_files.extend(sorted((root / "desk.d").glob("*.yaml")))
    for path in desk_files:
        items += (yaml.safe_load(path.read_text()) or {}).get("items") or []
    live = [i for i in items if i.get("state") == "open"]
    live.sort(key=lambda i: (str(i.get("due") or "9999"), str(i.get("id"))))
    waiting = [i for i in items if i.get("state") == "waiting"]
    shown = live if show_all else live[:limit]
    print(f"Desk: {len(live)} open, {len(waiting)} waiting")
    for i in shown:
        due = f" (due {i['due']})" if i.get("due") else ""
        print(f"{str(i['id']):>4}. [{i.get('type')}] {i.get('title')}{due}")
    if len(live) > len(shown):
        print(f"... {len(live) - len(shown)} more: work-ledger desk --all")
    return shown


def main(argv: list[str] | None = None) -> None:
    raw = list(sys.argv[1:] if argv is None else argv)
    root_arg = None
    if "--root" in raw:
        idx = raw.index("--root")
        root_arg = raw[idx + 1]
        del raw[idx : idx + 2]

    root = resolve_root(root_arg)
    cfg = load_config(root)
    cmd, args = (raw[0], raw[1:]) if raw else ("check", [])

    if cmd == "log":
        log_entry(args, root, cfg, commit="--no-commit" not in args)
        return
    if cmd == "inbox":
        inbox(root)
        return
    if cmd == "desk":
        desk(root, show_all="--all" in args, limit=int(cfg.get("desk_limit", 8)))
        return

    data = load(root, cfg)
    if cmd == "check":
        errors, warnings = check(data, root, stale_days=int(cfg.get("stale_days", 14)))
        for line in errors:
            print("ERROR      " + line)
        for line in sorted(warnings):
            print(line)
        print(
            f"\n{len(errors)} errors, {len(warnings)} warnings, "
            f"{sum(1 for _ in walk(data))} projects"
        )
        sys.exit(1 if errors else 0)
    elif cmd == "brief":
        full = "--all" in args
        rest = [a for a in args if a != "--all"]
        focus = " ".join(rest) if rest and rest != ["all"] else (None if not rest else "")
        brief(
            data,
            cfg,
            focus if focus != "" else None,
            days=7 if full else 2,
            limit=999 if full else 10,
        )
    elif cmd == "show":
        show(data, " ".join(args), cfg["companies"])
    elif cmd == "render":
        render(data, root)
    elif cmd == "verify":
        verify_queue(data, root, int(args[0]) if args else 12)
    elif cmd == "docs":
        companies = [args[0]] if args else cfg["companies"]
        for company in companies:
            for d in load_library(root, company):
                if d.get("status") == "current" and (len(args) < 2 or d.get("type") == args[1]):
                    print(
                        f"{company:<11}{d.get('type'):<13}{str(d.get('period')):<9}"
                        f"{d.get('id'):<40}{d.get('title')}\n{'':<33}{d.get('location')}"
                    )
    elif cmd == "find":
        needle = " ".join(args).lower()
        for company, pillar, p in walk(data):
            text = yaml.safe_dump(p).lower()
            if needle in text:
                print(f"{ref(company, pillar, p):<55} {p.get('status'):<17} {p.get('title')}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
