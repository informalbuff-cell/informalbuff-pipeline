"""Staged production binding, not wired to any scheduler or CLI.

No default live entrypoint. Dependency construction and execution require an
explicit final release config; tests inject fake CAS/GraphQL/upload only.
"""
from __future__ import annotations
import hashlib
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from durable_ledger import GitHubCAS, PublicationLedger
from publication_guard import guarded_buffer_post, verify_buffer_ack, GuardResult
from publishing.buffer_live import BufferClient, BufferError, build_post_input
from schedule import slot_for, PLATFORMS
from publish import release_ready

POST_FIELDS="id channelId channelService text dueAt status schedulingType isCustomScheduled assets { id mimeType }"
CHANNEL_FIELDS="""id organizationId service type isLocked isQueuePaused isDisconnected allowedActions
    metadata { ... on InstagramMetadata { defaultToReminders } ... on YoutubeMetadata { defaultToReminders } }"""

class StrictBufferClient(BufferClient):
    """Verify actual provider acknowledgement and a second independent read."""
    def approved_channel(self, org_id, platform, channel_id):
        q="query ExactChannel($id: ChannelId!) { channel(input: {id:$id}) { "+CHANNEL_FIELDS+" } }"
        obj=self._graph(q,{"id":channel_id}).get("channel")
        if not isinstance(obj,dict) or obj.get("id")!=channel_id or obj.get("organizationId")!=org_id or obj.get("service")!=platform:
            return None
        if any(obj.get(k) is not False for k in ("isLocked","isQueuePaused","isDisconnected")):
            return None
        if "scheduleUpdates" not in (obj.get("allowedActions") or []):
            return None
        kind=str(obj.get("type") or "").lower()
        if not kind or (platform=="instagram" and kind=="profile") or (platform=="facebook" and kind=="group"):
            return None
        if platform in {"instagram","youtube"} and (obj.get("metadata") or {}).get("defaultToReminders") is not False:
            return None
        return obj

    def create_and_verify(self, channel, text, asset, *, title, privacy, due_at):
        if not self.live:
            raise BufferError("explicit live client required")
        inp=build_post_input(channel,text,asset,title=title,privacy=privacy,due_at=due_at)
        q="mutation GuardedPost($input:CreatePostInput!) { createPost(input:$input) { __typename ... on PostActionSuccess { post { "+POST_FIELDS+" } } ... on MutationError { message } } }"
        value=self._graph(q,{"input":inp}).get("createPost") or {}
        if value.get("__typename")!="PostActionSuccess":
            return None
        created=value.get("post")
        def valid(p):
            return (isinstance(p,dict) and p.get("channelService")==channel["service"]
                and p.get("text")==text and p.get("schedulingType")=="automatic"
                and p.get("isCustomScheduled") is True and
                verify_buffer_ack(p,channel_id=channel["id"],due_at=due_at,asset_id=asset))
        ident=valid(created)
        if not ident:return None
        q="query VerifyScheduledPost($id:PostId!) { post(input:{id:$id}) { "+POST_FIELDS+" } }"
        verified=self._graph(q,{"id":ident}).get("post")
        return verified if valid(verified)==ident else None

def _approved(config):
    return (config.get("enabled") is True and config.get("dry_run") is False
            and isinstance(config.get("approval_ref"),str) and bool(config["approval_ref"].strip())
            and config.get("ledger_branch")=="main")

def dependencies_from_environment(config):
    """Construct only; caller must separately authorize deployment/entrypoint.
    This function never performs a network request or initializes a ledger.
    """
    if not _approved(config) or os.getenv("INFORMALBUFF_PUBLISHING_ENABLED")!="true":
        raise RuntimeError("Binding inactive; final release approval required")
    token=os.getenv("INFORMALBUFF_LEDGER_TOKEN","")
    hmac_hex=os.getenv("INFORMALBUFF_LEDGER_HMAC_HEX","")
    buffer_key=os.getenv("BUFFER_API_KEY","")
    if not token or not buffer_key or not re.fullmatch(r"[0-9a-fA-F]{64}",hmac_hex):
        raise RuntimeError("Approved ledger and Buffer credentials required")
    return PublicationLedger(GitHubCAS(token,"main"),bytes.fromhex(hmac_hex)),StrictBufferClient(buffer_key,live=True)

