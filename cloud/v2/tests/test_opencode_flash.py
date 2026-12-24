import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from opencode_flash import generate_narration,FlashBlocked,MODEL,ENDPOINT,MAX_TOKENS

SAFE=dict(enabled=True,provider_scope_verified=True,global_region_verified=True,use_balance_off_verified=True,allowance_verified=True)
KEY={"OPENCODE_GO_API_KEY":"synthetic-only"}
SESSION="synthetic-session-1234"
def test_default_and_missing_gates_never_transport():
    def fail(*args,**kwargs):raise AssertionError("no transport")
    for gate in SAFE:
        flags={**SAFE,gate:False}
        with pytest.raises(FlashBlocked):generate_narration("facts",transport=fail,session_id=SESSION,env=KEY,**flags)
    with pytest.raises(FlashBlocked):generate_narration("facts",transport=fail,session_id=SESSION,env={},**SAFE)

def test_exact_model_and_single_call():
    calls=[]
    def fake(endpoint,headers,payload,timeout):
        calls.append((endpoint,payload))
        assert endpoint==ENDPOINT and payload["model"]==MODEL=="deepseek-v4.1-flash"
        assert payload["max_tokens"]==MAX_TOKENS and payload["stream"] is False
        assert headers["Authorization"]=="Bearer synthetic-only"
        assert headers["x-opencode-session"]==SESSION and timeout==30
        return {"model":MODEL,"choices":[{"finish_reason":"stop","message":{"content":"Verified synthetic narration."}}]}
    assert generate_narration("verified facts",transport=fake,session_id=SESSION,env=KEY,**SAFE)=="Verified synthetic narration."
    assert len(calls)==1

def test_no_fallback_or_retry_and_sanitized_failure():
    for response in ({"model":"different-model","choices":[]},
        {"model":MODEL,"choices":[{"finish_reason":"length","message":{"content":"partial"}}]}):
        calls=[]
        def fake(*args,**kwargs):calls.append(1);return response
        with pytest.raises(FlashBlocked):generate_narration("facts",transport=fake,session_id=SESSION,env=KEY,**SAFE)
        assert calls==[1]
    calls=[]
    def fail(*args,**kwargs):calls.append(1);raise RuntimeError("private api key synthetic-only")
    with pytest.raises(FlashBlocked,match="Narration request unavailable; held") as exc:
        generate_narration("facts",transport=fail,session_id=SESSION,env=KEY,**SAFE)
    assert "synthetic-only" not in str(exc.value) and calls==[1]
