"""Buffer publishing adapter — disabled by default; testable with mocks.

No credentials are read here, no Buffer HTTP call is made, and live publishing
requires an explicit separate owner approval + live client implementation.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, asdict
from pathlib import Path


@dataclass
class Receipt:
    idempotency_key: str
    channel: str
    edition_id: str
    status: str
    post_id: str | None = None
    error: str | None = None


class LivePublishingDisabled(RuntimeError):
    pass


class FakeBufferClient:
    """In-memory mock used by tests; no network."""
    def __init__(self, fail_channels: set[str] | None = None):
        self.uploads = []
        self.posts = []
        self.fail_channels = fail_channels or set()

    def upload_asset(self, path: str, idempotency_key: str) -> str:
        self.uploads.append((path, idempotency_key))
        return "asset_" + idempotency_key[:12]

    def create_post(self, channel: str, asset_id: str, caption: str, idempotency_key: str) -> str:
        if channel in self.fail_channels:
            raise RuntimeError(f"mock failure for {channel}")
        self.posts.append((channel, asset_id, caption, idempotency_key))
        return "post_" + idempotency_key[:12]


class BufferPublisher:
    def __init__(self, client=None, allow_live: bool = False):
        self.client = client
        self.allow_live = allow_live
        self.receipts: list[Receipt] = []

    @staticmethod
    def key(edition_id: str, slot: str, channel: str, caption: str, asset_hash: str) -> str:
        return hashlib.sha256(f"{edition_id}|{slot}|{channel}|{caption}|{asset_hash}".encode()).hexdigest()[:24]

    def publish(self, items: list[dict], asset_path: str, captions: dict[str, str], asset_hash: str) -> list[Receipt]:
        if not self.allow_live:
            for it in items:
                cap = captions.get(it["channel"], "")
                k = self.key(it["edition_id"], it["slot"], it["channel"], cap, asset_hash)
                r = Receipt(k, it["channel"], it["edition_id"], "DRY_RUN")
                self.receipts.append(r)
            return self.receipts
        if self.client is None:
            raise LivePublishingDisabled("live publishing disabled: no approved live client")
        # Single asset upload, reused across channel posts where supported.
        asset_key = self.key("asset", "shared", "all", "", asset_hash)
        asset_id = self.client.upload_asset(asset_path, asset_key)
        for it in items:
            cap = captions.get(it["channel"], "")
            k = self.key(it["edition_id"], it["slot"], it["channel"], cap, asset_hash)
            if any(r.idempotency_key == k and r.status == "POSTED" for r in self.receipts):
                continue
            try:
                post_id = self.client.create_post(it["channel"], asset_id, cap, k)
                self.receipts.append(Receipt(k, it["channel"], it["edition_id"], "POSTED", post_id=post_id))
            except Exception as e:
                self.receipts.append(Receipt(k, it["channel"], it["edition_id"], "ERROR", error=str(e)[:180]))
        return self.receipts

    def write_receipts(self, path: Path) -> None:
        Path(path).write_text(json.dumps([asdict(r) for r in self.receipts], indent=2))
