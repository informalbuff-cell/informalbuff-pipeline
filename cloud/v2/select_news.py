"""Rule-based Top 10 selection. No paid model APIs; deterministic and testable."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone

HIGH_SOURCES = (
    "reuters", "associated press", "ap news", "bbc", "the guardian", "al jazeera",
    "the new york times", "the washington post", "financial times", "bloomberg",
    "cnbc", "npr", "cnn", "sky news", "dw", "france 24", "the hindu",
    "indian express", "times of india", "pib", "wmo", "nasa", "jpl", "icc",
    "un", "european commission", "uk gov", "eu commission",
)
IMPACT = frozenset(
    "war ceasefire strike missile attack killed dead protest election president "
    "prime minister parliament court ruling ban resign arrest sanction tariff inflation "
    "rate economy trade deal crash earthquake flood wildfire storm hostage nuclear "
    "border summit treaty oil chip law police explosion policy adds coverage"
    .split()
)
STOP = frozenset(
    "the a an and or of to in for on at by from with is are was were after over "
    "into as its it this that new says say said amid versus vs".split()
)
CATEGORY_LIMIT = 2
PUBLISHER_LIMIT = 2


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in STOP and len(w) > 2}


def similarity(a: str, b: str) -> float:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(1, min(len(ta), len(tb)))


def score_story(story: dict, now: datetime | None = None) -> float:
    text = " ".join(str(story.get(k, "")) for k in ("head", "spoken", "category"))
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    score = 6.0 if any(s in str(story.get("source", "")).lower() for s in HIGH_SOURCES) else 1.0
    score += min(5, len(words & IMPACT))
    if story.get("published_at"):
        try:
            when = datetime.fromisoformat(str(story["published_at"]).replace("Z", "+00:00"))
            age_h = ((now or datetime.now(timezone.utc)) - when).total_seconds() / 3600
            score += 2 if age_h <= 18 else 1 if age_h <= 36 else 0
        except Exception:
            pass
    if story.get("primary_source_verified"):
        score += 3
    return score


def select_stories(candidates: list[dict], limit: int = 10) -> list[dict]:
    pool = sorted(candidates, key=score_story, reverse=True)
    chosen, by_cat, by_pub = [], defaultdict(int), defaultdict(int)
    for item in pool:
        if len(chosen) >= limit:
            break
        cat = str(item.get("category") or "world").lower()
        pub = str(item.get("source") or "unknown").lower()
        if by_cat[cat] >= CATEGORY_LIMIT or by_pub[pub] >= PUBLISHER_LIMIT:
            continue
        if any(similarity(item.get("spoken") or item.get("head") or "", x.get("spoken") or x.get("head") or "") >= .55 for x in chosen):
            continue
        chosen.append(item)
        by_cat[cat] += 1
        by_pub[pub] += 1
    return chosen[:limit]
