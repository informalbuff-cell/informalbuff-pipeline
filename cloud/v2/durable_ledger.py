"""Inactive candidate: GitHub Contents API CAS for opaque publication receipts.

No initialization, scheduling, provider calls, or automatic reconciliation.
Publication remains blocked until a real authorized durable ledger is verified.
"""
from __future__ import annotations
import base64
import copy
import hashlib
import hmac
import json
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date

REPOSITORY="informalbuff-cell/informalbuff-pipeline"
LEDGER_PATH="state/publication-ledger.json"
ALLOWED_BRANCHES={"main","feat/informalbuff-2.0"}
PLATFORMS={"instagram","facebook","youtube","youtube_long","telegram"}
STATES={"A","C","H"}  # acquired/confirmed/hold, never raw provider IDs
MAX_BYTES=1_000_000
HEX64=re.compile(r"[0-9a-f]{64}\Z")
HEX32=re.compile(r"[0-9a-f]{32}\Z")
GIT_SHA=re.compile(r"[0-9a-f]{40}\Z")
class LedgerError(RuntimeError): pass
class AmbiguousLedgerWrite(LedgerError): pass

def validate(data: dict) -> dict:
    if not isinstance(data,dict) or set(data)!={"v","r"} or data["v"]!=1 or type(data["v"]) is not int or not isinstance(data["r"],dict):
        raise LedgerError("invalid ledger schema")
    for key,value in data["r"].items():
        if not isinstance(key,str) or not HEX64.fullmatch(key) or not isinstance(value,dict) or set(value)!={"s","n"}:
            raise LedgerError("nonopaque ledger record")
        if type(value.get("s")) is not str or value["s"] not in STATES or not isinstance(value.get("n"),str) or not HEX32.fullmatch(value["n"]):
            raise LedgerError("invalid ledger record")
    raw=json.dumps(data,separators=(",",":"),sort_keys=True).encode()
    if len(raw)>MAX_BYTES:raise LedgerError("ledger exceeds bounded size")
    return data

