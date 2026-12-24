#!/usr/bin/env python3
"""Rights-cleared real photo resolver for InformalBuff v2.

Searches Openverse for every story and admits only explicit commercial-use
licenses (CC0, Public Domain Mark, CC BY, CC BY-SA). Never uses publisher or
social media assets. If no relevant allowlisted image is found, the renderer
falls back to original maps/illustrations.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import time
from datetime import datetime, timezone
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

UA = "InformalBuffResearch/1.0 (InternalBuff private editorial test; contact: internal)"
OPENVERSE = "https://api.openverse.org/v1/images/"
COMMONS = "https://commons.wikimedia.org/w/api.php"
_OPENVERSE_DISABLED_UNTIL = 0.0
ALLOWED_LICENSES = {"cc0", "pdm", "by", "by-sa"}
# Generic real photos are only admitted where a clearly illustrative image is
# editorially appropriate. Person/politics/court/abstract stories use maps or
# original illustrations instead of unrelated stock photos.
ACCEPT_SCENES = {"map_weather", "data_breach", "screen", "phone", "space", "map_tanker", "protest", "culture", "console"}
STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "at", "by", "from", "with", "is", "are",
    "was", "were", "after", "over", "into", "as", "its", "it", "this", "that", "new", "says", "say", "said",
    "amid", "about", "will", "could", "would", "their", "his", "her", "they", "has", "have", "been", "more",
    "than", "first", "last", "year", "years", "today", "news", "update", "live", "report", "reports",
}
STOP_QUERY = STOP | {"referred", "announces", "reportedly", "outlines", "possible", "scenarios", "heading",
                     "spoils", "accessed", "adding", "weighs", "counter", "creating", "trapped", "becomes",
                     "longest", "operating", "surface", "mission", "says", "says:", "what", "when", "why"}


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 3 and w not in STOP_QUERY}


def query_terms(item: dict) -> list[str]:
    title = item.get("head") or ""
    countries = item.get("map_countries") or []
    scene = item.get("visual_scene") or "generic"
    country = countries[0] if countries else ""
    if scene == "map_tanker":
        return ["oil", "tanker"]
    if scene == "map_weather":
        t = title.lower()
        if "flood" in t or "detour" in t:
            return ["flood", "road"]
        return ["winter","storm"] if "winter" in t or "blizzard" in t else ["storm"]
    if scene == "parliament":
        return ["parliament", "building"]
    if scene == "phone":
        return ["smartphone", "security"]
    if scene == "screen":
        return ["smart", "television"]
    if scene == "data_breach":
        return ["cash", "machine", "atm"]
    if scene == "trade_chip":
        return ["semiconductor", "chip"]
    if scene == "space":
        t = title.lower()
        if "geomagnetic" in t or "solar" in t or "aurora" in t:
            return ["solar", "storm"]
        if "moon" in t or "lunar" in t:
            return ["moon", "nasa"]
        if "rover" in t or "mars" in t:
            return ["mars", "rover"]
        return ["nasa", "spacecraft"]
    if scene == "science":
        return ["optical", "tweezers"] if "tweezer" in title.lower() else ["science", "laboratory"]
    if scene == "finance":
        return ["federal", "reserve"] if "fed" in title.lower() or "inflation" in title.lower() else ["stock", "market"]
    words = [w for w in re.findall(r"[a-zA-Z]{4,}", title.lower()) if w not in STOP_QUERY]
    return words[:4]


def _both_text(r: dict) -> str:
    tags = " ".join(str(t.get("name", "")) for t in (r.get("tags") or []) if isinstance(t, dict))
    return " ".join([str(r.get("title") or ""), str(r.get("creator") or ""), tags, str(r.get("description") or "")]).lower()


def _relevant(terms: list[str], result: dict) -> bool:
    if not terms:
        return False
    # Match actual complete query words, including meaningful short terms such as oil.
    toks = set(re.findall(r"[a-z0-9]+",_both_text(result)))
    title_toks = set(re.findall(r"[a-z0-9]+",str(result.get("title") or "").lower()))
    hits = [t for t in terms if t.lower() in toks]
    title_hits = [t for t in terms if t.lower() in title_toks]
    # At least one query term must be in the asset title itself; this rejects
    # e.g. an oscilloscope teardown that merely mentions "chip" in its tags.
    if not title_hits:
        return False
    if len(terms) >= 3:
        return len(hits) >= 2
    return len(hits) == len(terms)


def _scene_relevant(item: dict, terms: list[str], result: dict) -> bool:
    if not _relevant(terms,result):return False
    scene=item.get("visual_scene")
    title=str(result.get("title") or "").lower()
    evidence=" ".join([title,str(result.get("description") or "").lower()])
    if scene in {"weather","generic"}:return False
    if scene=="map_weather":
        places=item.get("map_countries") or []
        if len(places)!=1:return False
        place=places[0].lower()
        aliases={"united states of america":["united states","usa"],"united kingdom":["united kingdom","britain","uk"],"australia":["australia","australian"],"canada":["canada","canadian"]}
        if not any(re.search(r"\b"+re.escape(alias)+r"\b",evidence) for alias in aliases.get(place,[place])):return False
    if scene=="space" and any(word in str(item.get("head") or "").lower() for word in ("geomagnetic","solar storm","aurora")):
        if not any(word in title for word in ("solar","geomagnetic","aurora","coronal","sun")):return False
        if any(word in title for word in ("cloud","thunderstorm","winter storm","rain","hurricane")):return False
    return True

def _search(terms: list[str]) -> list[dict]:
    global _OPENVERSE_DISABLED_UNTIL
    if time.time() < _OPENVERSE_DISABLED_UNTIL:
        return []
    params = {
        "q": " ".join(terms),
        "license": ",".join(sorted(ALLOWED_LICENSES)),
        "page_size": "8",
        "mature": "false",
    }
    for attempt in range(1, 3):
        try:
            req = urllib.request.Request(OPENVERSE + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                d = json.load(r)
            return list(d.get("results") or [])
        except urllib.error.HTTPError as exc:
            print(f"[media] Openverse HTTP {exc.code} for {terms} (attempt {attempt})", flush=True)
            if exc.code in (429, 403):
                _OPENVERSE_DISABLED_UNTIL = time.time() + 180
                return []
            return []
        except Exception as exc:
            print(f"[media] Openverse search failed for {terms}: {type(exc).__name__}", flush=True)
            return []
    return []


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def parse_wikimedia_license(short: str) -> tuple[str, str, str] | None:
    """Map a Commons license short name to (canonical, version, license_url)."""
    s = (short or "").strip()
    low = s.lower()
    if "nc" in re.split(r"[^a-z0-9]+", low) or "nd" in re.split(r"[^a-z0-9]+", low) or "noncommercial" in low:
        return None
    if low.startswith("cc0") or "public domain" in low or low.startswith("pdm"):
        return ("cc0", "", "https://creativecommons.org/publicdomain/zero/1.0/") if low.startswith("cc0") else ("pdm", "", "https://creativecommons.org/publicdomain/mark/1.0/")
    m = re.search(r"cc\s*by(\s*-\s*sa)?\s*(\d\.\d)", low)
    if not m:
        return None
    sa = bool(m.group(1))
    ver = m.group(2)
    kind = "by-sa" if sa else "by"
    return kind, ver, f"https://creativecommons.org/licenses/{'by-sa' if sa else 'by'}/{ver}/"


def _wikimedia_search(terms: list[str]) -> list[dict]:
    out: list[dict] = []
    for query in (" ".join(terms) + " filetype:bitmap", " ".join(terms)):
        params = {
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": "6",
            "gsrsearch": query, "gsrlimit": "8",
            "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": "1600",
        }
        try:
            req = urllib.request.Request(COMMONS + "?" + urllib.parse.urlencode(params), headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
        except Exception as exc:
            print(f"[media] Wikimedia Commons search failed for {query}: {type(exc).__name__}", flush=True)
            continue
        if d.get("error"):
            print(f"[media] Wikimedia Commons API error for {query}: {str(d['error'].get('code'))[:80]}", flush=True)
            continue
        for page in ((d.get("query") or {}).get("pages") or {}).values():
            ii = (page.get("imageinfo") or [{}])[0]
            mime = str(ii.get("mime") or "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            md = ii.get("extmetadata") or {}
            short = str((md.get("LicenseShortName") or {}).get("value") or "")
            parsed = parse_wikimedia_license(short)
            if not parsed:
                continue
            lic, ver, lic_url = parsed
            creator = _strip_html(str((md.get("Artist") or {}).get("value") or "")) or str(ii.get("user") or "").strip()
            landing = str(ii.get("descriptionurl") or "").strip()
            url = str(ii.get("thumburl") or ii.get("url") or "").strip()
            if not creator or not landing.startswith("https://") or not url.startswith("https://"):
                continue
            out.append({
                "id": page.get("pageid"), "title": page.get("title") or "", "creator": creator,
                "license": lic, "license_version": ver, "license_url": lic_url,
                "foreign_landing_url": landing, "url": url, "source": "Wikimedia Commons",
                "description": _strip_html(str((md.get("ImageDescription") or {}).get("value") or "")),
                "tags": [], "source_api": "Wikimedia Commons",
            })
        if out:
            break
    return out


def _download(url: str, dest: Path) -> tuple[int, int, str] | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=35) as r:
            raw = r.read(14 * 1024 * 1024)
        if len(raw) < 5000:
            return None
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im).convert("RGB")
        if im.width < 700 or im.height < 450:
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=90, optimize=True)
        return im.width, im.height, hashlib.sha256(dest.read_bytes()).hexdigest()
    except Exception as exc:
        print(f"[media] download failed: {type(exc).__name__}", flush=True)
        return None


def resolve_media(brief: dict, work: Path, out_dir: Path, ledger_path: Path) -> dict:
    """Attach at most one allowlisted real photo per story; fail closed to scenes."""
    work = Path(work)
    media_dir = work / "media"
    media_ledger = []
    used_urls: set[str] = set()
    for item in brief.get("items") or []:
        scene = item.get("visual_scene") or "generic"
        eligible = scene in ACCEPT_SCENES
        terms = query_terms(item)[:3]
        chosen = None
        for terms_try in ([terms] if (terms and eligible) else []):
            if not terms_try:
                continue
            candidate_sets = [("Openverse", _search(terms_try)), ("Wikimedia Commons", _wikimedia_search(terms_try))]
            for api_name, results in candidate_sets:
                for r in results:
                    lic = str(r.get("license") or "").lower()
                    if lic not in ALLOWED_LICENSES:
                        continue
                    if not _scene_relevant(item, terms_try, r):
                        continue
                    creator = str(r.get("creator") or "").strip()
                    landing = str(r.get("foreign_landing_url") or "").strip()
                    url = str(r.get("url") or "").strip()
                    if not creator or not landing.startswith("https://") or not url.startswith("https://"):
                        continue
                    if url in used_urls:
                        continue
                    dest = media_dir / f"{int(item.get('rank', 1)):02d}.jpg"
                    got = _download(url, dest)
                    if not got:
                        continue
                    w, h, sha = got
                    rel = dest.relative_to(work).as_posix()
                    attribution = f"{creator} • {lic.upper()} {r.get('license_version') or ''} • {api_name}".strip()
                    chosen = {
                        "path": rel,
                        "type": "photo",
                        "source_api": api_name,
                        "source": r.get("source") or api_name,
                        "title": r.get("title") or "",
                        "creator": creator,
                        "license": lic,
                        "license_version": r.get("license_version") or "",
                        "license_url": r.get("license_url") or "",
                        "foreign_landing_url": landing,
                        "download_url": url,
                        "width": w,
                        "height": h,
                        "sha256": sha,
                        "attribution": attribution,
                        "event_specific": False,
                        "label": "RIGHTS-CLEARED PHOTO • ILLUSTRATIVE / ARCHIVE",
                        "evidence": f"{api_name} API result at run time; explicit license in allowlist; downloaded and decoded by pipeline",
                    }
                    break
                if chosen:
                    break
            if chosen:
                break
            time.sleep(0.8)
        time.sleep(1.4)
        if chosen:
            used_urls.add(chosen["download_url"])
            item["media"] = chosen
            item["visual_type"] = "rights_cleared_photo"
            item["visual_license"] = chosen["license"]
            item["visual_attribution"] = chosen["attribution"]
            media_ledger.append({"rank": item.get("rank"), **chosen})
            print(f"[media] photo {item.get('rank'):02d} {chosen['license']} {chosen['creator']} -> {chosen['path']}", flush=True)
        else:
            item.pop("media", None)
            print(f"[media] no matching allowlisted photo for story {item.get('rank')}; using original scene {item.get('visual_scene')}", flush=True)
    # Persist the updated brief and enriched ledger.
    (work / "live-brief.json").write_text(json.dumps(brief, indent=2, ensure_ascii=False) + "\n")
    raw = json.loads((work / "live-brief.json").read_text())
    if ledger_path.exists():
        ledger = json.loads(ledger_path.read_text())
    else:
        ledger = {}
    ledger["media"] = media_ledger
    ledger["media_policy"] = {
        "allowed_licenses": sorted(ALLOWED_LICENSES),
        "source": "Openverse API and Wikimedia Commons API",
        "publisher_media_used": False,
        "note": "Real photos are illustrative/archive unless explicitly matched to the event; every entry carries creator, license URL, landing URL, download URL and SHA-256.",
    }
    ledger_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n")
    return raw


if __name__ == "__main__":
    print("media_resolver is invoked by run_live.py")
