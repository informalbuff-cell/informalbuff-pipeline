"""Dormant provider-write guard.

Inject ledger and provider callback; no credentials, network client or activation.
A caller must separately enforce final user approval, release QA and owner checks.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable
from durable_ledger import PublicationLedger, key_for
from schedule import slot_for

@dataclass(frozen=True)
class GuardResult:
    status: str
    ack_hmac: str | None = None

def _time(value: str) -> datetime:
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("aware timestamp required")
    return dt.astimezone(timezone.utc)

def verify_buffer_ack(post: dict, *, channel_id: str, due_at: str, asset_id: str) -> str | None:
    """Exact positive acknowledgement, not mere HTTP success or a returned ID."""
    try:
        if not isinstance(post,dict) or not isinstance(post.get("id"),str) or not post["id"]:
            return None
        if not channel_id or not asset_id or post.get("channelId")!=channel_id:
            return None
        if post.get("status")!="scheduled" or _time(post["dueAt"])!=_time(due_at):
            return None
        ids=[a["id"] for a in post.get("assets",[])]
        if ids!=[asset_id]:
            return None
        return post["id"]
    except (TypeError,ValueError,KeyError,AttributeError):
        return None

def verify_youtube_ack(upload: dict, verify: dict, *, channel_id: str, due_at: str) -> str | None:
    """A private upload alone is not a confirmed scheduled YouTube publication."""
    try:
        ident=upload.get("video_id")
        if not isinstance(ident,str) or not ident or ident!=verify.get("video_id"):
            return None
        if not channel_id or verify.get("channel_id")!=channel_id:
            return None
        if verify.get("privacy")!="private" or _time(verify["publish_at"])!=_time(due_at):
            return None
        return ident
    except (TypeError,ValueError,KeyError,AttributeError):
        return None

def _clock(now):
    value=now()
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("aware clock required")
    return value.astimezone(timezone.utc)

def _guarded_write(ledger: PublicationLedger, *, slot_key: str, platform: str,
                  due_at: str, allowed: bool,
                  provider: Callable[[], str | None],
                  now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> GuardResult:
    """Single attempt. provider() must return only a validated provider receipt ID.
    
    No callbacks occur before durable claim CAS succeeds. On ambiguity, retain hold
    and never automatically reacquire, even if the provider actually succeeded.
    Returned receipts are HMAC only; no raw ID, caption, exception or account data.
    """
    if allowed is not True:
        return GuardResult("HELD_NOT_APPROVED")
    try:
        d,edition=slot_key.split(":")
        slot=slot_for(edition,local_date=d)
        if slot.slot_key!=slot_key or _time(due_at)!=_time(slot.due_utc):
            return GuardResult("HELD_SLOT_MISMATCH")
        if _clock(now)>=_time(due_at):
            return GuardResult("HELD_LATE_SLOT")
        key=key_for(ledger.secret,slot_key,platform)
        result=ledger.claim(slot_key,platform)
    except Exception:
        return GuardResult("HELD_LEDGER_UNAVAILABLE")
    if not result.acquired or result.claim is None:
        return GuardResult(result.status)
    claim=result.claim
    # A claim cannot be reused for any other slot/platform.
    if claim.key!=key:
        return GuardResult("HELD_CLAIM_MISMATCH")
    def hold():
        try: ledger.hold(claim)
        except Exception: pass
    try:
        if _clock(now)>=_time(due_at):
            hold()
            return GuardResult("HELD_LATE_AFTER_CLAIM")
        ident=provider()
        if not isinstance(ident,str) or not ident.strip():
            hold()
            return GuardResult("HELD_PROVIDER_UNVERIFIED")
        ack=hmac.new(ledger.secret,
            ("informalbuff-ack-v1\0"+key+"\0"+ident).encode(),
            hashlib.sha256).hexdigest()
        if not ledger.confirm(claim):
            hold()
            return GuardResult("HELD_CONFIRMATION_UNCERTAIN",ack)
        return GuardResult("CONFIRMED",ack)
    except Exception:
        hold()
        return GuardResult("HELD_PROVIDER_UNCERTAIN")

def guarded_buffer_post(ledger, *, slot_key, platform, due_at, allowed,
                        channel_id, upload, create, now=lambda:datetime.now(timezone.utc)):
    """upload() returns asset ID; create(asset_id) returns Buffer acknowledgement."""
    if platform not in {"instagram","facebook","youtube"} or not channel_id:
        return GuardResult("HELD_DESTINATION_INVALID")
    def operation():
        asset=upload()
        if not isinstance(asset,str) or not asset:
            return None
        # No post if generation/upload crossed the slot deadline.
        if _clock(now)>=_time(due_at):
            return None
        return verify_buffer_ack(create(asset),channel_id=channel_id,due_at=due_at,asset_id=asset)
    return _guarded_write(ledger,slot_key=slot_key,platform=platform,due_at=due_at,
                          allowed=allowed,provider=operation,now=now)

def guarded_youtube_post(ledger, *, slot_key,due_at,allowed,channel_id,upload,verify,
                         now=lambda:datetime.now(timezone.utc)):
    """upload() returns provider ID; verify(id) must prove scheduled slot and owner."""
    if not channel_id:
        return GuardResult("HELD_DESTINATION_INVALID")
    def operation():
        result=upload()
        ident=result.get("video_id")
        if not isinstance(ident,str) or not ident:
            return None
        return verify_youtube_ack(result,verify(ident),channel_id=channel_id,due_at=due_at)
    return _guarded_write(ledger,slot_key=slot_key,platform="youtube_long",due_at=due_at,
                          allowed=allowed,provider=operation,now=now)
