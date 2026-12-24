"""No real CLI, secrets, source or inference: synthetic gate and receipt tests."""
import copy
import pytest
import antigravity_atom_author as m
import antigravity_historical_v4 as h
import antigravity_text as a
from test_antigravity_historical_v4 import build,fixture,valid_author
def test_independent_review_hash_and_exact_all_atoms():
    data={"normalization_sha256":m.NORMALIZATION_SHA,"override_sha256":m.OVERRIDE_SHA,"projection_sha256":m.PROJECTION_SHA,"accepted_atom_ids":[f"a{i}_{j}" for i in h.RANKS for j in range(1,6)],"approved":True,"decision":"independent_semantic_review"}
    assert m.verify_semantic_review(a.canonical(data))==data
    data["accepted_atom_ids"].pop()
    with pytest.raises(a.Hold,match="atom_author_semantic_receipt_hash"):m.verify_semantic_review(a.canonical(data))
def test_exact_preflight_rejects_unapproved_synthetic_before_runner(tmp_path):
    l,r=fixture();calls=[]
    with pytest.raises(a.Hold,match="historical_exact_hash"):
        m.run_exact_atom_writer(a.canonical(l),a.canonical(r),{}, {},b"{}",a.Journal(tmp_path),runner=lambda *a,**k:calls.append(1))
    assert not calls and not list(tmp_path.iterdir())
def test_exact_prior_receipt_hash_or_absence(tmp_path):
    j=a.Journal(tmp_path)
    with pytest.raises(a.Hold,match="atom_author_prior_hold"):m._prior_receipt(j,m.AUTHOR_KEY,m.AUTHOR_RAW_SHA,{})
    (tmp_path/(m.AUTHOR_KEY+".json")).write_bytes(b"{}")
    with pytest.raises(a.Hold,match="atom_author_prior_receipt_hash"):m._prior_receipt(j,m.AUTHOR_KEY,m.AUTHOR_RAW_SHA,{})
def fake_result(candidate):
    return {"structured_output":candidate,"conversation_id":"synthetic-cid","usage":{"input_tokens":1,"output_tokens":1,"thinking_tokens":0,"cache_read_tokens":0,"total_tokens":2}},1.0
def test_author_normalizes_short_terminal_only_and_never_replays(monkeypatch,tmp_path):
    p=build(*fixture());monkeypatch.setattr(m,"preflight",lambda *args:(p,"synthetic prompt"))
    raw=valid_author()
    for r in raw["stories"]:r["short"]=r["short"].rstrip(".")
    calls=[];seen=[]
    def runner(*args,**kw):calls.append(1);return fake_result(raw)
    candidate,receipt=m.run_exact_atom_writer(b"",b"",{}, {},b"",a.Journal(tmp_path),candidate_callback=lambda c,d:seen.append(d),runner=runner)
    assert len(calls)==1 and seen==[a.digest(raw)] and receipt["short_terminal_punctuation_added_ranks"]==list(h.RANKS)
    for old,new in zip(raw["stories"],candidate["stories"]):
        assert old["long"]==new["long"] and old["atom_ids"]==new["atom_ids"] and old["short"]+"."==new["short"]
    assert receipt["output_sha256"]==a.digest(candidate)
    with pytest.raises(a.Hold,match="duplicate_or_pending_receipt"):
        m.run_exact_atom_writer(b"",b"",{}, {},b"",a.Journal(tmp_path),runner=runner)
    assert len(calls)==1
def test_author_holds_invalid_numeric_after_strict_candidate(monkeypatch,tmp_path):
    p=build(*fixture());monkeypatch.setattr(m,"preflight",lambda *args:(p,"synthetic prompt"))
    bad=valid_author();bad["stories"][1]["long"]=bad["stories"][1]["long"].replace("3 million","30 million")
    with pytest.raises(a.Hold,match="historical_numeric"):
        m.run_exact_atom_writer(b"",b"",{}, {},b"",a.Journal(tmp_path),runner=lambda *a,**k:fake_result(bad))
    r=a.strict_json(next(tmp_path.glob("*.json")).read_bytes())
    assert r["state"]=="held" and r["candidate_sha256"]==a.digest(bad) and r["conversation_sha256"]==a.digest("synthetic-cid") and r["usage"]["total_tokens"]==2