def execute_binding(config, *, edition, slot_date, short_path, captions,
                    ledger, buffer, approved=False, now=lambda:datetime.now(timezone.utc),
                    qa=release_ready):
    """Return only sanitized statuses and HMACs, never provider/account/media IDs.
    This function is deliberately not invoked by publish.py or any workflow.
    """
    if approved is not True or not _approved(config):
        return {"ok":False,"status":"HELD_NOT_APPROVED","results":[]}
    try:
        if not slot_date: raise ValueError("frozen IST date required")
        slot=slot_for(edition,local_date=slot_date)
        due=datetime.fromisoformat(slot.due_utc)
        current=now()
        if current.tzinfo is None or current.utcoffset() is None or not due-timedelta(hours=2)<=current<due:
            raise ValueError("outside pregen window")
        media=Path(short_path)
        if not qa(media,"short") or not media.is_file():raise ValueError("QA missing")
        with media.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        required={p for p,k in PLATFORMS[edition].items() if k=="short"}
        org=config.get("buffer_organization_id"); ids=config.get("channels")
        if not isinstance(org,str) or not org or not isinstance(ids,dict) or any(not isinstance(ids.get(p),str) or not ids[p] for p in required):
            raise ValueError("exact approved destinations required")
        if len({ids[p] for p in required})!=len(required):raise ValueError("duplicate destinations")
        if "youtube" in required and config.get("youtube_short_privacy")!="public":raise ValueError("public Shorts explicitly required")
        for p in required:
            text=captions.get(p)
            if not isinstance(text,str) or not text.strip() or "private test" in text.lower() or "not for publishing" in text.lower():
                raise ValueError("unapproved caption")
        if "youtube" in required and not str(captions.get("youtube_title") or "").strip():raise ValueError("missing title")
    except Exception:
        return {"ok":False,"status":"HELD_PREFLIGHT","results":[]}
    try:
        preflight=buffer.check(approved_org=org,approved_ids=ids,required=required)
        if not preflight.get("ok") or not preflight.get("live_eligible") or preflight.get("organization_id")!=org:
            raise ValueError("provider channel check failed")
        channels={p:buffer.approved_channel(org,p,ids[p]) for p in required}
        if not all(channels.values()):raise ValueError("automatic scheduling not verified")
    except Exception:
        return {"ok":False,"status":"HELD_PROVIDER_PREFLIGHT","results":[]}
    results=[]
    for platform,kind in PLATFORMS[edition].items():
        if kind=="long":
            # No Buffer landscape fallback; YouTube direct OAuth consent and channel read absent.
            results.append({"platform":platform,"status":"HELD_YOUTUBE_OAUTH_REQUIRED"})
            continue
        def upload():
            # Recheck same artifact after claim; no upload if changed or QA invalidated.
            with media.open("rb") as f: same=hashlib.file_digest(f,"sha256").hexdigest()==digest
            if not same or not qa(media,"short"):return None
            response=buffer.upload_video(media,org)
            if response.get("status")!="ready" or not str(response.get("mimeType") or "").startswith("video/"):
                return None
            return response.get("asset_id")
        def create(asset):
            return buffer.create_and_verify(channels[platform],captions[platform],asset,
                title=str(captions.get("youtube_title") or ""),privacy=str(config.get("youtube_short_privacy") or "private"),due_at=slot.due_utc)
        result=guarded_buffer_post(ledger,slot_key=slot.slot_key,platform=platform,due_at=slot.due_utc,
            allowed=True,channel_id=ids[platform],upload=upload,create=create,now=now)
        results.append({"platform":platform,"status":result.status,**({"ack_hmac":result.ack_hmac} if result.ack_hmac else {})})
    ok=all(r["status"] in {"CONFIRMED","DUPLICATE_CONFIRMED"} for r in results)
    return {"ok":ok,"status":"CONFIRMED_OR_DUPLICATE" if ok else "HELD_OR_PARTIAL","results":results}
