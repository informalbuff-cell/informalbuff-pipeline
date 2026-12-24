"""Deterministic exact replacement tests, invented examples only."""
import copy
import pytest
import antigravity_span_repair as s
import antigravity_text as a
from test_antigravity_historical_v4 import build,fixture,valid_author
def setup():
    p=build(*fixture());raw=valid_author();out=copy.deepcopy(raw)
    before=raw["stories"][0]["short"];after=before.replace("receives approval","is approved")
    out["stories"][0]["short"]=after
    plan={"policy":s.POLICY,"raw_candidate_sha256":a.digest(raw),"output_sha256":a.digest(out),"ledger_sha256":p["ledger_sha256"],"review_sha256":p["review_sha256"],"changed_ranks":[1],"edits":[{"rank":1,"field":"short","before":before,"after":after,"why":"synthetic original paraphrase"}]}
    return p,raw,out,plan
def run(p,raw,out,plan):
    return s._apply(p,raw,plan,raw_sha=a.digest(raw),plan_sha=a.digest(plan),out_sha=a.digest(out),changed=(1,),span_count=1)
def test_exact_literal_replace_and_rest_unchanged():
    p,raw,out,plan=setup();got=run(p,raw,out,plan)
    assert got==out and raw!=got
    assert got["stories"][1:]==raw["stories"][1:]
    assert all(x["atom_ids"]==y["atom_ids"] for x,y in zip(raw["stories"],got["stories"]))
def test_wrong_rank_field_or_span_rejects():
    p,raw,out,plan=setup()
    for k,v in (("rank",2),("field","atom_ids"),("before","not present"),("before","not"),("after",plan["edits"][0]["before"])):
        bad=copy.deepcopy(plan);bad["edits"][0][k]=v
        with pytest.raises(a.Hold):run(p,raw,out,bad)
def test_changed_output_hash_or_input_hold():
    p,raw,out,plan=setup();bad=copy.deepcopy(out);bad["stories"][1]["short"]="Impossible extra change in the unaffected synthetic row."
    with pytest.raises(a.Hold):run(p,raw,bad,plan)
    with pytest.raises(a.Hold,match="span_repair_exact_input"):
        s._apply(p,raw,plan,raw_sha="0"*64,plan_sha=a.digest(plan),out_sha=a.digest(out),changed=(1,),span_count=1)
def test_actual_entrypoint_requires_exact_historical_blobs():
    l,r=fixture();_,raw,_,plan=setup()
    with pytest.raises(a.Hold,match="historical_exact_hash"):
        s.prepare_exact_local_repair(a.canonical(l),a.canonical(r),raw,plan,b"{}")
