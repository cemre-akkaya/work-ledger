import datetime as dt
import shutil
from pathlib import Path

from work_ledger import ledger

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "workspace"


def copy_example(tmp_path: Path) -> Path:
    dest = tmp_path / "workspace"
    shutil.copytree(EXAMPLE, dest)
    return dest


def test_check_example_workspace_has_zero_errors(tmp_path: Path):
    root = copy_example(tmp_path)
    cfg = ledger.load_config(root)
    data = ledger.load(root, cfg)
    errors, warnings = ledger.check(data, root, today=dt.date(2026, 9, 19))
    assert errors == []
    assert warnings == []


def test_check_catches_stale_and_overdue(tmp_path: Path):
    root = copy_example(tmp_path)
    cfg = ledger.load_config(root)
    data = ledger.load(root, cfg)
    errors, warnings = ledger.check(data, root, today=dt.date(2026, 11, 1))
    assert errors == []
    kinds = {w.split()[0] for w in warnings}
    assert {"STALE", "CHECK-IN", "DEADLINE", "READ-DUE", "TASK-LATE"} <= kinds


def test_check_catches_unlisted_pillar_and_bad_library_ref(tmp_path: Path):
    root = copy_example(tmp_path)
    (root / "northbound" / "rogue.yaml").write_text("pillar: rogue\nprojects: []\n")
    (root / "northbound" / "_library.yaml").write_text(
        "docs:\n  - id: bad\n    type: plan\n    title: Bad\n    status: current\n"
        "    location: https://example.com\n    projects:\n      - northbound/growth/does-not-exist\n"
    )
    cfg = ledger.load_config(root)
    data = ledger.load(root, cfg)
    errors, _ = ledger.check(data, root, today=dt.date(2026, 9, 19))
    assert any("not listed" in e for e in errors)
    assert any("unknown project" in e for e in errors)


def test_render_writes_board_markdown(tmp_path: Path):
    root = copy_example(tmp_path)
    cfg = ledger.load_config(root)
    data = ledger.load(root, cfg)
    board = ledger.render(data, root, today=dt.date(2026, 9, 19))
    text = board.read_text()
    assert "# Work Ledger Board" in text
    assert "checkout-express-test" in text
    assert "distributor-tier-pricing" in text


def test_stamp_preserves_yaml_comments(tmp_path: Path):
    root = copy_example(tmp_path)
    growth = root / "northbound" / "growth.yaml"
    growth.write_text("# important comment\n" + growth.read_text())
    ledger.stamp(["northbound/growth/checkout-express-test"], root, today=dt.date(2026, 9, 20))
    updated = growth.read_text()
    assert "# important comment" in updated
    assert "updated: 2026-09-20" in updated


def test_log_entry_updates_daily_log_and_board(tmp_path: Path):
    root = copy_example(tmp_path)
    cfg = ledger.load_config(root)
    log_path = ledger.log_entry(
        ["northbound/growth/welcome-series-v2", "-m", "Drafted Email 2 variants"],
        root,
        cfg,
        today=dt.date(2026, 9, 20),
        commit=False,
    )
    assert log_path.exists()
    assert "Drafted Email 2 variants" in log_path.read_text()
    assert (root / "BOARD.md").exists()


def test_brief_and_desk_caps(tmp_path: Path):
    root = copy_example(tmp_path)
    cfg = ledger.load_config(root)
    data = ledger.load(root, cfg)
    rows = ledger.brief(data, cfg, focus="northbound", days=7, today=dt.date(2026, 9, 20))
    assert len(rows) >= 2
    shown = ledger.desk(root, show_all=False, limit=1)
    assert len(shown) == 1
    assert shown[0]["id"] == 2  # earliest due date first


def test_verify_queue_and_inbox(tmp_path: Path):
    root = copy_example(tmp_path)
    cfg = ledger.load_config(root)
    data = ledger.load(root, cfg)
    queued = ledger.verify_queue(data, root, limit=5)
    assert len(queued) == 1
    assert queued[0][2] == "northbound/growth/welcome-series-v2"
    pending = ledger.inbox(root)
    assert len(pending) == 1
    assert pending[0]["owner"] == "Alex"