def key_for(secret: bytes, slot_key: str, platform: str) -> str:
    if not isinstance(secret,bytes) or len(secret)!=32:raise LedgerError("exact 32-byte HMAC key required")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}:(morning|evening)",slot_key) or platform not in PLATFORMS:
        raise LedgerError("invalid publication identity")
    try: date.fromisoformat(slot_key.split(":")[0])
    except ValueError: raise LedgerError("invalid slot date") from None
    return hmac.new(secret,("informalbuff-ledger-v1\0"+slot_key+"\0"+platform).encode(),hashlib.sha256).hexdigest()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class GitHubCAS:
    """Reads/writes only explicit known repository ledger file via Contents SHA CAS.
    The caller must provision the empty ledger and token separately with authorization.
    """
    def __init__(self, token: str, branch: str, opener=None):
        if not token or branch not in ALLOWED_BRANCHES:
            raise LedgerError("approved GitHub token and existing branch required")
        self.token=token
        self.branch=branch
        self.opener=opener or urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        self.url=f"https://api.github.com/repos/{REPOSITORY}/contents/{LEDGER_PATH}"
    def _request(self,method: str,body: dict|None=None) -> dict:
        url=self.url+("?"+urllib.parse.urlencode({"ref":self.branch}) if method=="GET" else "")
        req=urllib.request.Request(url,data=json.dumps(body,separators=(",",":")).encode() if body is not None else None,method=method,
            headers={"Authorization":"Bearer "+self.token,"Accept":"application/vnd.github+json",
                "X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"InformalBuff-Ledger/1"})
        try:
            with self.opener.open(req,timeout=30) as response:
                return json.loads(response.read(2_000_000))
        except urllib.error.HTTPError as exc:
            if method=="PUT" and exc.code==409:return {"conflict":True}
            if method=="PUT" and exc.code>=500:raise AmbiguousLedgerWrite("ledger write indeterminate") from None
            raise LedgerError("ledger request failed") from None
        except (OSError,ValueError,TypeError):
            if method=="PUT":raise AmbiguousLedgerWrite("ledger write indeterminate") from None
            raise LedgerError("ledger read failed") from None
    def read(self) -> tuple[str,dict]:
        response=self._request("GET")
        sha=response.get("sha")
        if response.get("type")!="file" or response.get("encoding")!="base64" or not isinstance(sha,str) or not GIT_SHA.fullmatch(sha):
            raise LedgerError("existing valid ledger required")
        try:
            raw=base64.b64decode("".join(response["content"].split()),validate=True)
            if len(raw)>MAX_BYTES:raise LedgerError("ledger exceeds bounded size")
            return sha,validate(json.loads(raw))
        except (KeyError,ValueError,TypeError):
            raise LedgerError("ledger content invalid") from None
    def cas(self,expected_sha: str,new_data: dict) -> bool:
        if not isinstance(expected_sha,str) or not GIT_SHA.fullmatch(expected_sha):
            raise LedgerError("existing ledger SHA required")
        raw=json.dumps(validate(new_data),separators=(",",":"),sort_keys=True).encode()
        payload={"message":"Update opaque publication receipt ledger","content":base64.b64encode(raw).decode(),
                 "sha":expected_sha,"branch":self.branch}
        response=self._request("PUT",payload)
        if response.get("conflict"):return False
        content=response.get("content") or {}
        if content.get("path")!=LEDGER_PATH or not isinstance(content.get("sha"),str) or not GIT_SHA.fullmatch(content["sha"]):
            raise AmbiguousLedgerWrite("ledger write not confirmed")
        return True

@dataclass(frozen=True)
class Claim:
    key: str
    nonce: str
@dataclass(frozen=True)
class ClaimResult:
    acquired: bool
    status: str
    claim: Claim|None=None

class PublicationLedger:
    def __init__(self,cas,secret: bytes,retries: int=4):
        if not isinstance(secret,bytes) or len(secret)!=32:raise LedgerError("exact 32-byte HMAC key required")
        self.cas,self.secret,self.retries=cas,secret,max(1,min(5,retries))
    def claim(self,slot_key: str,platform: str) -> ClaimResult:
        key=key_for(self.secret,slot_key,platform)
        nonce=secrets.token_hex(16)
        for _ in range(self.retries):
            try:
                sha,old=self.cas.read();validate(old)
                existing=old["r"].get(key)
                if existing:
                    return ClaimResult(False,"DUPLICATE_CONFIRMED" if existing["s"]=="C" else "HELD_NEEDS_RECONCILIATION")
                new=copy.deepcopy(old);new["r"][key]={"s":"A","n":nonce}
                if self.cas.cas(sha,validate(new)):
                    return ClaimResult(True,"ACQUIRED",Claim(key,nonce))
            except (LedgerError,OSError,ValueError,TypeError):
                return ClaimResult(False,"LEDGER_UNCERTAIN_HOLD")
        return ClaimResult(False,"CAS_CONFLICT_HOLD")
    def _transition(self,claim: Claim,state: str) -> bool:
        if state not in {"C","H"} or not HEX64.fullmatch(claim.key) or not HEX32.fullmatch(claim.nonce):
            raise LedgerError("invalid transition")
        for _ in range(self.retries):
            try:
                sha,old=self.cas.read();validate(old)
                record=old["r"].get(claim.key)
                if not record or record["n"]!=claim.nonce:return False
                if record["s"]==state:return True
                if record["s"]!="A":return False
                new=copy.deepcopy(old);new["r"][claim.key]={"s":state,"n":claim.nonce}
                if self.cas.cas(sha,validate(new)):return True
            except (LedgerError,OSError,ValueError,TypeError):return False
        return False
    def confirm(self,claim: Claim) -> bool:
        """Only call after a definitive provider acknowledgement; no automatic retry."""
        return self._transition(claim,"C")
    def hold(self,claim: Claim) -> bool:
        """Provider timeout or uncertain delivery blocks future claims."""
        return self._transition(claim,"H")
