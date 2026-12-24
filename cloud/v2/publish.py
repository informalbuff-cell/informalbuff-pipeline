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
import hashlib
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "publishing"))
from schedule import PLATFORMS, ReceiptStore, idempotency_key, load_config, slot_for, receipt_lock  # noqa: E402
from publishing.buffer_live import BufferClient, BufferError, LivePublishingDisabled  # noqa: E402
from publishing.youtube_oauth import YouTubeError, YouTubeOAuth, YouTubeUploadDisabled, build_metadata  # noqa: E402


def durable_ledger_ready() -> bool:
    """No verified transactional cross-run provider ledger is provisioned."""
    return False


def make_plan(edition: str, short_path: str, long_path: str | None, captions: dict, *, slot_date: str | None = None) -> list[dict]:
    slot = slot_for(edition, local_date=slot_date)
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


def _run(edition: str, short_path: str, long_path: str | None, config_path: str | None, receipts_path: str | None, live: bool = False, *, slot_date: str | None = None) -> dict:
    cfg = load_config(Path(config_path) if config_path else None)
    captions = {}
    slot_date=slot_for(edition,local_date=slot_date).local_date
    plan = make_plan(edition, short_path, long_path, captions,slot_date=slot_date)
    # fill captions from companion file if present
    for p in (Path(short_path).parent / "platform-captions.json", Path(short_path).parent / "captions.json"):
        if p.exists():
            try:
                captions = json.loads(p.read_text())
            except Exception:
                pass
    plan = make_plan(edition, short_path, long_path, captions,slot_date=slot_date)
    enabled = bool(cfg.get("enabled")) and cfg.get("dry_run", True) is False and bool(live) and os.environ.get("INFORMALBUFF_PUBLISHING_ENABLED", "").lower() == "true"
    summary = {"edition": edition, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "live": enabled, "dry_run": not enabled, "config_enabled": bool(cfg.get("enabled")), "plan": plan, "results": []}
    if not enabled:
        for item in plan:
            summary["results"].append({"idempotency_key": item["idempotency_key"], "platform": item["platform"], "status": "DRY_RUN"})
        if not captions:
            summary["warning"] = "no captions found yet; plan uses empty captions in dry-run"
        return summary
    # Internal entrypoint also fails closed: a local JSON receipt file is not a cross-run transaction ledger.
    if not durable_ledger_ready():
        summary["error"] = "Live held pending persistent transactional ledger and provider reconciliation"
        summary["live"] = False
        return summary
    if not receipts_path:
        summary["error"] = "Live requires approved durable receipts path"; return summary
    if any(datetime.fromisoformat(i["due_utc"]) <= datetime.now(timezone.utc) for i in plan):
        summary["error"] = "Past due slot; refusing live upload or publish"; return summary
    for item in plan:
        if not release_ready(Path(item["media"]), item["kind"]):
            summary["error"] = "Model and technical release QA not verified for media"; return summary
    store = ReceiptStore(Path(receipts_path))
    if all(store.should_skip(i["idempotency_key"]) for i in plan):
        summary["results"] = [{"platform":i["platform"],"idempotency_key":i["idempotency_key"],"status":"SKIPPED_IDEMPOTENT"} for i in plan]; return summary
    required={i["platform"] for i in plan if i["platform"] in ("instagram","facebook","youtube")}
    approved_org=cfg.get("buffer_organization_id")
    approved_ids=cfg.get("channels")
    if not approved_org or not isinstance(approved_ids,dict) or not all(isinstance(approved_ids.get(k),str) and approved_ids[k] for k in required):
        summary["error"]="Exact approved organization/channel IDs required";return summary
    bclient = BufferClient(live=True)
    check = bclient.check(approved_org=approved_org,approved_ids=approved_ids,required=required)
    if not check.get("ok"):
        summary["error"] = "Buffer channel check failed; refusing to publish"
        summary["buffer_check"] = check
        return summary
    org = check["organization_id"]
    matched = check["matched"]
    asset_id = None
    pending_short = [i for i in plan if i["kind"] == "short" and not store.should_skip(i["idempotency_key"])]
    if pending_short:
        short_item = pending_short[0]
        asset_key = idempotency_key(short_item["slot_key"], "buffer_asset")
        media = Path(short_item["media"])
        if not media.is_file():
            summary["error"] = "Short media missing"; return summary
        with media.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        previous = store.get(asset_key)
        if previous:
            receipt = previous.get("receipt") or {}
            if previous.get("status") != "ASSET_UPLOADED" or receipt.get("sha256") != digest or not receipt.get("asset_id"):
                summary["error"] = "Previous asset upload requires reconciliation"; return summary
            asset_id = receipt["asset_id"]
        else:
            if datetime.fromisoformat(short_item["due_utc"]) <= datetime.now(timezone.utc):
                summary["error"] = "Past due slot"; return summary
            store.mark(asset_key, "IN_FLIGHT", {"sha256":digest})
            try:
                up = bclient.upload_video(media, org)
                asset_id = up["asset_id"]
                store.mark(asset_key, "ASSET_UPLOADED", {"asset_id":asset_id,"sha256":digest})
                summary["upload"] = up
            except Exception as exc:
                store.hold(asset_key, type(exc).__name__)
                summary["error"] = "Buffer asset upload uncertain; reconcile before retry"; return summary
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
                if datetime.fromisoformat(item["due_utc"]) <= datetime.now(timezone.utc):
                    summary["error"]="Slot expired before create"; return summary
                store.mark(key,"IN_FLIGHT",{"due_utc":item["due_utc"],"asset_id":asset_id})
                post = bclient.create_post(ch, item["caption"], asset_id, title=title, privacy=str(cfg.get("youtube_short_privacy") or "private"), due_at=item["due_utc"])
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
                if datetime.fromisoformat(item["due_utc"]) <= datetime.now(timezone.utc):
                    summary["error"]="Slot expired before upload"; return summary
                store.mark(key,"IN_FLIGHT",{"due_utc":item["due_utc"]})
                res = yt.upload(Path(item["media"]), md, live=True)
                store.mark(key,"UPLOADED_PRIVATE",{"video_id":res["video_id"],"verification_pending":True})
                ver = yt.verify(res["video_id"])
                store.mark(key, "UPLOADED_PRIVATE", {"upload": res, "verify": ver})
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "UPLOADED_PRIVATE", "video_id": ver.get("video_id"), "privacy": ver.get("privacy")})
            except Exception as exc:
                store.hold(key, f"{type(exc).__name__}: {str(exc)[:180]}")
                summary["results"].append({"idempotency_key": key, "platform": item["platform"], "status": "UNCERTAIN", "error": str(exc)[:240]})
    return summary


