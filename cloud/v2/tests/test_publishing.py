import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from publishing.plan import build_daily_plan  # noqa: E402
from publishing.buffer_adapter import BufferPublisher, FakeBufferClient  # noqa: E402


def test_daily_plan_limits_youtube_to_strongest_edition():
    plan = build_daily_plan([
        {"id": "m", "slot": "morning", "quality_score": 5},
        {"id": "e", "slot": "evening", "quality_score": 9},
    ])
    assert len(plan["items"]) == 7
    yt = [x for x in plan["items"] if x["channel"] == "youtube"]
    assert len(yt) == 1 and yt[0]["edition_id"] == "e"
    assert plan["live_publishing_allowed"] is False
    assert {x["channel"] for x in plan["items"]} == {"instagram", "facebook", "telegram", "youtube"}


def test_publisher_dry_run_makes_zero_calls():
    client = FakeBufferClient()
    p = BufferPublisher(client=client, allow_live=False)
    out = p.publish(
        [{"edition_id": "e", "slot": "evening", "channel": "instagram"}],
        "/tmp/asset.mp4", {"instagram": "caption"}, "abc123",
    )
    assert out[0].status == "DRY_RUN"
    assert client.uploads == [] and client.posts == []
    assert out[0].idempotency_key


def test_mock_publishing_shares_asset_and_isolates_failures():
    client = FakeBufferClient(fail_channels={"youtube"})
    p = BufferPublisher(client=client, allow_live=True)
    items = [
        {"edition_id": "e", "slot": "evening", "channel": "instagram"},
        {"edition_id": "e", "slot": "evening", "channel": "youtube"},
    ]
    out = p.publish(items, "/tmp/asset.mp4", {"instagram": "ig", "youtube": "yt"}, "hash")
    assert len(client.uploads) == 1
    assert len(client.posts) == 1
    assert out[0].status == "POSTED"
    assert out[1].status == "ERROR"
    # Idempotent rerun does not duplicate the success.
    out2 = p.publish(items, "/tmp/asset.mp4", {"instagram": "ig", "youtube": "yt"}, "hash")
    assert len([r for r in out2 if r.channel == "instagram" and r.status == "POSTED"]) == 1
