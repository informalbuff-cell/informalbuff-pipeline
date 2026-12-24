#!/usr/bin/env python3
"""Canonical IST scheduler keys, slot plans and idempotent receipt store."""
from __future__ import annotations

import json
import fcntl
from contextlib import contextmanager
import os
import tempfile
from dataclasses import dataclass, asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
SLOTS = {
    "morning": {"hour": 7, "minute": 0, "label": "07:00 IST"},
    "evening": {"hour": 19, "minute": 0, "label": "19:00 IST"},
}
# Morning: short to Instagram/Facebook/YouTube Shorts; evening: short to IG/FB,
# long-form documentary to YouTube (separate official OAuth path).
PLATFORMS = {
    "morning": {"instagram": "short", "facebook": "short", "youtube": "short"},
    "evening": {"instagram": "short", "facebook": "short", "youtube_long": "long"},
}


@dataclass
class Slot:
    edition: str
    local_date: str
    due_utc: str
    slot_key: str

    def as_dict(self):
        return asdict(self)


def slot_for(edition: str, now: datetime | None = None, *, local_date: str | None = None) -> Slot:
    if edition not in SLOTS:
        raise ValueError(f"unknown edition {edition}")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None: raise ValueError("aware time required")
    now = now.astimezone(IST)
    spec = SLOTS[edition]
    d = date.fromisoformat(local_date) if local_date is not None else now.date()
    if local_date is not None and d.isoformat()!=local_date: raise ValueError("canonical ISO date required")
    due_local = datetime(d.year,d.month,d.day,spec["hour"],spec["minute"],tzinfo=IST)
    return Slot(
        edition=edition,
        local_date=due_local.strftime("%Y-%m-%d"),
        due_utc=due_local.astimezone(timezone.utc).isoformat(timespec="seconds"),
        slot_key=f"{due_local.strftime('%Y-%m-%d')}:{edition}",
    )


def idempotency_key(slot_key: str, platform: str) -> str:
    return f"{slot_key}:{platform}"


def load_config(path: Path | None = None) -> dict:
    p = path or (Path(os.environ["INFORMALBUFF_PUBLISH_CONFIG"]) if os.environ.get("INFORMALBUFF_PUBLISH_CONFIG") else None)
    if not p or not Path(p).is_file():
        return {"enabled": False, "dry_run": True, "buffer_organization_id": "", "channels": {}, "youtube": {"enabled": False}}
    cfg = json.loads(p.read_text())
    cfg.setdefault("enabled", False)
    cfg.setdefault("dry_run", True)
    return cfg


class ReceiptStore:
    """Durable slot+platform receipts. Writes are atomic; uncertain outcomes are held."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data = json.loads(self.path.read_text()) if self.path.exists() else {}

    def get(self, key: str) -> dict | None:
        return (self.data.get("receipts") or {}).get(key)

    def should_skip(self, key: str) -> bool:
        r = self.get(key)
        return bool(r and r.get("status") in {"POSTED", "SCHEDULED", "DRY_RUN", "UNCERTAIN", "UPLOADED_PRIVATE", "IN_FLIGHT"})

    def hold(self, key: str, reason: str = "") -> None:
        prev = self.get(key) or {}
        self._set(key, {"status": "UNCERTAIN", "reason": reason, "receipt":prev.get("receipt") or {}, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})

    def mark(self, key: str, status: str, receipt: dict | None = None) -> None:
        self._set(key, {"status": status, "receipt": receipt or {}, "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})

    def _set(self, key: str, value: dict) -> None:
        self.data.setdefault("receipts", {})[key] = value
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".receipts.", suffix=".json")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(self.data, f, indent=2, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            dfd = os.open(self.path.parent, os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


@contextmanager
def receipt_lock(path: Path):
    path=Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix+".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try: yield
        finally: fcntl.flock(lock, fcntl.LOCK_UN)

# Proposed pre-generation times; defining them does not activate any workflow.
CRON_EDITION={"30 23 * * *":"morning","30 11 * * *":"evening"}
def pregen_plan(cron: str, now: datetime | None = None) -> dict:
    if cron not in CRON_EDITION: raise ValueError("unknown pre-generation cron")
    now=now or datetime.now(timezone.utc)
    slot=slot_for(CRON_EDITION[cron],now)
    due=datetime.fromisoformat(slot.due_utc)
    ready=due-timedelta(hours=2)<=now<due
    return {**slot.as_dict(),"ready":ready,"reason":None if ready else "OUTSIDE_SLOT_WINDOW","publishing_enabled":False}

if __name__=="__main__":
    import argparse,sys
    ap=argparse.ArgumentParser(description="Dry-run frozen IST scheduling slot; never publishes")
    ap.add_argument("--cron",required=True,choices=list(CRON_EDITION))
    ap.add_argument("--at",default="")
    args=ap.parse_args()
    try:
        plan=pregen_plan(args.cron,datetime.fromisoformat(args.at) if args.at else None)
        print(json.dumps(plan,indent=2))
        sys.exit(0 if plan["ready"] else 2)
    except ValueError as exc:
        print(json.dumps({"ready":False,"reason":str(exc),"publishing_enabled":False}))
        sys.exit(2)