def release_ready(path: Path, kind: str) -> bool:
    """Bind technical/model QA to exact video; fail closed on old or absent reports."""
    try:
        qa=json.loads((path.parent / ("long-render-qa.json" if kind=="long" else "render-qa.json")).read_text())
        public=json.loads((path.parent / "qa-summary-public.json").read_text())
        with path.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        return qa.get("release_ready") is True and qa.get("media_sha256")==digest and all(public.get("gates",{}).get(k) is True for k in ("technical","editorial","visual"))
    except (OSError, ValueError, TypeError):
        return False

def run(edition: str, short_path: str, long_path: str | None, config_path: str | None, receipts_path: str | None, live: bool = False, *, slot_date: str | None = None) -> dict:
    cfg = load_config(Path(config_path) if config_path else None)
    active = bool(live) and cfg.get("enabled") is True and cfg.get("dry_run", True) is False and os.environ.get("INFORMALBUFF_PUBLISHING_ENABLED","").lower()=="true"
    if not active:
        return _run(edition,short_path,long_path,config_path,receipts_path,live=False,slot_date=slot_date)
    if slot_date is None:
        return {"error":"Explicit frozen IST slot date required","live":False,"results":[]}
    try:slot_for(edition,local_date=slot_date)
    except ValueError:return {"error":"Invalid IST slot date","live":False,"results":[]}
    # No verified external transactional ledger exists. An env flag or local runner file is not durable multi-run state.
    return {"error":"Live held pending persistent transactional ledger and provider reconciliation","live":False,"results":[]}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edition", choices=["morning", "evening"], required=True)
    ap.add_argument("--short", required=True)
    ap.add_argument("--long", default="")
    ap.add_argument("--config", default="")
    ap.add_argument("--receipts", default="")
    ap.add_argument("--slot-date", default="",help="Frozen IST date YYYY-MM-DD; required for future live handoff")
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args()
    out = run(args.edition, args.short, args.long or None, args.config or None, args.receipts or None, live=args.live,slot_date=args.slot_date or None)
    print(json.dumps(out, indent=2))
    if out.get("error") or any(r.get("status","").startswith(("ERROR","UNCERTAIN","HELD","DISABLED")) for r in out.get("results",[])):
        sys.exit(1)


if __name__ == "__main__":
    main()
