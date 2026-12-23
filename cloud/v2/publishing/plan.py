"""Publishing plan and quota rules; no network side effects."""
from __future__ import annotations

from dataclasses import dataclass, asdict

CHANNELS = ("instagram", "facebook", "telegram", "youtube")
DAILY_CALL_LIMIT = 600
WINDOW_CALL_LIMIT = 150
MONTHLY_CALL_LIMIT = 3000
QUEUE_PER_CHANNEL = 10
YOUTUBE_SHORTS_PER_24H = 1


@dataclass(frozen=True)
class PlanItem:
    edition_id: str
    slot: str
    channel: str
    media_type: str
    caption_key: str
    strongest_youtube: bool = False


def build_daily_plan(editions: list[dict]) -> dict:
    """Morning/evening to IG/FB/Telegram; YouTube gets only the strongest edition.

    This is a plan only. It never uploads or publishes anything.
    """
    items = []
    eligible = [e for e in editions if e.get("slot") in ("morning", "evening")]
    best = max(eligible, key=lambda e: (e.get("quality_score", 0), e.get("slot") == "evening"), default=None)
    for ed in eligible:
        for ch in ("instagram", "facebook", "telegram"):
            items.append(PlanItem(str(ed["id"]), ed["slot"], ch, "reel" if ch != "telegram" else "video", ch).__dict__)
        if best and ed["id"] == best["id"]:
            items.append(PlanItem(str(ed["id"]), ed["slot"], "youtube", "short", "youtube", True).__dict__)
    return {
        "items": items,
        "youtube_selected_edition": best["id"] if best else None,
        "limits": {
            "queue_per_channel": QUEUE_PER_CHANNEL,
            "api_calls_per_15min": WINDOW_CALL_LIMIT,
            "api_calls_per_day": DAILY_CALL_LIMIT,
            "api_calls_per_30_days": MONTHLY_CALL_LIMIT,
            "youtube_shorts_per_24h": YOUTUBE_SHORTS_PER_24H,
        },
        "live_publishing_allowed": False,
        "note": "No Buffer/Instagram/Facebook/YouTube upload or publish is performed by this plan.",
    }
