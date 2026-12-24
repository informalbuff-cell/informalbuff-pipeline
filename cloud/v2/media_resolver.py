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
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

UA = "InformalBuffResearch/1.0 (InternalBuff private editorial test; contact: internal)"
OPENVERSE = "https://api.openverse.org/v1/images/"
ALLOWED_LICENSES = {"cc0", "pdm", "by", "by-sa"}
# Generic real photos are only admitted where a clearly illustrative image is
# editorially appropriate. Person/politics/court/abstract stories use maps or
# original illustrations instead of unrelated stock photos.
ACCEPT_SCENES = {"map_weather", "data_breach", "screen", "phone", "space", "science", "trade_chip", "map_tanker", "protest", "culture", "console"}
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
            return [w for w in (country, "flood", "road") if w]
        return [w for w in (country, "winter", "storm") if w]
    if scene == "parliament":
        return ["parliament", "building"]
    if scene == "phone":
        return ["smartphone", "security"]
    if scene == "screen":
        return ["smart", "television"]
    if scene == "data_breach":
        return ["cash", "machine", "atm"]
    if scene == "trade_chip":
        return [w for w in (country, "semiconductor", "chip") if w]
    if scene == "space":
        return ["mars", "rover"] if "rover" in title.lower() or "mars" in title.lower() else ["space", "telescope"]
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
    toks = _tokens(_both_text(result))
    hits = [t for t in terms if t.lower() in toks]
    if len(terms) >= 3:
        return len(hits) >= 2
    return len(hits) >= max(1, len(terms) - 1)


def _search(terms: list[str]) -> list[dict]:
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
            if exc.code == 429 and attempt == 1:
                time.sleep(10)
                continue
            return []
        except Exception as exc:
            print(f"[media] Openverse search failed for {terms}: {type(exc).__name__}", flush=True)
            return []
    return []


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
        for terms_try in ([terms] if terms else []):
            if not terms_try:
                continue
            results = _search(terms_try)
            for r in results:
                if not eligible:
                    break
                lic = str(r.get("license") or "").lower()
                if lic not in ALLOWED_LICENSES:
                    continue
                if not _relevant(terms_try, r):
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
                attribution = f"{creator} • {lic.upper()} {r.get('license_version') or ''} • {r.get('source') or 'Openverse'}".strip()
                chosen = {
                    "path": rel,
                    "type": "photo",
                    "source_api": "Openverse",
                    "source": r.get("source") or "",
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
                    "evidence": "Openverse API result at run time; explicit license in allowlist; downloaded and decoded by pipeline",
                }
                break
            if chosen:
                break
            time.sleep(1.0)
        time.sleep(2.2)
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
        "source": "Openverse API",
        "publisher_media_used": False,
        "note": "Real photos are illustrative/archive unless explicitly matched to the event; every entry carries creator, license URL, landing URL, download URL and SHA-256.",
    }
    ledger_path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n")
    return raw


if __name__ == "__main__":
    print("media_resolver is invoked by run_live.py")
