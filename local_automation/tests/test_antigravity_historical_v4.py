"""Historical gate pure tests use invented fixture hashes only in private helper.
No actual frozen source files or Antigravity calls on GitHub.
"""
from pathlib import Path
import copy,json,sys
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import antigravity_historical_v4 as h
import antigravity_text as a

TOWNS=["Alder","Birch","Cedar","Dale","Elm","Fern","Grove","Hill","Iris","Juniper"]

def fixture():
    rows=[]
    for rank,town in enumerate(TOWNS,1):
        claims=[
            f"The {town} council approved a temporary ferry trial.",
            f"Funding for {town} is 3 million credits.",
            f"The {town} approval does not cover permanent service.",
            f"{town} staff plan to complete an access assessment before opening.",
            f"{town} transport staff plan passenger counts after the trial."
        ]
        ex=[{"excerpt_id":f"e{rank}_{i}","text":v,"exact_substring_verified":True} for i,v in enumerate(claims,1)]
        if rank in (1,2):ex.append({"excerpt_id":f"e{rank}_6","text":f"{town} officials released a fictional statement.","exact_substring_verified":True})
        sid=f"s{rank}"
        rows.append({"rank":rank,"head":f"{town} council approves ferry trial","publisher":"FICTIONAL TEST","url":f"https://example.com/news/{rank}","sources":[{"id":sid,"publisher":"FICTIONAL TEST","url":f"https://example.com/news/{rank}?tracking=do_not_send","raw_html_sha256":"a"*64,"local_snapshot":"/private-should-never-be-transmitted","excerpts":ex}],"fact_atoms":[{"id":f"a{rank}_{i}","claim":v,"evidence_ids":[sid],"support_verified":False,"qualification":"Temporary fictional trial"} for i,v in enumerate(claims,1)]})
    ledger={"stories":rows};review={"accepted_atom_binding":{"atom_accepted_ids":sorted(h.ACCEPTED)}}
    return ledger,review
def build(l,r):
    lb=a.canonical(l);rb=a.canonical(r)
    return h._build_packet(lb,rb,h.file_sha(lb),h.file_sha(rb))
def valid_author():
    stories=[]
    for rank,town in enumerate(TOWNS,1):
        long=(f"In fictional {town}, council members accepted the proposed pilot ferry operation and will keep it temporary. "
              f"The budget allocated in {town} amounts to 3 million credits, without permitting permanent operations in the town. "
              f"Before the proposed opening at {town}, staff intend to examine accessibility, and transport officials will collect rider information during the trial and then publish passenger counts after the pilot finishes.")
        if rank==1:long=long.replace("during the trial","during the temporary service that the local council has approved")
        stories.append({"rank":rank,"short":f"Temporary ferry pilot receives approval from the {town} council.","long":long,"atom_ids":[f"a{rank}_{i}" for i in range(1,6)]})
    return {"stories":stories}
def valid_review():
    return {"approved":True,"edition_distinct":True,"stories":[{"rank":r,"accepted_atom_ids":[f"a{r}_{i}" for i in range(1,6)],"short_supported":True,"long_supported":True,"original":True,"numeric_exact":True,"all_atoms_used":True,"no_filler":True,"errors":[]} for r in h.RANKS]}
def test_exact_real_hash_never_accepts_fixture():
    l,r=fixture()
    with pytest.raises(a.Hold,match="historical_exact_hash"):h.load_exact_v4(a.canonical(l),a.canonical(r))
    p=build(l,r)
    assert len(p["stories"])==10 and p["kind"]=="historical_v4_review_only"
    data=a.canonical(p).decode()
    assert "/private-should-never-be-transmitted" not in data and "tracking" not in data
    assert sum(len(q["excerpts"]) for s in p["stories"] for q in s["sources"])==52
def test_source_review_binding_rejects_changes():
    l,r=fixture()
    m=copy.deepcopy(r);m["accepted_atom_binding"]["atom_accepted_ids"].pop()
    with pytest.raises(a.Hold,match="historical_independent_review_binding"):build(l,m)
    m=copy.deepcopy(l);m["stories"][0]["sources"][0]["excerpts"][0]["exact_substring_verified"]=False
    with pytest.raises(a.Hold,match="historical_excerpt"):build(m,r)
    m=copy.deepcopy(l);m["stories"][0]["fact_atoms"][0]["evidence_ids"]=["wrong"]
    with pytest.raises(a.Hold,match="historical_atom"):build(m,r)
def test_batch_author_and_fresh_reviewer_contract():
    l,r=fixture();p=build(l,r);out=valid_author()
    assert len(h.validate_author(p,out))==10
    assert h.validate_review(p,out,valid_review())
    assert len(h.prompt(p,"generate"))<h.MAX_HIST_PROMPT
    assert len(h.prompt(p,"review",out))<h.MAX_HIST_PROMPT
def test_author_numeric_copy_wrong_ids_rank_and_history_hold():
    l,r=fixture();p=build(l,r)
    for mut in ("numeric","copy","atom","rank","historical","short"):
        v=valid_author();row=v["stories"][0]
        if mut=="numeric":row["long"]=row["long"].replace("3 million credits","30 million credits")
        if mut=="copy":row["long"]=row["long"].replace("council members accepted the proposed pilot ferry operation and will keep it temporary","council approved a temporary ferry trial. Funding for Alder is 3 million credits")
        if mut=="atom":row["atom_ids"][0]="a2_1"
        if mut=="rank":row["rank"]=2
        if mut=="historical":row["short"]="Today the Alder council announces new temporary ferry trial."
        if mut=="short":row["short"]="The Alder council approved."
        with pytest.raises(a.Hold):h.validate_author(p,v)
def test_independent_reviewer_any_negative_holds():
    p=build(*fixture());author=valid_author()
    for key in ("short_supported","long_supported","original","numeric_exact","all_atoms_used","no_filler"):
        v=valid_review();v["stories"][0][key]=False
        with pytest.raises(a.Hold):h.validate_review(p,author,v)
    v=valid_review();v["edition_distinct"]=False
    with pytest.raises(a.Hold):h.validate_review(p,author,v)
def test_actual_entrypoint_protects_before_model_call(tmp_path):
    l,r=fixture();calls=[]
    def no(*args,**kw):calls.append(True);raise AssertionError("must never infer")
    with pytest.raises(a.Hold,match="historical_exact_hash"):h.run_historical_stage(a.canonical(l),a.canonical(r),"generate",a.Journal(tmp_path),runner=no)
    assert not calls and not list(tmp_path.iterdir())


def test_historical_reviewer_cap_includes_actual_corpus_and_candidate():
    p=build(*fixture());out=valid_author()
    # Synthetic scale-only fixture: emulate the observed ~31.5k serialized reviewer packet.
    # This does not expand the real entrypoint: that still checks exact immutable hashes.
    raw=a.canonical({"historical_packet":p,"candidate":out}).decode()
    p["date_label"]+=" "+("X"*(32100-len(raw)))
    assert 32000<len(h.prompt(p,"review",out))<38000
    p["date_label"]+="X"*8000
    with pytest.raises(a.Hold,match="historical_prompt_cap"):h.prompt(p,"review",out)
