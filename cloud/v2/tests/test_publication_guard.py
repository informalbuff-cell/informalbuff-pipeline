import copy
import threading
from datetime import datetime,timezone,timedelta
from durable_ledger import PublicationLedger,AmbiguousLedgerWrite
from publication_guard import guarded_buffer_post,guarded_youtube_post

class FakeCAS:
    def __init__(self):
        self.state={"v":1,"r":{}};self.version=0;self.lock=threading.Lock();self.ambiguous=False;self.fail_after_claim=False
    def read(self):
        with self.lock:return f"{self.version:040x}",copy.deepcopy(self.state)
    def cas(self,expected,data):
        with self.lock:
            if expected!=f"{self.version:040x}":return False
            if self.fail_after_claim and self.version>=1:raise AmbiguousLedgerWrite("fake")
            self.state=copy.deepcopy(data);self.version+=1
            if self.ambiguous:raise AmbiguousLedgerWrite("fake")
            return True

SLOT="2026-12-24:morning";DUE="2026-12-24T01:30:00+00:00"
NOW=lambda:datetime(2026,12,24,0,0,tzinfo=timezone.utc)
def setup():
    fake=FakeCAS();ledger=PublicationLedger(fake,b"x"*32)
    calls=[]
    def upload():calls.append("upload");return "asset-id"
    def create(asset):
        calls.append("create");return {"id":"private-provider-id","status":"scheduled","dueAt":DUE,"channelId":"channel-id","assets":[{"id":asset}]}
    return fake,ledger,calls,dict(slot_key=SLOT,platform="instagram",due_at=DUE,allowed=True,channel_id="channel-id",upload=upload,create=create,now=NOW)

def test_duplicate_held_at_durable_claim():
    fake,L,calls,args=setup()
    first=guarded_buffer_post(L,**args)
    assert first.status=="CONFIRMED" and len(first.ack_hmac)==64
    assert "private-provider-id" not in repr(first) and "private-provider-id" not in repr(fake.state)
    assert guarded_buffer_post(L,**args).status=="DUPLICATE_CONFIRMED"
    assert calls==["upload","create"]

def test_unapproved_and_mismatched_slot_no_calls():
    fake,L,calls,args=setup()
    assert guarded_buffer_post(L,**{**args,"allowed":False}).status=="HELD_NOT_APPROVED"
    assert guarded_buffer_post(L,**{**args,"due_at":"2026-12-25T01:30:00+00:00"}).status=="HELD_SLOT_MISMATCH"
    assert guarded_buffer_post(L,**{**args,"now":lambda:datetime.fromisoformat(DUE)}).status=="HELD_LATE_SLOT"
    assert not calls and fake.version==0

def test_ambiguous_claim_never_calls_provider():
    fake,L,calls,args=setup();fake.ambiguous=True
    assert guarded_buffer_post(L,**args).status=="LEDGER_UNCERTAIN_HOLD"
    fake.ambiguous=False
    assert guarded_buffer_post(L,**args).status=="HELD_NEEDS_RECONCILIATION"
    assert not calls

def test_bad_ack_held_no_repost():
    for mismatch in ({"channelId":"wrong"},{"dueAt":"2026-12-25T01:30:00Z"},{"status":"draft"},{"assets":[{"id":"wrong"}]},{"id":None}):
        fake,L,calls,args=setup()
        original=args["create"]
        args["create"]=lambda asset:{**original(asset),**mismatch}
        assert guarded_buffer_post(L,**args).status=="HELD_PROVIDER_UNVERIFIED"
        assert guarded_buffer_post(L,**args).status=="HELD_NEEDS_RECONCILIATION"
        assert calls==["upload","create"]

def test_provider_exception_and_confirm_failure_never_retry():
    fake,L,calls,args=setup()
    def broken(asset):calls.append("create");raise TimeoutError("private provider details")
    assert guarded_buffer_post(L,**{**args,"create":broken}).status=="HELD_PROVIDER_UNCERTAIN"
    assert guarded_buffer_post(L,**args).status=="HELD_NEEDS_RECONCILIATION"
    assert calls==["upload","create"]
    fake,L,calls,args=setup();fake.fail_after_claim=True
    assert guarded_buffer_post(L,**args).status=="HELD_CONFIRMATION_UNCERTAIN"
    fake.fail_after_claim=False
    assert guarded_buffer_post(L,**args).status=="HELD_NEEDS_RECONCILIATION"
    assert calls==["upload","create"]

def test_deadline_crossed_after_upload_no_post():
    fake,L,calls,args=setup()
    clocks=iter([NOW(),NOW(),datetime.fromisoformat(DUE)])
    assert guarded_buffer_post(L,**{**args,"now":lambda:next(clocks)}).status=="HELD_PROVIDER_UNVERIFIED"
    assert calls==["upload"]

def test_parallel_workers_one_provider_call():
    fake,L,calls,args=setup()
    barrier=threading.Barrier(2);out=[]
    def worker():
        barrier.wait();out.append(guarded_buffer_post(PublicationLedger(fake,b"x"*32),**args).status)
    ts=[threading.Thread(target=worker) for _ in range(2)]
    for t in ts:t.start()
    for t in ts:t.join()
    assert out.count("CONFIRMED")==1 and calls==["upload","create"]

def test_youtube_private_only_not_confirmed():
    fake,L,calls,_=setup();due="2026-12-24T13:30:00+00:00"
    args=dict(slot_key="2026-12-24:evening",due_at=due,allowed=True,channel_id="yt-owner",now=NOW,
        upload=lambda:{"video_id":"private-id"},verify=lambda ident:{"video_id":ident,"privacy":"private","channel_id":"yt-owner"})
    assert guarded_youtube_post(L,**args).status=="HELD_PROVIDER_UNVERIFIED"
    assert guarded_youtube_post(L,**args).status=="HELD_NEEDS_RECONCILIATION"
    fake,L,calls,_=setup();args["verify"]=lambda ident:{"video_id":ident,"privacy":"private","channel_id":"yt-owner","publish_at":due}
    assert guarded_youtube_post(L,**args).status=="CONFIRMED"
