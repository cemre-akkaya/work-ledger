import datetime as dt
import json
import os
from pathlib import Path

from work_ledger import health


def test_log_check_passes_fresh_clean_log(tmp_path: Path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "2026-09-20.log"
    log_file.write_text("started\nRUN_OK\n")
    now = dt.datetime.fromtimestamp(log_file.stat().st_mtime, dt.UTC) + dt.timedelta(hours=1)
    state, detail = health.check_log(
        {"ref": str(log_dir), "max_age_hours": 24, "ok": "RUN_OK", "bad": ["Traceback"]},
        now=now,
    )
    assert state == "OK"
    assert detail == ""


def test_log_check_fails_on_bad_pattern_even_with_ok_marker(tmp_path: Path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "2026-09-20.log"
    log_file.write_text("Traceback: timeout\nRUN_OK\n")
    now = dt.datetime.fromtimestamp(log_file.stat().st_mtime, dt.UTC) + dt.timedelta(minutes=5)
    state, detail = health.check_log(
        {"ref": str(log_dir), "max_age_hours": 24, "ok": "RUN_OK", "bad": ["Traceback"]},
        now=now,
    )
    assert state == "FAIL"
    assert "Traceback" in detail


def test_log_check_fails_when_stale(tmp_path: Path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "2026-09-01.log"
    log_file.write_text("RUN_OK\n")
    old_ts = dt.datetime(2026, 9, 1, 8, 0, tzinfo=dt.UTC).timestamp()
    os.utime(log_file, (old_ts, old_ts))
    now = dt.datetime(2026, 9, 5, 8, 0, tzinfo=dt.UTC)
    state, detail = health.check_log(
        {"ref": str(log_dir), "max_age_hours": 24, "ok": "RUN_OK"},
        now=now,
    )
    assert state == "FAIL"
    assert "last run" in detail


def test_log_check_returns_unknown_when_missing(tmp_path: Path):
    state, detail = health.check_log(
        {"ref": str(tmp_path / "missing"), "max_age_hours": 24, "ok": "RUN_OK"},
        now=dt.datetime(2026, 9, 20, tzinfo=dt.UTC),
    )
    assert state == "UNKNOWN"
    assert "no log" in detail


def test_task_check_reads_scheduled_tasks_json(tmp_path: Path):
    tasks_file = tmp_path / "scheduled-tasks.json"
    now = dt.datetime(2026, 9, 20, 12, 0, tzinfo=dt.UTC)
    recent_ms = int((now - dt.timedelta(hours=2)).timestamp() * 1000)
    tasks_file.write_text(
        json.dumps(
            {
                "scheduledTasks": [
                    {"id": "morning-desk", "enabled": True, "lastRunAt": recent_ms},
                    {"id": "paused-job", "enabled": False, "lastRunAt": recent_ms},
                ]
            }
        )
    )
    assert health.check_task({"ref": "morning-desk", "max_age_hours": 24}, now=now, task_files=[str(tasks_file)]) == (
        "OK",
        "started on time",
    )
    assert health.check_task({"ref": "paused-job", "max_age_hours": 24}, now=now, task_files=[str(tasks_file)]) == (
        "FAIL",
        "switched off",
    )
    assert health.check_task({"ref": "missing-job", "max_age_hours": 24}, now=now, task_files=[str(tasks_file)]) == (
        "UNKNOWN",
        "task not found",
    )


def test_render_report_sorts_fail_before_unknown_before_ok():
    results = [
        ({"name": "Alpha", "owner": "Alex"}, "OK", ""),
        ({"name": "Beta", "owner": "Sam"}, "UNKNOWN", "task not found"),
        ({"name": "Gamma", "owner": "Lead"}, "FAIL", "last run 80h ago"),
    ]
    md = health.render_report(results, now=dt.datetime(2026, 9, 20, 9, 0))
    assert "1 of 3 ok" in md
    assert "1 broken: Gamma" in md
    assert md.index("| Gamma |") < md.index("| Beta |") < md.index("| Alpha |")
