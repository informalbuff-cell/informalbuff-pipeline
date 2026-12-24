"""Pure regression for writer-safe projection; no actual source or model."""
import copy
import pytest
import antigravity_atom_writer_safe as s
import antigravity_atom_brief as b
import antigravity_text as a
from test_antigravity_historical_v4 import fixture,build
from test_antigravity_atom_brief import normal
def example():
    l,r=fixture();l["stories"][0]["fact_atoms"][0]["qualification"]="Temporary fictional trial; context count 80."
    p=build(l,r);n=normal(p);n["atoms"][0]["qualifier"]="Temporary fictional trial; contextual count 80."
    nh=a.digest(n);base=b._build(p,n,nh);unsafe=s.unsafe_qualifiers(base)
    assert set(unsafe)=={"a1_1"} and unsafe["a1_1"]["forbidden_numeric_tokens"]==[["80",""]]
    o={"policy":s.POLICY,"packet_sha256":a.digest(p),"normalization_sha256":nh,"overrides":{"a1_1":{"qualifier_sha256":unsafe["a1_1"]["qualifier_sha256"],"writer_qualifier":"Temporary fictional trial; background context only."}}}
    return p,n,nh,o,base
def test_writer_safe_projection_preserves_full_private_original():
    p,n,nh,o,base=example();w=s._project(p,n,nh,o,a.digest(o))
    assert n["atoms"][0]["qualifier"].endswith("80.")
    assert base["stories"][0]["facts"][0]["qualifier"].endswith("80.")
    assert "80." not in w["stories"][0]["facts"][0]["qualifier"]
    for x,y in zip(base["stories"],w["stories"]):
        for i,j in zip(x["facts"],y["facts"]):
            assert all(i[k]==j[k] for k in i if k!="qualifier")
    assert len(s.writer_prompt(w))<38000
def test_exact_coverage_hash_and_safe_numeric_required():
    p,n,nh,o,_=example()
    for m in ("missing","wronghash","numeric","modal","extra"):
        bad=copy.deepcopy(o)
        if m=="missing":bad["overrides"]={}
        elif m=="wronghash":bad["overrides"]["a1_1"]["qualifier_sha256"]="0"*64
        elif m=="numeric":bad["overrides"]["a1_1"]["writer_qualifier"]="Temporary fictional trial; contextual count 81."
        elif m=="modal":
            # Limited modality is in the normalized fact; mutate qualifier to disrupt source binding instead.
            bad["normalization_sha256"]="0"*64
        else:bad["overrides"]["a1_2"]=bad["overrides"]["a1_1"]
        with pytest.raises(a.Hold):s._project(p,n,nh,bad,a.digest(bad))
    with pytest.raises(a.Hold,match="writer_safe_override_hash"):s._project(p,n,nh,o,"0"*64)
