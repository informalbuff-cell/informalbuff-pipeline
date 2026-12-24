#!/usr/bin/env python3
"""Phase 0: exactly one read-only Buffer GraphQL request.

Reads BUFFER_API_KEY and BUFFER_ORGANIZATION_ID from env. No retry. Never
prints the token or the raw response. Exits without making a request if the
organization id is missing.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

EXPECTED = {
    "instagram": "informal.buff",
    "facebook": "informal buff",
    "youtube": "informal buff",
}

QUERY = """
query Phase0Channels($organizationId: OrganizationId!) {
  channels(input: {organizationId: $organizationId}) {
    id
    name
    displayName
    service
    isQueuePaused
  }
}
"""


def main() -> int:
    key = os.environ.get("BUFFER_API_KEY", "").strip()
    org = os.environ.get("BUFFER_ORGANIZATION_ID", "").strip()
    if not key or not org:
        print(json.dumps({"status": "not_run", "reason": "BUFFER_API_KEY or BUFFER_ORGANIZATION_ID missing", "buffer_requests": 0}))
        return 2

    payload = json.dumps({"query": QUERY, "variables": {"organizationId": org}}).encode()
    req = urllib.request.Request(
        "https://api.buffer.com",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key, "User-Agent": "informalbuff-phase0/1"},
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            status = resp.status
            body = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        print(json.dumps({"status": "error", "http_status": e.code, "buffer_requests": 1, "error": "HTTP error"}))
        return 1
    except Exception as e:
        print(json.dumps({"status": "error", "buffer_requests": 1, "error": type(e).__name__}))
        return 1

    try:
        doc = json.loads(body)
    except Exception:
        print(json.dumps({"status": "error", "http_status": status, "buffer_requests": 1, "error": "invalid JSON"}))
        return 1
    if doc.get("errors"):
        first = doc["errors"][0] or {}
        print(json.dumps({"status": "error", "http_status": status, "buffer_requests": 1, "error": str(first.get("message", "GraphQL error"))[:160]}))
        return 1
    channels = ((doc.get("data") or {}).get("channels") or [])
    types = sorted({str(c.get("service") or "").lower() for c in channels if c.get("service")})
    matched = {}
    for service, expected in EXPECTED.items():
        matched[service] = any(
            str(c.get("service") or "").lower() == service
            and expected in (" ".join(str(c.get(k) or "") for k in ("name", "displayName")).lower())
            for c in channels
        )
    print(json.dumps({
        "status": "ok" if matched.get("instagram") and matched.get("facebook") and matched.get("youtube") else "mismatch",
        "http_status": status,
        "buffer_requests": 1,
        "channel_count": len(channels),
        "channel_types": types,
        "expected_matches": matched,
        "organization_id_present": True,
    }))
    return 0 if all(matched.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
