#!/usr/bin/env python3
"""Live news intake for InformalBuff 2.0.

Reuses the existing main pipeline's FreeNewsAPI client (`cloud/make_reel.py`)
and its rule-based scoring/filters (`cloud/make_top10.py`). No fixture headlines,
hook, story order, images or clips are read by this module. Every source page is
fetched and its title/incipit tokens are matched before a story is admitted.
Only original code-generated graphics are used by the live renderer.
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLOUD = ROOT.parent
sys.path.insert(0, str(CLOUD))
import make_reel  # noqa: E402
import make_top10 as main_news  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
LIVE_TOPICS = ("world", "politics", "business", "science", "health", "environment", "technology")
MAX_AGE_HOURS = 48
MAX_PER_TOPIC = 2
MAX_PER_PUBLISHER = 1
ATTEMPTS = 28
DISALLOWED_HOSTS = {"youtube.com", "youtu.be", "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com"}

EXTRA_BORING_RE = re.compile(
    r"\b(best|review|reviewed|tested|how to watch|horoscope|recipe|deals?|for sale|"
    r"black friday|cyber monday|gift guide|box office|celebrity|red carpet|dating|"
    r"relationship|kardashian|taylor swift|therapy lamps?|winter blues|streaming guide|"
    r"what to know|explainer|opinion|analysis|podcast|newsletter|quiz|crossword)\b",
    re.I,
)
TAG_RE = re.compile(r"<script\b.*?</script>|<style\b.*?</style>|<[^>]+>", re.I | re.S)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
STOP = set(main_news.STOP) | {"with", "from", "that", "this", "after", "over", "into", "says", "said", "amid"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_dt(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except Exception:
        return None


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 3 and w not in STOP}


def clean_incipit(value: str) -> str:
    s = html.unescape(value or "").strip()
    # Remove feed datelines / posting headers; keep the factual sentence that follows.
    s = re.sub(r"^Posted\s+.*?\b(?:am|pm)\.\s*(?:Last Updated\s+.*?\b(?:am|pm)\.\s*)?", "", s, flags=re.I)
    s = re.sub(r"^[A-Z][A-Za-z .'-]+(?:,\s*[A-Z][a-z]+)?\s*\([A-Z]+\)\s*[—–-]\s*", "", s)
    s = s.strip()
    first = re.split(r"(?<=[.!?])\s+", s)[0] if s else ""
    return first.strip()


def _fetch_pool() -> list[dict]:
    pool: list[dict] = []
    seen: set[str] = set()
    now = _now()
    for topic in LIVE_TOPICS:
        for offset in (0, 10, 20):
            try:
                items = make_reel.fetch_candidates(topic, use_topic=True, offset=offset)
            except BaseException as exc:
                print(f"[live] feed {topic} offset {offset} unavailable: {type(exc).__name__}", flush=True)
                time.sleep(1.5)
                continue
            for it in items:
                uuid = str(it.get("uuid") or "")
                if not uuid or uuid in seen:
                    continue
                seen.add(uuid)
                title = (it.get("title") or "").strip()
                if len(title.split()) < 4:
                    continue
                if main_news.BORING_RE.search(title) or EXTRA_BORING_RE.search(title):
                    continue
                when = _parse_dt(it.get("published_at") or "")
                if not when:
                    continue
                age_h = (now - when).total_seconds() / 3600
                if age_h > MAX_AGE_HOURS or age_h < -2:
                    continue
                pool.append(it)
            time.sleep(1.25)
    return pool


def _score(item: dict) -> int:
    score = main_news.score_story(item)
    pub = (item.get("publisher") or "").lower()
    if any(p in pub for p in main_news.HIGH_SOURCES):
        score += 3
    return score


def _verify_article(story: dict) -> dict:
    url = str(story.get("url") or "")
    if not url.startswith("https://"):
        return {"verified": False, "error": "source url is not https"}
    host = urllib.parse.urlparse(url).netloc.lower()
    if any(d in host for d in DISALLOWED_HOSTS):
        return {"verified": False, "error": "social/broadcast URL rejected"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": make_reel.UA, "Accept": "text/html,application/xhtml+xml"})
        with urllib.request.urlopen(req, timeout=25) as r:
            status = getattr(r, "status", 200)
            raw = r.read(600_000).decode("utf-8", "replace")
            final = r.geturl()
    except Exception as exc:
        return {"verified": False, "error": f"source fetch failed: {type(exc).__name__}"}
    if status != 200:
        return {"verified": False, "error": f"source HTTP {status}"}
    title_text = " ".join(TITLE_RE.findall(raw)) or ""
    body_text = TAG_RE.sub(" ", raw)
    page_tokens = _tokens(title_text + " " + body_text)
    title_tokens = _tokens(story.get("title") or "")
    inc_tokens = _tokens(story.get("incipit") or "")
    title_match = len(title_tokens & page_tokens) / max(1, len(title_tokens))
    inc_match = len(inc_tokens & page_tokens) / max(1, len(inc_tokens)) if inc_tokens else 0.0
    if title_match < 0.5 and inc_match < 0.5:
        return {"verified": False, "error": "source page does not match headline/incipit", "title_match": round(title_match, 3), "incipit_match": round(inc_match, 3), "final_url": final}
    return {
        "verified": True,
        "http_status": status,
        "final_url": final,
        "title_match": round(title_match, 3),
        "incipit_match": round(inc_match, 3),
        "verified_at": _now().isoformat(timespec="seconds"),
    }


def _short_phrase(title: str, words: int = 9) -> str:
    s = re.sub(r"\s+[-–—]\s+[^-–—]{1,40}$", "", title or "").strip().strip("\"'“”")
    s = s.rstrip(".!? ")
    parts = s.split()
    return " ".join(parts[:words]).strip()


def _published_label(value: str) -> str:
    dt = _parse_dt(value)
    if not dt:
        return ""
    return dt.astimezone(IST).strftime("%d %b • %H:%M IST").upper()


def select_live_stories() -> list[dict]:
    pool = _fetch_pool()
    print(f"[live] fresh candidate pool: {len(pool)}", flush=True)
    if len(pool) < 10:
        raise SystemExit(f"live feed produced only {len(pool)} fresh candidates")
    pool.sort(key=_score, reverse=True)
    chosen: list[dict] = []
    by_topic: dict[str, int] = {}
    by_pub: dict[str, int] = {}
    attempts = 0
    for it in pool:
        if len(chosen) >= 10 or attempts >= ATTEMPTS:
            break
        topic = it.get("topic") or "world"
        pub = (it.get("publisher") or "unknown").strip().lower()
        if by_topic.get(topic, 0) >= MAX_PER_TOPIC or by_pub.get(pub, 0) >= MAX_PER_PUBLISHER:
            continue
        if main_news.too_similar(it.get("title") or "", chosen):
            continue
        attempts += 1
        try:
            det = make_reel.detail(it["uuid"])
        except Exception as exc:
            print(f"[live] detail failed for {it.get('title','')[:55]}: {type(exc).__name__}", flush=True)
            time.sleep(1.25)
            continue
        story = dict(it)
        story["incipit"] = clean_incipit(det.get("incipit") or "")
        story["url"] = str(det.get("original_url") or "").strip()
        story["publisher"] = it.get("publisher") or det.get("publisher") or "Source"
        story["title"] = it.get("title") or det.get("title") or ""
        story["authors"] = det.get("authors") or []
        story["thumbnail_ignored"] = bool(det.get("thumbnail"))
        verification = _verify_article(story)
        time.sleep(1.25)
        if not verification.get("verified"):
            print(f"[live] rejected unverified source: {story['title'][:60]} ({verification.get('error')})", flush=True)
            continue
        story["verification"] = verification
        chosen.append(story)
        by_topic[topic] = by_topic.get(topic, 0) + 1
        by_pub[pub] = by_pub.get(pub, 0) + 1
        print(f"[live] verified {len(chosen):02d}: {story['title'][:80]}", flush=True)
    if len(chosen) != 10:
        raise SystemExit(f"only {len(chosen)} verified fresh stories; refusing to render")
    return chosen


def _safe_incipit(value: str, title: str) -> str:
    """Return a clean, complete extra sentence from the feed, or empty.

    Feed incipits sometimes begin with page furniture (Updated /, Getty, Home
    Latest ..., AI-generated, image alt text) or are cut mid-sentence. Those are
    rejected so they never enter narration; headline + attribution is used.
    """
    s = clean_incipit(value)
    s = re.sub(r"(?:Image|Getty|Getty Images|AI-generated)$", "", s, flags=re.I).strip()
    s = re.sub(r"^(?:Updated\s*/\s*)?[A-Z][a-z]+day,?\s+\d{1,2}\s+[A-Z][a-z]{2}\s+\d{4}\s+\d{1,2}:\d{2}\s*", "", s, flags=re.I).strip()
    s = re.sub(r"^[A-Z][A-Z .'-]{1,20}\s*[—–-]\s*", "", s, flags=re.I).strip()
    if not s or s[-1] not in ".!?":
        return ""
    low = s.lower()
    bad = ("home latest", "updated /", "getty", "image", "ai-generated", "advertisement", "subscribe", "read more", "posted ", "last updated", "share ", "photo", "credit:", "watch:", "video", " ...")
    if any(b in low for b in bad):
        return ""
    if len(s.split()) < 8:
        return ""
    if s.split()[-1].lower().strip(".,;:") in {"showed", "said", "says", "is", "are", "was", "were", "has", "have", "will", "to", "of", "and", "by", "in", "on", "for", "with", "from", "that", "the"}:
        return ""
    t_tokens, s_tokens = _tokens(title), _tokens(s)
    if t_tokens and s_tokens and len(t_tokens & s_tokens) / max(1, len(s_tokens)) > 0.72:
        return ""
    return s


def _source_short(publisher: str) -> str:
    p = (publisher or "the source").split("|")[-1].strip()
    p = re.sub(r"\s*\(\.gov\)\s*$", "", p, flags=re.I)
    words = p.split()
    if len(words) > 4:
        p = " ".join(words[:4])
    return p


def narration_line(title: str, incipit: str, publisher: str) -> str:
    """Factual, complete narration: headline + clean sentence, or attribution."""
    title = " ".join((title or "").split()).strip().rstrip(".")
    extra = _safe_incipit(incipit, title)
    if extra and len((title + " " + extra).split()) <= 30:
        line = f"{title}. {extra}"
    else:
        line = f"{title}. Reported by {_source_short(publisher)}."
    return line.strip()


def _hook_phrase(title: str) -> str:
    """Use a complete headline fragment: after a colon when available, else full."""
    s = " ".join((title or "").split()).strip().strip("\"'“”")
    if ":" in s:
        left, right = s.split(":", 1)
        if len(right.split()) >= 5:
            s = right.strip()
    return s.rstrip(".!? ")


def build_live_brief(out_path: Path) -> dict:
    stories = select_live_stories()
    now = _now()
    date_label = now.astimezone(IST).strftime("%d %b %Y").upper()
    items = []
    for i, st in enumerate(stories, 1):
        title = " ".join((st.get("title") or "").split()).strip()
        publisher = st.get("publisher") or "Source"
        spoken = narration_line(title, st.get("incipit") or "", publisher)
        if not spoken:
            raise SystemExit(f"empty narration line for story {i}")
        topic = (st.get("topic") or "world").upper()
        items.append({
            "rank": i,
            "category": topic,
            "head": title,
            "spoken": spoken,
            "source": publisher,
            "publisher": publisher,
            "url": st["url"],
            "published_at": st.get("published_at") or "",
            "published_label": _published_label(st.get("published_at") or ""),
            "visual_type": "code_generated",
            "visual_license": "original_project_generated",
            "visual_attribution": "InformalBuff original code-generated graphic; no event footage or publisher image used",
            "verification": st.get("verification") or {},
        })
    hook_candidates = [i for i in items if len(str(i["head"]).split()) <= 14][:2]
    if len(hook_candidates) < 2:
        hook_candidates = items[:2]
    hook = f"Today: {_hook_phrase(str(hook_candidates[0]['head']))}. {_hook_phrase(str(hook_candidates[1]['head']))}. Eight more stories in one minute."
    brief = {
        "kind": "top10_live_v2",
        "edition": f"{date_label} • LIVE NEWS EDITION",
        "date_label": date_label,
        "generated_at": now.isoformat(timespec="seconds"),
        "feed_source": "FreeNewsAPI via existing cloud/make_reel.py client",
        "selection": {
            "topics": list(LIVE_TOPICS),
            "max_age_hours": MAX_AGE_HOURS,
            "max_per_topic": MAX_PER_TOPIC,
            "max_per_publisher": MAX_PER_PUBLISHER,
            "source_verification": "article URL fetched; title/incipit token match required",
            "visuals": "100% original code-generated graphics; publisher media ignored",
        },
        "hook": hook,
        "outro": "That's your live briefing. Stay curious.",
        "items": items,
    }
    out_path.write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n")
    return brief


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "live-brief.json"
    brief = build_live_brief(out)
    print(json.dumps({"stories": len(brief["items"]), "edition": brief["edition"], "hook": brief["hook"]}, indent=2))
