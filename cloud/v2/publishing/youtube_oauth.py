#!/usr/bin/env python3
"""Official YouTube Data API v3 OAuth upload path for 16:9 long-form.

Credentials come only from YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN.
Default is dry-run; an actual upload requires live=True. Uploads are private.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
API_URL = "https://www.googleapis.com/youtube/v3/videos"


class YouTubeUploadDisabled(RuntimeError):
    pass


class YouTubeError(RuntimeError):
    pass


def credentials_present() -> bool:
    return all(bool(os.environ.get(k, "").strip()) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def build_metadata(title: str, description: str, privacy: str = "private", category_id: str = "25", tags: list[str] | None = None) -> dict:
    return {
        "snippet": {
            "title": title[:100].replace("<", " ").replace(">", " "),
            "description": description[:5000].replace("<", " ").replace(">", " "),
            "categoryId": str(category_id),
            "tags": tags or ["InformalBuff", "news"],
        },
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }


class YouTubeOAuth:
    def __init__(self, *, http_post=None, http_put=None, http_get=None):
        self.client_id = os.environ.get("YT_CLIENT_ID", "").strip()
        self.client_secret = os.environ.get("YT_CLIENT_SECRET", "").strip()
        self.refresh_token = os.environ.get("YT_REFRESH_TOKEN", "").strip()
        self._post = http_post or self._http_post
        self._put = http_put or self._http_put
        self._get = http_get or self._http_get

    def _http_post(self, url, body: bytes, headers: dict):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return getattr(r, "status", 200), dict(r.headers), json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf-8", "replace")[:400]

    def _http_put(self, url, body: bytes, headers: dict):
        req = urllib.request.Request(url, data=body, headers=headers, method="PUT")
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return getattr(r, "status", 200), dict(r.headers), json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode("utf-8", "replace")[:400]

    def _http_get(self, url, headers: dict):
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)

    def access_token(self) -> str:
        if not all([self.client_id, self.client_secret, self.refresh_token]):
            raise YouTubeError("YT_CLIENT_ID/YT_CLIENT_SECRET/YT_REFRESH_TOKEN missing")
        body = urllib.parse.urlencode({
            "client_id": self.client_id, "client_secret": self.client_secret,
            "refresh_token": self.refresh_token, "grant_type": "refresh_token",
        }).encode()
        status, _, d = self._post(TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"})
        if status != 200 or not isinstance(d, dict) or not d.get("access_token"):
            raise YouTubeError(f"OAuth token refresh failed HTTP {status}")
        return str(d["access_token"])

    def upload(self, path: Path, metadata: dict, *, live: bool = False) -> dict:
        path = Path(path)
        if not live:
            raise YouTubeUploadDisabled("YouTube upload requires live=True and explicit approval")
        if not path.exists() or path.suffix.lower() != ".mp4":
            raise YouTubeError("mp4 file required")
        token = self.access_token()
        payload = json.dumps(metadata).encode()
        headers = {
            "Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(path.stat().st_size),
        }
        url = UPLOAD_URL + "?" + urllib.parse.urlencode({"uploadType": "resumable", "part": "snippet,status"})
        status, resp_headers, body = self._post(url, payload, headers)
        if status not in (200, 201):
            raise YouTubeError(f"resumable init failed HTTP {status}")
        loc = None
        for k, v in resp_headers.items():
            if k.lower() == "location":
                loc = v
                break
        if not loc:
            raise YouTubeError("resumable upload URI missing")
        data = path.read_bytes()
        status, _, res = self._put(loc, data, {"Content-Type": "video/mp4", "Content-Length": str(len(data))})
        if status not in (200, 201) or not isinstance(res, dict) or not res.get("id"):
            raise YouTubeError(f"video upload failed HTTP {status}")
        return {"video_id": res["id"], "privacy": (res.get("status") or {}).get("privacyStatus", metadata.get("status", {}).get("privacyStatus")), "raw_status": status}

    def verify(self, video_id: str) -> dict:
        token = self.access_token()
        d = self._get(API_URL + "?" + urllib.parse.urlencode({"part": "snippet,status", "id": video_id}), {"Authorization": f"Bearer {token}"})
        items = d.get("items") or []
        if not items:
            raise YouTubeError("uploaded video not found")
        return {"video_id": video_id, "title": items[0].get("snippet", {}).get("title"), "privacy": items[0].get("status", {}).get("privacyStatus")}


if __name__ == "__main__":
    print(json.dumps({"credentials_present": credentials_present()}))
