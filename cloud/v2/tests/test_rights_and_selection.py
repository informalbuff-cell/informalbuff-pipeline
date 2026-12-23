import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rights import build_rights_ledger, validate_fixture  # noqa: E402
from select_news import select_stories  # noqa: E402


def test_fixture_is_ten_distinct_primary_stories():
    briefing = json.loads((ROOT / "fixtures/top10/briefing.json").read_text())
    assets = json.loads((ROOT / "fixtures/top10/asset_urls.json").read_text())
    out = validate_fixture(briefing, assets)
    assert out["stories"] == 10
    assert out["media"] == 4
    chosen = select_stories(briefing["items"], 10)
    assert len(chosen) == 10
    assert len({x["url"] for x in chosen}) == 10


def test_rights_ledger_keeps_private_preview_status():
    briefing = json.loads((ROOT / "fixtures/top10/briefing.json").read_text())
    assets = json.loads((ROOT / "fixtures/top10/asset_urls.json").read_text())
    ledger = build_rights_ledger(briefing, assets, {})
    assert ledger["status"] == "PRIVATE_PREVIEW_ONLY"
    assert len(ledger["story_sources"]) == 10
    assert ledger["audio"]["voice"].startswith("Kokoro v1.0")
    assert all("nasa.gov" in m["source_url"] or "wikimedia.org" in m["source_url"] for m in ledger["media"])
