import base64,copy,json,sys,threading
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from durable_ledger import PublicationLedger,GitHubCAS,LedgerError,AmbiguousLedgerWrite,key_for,validate,LEDGER_PATH

class FakeCAS:
    def __init__(self):
        self.state={"v":1,"r":{}};self.version=0;self.lock=threading.Lock();self.conflicts=0;self.ambiguous=False
    def read(self):
        with self.lock:return f"{self.version:040x}",copy.deepcopy(self.state)
    def cas(self,expected,data):
        with self.lock:
            if expected!=f"{self.version:040x}":return False
            if self.conflicts:
                self.conflicts-=1;return False
            self.state=copy.deepcopy(data);self.version+=1
            if self.ambiguous:raise AmbiguousLedgerWrite("test")
            return True

KEY=b"t"*32
SLOT="2026-12-24:morning"

def test_hmac_identity_is_opaque_and_stable():
    key=key_for(KEY,SLOT,"instagram")
    assert len(key)==64 and SLOT not in key and "instagram" not in key
    assert key==key_for(KEY,SLOT,"instagram") and key!=key_for(b"x"*32,SLOT,"instagram")
    with pytest.raises(LedgerError):key_for(b"short",SLOT,"instagram")
    with pytest.raises(LedgerError):key_for(KEY,"2026-99-99:morning","instagram")

def test_cross_worker_race_one_claim():
    fake=FakeCAS()
    workers=[PublicationLedger(fake,KEY),PublicationLedger(fake,KEY)]
    barrier=threading.Barrier(2)
    results=[]
    def go(worker):
        barrier.wait();results.append(worker.claim(SLOT,"instagram"))
    threads=[threading.Thread(target=go,args=(w,)) for w in workers]
    for t in threads:t.start()
    for t in threads:t.join()
    assert sum(r.acquired for r in results)==1
    assert len(fake.state["r"])==1

def test_confirmed_and_uncertain_never_repost():
    fake=FakeCAS();L=PublicationLedger(fake,KEY)
    claim=L.claim(SLOT,"instagram").claim
    assert claim and L.confirm(claim)
    assert L.claim(SLOT,"instagram").status=="DUPLICATE_CONFIRMED"
    uncertain=L.claim(SLOT,"facebook").claim
    assert uncertain and L.hold(uncertain)
    assert L.claim(SLOT,"facebook").status=="HELD_NEEDS_RECONCILIATION"
    assert not L.confirm(uncertain)

def test_ambiguous_commit_cannot_authorize_provider():
    fake=FakeCAS();fake.ambiguous=True;L=PublicationLedger(fake,KEY)
    first=L.claim(SLOT,"youtube")
    assert not first.acquired and first.claim is None
    fake.ambiguous=False
    assert L.claim(SLOT,"youtube").status=="HELD_NEEDS_RECONCILIATION"
    assert len(fake.state["r"])==1

def test_bounded_conflicts_and_nonopaque_data_rejected():
    fake=FakeCAS();fake.conflicts=10
    assert PublicationLedger(fake,KEY,retries=2).claim(SLOT,"instagram").status=="CAS_CONFLICT_HOLD"
    assert fake.state=={"v":1,"r":{}}
    with pytest.raises(LedgerError):validate({"v":1,"r":{"2026-12-24:instagram":{"s":"A","n":"0"*32}}})
    with pytest.raises(LedgerError):validate({"v":1,"r":{"a"*64:{"s":"A","n":"0"*32,"provider_id":"secret"}}})

def test_github_cas_preserves_existing_sha_and_opaque_payload_only():
    class Capture(GitHubCAS):
        def __init__(self):super().__init__("synthetic-token","feat/informalbuff-2.0");self.requests=[]
        def _request(self,method,body=None):
            self.requests.append((method,body))
            if method=="GET":return {"type":"file","encoding":"base64","sha":"a"*40,"content":base64.b64encode(b'{"v":1,"r":{}}').decode()}
            return {"content":{"sha":"b"*40,"path":LEDGER_PATH}}
    remote=Capture();r=PublicationLedger(remote,KEY).claim(SLOT,"telegram")
    assert r.acquired
    method,body=remote.requests[-1]
    assert method=="PUT" and body["sha"]=="a"*40 and body["branch"]=="feat/informalbuff-2.0"
    decoded=json.loads(base64.b64decode(body["content"]))
    assert list(decoded["r"])==[r.claim.key]
    assert SLOT not in json.dumps(body) and "telegram" not in json.dumps(body) and "synthetic-token" not in json.dumps(body)
    with pytest.raises(LedgerError):GitHubCAS("synthetic","new-branch")
