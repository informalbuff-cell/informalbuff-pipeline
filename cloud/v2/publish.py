#!/usr/bin/env python3
"""Consolidated publishing orchestrator (default dry-run, all live paths disabled).

Morning: short → Buffer Instagram/Facebook/YouTube Shorts.
Evening: short → Buffer Instagram/Facebook; long 16:9 → official YouTube OAuth.
Telegram stays on the existing production reels-cloud path; this orchestrator
never posts to Telegram and never activates a schedule.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "publishing"))
from schedule import PLATFORMS, ReceiptStore, idempotency_key, load_config, slot_for  # noqa: E402
from publishing.buffer_live import BufferClient, BufferError, LivePublishingDisabled  # noqa: E402
from publishing.youtube_oauth import YouTubeError, YouTubeOAuth, YouTubeUploadDisabled, build_metadata  # noqa: E402


def make_plan(edition: str, short_path: str, long_path: str | None, captions: dict) -> list[dict]:
    slot = slot_for(edition)
    plan = []
    for platform, kind in PLATFORMS[edition].items():
        key = idempotency_key(slot.slot_key, platform)
        media = short_path if kind == "short" else (long_path or "")
        plan.append({
            "slot_key": slot.slot_key, "edition": edition, "platform": platform, "kind": kind,
            "idempotency_key": key, "media": media, "due_utc": slot.due_utc,
            "caption": str(captions.get(platform) or captions.get("youtube" if platform.startswith("youtube") else platform) or captions.get("default") or ""),
        })
    return plan


def run(edition: str, short_path: str, long_path: str | None, config_path: str | None, receipts_path: str | None, live: bool = False) -> dict:
    cfg = load_config(Path(config_path) if config_path else None)
    captions = {}
    plan = make_plan(edition, short_path, long_path, captions)
    # fill captions from companion file if present
    for p in (Path(short_path).parent / "platform-captions.json", Path(short_path).parent / "captions.json"):
        if p.exists():
            try:
                captions = json.loads(p.read_text())
            except Exception:
                pass
    plan = make_plan(edition, short_path, long_path, captions)
    enabled = bool(cfg.get("enabled")) and bool(live) and os.environ.get("INFORMALBUFF_PUBLISHING_ENABLED", "").lower() == "true"
    summary = {"edition": edition, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "live": enabled, "dry_run": not enabled, "config_enabled": bool(cfg.get("enabled")), "plan": plan, "results": []}
    if not enabled:
        for item in plan:
            summary["results"].append({"idempotency_key": item["idempotency_key"], "platform": item["platform"], "status": "DRY_RUN"})
        if not captions:
            summary["warning"] = "no captions found yet; plan uses empty captions in dry-run"
        return summary
    store = ReceiptStore(Path(receipts_path or "state/publish-receipts.json"))
    bclient = BufferClient(live=True)
    check = bclient.check()
    if not check.get("ok"):
        summary["error"] = "Buffer channel check failed; refusing to publish"
        summary["buffer_check"] = check
        return summary
    org = check["organization_id"]
    matched = check["matched"]
    asset_id = None
    short_item = next((i for i in plan if i["kind"] == "short"), None)
    if short_item:
        try:
            up = bclient.upload_video(Path(short_item["media"]), org)
            asset_id = up["asset_id"]
            summary["upload"] = up
        except Exception as exc:
            summary["error"] = f"Buffer upload failed: {type(exc).__name__}: {str(exc)[:200]}"
            return summary
    for item in plan:
        key = item["idempotency_key"]
        if item["platform"] in ("instagram", "facebook", "youtube"):
            if store.should_skip(key):
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "SKIPPED_IDEMPOTENT"})
                continue
            if not asset_id:
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "ERROR_NO_ASSET"})
                continue
            try:
                ch = matched[item["platform"]]
                title = captions.get("youtube_title") or (captions.get("default") or "InformalBuff briefing")[:95]
                post = bclient.create_post(ch, item["caption"], asset_id, title=title, privacy=str(cfg.get("youtube_short_privacy") or "private"))
                store.mark(key, "SCHEDULED", {"post": post, "asset_id": asset_id})
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "SCHEDULED", "post_id": post.get("id"), "dueAt": post.get("dueAt")})
            except Exception as exc:
                store.hold(key, f"{type(exc).__name__}: {str(exc)[:180]}")
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "UNCERTAIN", "error": str(exc)[:240]})
        elif item["platform"] == "youtube_long":
            if store.should_skip(key):
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "SKIPPED_IDEMPOTENT"})
                continue
            if not cfg.get("youtube", {}).get("enabled"):
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "DISABLED_YOUTUBE_LONG"})
                continue
            if not item["media"] or not Path(item["media"]).exists():
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "ERROR_NO_MEDIA"})
                continue
            try:
                yt = YouTubeOAuth()
                md = build_metadata(captions.get("youtube_title") or "InformalBuff Evening Briefing", captions.get("youtube") or "", privacy=str(cfg.get("youtube", {}).get("privacy") or "private"))
                res = yt.upload(Path(item["media"]), md, live=True)
                ver = yt.verify(res["video_id"])
                store.mark(key, "UPLOADED_PRIVATE", {"upload": res, "verify": ver})
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "UPLOADED_PRIVATE", "video_id": ver.get("video_id"), "privacy": ver.get("privacy")})
            except Exception as exc:
                store.hold(key, f"{type(exc).__name__}: {str(exc)[:180]}")
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "UNCERTAIN", "error": str(exc)[:240]})
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edition", choices=["morning", "evening"], required=True)
    ap.add_argument("--short", required=True)
    ap.add_argument("--long", default="")
    ap.add_argument("--config", default="")
    ap.add_argument("--receipts", default="")
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args()
    out = run(args.edition, args.short, args.long or None, args.config or None, args.receipts or None, live=args.live)
    print(json.dumps(out, indent=2))
    if out.get("error"):
        sys.exit(1)


if __name__ == "__main__":
    main()
