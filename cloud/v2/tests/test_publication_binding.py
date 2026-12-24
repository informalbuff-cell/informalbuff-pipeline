import copy
import io
import threading
from datetime import datetime,timezone
from unittest.mock import patch
from durable_ledger import PublicationLedger,AmbiguousLedgerWrite
import publication_binding as binding
import publishing.buffer_live as buffer_live

NOW=lambda:datetime(2026,12,24,0,0,tzinfo=timezone.utc)
SLOT="2026-12-24"
ORG="synthetic-org"
IDS={"instagram":"fake-ig","facebook":"fake-fb","youtube":"fake-yt"}
CONFIG={"enabled":True,"dry_run":False,"approval_ref":"synthetic-approval","ledger_branch":"main",
        "buffer_organization_id":ORG,"channels":IDS,"youtube_short_privacy":"public"}
CAPTIONS={"instagram":"IG briefing","facebook":"FB briefing","youtube":"YT briefing","youtube_title":"Morning briefing"}

class FakeMedia:
    suffix=".mp4"
    def open(self,mode):return io.BytesIO(b"synthetic video payload")
    def is_file(self):return True

class FakeCAS:
    def __init__(self):
        self.state={"v":1,"r":{}};self.version=0;self.lock=threading.Lock();self.ambiguous=False
    def read(self):
        with self.lock:return f"{self.version:040x}",copy.deepcopy(self.state)
    def cas(self,expected,data):
        with self.lock:
            if expected!=f"{self.version:040x}":return False
            self.state=copy.deepcopy(data);self.version+=1
            if self.ambiguous:raise AmbiguousLedgerWrite("synthetic")
            return True

def setup(fault=None):
    store=FakeCAS();ledger=PublicationLedger(store,b"q"*32);calls=[];posts={}
    channels=[{"id":ident,"organizationId":ORG,"name":"Informal Buff","displayName":"Informal Buff",
               "service":p,"type":"business" if p=="instagram" else "page",
               "isLocked":False,"isQueuePaused":False,"isDisconnected":False,
               "allowedActions":["scheduleUpdates"],"metadata":{"defaultToReminders":False}}
               for p,ident in IDS.items()]
    def graph(query,variables=None):
        variables=variables or {}
        if "AccountOrgs" in query:return {"account":{"organizations":[{"id":ORG}]}}
        if "query Channels" in query:return {"channels":channels}
        if "ExactChannel" in query:
            c=next(c for c in channels if c["id"]==variables["id"])
            return {"channel":{**c,**({"isDisconnected":True} if fault=="disconnect" else {}),
                                     **({"metadata":{"defaultToReminders":True}} if fault=="notification" else {})}}
        if "mutation GuardedPost" in query:
            calls.append("create");i=variables["input"];ident=f"private-id-{len(calls)}"
            p=next(k for k,v in IDS.items() if v==i["channelId"])
            post={"id":ident,"channelId":i["channelId"],"channelService":p,"text":i["text"],
                  "status":"scheduled","schedulingType":"automatic","isCustomScheduled":True,
                  "dueAt":i["dueAt"],"assets":[{"id":i["assets"][0]["video"]["id"]}]}
            posts[ident]=post
            return {"createPost":{"__typename":"PostActionSuccess","post":post}}
        if "VerifyScheduledPost" in query:
            calls.append("verify");post=posts[variables["id"]]
            if fault=="timeout":raise TimeoutError("private details")
            if fault=="wrong_asset":post={**post,"assets":[{"id":"wrong"}]}
            if fault=="wrong_channel":post={**post,"channelId":"wrong"}
            if fault=="wrong_time":post={**post,"dueAt":"2026-12-25T01:30:00Z"}
            if fault=="wrong_mode":post={**post,"schedulingType":"notification"}
            return {"post":post}
        raise AssertionError("unexpected synthetic query")
    def upload(path,org):
        calls.append("upload");assert org==ORG
        return {"id":"synthetic-asset","status":"ready","mimeType":"video/mp4"}
    client=binding.StrictBufferClient("synthetic",graph=graph,upload=upload,live=True)
    args=dict(config=CONFIG,edition="morning",slot_date=SLOT,short_path=FakeMedia(),captions=CAPTIONS,
        ledger=ledger,buffer=client,approved=True,now=NOW,qa=lambda p,k:True)
    return store,calls,args

def run(args):
    with patch.object(binding,"Path",lambda x:x), patch.object(buffer_live,"Path",lambda x:x):return binding.execute_binding(**args)

def test_end_to_end_schedule_claim_upload_verify_confirm():
    store,calls,args=setup()
    first=run(args)
    assert first["ok"] and calls==["upload","create","verify"]*3
    assert len(store.state["r"])==3 and all(v["s"]=="C" for v in store.state["r"].values())
    assert "private-id" not in repr(first) and ORG not in repr(first)
    assert run(args)["ok"] and len(calls)==9

def test_ack_mismatch_and_timeout_hold_no_retry():
    for fault in ("wrong_asset","wrong_channel","wrong_time","wrong_mode","timeout"):
        store,calls,args=setup(fault)
        first=run(args)
        assert not first["ok"] and all(v["s"]=="H" for v in store.state["r"].values())
        assert len(calls)==9
        assert not run(args)["ok"] and len(calls)==9

def test_ambiguous_claim_never_uploads():
    store,calls,args=setup();store.ambiguous=True
    assert not run(args)["ok"] and calls==[]
    store.ambiguous=False
    assert not run(args)["ok"] and calls==[]

def test_preflight_blockers_never_claim_or_upload():
    for fault in ("disconnect","notification"):
        store,calls,args=setup(fault)
        assert run(args)["status"]=="HELD_PROVIDER_PREFLIGHT"
        assert calls==[] and store.version==0
    store,calls,args=setup()
    for updates in ({"approved":False},{"slot_date":None},{"qa":lambda p,k:False},
                    {"captions":{**CAPTIONS,"instagram":"PRIVATE TEST"}},
                    {"config":{**CONFIG,"youtube_short_privacy":"private"}},
                    {"config":{**CONFIG,"ledger_branch":"feat/informalbuff-2.0"}}):
        assert not run({**args,**updates})["ok"]
    assert calls==[] and store.version==0

def test_evening_direct_youtube_held_not_buffered():
    store,calls,args=setup()
    args.update(edition="evening",now=lambda:datetime(2026,12,24,12,0,tzinfo=timezone.utc))
    result=run(args)
    assert not result["ok"] and len(calls)==6
    assert result["results"][-1]=={"platform":"youtube_long","status":"HELD_YOUTUBE_OAUTH_REQUIRED"}

def test_dependency_factory_default_denies_without_secret_read_or_network():
    with patch.dict(binding.os.environ,{},clear=True):
        try:binding.dependencies_from_environment(CONFIG)
        except RuntimeError:pass
        else:raise AssertionError("unexpected dependency construction")
