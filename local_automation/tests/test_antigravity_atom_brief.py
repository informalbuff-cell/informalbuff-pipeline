"""Synthetic tests only; no private normalized facts and no CLI invocation."""
import copy
import pytest
import antigravity_atom_brief as b
import antigravity_text as a
import antigravity_historical_v4 as h
from test_antigravity_historical_v4 import fixture,build,TOWNS,valid_author
def normal(packet):
    rows=[]
    for story in packet["stories"]:
        town=TOWNS[story["rank"]-1]
        new=[
            f"{town} approved a ferry pilot on a temporary basis.",
            f"The allotted funding is 3 million credits for {town}.",
            f"Permanent ferry service in {town} is not within that approval.",
            f"Before the opening, {town} staff plan an accessibility examination.",
            f"Passenger counts are planned by transport staff in {town} after the pilot."
        ]
        for atom,f in zip(story["atoms"],new):
            rows.append({"atom_id":atom["atom_id"],"atom_sha256":a.digest(atom),"fact":f,"qualifier":"Temporary fictional trial","source_ids":atom["source_ids"],"modality_flags":b.flags(atom["claim"]+" "+atom["qualification"])})
    return {"policy":b.POLICY,"ledger_sha256":packet["ledger_sha256"],"review_sha256":packet["review_sha256"],"packet_sha256":a.digest(packet),"atoms":rows}
def test_writer_projection_has_no_evidence_or_source_wording():
    p=build(*fixture());n=normal(p);w=b._build(p,n,a.digest(n));prompt=b.writer_prompt(w)
    assert len(w["stories"])==10
    assert all(len(s["facts"])==5 for s in w["stories"])
    assert 'excerpts' not in a.canonical(w).decode() and 'http' not in a.canonical(w).decode() and '"head"' not in a.canonical(w).decode()
    assert len(prompt)<h.MAX_HIST_PROMPT
    assert len(h.validate_author(p,valid_author()))==10
def test_contamination_preflight_detects_unaltered_atoms():
    p=build(*fixture());n=normal(p);req=b.normalization_requirements(p)
    assert len(req)==50 and any(r["requires_rewording"] for r in req)
    n["atoms"][0]["fact"]=p["stories"][0]["atoms"][0]["claim"]
    with pytest.raises(a.Hold,match="atom_brief_source_copy"):b._build(p,n,a.digest(n))
def test_exact_numeric_modality_and_atom_binding_required():
    p=build(*fixture());n=normal(p)
    for mutation in ("numeric","modality","binding","ledger","external"):
        m=copy.deepcopy(n)
        if mutation=="numeric":m["atoms"][1]["fact"]=m["atoms"][1]["fact"].replace("3 million","30 million")
        if mutation=="modality":m["atoms"][2]["fact"]=m["atoms"][2]["fact"].replace("not within","within")
        if mutation=="binding":m["atoms"][0]["atom_sha256"]="0"*64
        if mutation=="ledger":m["ledger_sha256"]="0"*64
        if mutation=="external":m["atoms"][0]["fact"]+=" https://example.com"
        with pytest.raises(a.Hold):b._build(p,m,a.digest(m))
    with pytest.raises(a.Hold,match="atom_brief_normalization_hash"):b._build(p,n,"0"*64)
def test_real_entrypoint_still_rejects_unapproved_inputs():
    l,r=fixture();n=normal(build(l,r))
    with pytest.raises(a.Hold,match="historical_exact_hash"):b.prepare_exact_writer(a.canonical(l),a.canonical(r),n,expected_normalization_sha=a.digest(n))
