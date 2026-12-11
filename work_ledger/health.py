#!/usr/bin/env python3
"""Health of every scheduled job in agents.yaml. Read-only. Writes inbox/agent-health.md.

Green is not enough: a run also fails here if its log shows a known bad line or it is late.
Anything that cannot be checked is reported as UNKNOWN, never as OK.
"""

from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import glob
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.request
from typing import Any

import yaml

from work_ledger.ledger import resolve_root


def sh(*cmd: str) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if r.returncode:
        raise RuntimeError((r.stderr or "command failed").strip()[:100])
    return r.stdout


def age_hours(t: dt.datetime, now: dt.datetime) -> float:
    return (now - t).total_seconds() / 3600


def scan_bad_patterns(text: str, check_cfg: dict[str, Any]) -> tuple[str, str] | None:
    for pattern in check_cfg.get("bad") or []:
        match = re.search(pattern, text)
        if match:
            return "FAIL", "log shows: " + match.group(0)
    return None


def check_late(hours: float, check_cfg: dict[str, Any]) -> tuple[str, str] | None:
    max_age = check_cfg["max_age_hours"]
    if hours > max_age:
        return "FAIL", f"last run {hours:.0f}h ago, expected within {max_age}h"
    return None


def check_gh(check_cfg: dict[str, Any], *, now: dt.datetime) -> tuple[str, str]:
    repo = check_cfg.get("repo") or os.environ.get("WORK_LEDGER_GH_REPO")
    if not repo:
        return "UNKNOWN", "no repo configured for gh check"
    runs = json.loads(
        sh(
            "gh",
            "run",
            "list",
            "-R",
            repo,
            "--workflow",
            check_cfg["ref"],
            "-e",
            "schedule",
            "-L",
            "8",
            "--json",
            "databaseId,conclusion,status,createdAt",
        )
    )
    done = [r for r in runs if r["status"] == "completed"]
    if not done:
        return "UNKNOWN", "no completed scheduled run found"
    latest = done[0]
    if latest["conclusion"] != "success":
        n = next((i for i, x in enumerate(done) if x["conclusion"] == "success"), len(done))
        suffix = "+" if n == len(done) else ""
        return "FAIL", f"{latest['conclusion']}, last {n}{suffix} runs"
    t = dt.datetime.fromisoformat(latest["createdAt"].replace("Z", "+00:00"))
    bad = check_late(age_hours(t, now), check_cfg)
    if not bad and check_cfg.get("bad"):
        # Strip the runner's echoed command lines so a pattern inside a script is not a hit.
        log_txt = sh("gh", "run", "view", str(latest["databaseId"]), "-R", repo, "--log")
        bad = scan_bad_patterns(
            "\n".join(line for line in log_txt.splitlines() if "[36;1m" not in line),
            check_cfg,
        )
    return bad or ("OK", "")


def check_task(
    check_cfg: dict[str, Any],
    *,
    now: dt.datetime,
    task_files: list[str] | None = None,
) -> tuple[str, str]:
    files = task_files if task_files is not None else glob.glob(
        os.path.expanduser(
            "~/Library/Application Support/Claude/claude-code-sessions/*/*/scheduled-tasks.json"
        )
    )
    for path in files:
        with open(path) as fh:
            tasks = json.load(fh).get("scheduledTasks", [])
        for t in tasks:
            if t.get("id") == check_cfg["ref"] or t.get("taskId") == check_cfg["ref"]:
                if not t.get("enabled"):
                    return "FAIL", "switched off"
                v = t.get("lastRunAt")
                if not v:
                    return "UNKNOWN", "never run"
                x = (
                    dt.datetime.fromtimestamp(v / 1000, dt.UTC)
                    if isinstance(v, (int, float))
                    else dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
                )
                return check_late(age_hours(x, now), check_cfg) or ("OK", "started on time")
    return "UNKNOWN", "task not found"


