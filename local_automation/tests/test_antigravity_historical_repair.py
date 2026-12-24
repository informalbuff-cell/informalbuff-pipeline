"""Pure tests of the exact repair seam; no actual model call or private data."""
import copy
import pytest
import antigravity_historical_repair as r
import antigravity_historical_v4 as h
import antigravity_text as a
from test_antigravity_historical_v4 import fixture,build,valid_author

def patch(candidate):
    rows=copy.deepcopy(candidate["stories"])
    return {"full_rows":[x for x in rows if x["rank"] in r.FULL],"short_rows":[{"rank":x["rank"],"short":x["short"]} for x in rows if x["rank"] in r.SHORT]}
def test_repair_precise_merge_and_frozen_rows():
    p=build(*fixture());candidate=valid_author()
    for x in candidate["stories"]:x["short"]=x["short"].rstrip(".")
    out=r._merge(p,candidate,patch(candidate))
    for old,new in zip(candidate["stories"],out["stories"]):
        if old["rank"] not in r.FULL:assert old["long"]==new["long"] and old["atom_ids"]==new["atom_ids"]
        if old["rank"] not in r.FULL+r.SHORT:assert old["short"]+"."==new["short"]
    assert len(h.validate_author(p,out))==10
def test_repair_patch_cannot_change_frozen_or_unsupported_rows():
    p=build(*fixture());candidate=valid_author()
    fix=patch(candidate);fix["full_rows"][0]["rank"]=5
    with pytest.raises(a.Hold,match="repair_patch_shape"):r._merge(p,candidate,fix)
    fix=patch(candidate);fix["short_rows"][0]["long"]="extra"
    with pytest.raises(a.Hold,match="repair_patch_shape"):r._merge(p,candidate,fix)
    fix=patch(candidate);fix["full_rows"][1]["long"]=fix["full_rows"][1]["long"].replace("3 million","300 million")
    with pytest.raises(a.Hold,match="historical_numeric"):r._merge(p,candidate,fix)
def test_repair_source_prompt_only_affected():
    p=build(*fixture());candidate=valid_author();prompt=r._prompt(p,candidate)
    assert "Alder" in prompt and "Juniper" not in prompt
    assert candidate["stories"][5]["long"] not in prompt
def test_actual_hash_gate_and_prior_hold(tmp_path):
    l,rv=fixture();c=valid_author();j=a.Journal(tmp_path);calls=[]
    def fail(*args,**kw):calls.append(1);raise AssertionError("never infer")
    with pytest.raises(a.Hold,match="historical_exact_hash"):r.run_exact_repair(a.canonical(l),a.canonical(rv),c,j,runner=fail)
    with pytest.raises(a.Hold,match="repair_no_held_author"):r._held_receipt(build(l,rv),c,j)
    assert not calls and not list(tmp_path.iterdir())
