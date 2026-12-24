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
QUALITY_ATTEMPTS = 44
DISALLOWED_HOSTS = {"youtube.com", "youtu.be", "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com"}

EXTRA_BORING_RE = re.compile(
    r"\b(best|review|reviewed|tested|how to watch|horoscope|recipe|deals?|for sale|"
    r"black friday|cyber monday|gift guide|box office|celebrity|red carpet|dating|"
    r"relationship|kardashian|taylor swift|therapy lamps?|winter blues|streaming guide|"
    r"what to know|explainer|opinion|analysis|podcast|newsletter|quiz|crossword)\b|"
    r"\b(sciopen|transferred to|indexed in|impact factor|citation)\b",
    re.I,
)
LOW_VALUE_PUBLISHERS = ("eurekalert", "pr newswire", "business wire", "globenewswire")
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
                if any(p in (it.get("publisher") or "").lower() for p in LOW_VALUE_PUBLISHERS):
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
    # Retain only complete relevant feed sentences also found literally on the fetched publisher page.
    page_text = " ".join(html.unescape(body_text).lower().split())
    verified_context = []
    for sentence in extract_context_sentences(story.get("body") or "",story.get("title") or "",story.get("incipit") or "",limit=10):
        if " ".join(sentence["text"].lower().split()) in page_text:
            verified_context.append(dict(sentence,source_field="publisher_page"))
    # When feed text is abbreviated, assess actual source page paragraphs rather than inventing background.
    seen={x["text"].lower() for x in verified_context}
    for paragraph in re.findall(r"<p\b[^>]*>(.*?)</p>",raw,re.I|re.S):
        for sentence in extract_context_sentences(paragraph,story.get("title") or "",story.get("incipit") or "",limit=5):
            key=sentence["text"].lower()
            if key not in seen:
                verified_context.append(dict(sentence,source_field="publisher_page"))
                seen.add(key)
            if len(verified_context)>=10:break
        if len(verified_context)>=10:break
    return {
        "verified": True,
        "verified_context": verified_context,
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


def select_live_stories(accept=None,batch_accept=None) -> list[dict]:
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
        if len(chosen) >= (36 if batch_accept else 10) or attempts >= (QUALITY_ATTEMPTS if accept or batch_accept else ATTEMPTS):
            break
        if sensitive_mass_attack(it.get("title") or ""):
            continue
        topic = it.get("topic") or "world"
        pub = (it.get("publisher") or "unknown").strip().lower()
        if batch_accept is None and (by_topic.get(topic, 0) >= MAX_PER_TOPIC or by_pub.get(pub, 0) >= MAX_PER_PUBLISHER):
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
        story["body"] = str(det.get("body") or "")[:6000]
        story["thumbnail_ignored"] = bool(det.get("thumbnail"))
        verification = _verify_article(story)
        time.sleep(1.25)
        if not verification.get("verified"):
            print(f"[live] rejected unverified source: {story['title'][:60]} ({verification.get('error')})", flush=True)
            continue
        story["verification"] = verification
        if accept is not None:
            # Candidate review runs before admitting it or consuming category/publisher quotas.
            item = story_to_item(story,len(chosen)+1,strict_source=True)
            if len(chosen)>=7 and len({x["_accepted_item"]["visual_scene"] for x in chosen})<4 and item["visual_scene"] in {x["_accepted_item"]["visual_scene"] for x in chosen}:
                continue
            candidate = accept(item)
            if candidate is None:
                continue
            story["_accepted_item"] = candidate
        chosen.append(story)
        by_topic[topic] = by_topic.get(topic, 0) + 1
        by_pub[pub] = by_pub.get(pub, 0) + 1
        print(f"[live] verified {len(chosen):02d}: {story['title'][:80]}", flush=True)
    if batch_accept is not None:
        candidates=[story_to_item(st,i,strict_source=True) for i,st in enumerate(chosen,1)]
        admitted=batch_accept(candidates)
        if len(admitted)!=10:raise SystemExit("verified candidate pool did not produce ten fully approved stories; holding edition")
        previous={i:st for i,st in enumerate(chosen,1)}
        chosen=[dict(previous[item["rank"]],_accepted_item=item) for item in admitted]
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
    """Short, factual narration: complete headline clause + short attribution.

    Keeps scripts short enough for natural 0.86-speed Kokoro delivery; never
    cuts a sentence mid-clause just to fit a fixed audio cap.
    """
    title = _spoken_title(title)
    return f"{title}."


def _spoken_title(title: str) -> str:
    s = " ".join((title or "").split()).strip().strip("\"'“”")
    s = re.sub(r"\s+[-–—]\s+[^-–—]{1,45}$", "", s).strip()
    s = re.sub(r"\s*\.\.\.\s*.*$", "", s).strip()
    s = re.sub(r"\s*…\s*.*$", "", s).strip()
    if ":" in s:
        left, right = s.split(":", 1)
        if len(right.split()) >= 4:
            s = right.strip()
    if ";" in s:
        s = s.split(";", 1)[0].strip()
    max_words = 10
    if len(s.split()) > max_words:
        parts = [p.strip(" ,;") for p in re.split(r",\s+|\s+[—–-]\s+|\s+;\s+|\s+as\s+|\s+to\s+|\s+for\s+", s) if p.strip(" ,;")]
        good = [p for p in parts if 5 <= len(p.split()) <= max_words and p.split()[-1].lower().strip(".,;:") not in {"to", "of", "and", "by", "in", "on", "for", "with", "from", "that", "the", "a", "an", "as", "at", "is", "are", "was", "were"}]
        if good:
            s = max(good, key=len)
    words = s.split()
    if len(words) > max_words:
        words = words[:max_words]
        while len(words) > 5 and words[-1].lower().strip(".,;:") in {"to", "of", "and", "by", "in", "on", "for", "with", "from", "that", "the", "a", "an", "as", "at", "is", "are", "was", "were"}:
            words = words[:-1]
        s = " ".join(words)
    return s.rstrip(".!? ")


FACT_RE = re.compile(
    r"(?<![\w.])(\$?\d[\d,]*(?:\.\d+)?\s*(?:%|percent|km/h|kmh|kph|mph|billion|million|trillion|thousand|km|kilomet(?:er|re)s?|"
    r"miles?|years?|days?|hours?|minutes?|seconds?|people|tankers?|ships?|countries|tonnes?|tons?|degrees?|feet|metres?|meters?))",
    re.I,
)
COUNTRY_RULES = [
    (r"\biraq\b|\bbasra\b", "Iraq"),
    (r"\biran\b", "Iran"),
    (r"\bchina\b", "China"),
    (r"\bu\.s\.|\bunited states\b|\btrump\b|\bwashington\b|\bcongress\b", "United States of America"),
    (r"\bcuba\b", "Cuba"),
    (r"\bargentina\b", "Argentina"),
    (r"\bparaguay\b|\basunci[oó]n\b", "Paraguay"),
    (r"\bindia\b|\bdelhi\b|\bdeputy commissioner\b", "India"),
    (r"\bcambodia\b", "Cambodia"),
    (r"\bindonesia\b", "Indonesia"),
    (r"\bireland\b|\birish\b|\bcatherine connolly\b|\btriple lock\b", "Ireland"),
    (r"\buk\b|\bbritain\b|\bbritish\b", "United Kingdom"),
    (r"\bunited arab emirates\b|\buae\b|\bdubai\b|\babu dhabi\b", "United Arab Emirates"),
    (r"\bisrael\b|\bherzog\b|\bkatz\b", "Israel"),
    (r"\biran\b", "Iran"),
    (r"\bpalestine\b|\bgaza\b", "Palestine"),
    (r"\bukraine\b", "Ukraine"),
    (r"\brussia\b", "Russia"),
    (r"\bkyiv\b", "Ukraine"),
    (r"\bfrance\b", "France"),
    (r"\bgermany\b", "Germany"),
    (r"\bjapan\b", "Japan"),
    (r"\bsouth korea\b", "South Korea"),
    (r"\btaiwan\b", "Taiwan"),
    (r"\bmexico\b", "Mexico"),
    (r"\bbrazil\b", "Brazil"),
    (r"\bcanada\b|\bcanadian\b", "Canada"),
    (r"\baustralia\b|\baustralian\b", "Australia"),
    (r"\bbangladesh\b", "Bangladesh"),
    (r"\bsudan\b", "Sudan"),
    (r"\byemen\b|\btaiz\b", "Yemen"),
    (r"\bsuez\b", "Egypt"),
    (r"\bturkey\b|\btürkiye\b", "Turkey"),
    (r"\bpakistan\b", "Pakistan"),
    (r"\bnigeria\b", "Nigeria"),
    (r"\bkenya\b", "Kenya"),
]


def extract_facts(title: str, incipit: str, body: str) -> list[dict]:
    """Extract only figures that literally occur in the fetched source text."""
    facts: list[dict] = []
    seen: set[str] = set()
    sources = [("title", title), ("incipit", incipit)]
    for field, text in sources:
        for m in FACT_RE.finditer(text or ""):
            value = " ".join(m.group(0).split())
            key = value.lower()
            if key in seen or len(value) > 28:
                continue
            seen.add(key)
            a, b = max(0, m.start() - 48), min(len(text), m.end() + 48)
            snippet = " ".join((text[a:b] or "").split())
            if key not in snippet.lower():
                continue
            facts.append({
                "value": value,
                "context": snippet,
                "source_field": field,
                "verified": True,
                "source_url": "",
            })
            if len(facts) >= 2:
                return facts
    return facts


def find_countries(text: str) -> list[str]:
    hits: list[tuple[int, str]] = []
    t = (text or "").lower()
    for pattern, country in COUNTRY_RULES:
        m = re.search(pattern, t, re.I)
        if m and country not in [c for _, c in hits]:
            hits.append((m.start(), country))
    hits.sort(key=lambda x: x[0])
    return [c for _, c in hits[:2]]


def _has(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(r"\b" + re.escape(w) + r"\b", text, re.I) for w in words)


MAP_SCENES={"map_weather","map_tanker","map_geo","trade_chip"}
def verified_map_countries(title: str, incipit: str, scene: str) -> list[str]:
    """Only map a verified geographic subject, not incidental body mentions."""
    if scene not in MAP_SCENES:return []
    explicit=find_countries(title)
    if explicit:return explicit[:2] if scene in {"map_geo","trade_chip"} else explicit[:1] if len(explicit)==1 else []
    # For geographic events only, one unambiguous country in the verified incipit.
    hinted=find_countries(incipit)
    return hinted if scene in {"map_weather","map_tanker"} and len(hinted)==1 else []

def sensitive_mass_attack(title: str) -> bool:
    """Defer operationally sensitive mass-attack stories for human editorial review."""
    return bool(re.search(r"\b(?:shootings?|bombings?|stabbings?|gunman|gunmen|mass killing|mass murder|mass attack|massacre|terror(?:ist)? attack|mass casualty attack)\b",title or "",re.I))

def classify_scene(title: str, countries: list[str]) -> str:
    t = (title or "").lower()
    if _has(t, ("geomagnetic", "solar storm", "solar flare", "aurora", "coronal mass")):
        return "space"
    if _has(t, ("flood", "road closure", "detour", "storm", "blizzard", "wildfire", "earthquake", "cyclone", "hurricane", "weather")):
        return "map_weather"
    if _has(t, ("oil tanker", "tanker", "ship", "port", "strait", "naval")):
        return "map_tanker"
    if _has(t, ("rare earth", "chip bill", "chips bill", "semiconductor", "export ban", "rare-earth")):
        return "trade_chip"
    if _has(t, ("memristive", "on-chip", "hardware chip", "chip design", "chips")) or _has(t, ("chip",)) and _has(t, ("ai", "training", "memory", "processor", "export", "bill")):
        return "trade_chip"
    if _has(t, ("eurovision", "song contest", "film festival", "music festival")):
        return "culture"
    if _has(t, ("smart tv", "webos", "television", "streaming device", "media player", "smart tvs")):
        return "screen"
    if _has(t, ("gta", "rockstar", "gaming", "xbox", "console", "red dead", "video game")):
        return "console"
    if _has(t, ("iphone", "ios", "android", "phone", "patch", "vulnerability", "security update", "flaw")):
        return "phone"
    if _has(t, ("crypto", "bitcoin", "token", "venture", "blockchain", "stablecoin")):
        return "crypto"
    if _has(t, ("epstein", "files", "transparency", "reporter", "investigation", "documents", "leak")):
        return "documents"
    if _has(t, ("data breach", "breach", "cash machine", "personal data", "hacked", "cyber attack", "ransomware")) or ("data" in t and "accessed" in t):
        return "data_breach"
    if _has(t, ("slogan", "protest", "police arrest", "arrested", "demonstration", "rally")):
        return "protest"
    if _has(t, ("nasa", "rover", "mars", "space", "telescope", "planet", "astronaut", "supermoon", "spacecraft", "satellite")):
        return "space"
    if _has(t, ("hospital","health","medicine","medical","vaccine","disease","patients","public health","healthcare","hospice","palliative")):
        return "health"
    if _has(t, ("molecule", "optical tweezer", "quantum", "spin-squeezed", "atom", "physics", "fossil", "teeth", "hominin", "ancient", "study", "scientists")):
        return "science"
    if _has(t, ("inflation", "federal reserve", "fed's", "fed", "interest rate", "central bank", "economy", "market", "stocks", "tariff", "oil price")):
        return "finance"
    if _has(t, ("parliament", "bill", "court", "supreme", "election", "president", "minister", "senate", "government", "policy", "referendum")):
        return "parliament"
    if _has(t, ("power grid","electricity","power outage","energy","renewable","solar power","power station")):
        return "energy"
    if _has(t, ("railway","train","airport","airline","flight","transport","transit")):
        return "transport"
    if countries and _has(t, ("border","summit","diplomatic","exile","return home","cooperation","territorial","cross-border")):
        return "map_geo"
    return "generic"


def extract_context_sentences(body: str, title: str, incipit: str, limit: int = 4) -> list[dict]:
    """Return literal complete body sentences relevant to the headline."""
    raw = TAG_RE.sub(" ", body or "")
    raw = html.unescape(re.sub(r"\s+", " ", raw)).strip()
    key_tokens = _tokens(title)
    bad = ("subscribe", "newsletter", "sign up", "cookie", "advertisement", "read more", "click here",
           "all rights reserved", "copyright", "follow us", "download the app", "photo:", "image:")
    out: list[dict] = []
    for sent in re.split(r"(?<=[.!?])\s+", raw):
        s = " ".join(sent.split()).strip()
        if not s or s[-1] not in ".!?":
            continue
        words = s.split()
        if len(words) < 10 or len(words) > 38:
            continue
        low = s.lower()
        if any(b in low for b in bad):
            continue
        toks = _tokens(s)
        if key_tokens and not (toks & key_tokens):
            continue
        if s.lower() not in raw.lower():
            continue
        out.append({"text": s, "source_field": "body", "verified": True})
        if len(out) >= limit:
            break
    return out


def _hook_phrase(title: str) -> str:
    """Use a complete, short headline fragment: after a colon when available, else trimmed."""
    s = " ".join((title or "").split()).strip().strip("\"'“”")
    if ":" in s:
        left, right = s.split(":", 1)
        if len(right.split()) >= 5:
            s = right.strip()
    return _spoken_title(s)


def ensure_spoken_depth(items: list[dict], target_words: int = 98, max_words: int = 108) -> int:
    """Add one short literal body sentence to short-spoken stories up to target.

    Short headlines otherwise make the 60 s format under-run; only complete
    sentences already extracted and verified from the fetched article body are
    eligible. No invented filler.
    """
    total = sum(len(str(i.get("spoken") or "").split()) for i in items)
    if total >= target_words:
        return total
    cands = []
    for item in items:
        for c in item.get("context_sentences") or []:
            text = str(c.get("text") or "").strip()
            w = len(text.split())
            if c.get("verified") is True and 8 <= w <= 14 and text and text[-1] in ".!?":
                cands.append((w, item, text))
    cands.sort(key=lambda x: x[0])
    touched: set[int] = set()
    for w, item, text in cands:
        if total >= target_words:
            break
        if id(item) in touched or total + w > max_words:
            continue
        base = str(item.get("spoken") or "").rstrip(" .!?")
        item["spoken"] = f"{base}. {text}"
        total += w
        touched.add(id(item))
    return total


def adjust_short_script_for_duration(brief: dict, total: float) -> bool:
    """One bounded source-only script adjustment before picture; never speed up speech."""
    items=brief["items"]
    before=[str(i.get("spoken") or "") for i in items]
    if total>72.0:
        # Remove optional body sentences, preserving existing complete headline narration.
        for item in items:
            item["spoken"]=narration_line(item["head"],"",item.get("publisher",""))
    elif total<50.0:
        ensure_spoken_depth(items,target_words=110,max_words=120)
    else:
        return False
    return before!=[str(i.get("spoken") or "") for i in items]

def scene_category(scene: str) -> str:
    return {
        "health":"HEALTH","weather":"ENVIRONMENT","map_weather":"ENVIRONMENT","energy":"ENERGY",
        "transport":"TRANSPORT","map_tanker":"SHIPPING","map_geo":"WORLD","trade_chip":"TECHNOLOGY",
        "phone":"TECHNOLOGY","screen":"TECHNOLOGY","data_breach":"TECHNOLOGY","crypto":"BUSINESS","finance":"BUSINESS",
        "space":"SCIENCE","science":"SCIENCE","parliament":"POLITICS","protest":"POLITICS","culture":"CULTURE",
        "console":"GAMING","documents":"WORLD"
    }.get(scene,"NEWS")

def story_to_item(st: dict,i: int,strict_source=False) -> dict:
    title = " ".join((st.get("title") or "").split()).strip()
    publisher = st.get("publisher") or "Source"
    spoken = narration_line(title, st.get("incipit") or "", publisher)
    if not spoken:
        raise SystemExit(f"empty narration line for story {i}")
    topic = (st.get("topic") or "world").upper()
    body = st.get("body") or ""
    facts = extract_facts(title, st.get("incipit") or "", body)
    for fact in facts:
        fact["source_url"] = st["url"]
    headline_countries = find_countries(title)
    scene = classify_scene(title, headline_countries)
    countries = verified_map_countries(title, st.get("incipit") or "", scene)
    if scene in {"map_weather","map_tanker","map_geo"} and not countries:
        scene = "weather" if scene=="map_weather" else "generic"
    context_sentences = ((st.get("verification") or {}).get("verified_context") or []) if strict_source else extract_context_sentences(body,title,st.get("incipit") or "")
    return {
        "rank": i,
        "category": scene_category(scene) if strict_source else topic,
        "feed_topic": topic,
        "head": title,
        "spoken": spoken,
        "source": publisher,
        "publisher": publisher,
        "url": st["url"],
        "published_at": st.get("published_at") or "",
        "published_label": _published_label(st.get("published_at") or ""),
        "visual_type": "code_generated",
        "visual_scene": scene,
        "map_countries": countries,
        "facts": facts,
        "context_sentences": context_sentences,
        "visual_license": "original_project_generated",
        "visual_attribution": "InformalBuff original code-generated illustration/map composition; no event footage or publisher image used",
        "verification": {k:v for k,v in (st.get("verification") or {}).items() if k!="verified_context"},
    }

def build_live_brief(out_path: Path, accept=None,batch_accept=None) -> dict:
    stories = select_live_stories(accept,batch_accept) if accept or batch_accept else select_live_stories()
    now = _now()
    date_label = now.astimezone(IST).strftime("%d %b %Y").upper()
    items = [dict(st["_accepted_item"],rank=i) if "_accepted_item" in st else story_to_item(st,i) for i,st in enumerate(stories,1)]
    ensure_spoken_depth(items)
    if accept is not None or batch_accept is not None:
        if len({i["visual_scene"] for i in items})<4 or max((i.get("editorial_importance",0) for i in items if i["visual_scene"]!="generic"),default=0)<70:
            raise SystemExit("verified candidate pool did not meet visual/editorial diversity; holding edition")
        if sum(len(i.get("approved_long_summary","").split()) for i in items)<620:
            raise SystemExit("verified long context too short; holding edition")
    hook_candidates = [i for i in items if len(str(i["head"]).split()) <= 14][:2]
    if len(hook_candidates) < 2:
        hook_candidates = items[:2]
    top = hook_candidates[0]
    hook = f"{_hook_phrase(str(top['head']))}. Ten stories in one minute."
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
            "quality_category_basis": "verified scene-derived category, not feed query tag" if batch_accept else "feed topic",
            "max_per_publisher": MAX_PER_PUBLISHER,
            "source_verification": "article URL fetched; title/incipit token match required",
            "visuals": "original code-generated story scenes, Natural Earth public-domain maps where applicable; publisher media ignored",
        },
        "hook": hook,
        "outro": "That's your briefing. Sources are linked.",
        "items": items,
    }
    out_path.write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n")
    return brief


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "live-brief.json"
    brief = build_live_brief(out)
    print(json.dumps({"stories": len(brief["items"]), "edition": brief["edition"], "hook": brief["hook"]}, indent=2))
