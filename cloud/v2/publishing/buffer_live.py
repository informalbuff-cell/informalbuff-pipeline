#!/usr/bin/env python3
"""Official Buffer API client (GraphQL + tus uploads) for InformalBuff v2.

Read-only `--check` is safe and prints only summary metadata. Any upload or
createPost call requires `live=True`, which the orchestrator only passes when
INFORMALBUFF_PUBLISHING_ENABLED=true. No token is ever logged.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"
ALLOWED_MEDIA = {".mp4", ".mov", ".m4v", ".webm"}


class LivePublishingDisabled(RuntimeError):
    pass


class BufferError(RuntimeError):
    pass


def _norm(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


EXPECTED_CHANNELS = {
    "instagram": ("informal.buff", "informal buff"),
    "facebook": ("informal buff",),
    "youtube": ("informal buff",),
}


def match_channels(channels: list[dict], approved_ids: dict | None = None) -> dict:
    out={}
    for service,names in EXPECTED_CHANNELS.items():
        wanted={_norm(n) for n in names}
        candidates=[c for c in channels if str(c.get("service") or "").lower()==service
                    and bool(wanted & {_norm(c.get("name") or ""),_norm(c.get("displayName") or "")})]
        if approved_ids is not None:
            expected=approved_ids.get(service)
            candidates=[c for c in candidates if expected and str(c.get("id"))==str(expected)]
        out[service]=candidates[0] if len(candidates)==1 else None
    return out

def build_post_input(channel: dict, text: str, asset_id: str, *, title: str = "", privacy: str = "private", due_at: str | None = None) -> dict:
    """Build the smallest supported createPost input for each service."""
    service = str(channel.get("service") or "").lower()
    if service not in {"instagram", "facebook", "youtube"}:
        raise BufferError(f"unsupported service {service}")
    if not channel.get("id"):
        raise BufferError("channel id missing")
    assets = [{"video": {"id": asset_id}}]
    inp = {"text": text, "channelId": channel["id"], "assets": assets, "schedulingType": "automatic"}
    if due_at:
        inp["mode"] = "customScheduled"
        inp["dueAt"] = due_at
    else:
        inp["mode"] = "addToQueue"
    if service == "instagram":
        inp["metadata"] = {"instagram": {"type": "reel", "shouldShareToFeed": True}}
    elif service == "facebook":
        inp["metadata"] = {"facebook": {"type": "reel"}}
    else:
        if not title:
            raise BufferError("YouTube title required")
        inp["metadata"] = {"youtube": {"title": title[:100], "categoryId": "25", "type": "short", "privacy": privacy, "madeForKids": False, "notifySubscribers": False}}
    return inp


class BufferClient:
    def __init__(self, api_key: str | None = None, *, graph=None, upload=None, live: bool = False):
        self.api_key = (api_key if api_key is not None else os.environ.get("BUFFER_API_KEY", "")).strip()
        self._graph = graph or self._http_graph
        self._upload = upload or self._http_upload
        self.live = live

    def _http_graph(self, query: str, variables: dict | None = None) -> dict:
        if not self.api_key:
            raise BufferError("BUFFER_API_KEY missing")
        body = json.dumps({"query": query, "variables": variables or {}}).encode()
        req = urllib.request.Request(API, data=body, headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", "User-Agent": "InformalBuff-v2/1.0"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise BufferError(f"Buffer GraphQL HTTP {e.code}") from None
        except Exception as e:
            raise BufferError(f"Buffer GraphQL {type(e).__name__}") from None
        try:
            d = json.loads(raw)
        except Exception:
            raise BufferError("Buffer GraphQL invalid JSON") from None
        if d.get("errors"):
            raise BufferError("Buffer GraphQL errors: " + "; ".join(str(x.get("message", ""))[:160] for x in d["errors"][:3]))
        return d.get("data") or {}

    def organizations(self) -> list[dict]:
        d = self._graph("query AccountOrgs { account { id organizations { id name } } }")
        return list((d.get("account") or {}).get("organizations") or [])

    def channels(self, org_id: str) -> list[dict]:
        q = """query Channels($org: OrganizationId!) { channels(input: {organizationId: $org}) { id name displayName service type descriptor scopes allowedActions isQueuePaused isLocked isDisconnected products externalLink } }"""
        d = self._graph(q, {"org": org_id})
        return list(d.get("channels") or [])

    def check(self, approved_org: str | None = None, approved_ids: dict | None = None, required: set[str] | None = None) -> dict:
        required=set(required or EXPECTED_CHANNELS)
        out={"ok":False,"live_eligible":False,"organizations":[],"channels":[]}
        if not required<=set(EXPECTED_CHANNELS): return out
        if self.live and (not approved_org or not isinstance(approved_ids,dict)
             or not all(approved_ids.get(s) for s in required)
             or len({str(approved_ids[s]) for s in required})!=len(required)):
            return out
        orgs=self.organizations()
        out["organizations"]=[{"id":o.get("id"),"name":o.get("name")} for o in orgs]
        candidates=[]
        for org in orgs:
            if approved_org is not None and str(org.get("id"))!=str(approved_org):continue
            chs=self.channels(str(org["id"]))
            matched=match_channels(chs,approved_ids)
            for c in chs:
                out["channels"].append({k:c.get(k) for k in ("id","name","displayName","service","type","isLocked","isQueuePaused","isDisconnected","allowedActions")})
            if all(matched.get(k) for k in required):
                candidates.append((org,matched))
        if len(candidates)!=1:
            out["reason"]="No unique approved organization and destinations"
            return out
        org,matched=candidates[0]
        out["organization_id"]=org["id"]
        out["matched"]=matched
        out["ok"]=True
        if self.live:
            out["live_eligible"]=all(
                matched[k].get("isLocked") is False and matched[k].get("isQueuePaused") is False
                and matched[k].get("isDisconnected") is False
                and "scheduleUpdates" in (matched[k].get("allowedActions") or [])
                for k in required)
            out["ok"]=out["live_eligible"]
        return out

    def _http_upload(self, path: Path, org_id: str) -> dict:
        data = path.read_bytes()
        if len(data) > 100 * 1024 * 1024:
            raise BufferError("single-request upload >100MB requires tus parts; not implemented")
        meta = f"filename {base64.b64encode(path.name.encode()).decode()},organizationId {base64.b64encode(org_id.encode()).decode()}"
        req = urllib.request.Request(UPLOADS, data=data, method="POST", headers={
            "Authorization": f"Bearer {self.api_key}", "Tus-Resumable": "1.0.0",
            "Content-Type": "application/offset+octet-stream", "Upload-Length": str(len(data)),
            "Upload-Metadata": meta, "User-Agent": "InformalBuff-v2/1.0",
        })
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                status = getattr(r, "status", 200)
                d = json.load(r)
        except urllib.error.HTTPError as e:
            raise BufferError(f"Buffer upload HTTP {e.code}") from None
        except Exception as e:
            raise BufferError(f"Buffer upload {type(e).__name__}") from None
        if status not in (200, 201) or not d.get("id"):
            raise BufferError("Buffer upload did not return asset id")
        if d.get("status") not in (None, "ready"):
            raise BufferError(f"Buffer asset not ready: {d.get('status')}")
        return d

    def upload_video(self, path: Path, org_id: str) -> dict:
        if not self.live:
            raise LivePublishingDisabled("Buffer upload requires live=True")
        path = Path(path)
        if path.suffix.lower() not in ALLOWED_MEDIA:
            raise BufferError("unsupported media extension")
        if not self.api_key:
            raise BufferError("BUFFER_API_KEY missing")
        d = self._upload(path, org_id)
        return {"asset_id": d["id"], "status": d.get("status"), "type": d.get("type"), "mimeType": d.get("mimeType"), "size": d.get("size"), "video": d.get("video")}

    def create_post(self, channel: dict, text: str, asset_id: str, *, title: str = "", privacy: str = "private", due_at: str | None = None) -> dict:
        if not self.live:
            raise LivePublishingDisabled("createPost requires live=True")
        inp = build_post_input(channel, text, asset_id, title=title, privacy=privacy, due_at=due_at)
        q = """mutation CreatePost($input: CreatePostInput!) { createPost(input: $input) { ... on PostActionSuccess { post { id text dueAt status assets { id mimeType } } } ... on MutationError { message } } }"""
        d = self._graph(q, {"input": inp})
        res = d.get("createPost") or {}
        if res.get("message"):
            raise BufferError("createPost: " + str(res["message"])[:240])
        post = res.get("post")
        if not post or not post.get("id"):
            raise BufferError("createPost returned no post id")
        return post


if __name__ == "__main__":
    if "--check" not in sys.argv:
        print("usage: buffer_live.py --check   (read-only)")
        sys.exit(2)
    try:
        summary = BufferClient().check()
        safe={"ok":summary.get("ok"),"live_eligible":False,"matched_services":[k for k,v in (summary.get("matched") or {}).items() if v],"organization_count":len(summary.get("organizations") or [])}
        print(json.dumps(safe,indent=2))
        sys.exit(0 if summary.get("ok") else 1)
    except BufferError as exc:
        print(json.dumps({"ok": False, "error": str(exc)[:300]}))
        sys.exit(1)
