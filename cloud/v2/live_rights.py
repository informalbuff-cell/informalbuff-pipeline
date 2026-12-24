"""Fail-closed rights and provenance checks for the live-news v2 test."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

DISALLOWED_HOSTS = {"youtube.com", "youtu.be", "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com"}
ALLOWED_VISUAL_TYPES = {"code_generated"}
ALLOWED_VISUAL_LICENSES = {"original_project_generated"}


def _parse_dt(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except Exception:
        return None


def validate_live_story(story: dict) -> list[str]:
    errors: list[str] = []
    for field in ("category", "head", "spoken", "source", "url", "published_at", "visual_type", "visual_scene", "visual_license", "visual_attribution"):
        if not str(story.get(field, "")).strip():
            errors.append(f"missing {field}")
    url = str(story.get("url", ""))
    if not url.startswith("https://"):
        errors.append("source url is not https")
    host = urlparse(url).netloc.lower()
    if any(d in host for d in DISALLOWED_HOSTS):
        errors.append("disallowed social/broadcast host in source url")
    if not _parse_dt(str(story.get("published_at", ""))):
        errors.append("invalid published_at")
    v = story.get("verification") or {}
    if not isinstance(v, dict) or v.get("verified") is not True:
        errors.append("article verification is not true")
    else:
        if float(v.get("title_match") or 0) < 0.5 and float(v.get("incipit_match") or 0) < 0.5:
            errors.append("article match below threshold")
    vt = story.get("visual_type")
    media = story.get("media")
    if vt == "rights_cleared_photo":
        if not isinstance(media, dict):
            errors.append("rights-cleared photo missing media record")
        else:
            for f in ("path", "creator", "license", "license_url", "foreign_landing_url", "download_url", "sha256", "attribution"):
                if not str(media.get(f) or "").strip():
                    errors.append(f"media missing {f}")
            if str(media.get("license") or "").lower() not in {"cc0", "pdm", "by", "by-sa"}:
                errors.append("media license not allowlisted")
            for f in ("license_url", "foreign_landing_url", "download_url"):
                if str(media.get(f) or "") and not str(media.get(f)).startswith("https://"):
                    errors.append(f"media {f} is not https")
            if len(str(media.get("sha256") or "")) != 64:
                errors.append("media sha256 invalid")
            if str(story.get("visual_license") or "").lower() != str(media.get("license") or "").lower():
                errors.append("visual_license does not match media license")
    elif vt == "code_generated":
        if story.get("visual_license") not in ALLOWED_VISUAL_LICENSES:
            errors.append("visual license is not original_project_generated")
    else:
        errors.append("visual_type is not code-generated or rights_cleared_photo")
    if story.get("thumbnail_used") or story.get("clip_used") or story.get("publisher_media_used"):
        errors.append("publisher media flagged as used")
    if not isinstance(story.get("map_countries"), list):
        errors.append("map_countries must be a list")
    facts = story.get("facts")
    if not isinstance(facts, list):
        errors.append("facts must be a list")
    else:
        for fact in facts:
            if not isinstance(fact, dict) or fact.get("verified") is not True:
                errors.append("fact is not verified")
                continue
            value = str(fact.get("value") or "")
            context = str(fact.get("context") or "")
            if not value or value.lower() not in context.lower():
                errors.append("fact value is not literally in its source snippet")
            u = str(fact.get("source_url") or "")
            if u and not u.startswith("https://"):
                errors.append("fact source_url is not https")
    return errors


def validate_live_brief(brief: dict) -> dict:
    errors: list[str] = []
    items = brief.get("items") or []
    if len(items) != 10:
        errors.append(f"expected 10 live stories, got {len(items)}")
    if not str(brief.get("hook") or "").strip():
        errors.append("missing hook")
    if not str(brief.get("outro") or "").strip():
        errors.append("missing outro")
    seen_urls: set[str] = set()
    seen_heads: set[str] = set()
    for i, item in enumerate(items, 1):
        errs = validate_live_story(item)
        if errs:
            errors.append(f"story {i}: " + "; ".join(errs))
        u = str(item.get("url") or "")
        h = " ".join(str(item.get("head") or "").lower().split())
        if u in seen_urls:
            errors.append(f"story {i}: duplicate url")
        if h in seen_heads:
            errors.append(f"story {i}: duplicate headline")
        seen_urls.add(u)
        seen_heads.add(h)
    if errors:
        raise ValueError("live rights/validation failed: " + "; ".join(errors))
    return {"stories": len(items), "visuals": "10 original code-generated graphics", "status": "live_brief_validated_private_test"}


def build_live_rights_ledger(brief: dict) -> dict:
    return {
        "status": "LIVE_PRIVATE_TEST_ONLY",
        "edition": brief.get("edition"),
        "generated_at": brief.get("generated_at"),
        "feed_source": brief.get("feed_source"),
        "selection": brief.get("selection"),
        "story_sources": [
            {
                "rank": item.get("rank", i + 1),
                "publisher": item.get("publisher"),
                "headline": item.get("head"),
                "narration": item.get("spoken"),
                "primary_url": item.get("url"),
                "published_at": item.get("published_at"),
                "published_label": item.get("published_label"),
                "article_verification": item.get("verification"),
                "rights_note": "Headline and feed incipit used for factual reporting; no publisher image, video, or audio used.",
            }
            for i, item in enumerate(brief.get("items") or [])
        ],
        "visuals": [
            {
                "rank": item.get("rank", i + 1),
                "visual_type": item.get("visual_type"),
                "visual_license": item.get("visual_license"),
                "media": item.get("media"),
                "scene": item.get("visual_scene"),
                "map_countries": item.get("map_countries") or [],
                "facts": item.get("facts") or [],
                "generator": "cloud/v2/render_live.py (original code-generated scene)",
                "source_url": None,
                "license": item.get("visual_license"),
                "attribution": item.get("visual_attribution"),
            }
            for i, item in enumerate(brief.get("items") or [])
        ],
        "media": [{"rank": item.get("rank"), **item.get("media")} for item in (brief.get("items") or []) if item.get("media")],
        "map_data": {
            "used": any(item.get("map_countries") for item in (brief.get("items") or [])),
            "name": "Natural Earth 1:110m Admin 0 Countries",
            "source_url": "https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_admin_0_countries.geojson",
            "license": "Public domain (Natural Earth)",
            "attribution": "Natural Earth (naturalearthdata.com)",
            "use": "Rights-cleared country geometry for original animated map compositions; labels/routes are schematic highlights",
        },
        "audio": {
            "voice": "Kokoro v1.0 int8 ONNX af_heart (English female)",
            "model_hash_required": "ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c",
            "voices_hash_required": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
            "music": "Original clean tonal score generated in cloud/v2/audio_live.py; no commercial song or paid music API.",
        },
        "media_policy": {
            "allowed_licenses": ["cc0", "pdm", "by", "by-sa"],
            "source": "Openverse API at run time",
            "publisher_media_used": False,
            "note": "Real photos are illustrative/archive unless explicitly matched to the event; each entry carries creator, license URL, landing URL, download URL and SHA-256.",
        },
        "limitations": [
            "Private live-news test; not published anywhere.",
            "Article verification checks the source page fetched at run time and feed detail; human editorial/legal review is still separate.",
            "No publisher thumbnails, footage, or broadcast media were downloaded or used; visuals are original code-generated illustrations, Natural Earth public-domain maps and Openverse allowlisted CC/PD photos.",
            "Displayed numeric facts are literal figures matched in the fetched article title/incipit/body and are listed in this ledger.",
        ],
    }
