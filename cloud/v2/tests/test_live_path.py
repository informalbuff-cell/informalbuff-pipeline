import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from live_news import _safe_incipit, narration_line  # noqa: E402
from live_rights import build_live_rights_ledger, validate_live_brief  # noqa: E402


def _brief():
    items = []
    for i in range(1, 11):
        items.append({
            "rank": i,
            "category": "WORLD",
            "head": f"Fresh live headline number {i}",
            "spoken": f"Fresh live headline number {i}. Reported by Source.",
            "source": "Source",
            "publisher": "Source",
            "url": f"https://example.com/story-{i}",
            "published_at": "2026-12-23T12:00:00Z",
            "published_label": "23 DEC • 17:30 IST",
            "visual_type": "code_generated",
            "visual_license": "original_project_generated",
            "visual_attribution": "InformalBuff original code-generated graphic",
            "verification": {"verified": True, "title_match": 1.0, "incipit_match": 1.0},
        })
    return {
        "edition": "23 DEC 2026 • LIVE NEWS EDITION",
        "generated_at": "2026-12-23T12:00:00+00:00",
        "feed_source": "FreeNewsAPI via existing cloud/make_reel.py client",
        "hook": "Today: One. Two. Eight more stories in one minute.",
        "outro": "That's your live briefing. Stay curious.",
        "items": items,
    }


def test_feed_page_furniture_is_not_spoken():
    assert _safe_incipit("Updated / Wednesday, 23 Dec 2026 14:26 Getty Several airports", "Blizzard conditions threaten travel") == ""
    assert _safe_incipit("Home Latest Energy News By Michael Kern - Dec 23,", "China Weighs Rare Earth Export Ban") == ""
    assert _safe_incipit("AI-generated", "After outage spoils holiday gaming plans") == ""
    line = narration_line("NASA’s Curiosity Mars Rover Becomes Longest-Operating Surface Mission", "Updated / Wednesday 14:26 Getty", "NASA")
    assert "Reported by NASA" in line and "Getty" not in line


def test_live_voice_is_slowed_from_fixture_pacing():
    audio = (ROOT / "audio_live.py").read_text()
    runtime = (ROOT / "approved" / "voice_runtime.py").read_text()
    assert "speed=0.86" in audio
    assert "speed=speed" in runtime
    assert "lim = 6.2" in audio and "5.5" in audio


def test_live_brief_requires_ten_distinct_verified_code_graphics():
    brief = _brief()
    assert validate_live_brief(brief)["stories"] == 10
    ledger = build_live_rights_ledger(brief)
    assert ledger["status"] == "LIVE_PRIVATE_TEST_ONLY"
    assert len(ledger["story_sources"]) == 10 and len(ledger["visuals"]) == 10
    bad = _brief()
    bad["items"][0]["visual_type"] = "publisher_thumbnail"
    try:
        validate_live_brief(bad)
    except ValueError as exc:
        assert "code-generated" in str(exc)
    else:
        raise AssertionError("publisher visual should fail closed")
    dup = _brief()
    dup["items"][1]["url"] = dup["items"][0]["url"]
    try:
        validate_live_brief(dup)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate URL should fail closed")
