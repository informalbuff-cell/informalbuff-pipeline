import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analytics.report import normalized_metrics, variant_summary, load_fixture  # noqa: E402


def test_schema_loads_and_analytics_marks_missing_stale():
    con = sqlite3.connect(":memory:")
    con.executescript((ROOT / "analytics/schema.sql").read_text())
    data = load_fixture(ROOT / "analytics/fixtures/metrics-fixture.json")
    rows = normalized_metrics(data["editions"])
    assert any(r["missing"] for r in rows)
    assert any(r["stale"] for r in rows)
    assert any(r["engagement_rate"] is not None for r in rows)
    summary = variant_summary(data["editions"])
    assert summary["by_variant_channel"]
    assert "Fixture/mock only" in summary["note"]
    assert data["source"].startswith("FIXTURE_ONLY")
