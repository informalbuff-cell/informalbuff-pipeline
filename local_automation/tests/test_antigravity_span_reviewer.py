"""Synthetic reviewer-only seam regression, no private source/model invocation."""
import copy
import pytest
import antigravity_span_reviewer as r
import antigravity_span_repair as s
import antigravity_historical_v4 as h
import antigravity_text as a
from test_antigravity_historical_v4 import build,fixture,valid_author,valid_review
def mock_result(reply):
    return {"structured_output":reply,"conversation_id":"synthetic-fresh-review","usage":{"input_tokens":1,"output_tokens":1,"thinking_tokens":0,"cache_read_tokens":0,"total_tokens":2}},1.0
def test_exact_real_signoff_schema_and_hash():
    m={"decision":"independent_candidate_semantic_review","approved":True,"raw_candidate_sha256":s.RAW_SHA,"repair_plan_sha256":s.PLAN_SHA,"candidate_sha256":s.OUTPUT_SHA,"ledger_sha256":h.LEDGER_SHA,"review_sha256":h.REVIEW_SHA,"accepted_atom_ids":[f"a{i}_{j}" for i in h.RANKS for j in range(1,6)]}
    r.verify_signoff(a.canonical(m))
    m["accepted_atom_ids"].pop()
    with pytest.raises(a.Hold,match="span_review_signoff_hash"):r.verify_signoff(a.canonical(m))
    with pytest.raises(a.Hold,match="span_review_native_hash"):r.verify_native(b"{}")
def test_actual_preflight_stops_before_runner_if_no_held(tmp_path):
    calls=[]
    with pytest.raises(a.Hold,match="span_review_held_absent"):
        r.run_exact_span_reviewer(b"",b"",{}, {},{},b"",b"",a.Journal(tmp_path),runner=lambda *a,**k:calls.append(1))
    assert calls==[] and list(tmp_path.iterdir())==[]
def test_mock_reviewer_fresh_single_call_and_no_replay(monkeypatch,tmp_path):
    p=build(*fixture());author=valid_author();result=valid_review();monkeypatch.setattr(r,"preflight",lambda *args:(p,"synthetic review prompt"))
    calls=[]
    def runner(prompt,schema,cwd,prior,*,historical):
        calls.append((prior,historical));return mock_result(result)
    reply,receipt=r.run_exact_span_reviewer(b"",b"",{}, {},author,b"",b"",a.Journal(tmp_path),runner=runner)
    assert reply==result and receipt["state"]=="passed" and receipt["production_release_authorized"] is False
    assert calls==[((s.CONVERSATION_SHA,),True)] and receipt["conversation_sha256"]!=s.CONVERSATION_SHA
    with pytest.raises(a.Hold,match="duplicate_or_pending_receipt"):
        r.run_exact_span_reviewer(b"",b"",{}, {},author,b"",b"",a.Journal(tmp_path),runner=runner)
    assert len(calls)==1
def test_reviewer_negative_evidence_hold_not_publish(monkeypatch,tmp_path):
    p=build(*fixture());author=valid_author();bad=valid_review();bad["stories"][0]["original"]=False
    monkeypatch.setattr(r,"preflight",lambda *args:(p,"synthetic review prompt"))
    with pytest.raises(a.Hold,match="historical_review_hold"):
        r.run_exact_span_reviewer(b"",b"",{}, {},author,b"",b"",a.Journal(tmp_path),runner=lambda *a,**k:mock_result(bad))
    receipt=a.strict_json(next(tmp_path.glob("*.json")).read_bytes())
    assert receipt["state"]=="held" and receipt["response_sha256"]==a.digest(bad) and receipt["published"] is False
