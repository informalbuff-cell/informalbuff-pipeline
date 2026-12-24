import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "publishing"))

from schedule import ReceiptStore, idempotency_key, slot_for  # noqa: E402
from publish import make_plan, run  # noqa: E402
from publishing.buffer_live import BufferClient, LivePublishingDisabled, build_post_input, match_channels  # noqa: E402
from publishing.youtube_oauth import YouTubeOAuth, YouTubeUploadDisabled, build_metadata  # noqa: E402
import media_resolver  # noqa: E402


def test_schedule_ist_to_utc():
    s = slot_for("morning", datetime(2026, 12, 23, 2, 0, tzinfo=timezone.utc))
    assert s.slot_key == "2026-12-23:morning" and s.due_utc == "2026-12-23T01:30:00+00:00"
    e = slot_for("evening", datetime(2026, 12, 23, 8, 0, tzinfo=timezone.utc))
    assert e.slot_key == "2026-12-23:evening" and e.due_utc == "2026-12-23T13:30:00+00:00"


def test_receipt_store_idempotent(tmp_path):
    st = ReceiptStore(tmp_path / "r.json")
    k = idempotency_key("2026-12-23:morning", "instagram")
    assert not st.should_skip(k)
    st.mark(k, "SCHEDULED", {"post_id": "p1"})
    assert st.should_skip(k)
    st.hold("2026-12-23:morning:facebook", "timeout")
    assert st.get("2026-12-23:morning:facebook")["status"] == "UNCERTAIN"


def test_buffer_channel_match_and_payloads():
    channels = [
        {"id": "ig1", "name": "informal.buff", "service": "instagram", "type": "business"},
        {"id": "fb1", "name": "Informal Buff", "service": "facebook", "type": "page"},
        {"id": "yt1", "name": "Informal Buff", "service": "youtube", "type": "channel"},
    ]
    m = match_channels(channels)
    assert {k: (v or {}).get("id") for k, v in m.items()} == {"instagram": "ig1", "facebook": "fb1", "youtube": "yt1"}
    ig = build_post_input(m["instagram"], "cap", "asset1")
    assert ig["metadata"]["instagram"]["type"] == "reel" and ig["assets"][0]["video"]["id"] == "asset1"
    fb = build_post_input(m["facebook"], "cap", "asset1")
    assert fb["metadata"]["facebook"]["type"] == "reel"
    yt = build_post_input(m["youtube"], "desc", "asset1", title="Briefing title", privacy="private")
    assert yt["metadata"]["youtube"]["type"] == "short" and yt["metadata"]["youtube"]["privacy"] == "private"
    c = BufferClient(api_key="x")
    try:
        c.upload_video(Path("x.mp4"), "org")
        raise AssertionError("upload should be disabled")
    except LivePublishingDisabled:
        pass


def test_buffer_check_uses_injected_graph_and_no_token():
    def graph(q, variables=None):
        if "AccountOrgs" in q:
            return {"account": {"id": "a", "organizations": [{"id": "org1", "name": "Informal"}]}}
        return {"channels": [
            {"id": "ig", "name": "informal.buff", "service": "instagram", "type": "business", "scopes": ["instagram_content_publish"], "allowedActions": ["createPost"]},
            {"id": "fb", "name": "Informal Buff", "service": "facebook", "type": "page", "scopes": [], "allowedActions": ["createPost"]},
            {"id": "yt", "name": "Informal Buff", "service": "youtube", "type": "channel", "scopes": [], "allowedActions": ["createPost"]},
        ]}
    res = BufferClient(api_key="super-secret", graph=graph).check()
    assert res["ok"] and res["organization_id"] == "org1"
    assert "super-secret" not in json.dumps(res)


def test_youtube_dry_run_and_metadata():
    y = YouTubeOAuth()
    md = build_metadata("Title <x>", "Desc <b>")
    assert "<" not in md["snippet"]["title"] and "<" not in md["snippet"]["description"]
    try:
        y.upload(Path("nonexistent.mp4"), md, live=False)
        raise AssertionError("youtube upload should default disabled")
    except YouTubeUploadDisabled:
        pass


def test_media_resolver_blocks_noncommercial_and_matches_terms():
    assert media_resolver.ALLOWED_LICENSES == {"cc0", "pdm", "by", "by-sa"}
    assert "by-nc" not in media_resolver.ALLOWED_LICENSES
    assert "parliament" not in media_resolver.ACCEPT_SCENES and "map_weather" in media_resolver.ACCEPT_SCENES and "trade_chip" not in media_resolver.ACCEPT_SCENES
    assert media_resolver._relevant(["oil", "tanker"], {"title": "Oil tanker in South Portland", "tags": []})
    assert not media_resolver._relevant(["oil", "tanker"], {"title": "Mountain sunset", "tags": []})
    assert not media_resolver._relevant(["semiconductor", "chip"], {"title": "Agilent oscilloscope teardown", "tags": [{"name": "chip"}]})
    assert media_resolver.query_terms({"head": "Two oil tankers attacked off Iraq's Basra port", "visual_scene": "map_tanker", "map_countries": ["Iraq"]}) == ["oil", "tanker"]
    assert media_resolver.parse_wikimedia_license("CC BY-SA 4.0")[0] == "by-sa"
    assert media_resolver.parse_wikimedia_license("CC BY-NC 4.0") is None
    assert media_resolver.parse_wikimedia_license("Public domain")[0] == "pdm"
    assert media_resolver.query_terms({"head": "NASA prepares fleet of lunar drones for ambitious 2028 Moon mission", "visual_scene": "space"}) == ["moon", "nasa"]
    from live_news import classify_scene
    from live_news import ensure_spoken_depth
    its = [{"spoken": "Short title one.", "context_sentences": [{"text": "A verified factual sentence from the fetched article body appears here.", "verified": True}]}, {"spoken": "Short title two.", "context_sentences": []}]
    ensure_spoken_depth(its, target_words=12)
    assert len(its[0]["spoken"].split()) >= 14 and "verified factual sentence" in its[0]["spoken"]
    assert classify_scene("Former Bangladesh PM Sheikh Hasina plans to end exile in India, return home", ["Bangladesh", "India"]) == "map_geo"
    assert classify_scene("Geomagnetic storm expected to hit Earth", []) == "space"
    assert "science" not in media_resolver.ACCEPT_SCENES
    assert media_resolver.query_terms({"head": "Geomagnetic storm expected to hit Earth", "visual_scene": "space"}) == ["solar", "storm"]


def test_publish_dry_run_makes_no_live_plan(tmp_path, monkeypatch):
    monkeypatch.delenv("INFORMALBUFF_PUBLISHING_ENABLED", raising=False)
    short = tmp_path / "short.mp4"
    short.write_bytes(b"x" * 100)
    out = run("morning", str(short), None, None, str(tmp_path / "r.json"), live=True)
    assert out["dry_run"] is True and out["live"] is False
    assert {r["platform"] for r in out["results"]} == {"instagram", "facebook", "youtube"}
    assert all(r["status"] == "DRY_RUN" for r in out["results"])
    plan = make_plan("evening", str(short), str(tmp_path / "long.mp4"), {})
    assert {p["platform"] for p in plan} == {"instagram", "facebook", "youtube_long"}
    assert not (tmp_path / "r.json").exists()