def check_log(check_cfg: dict[str, Any], *, now: dt.datetime) -> tuple[str, str]:
    base = os.path.expanduser(check_cfg["ref"])
    name_re = check_cfg.get("name_re", r"\d{4}-\d\d-\d\d\.log")
    files = [f for f in glob.glob(os.path.join(base, "*.log")) if re.fullmatch(name_re, os.path.basename(f))]
    if not files:
        return "UNKNOWN", "no log found"
    latest = max(files, key=os.path.getmtime)
    mtime = dt.datetime.fromtimestamp(os.path.getmtime(latest), dt.UTC)
    bad = check_late(age_hours(mtime, now), check_cfg)
    txt = pathlib.Path(latest).read_text(errors="replace")
    ok_marker = check_cfg.get("ok")
    return (
        bad
        or scan_bad_patterns(txt, check_cfg)
        or (("OK", "") if (not ok_marker or ok_marker in txt) else ("FAIL", "did not finish"))
    )


def check_launchd(check_cfg: dict[str, Any], *, now: dt.datetime) -> tuple[str, str]:
    del now
    for line in sh("launchctl", "list").splitlines():
        parts = line.split("\t")
        if parts[-1] == check_cfg["ref"]:
            return ("OK", "") if parts[1] == "0" else ("FAIL", f"exits with error {parts[1]}")
    return "FAIL", "not loaded"


def check_http(check_cfg: dict[str, Any], *, now: dt.datetime) -> tuple[str, str]:
    del now
    with urllib.request.urlopen(check_cfg["ref"], timeout=20) as resp:
        return "OK", f"page opens ({resp.status}), answers not tested"


CHECKERS = {
    "gh": check_gh,
    "task": check_task,
    "log": check_log,
    "launchd": check_launchd,
    "http": check_http,
}


def run_check(agent: dict[str, Any], *, now: dt.datetime | None = None) -> tuple[dict, str, str]:
    now = now or dt.datetime.now(dt.UTC)
    try:
        kind = agent["check"]["type"]
        state, detail = CHECKERS[kind](agent["check"], now=now)
        return agent, state, detail
    except Exception as exc:
        return agent, "UNKNOWN", f"check failed: {str(exc)[:80]}"


def render_report(
    results: list[tuple[dict, str, str]],
    *,
    now: dt.datetime | None = None,
) -> str:
    now = now or dt.datetime.now()
    buckets = {k: [r for r in results if r[1] == k] for k in ("OK", "FAIL", "UNKNOWN")}
    line = f"*Agents*: {len(buckets['OK'])} of {len(results)} ok"
    if buckets["FAIL"]:
        line += f" · {len(buckets['FAIL'])} broken: " + ", ".join(r[0]["name"] for r in buckets["FAIL"])
    if buckets["UNKNOWN"]:
        line += f" · {len(buckets['UNKNOWN'])} could not be checked"
    out = [
        f"# Agent health, {now:%a %d %b %H:%M}",
        "",
        line,
        "",
        "| Agent | State | Detail | Owner |",
        "|---|---|---|---|",
    ]
    order = ["FAIL", "UNKNOWN", "OK"]
    for agent, state, detail in sorted(results, key=lambda r: order.index(r[1])):
        out.append(
            f"| {agent['name']} | {state} | {detail.replace('|', '/')} | {agent.get('owner', '-')} |"
        )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    root_arg = None
    if "--root" in raw:
        idx = raw.index("--root")
        root_arg = raw[idx + 1]
        del raw[idx : idx + 2]
    root = resolve_root(root_arg)
    agents = yaml.safe_load((root / "agents.yaml").read_text()) or []
    now = dt.datetime.now(dt.UTC)
    with cf.ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda a: run_check(a, now=now), agents))
    report = render_report(results)
    inbox_dir = root / "inbox"
    inbox_dir.mkdir(exist_ok=True)
    (inbox_dir / "agent-health.md").write_text(report)
    print("\n".join(report.splitlines()[2:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
