"""Synthetic-only contract tests; no factual/semantic claim about model output."""
import sys
from datetime import datetime,timezone
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import variable_depth_newsroom as v

NOW=datetime(2026,12,24,10,0,tzinfo=timezone.utc)
TOPICS=["harbor","hospital","weather","library","energy","rail","research","court","water","school"]
ACTIONS=["announced","confirmed","described","approved","documented","updated","reviewed","reported","scheduled","released"]
DETAILS=["route","safety","service","policy","training","equipment","funding","maintenance","timeline","notice"]

def newsroom(counts=(8,3,3,4,5,3,7,4,5,4)):
    result=[]
    for n,size in enumerate(counts,1):
        topic=TOPICS[n-1]
        publisher=f"Synthetic outlet {n}";url=f"https://example.org/synthetic/{n}"
        evidence=[];atoms=[]
        for m in range(size):
            # Distinct synthetic fact identity; not a real event.
            claim=f"{topic} committee {ACTIONS[m]} distinct {DETAILS[m]} arrangements"
            key=f"{n}-e-{m}"
            evidence.append({"id":key,"url":url,"publisher":publisher,"excerpt":claim+". Additional details are available in the synthetic document.","origin":"primary","source_verified":True,"same_event_verified":True,"text_only":True,"verified_at":"2026-12-24T09:00:00Z"})
            atoms.append({"id":f"{n}-a-{m}","claim":claim,"evidence_ids":[key],"support_verified":True})
        result.append({"rank":n,"category":f"category-{(n-1)//2}","publisher":publisher,"url":url,"visual_scene":f"scene-{(n-1)%5}","editorial_importance":85 if n==1 else 60,"verification":{"verified":True},"visual_type":"code_generated","visual_license":"original_project_generated","evidence":evidence,"fact_atoms":atoms})
    return result

def test_variable_depth_preserves_ten_and_aggregate_not_equal_word_count():
    stories=newsroom()
    plan=v.allocate_depth(stories,now=NOW)
    assert len(plan["stories"])==10 and plan["target_words"]>=620
    p={x["rank"]:x for x in plan["stories"]}
    assert p[1]["target_words"]>p[2]["target_words"] and p[7]["target_words"]>p[6]["target_words"]
    assert len({x["target_words"] for x in plan["stories"]})>1
    assert all(x["max_words"]<=16*x["verified_atom_count"] and x["min_words"]>=32 for x in plan["stories"])

def test_sparse_story_and_aggregate_hold_without_filler():
    counts=[8,2,3,4,5,3,7,4,5,4]
    with pytest.raises(v.EditorialHold,match="sparse_story"):v.allocate_depth(newsroom(counts),now=NOW)
    with pytest.raises(v.EditorialHold,match="insufficient_aggregate_evidence"):v.allocate_depth(newsroom([5]+[3]*9),now=NOW)

def test_cross_story_duplicate_atom_rejected_even_with_different_labels():
    stories=newsroom()
    stories[1]["fact_atoms"][0]["claim"]=stories[0]["fact_atoms"][0]["claim"]
    with pytest.raises(v.EditorialHold,match="duplicate_fact"):v.allocate_depth(stories,now=NOW)

def test_unverified_enrichment_cannot_increase_depth():
    stories=newsroom()
    stories[0]["evidence"].append({"id":"unverified","url":"https://other.example/article","publisher":"Other","excerpt":"Untrusted extra text must not grant an additional original verified fact.","origin":"enrichment","source_verified":True,"same_event_verified":False,"text_only":True,"verified_at":"2026-12-24T09:00:00Z"})
    with pytest.raises(v.EditorialHold,match="unverified_enrichment"):v.allocate_depth(stories,now=NOW)

def test_exact_ten_and_publisher_scene_balance():
    stories=newsroom()
    with pytest.raises(v.EditorialHold,match="exact_ten_required"):v.allocate_depth(stories[:-1],now=NOW)
    stories[1]["publisher"]=stories[0]["publisher"]
    with pytest.raises(v.EditorialHold,match="publisher_balance"):v.allocate_depth(stories,now=NOW)

def fake_text(rank,n):
    # Test-only unique opaque tokens: semantic release gates are NOT represented.
    ws=[f"synthetic{rank}token{i}" for i in range(n)]
    split=n//2
    return " ".join(ws[:split])+". "+" ".join(ws[split:])+"."

def test_aggregate_narration_gate_and_depth_balance():
    stories=newsroom();plan=v.allocate_depth(stories,now=NOW)
    outputs=[{"rank":p["rank"],"text":fake_text(p["rank"],p["target_words"]),"atom_ids":[a["id"] for a in stories[p["rank"]-1]["fact_atoms"]]} for p in plan["stories"]]
    checked=v.check_narration(stories,plan,outputs,now=NOW)
    assert checked["word_count"]==plan["target_words"] and checked["deterministic_passed"]
    for p,o in zip(plan["stories"],outputs):o["text"]=fake_text(p["rank"],p["min_words"])
    assert sum(len(o["text"].split()) for o in outputs)<620
    with pytest.raises(v.EditorialHold,match="aggregate_narration_length"):v.check_narration(stories,plan,outputs,now=NOW)

def test_missing_atom_cannot_buy_unearned_narration_depth():
    stories=newsroom();plan=v.allocate_depth(stories,now=NOW)
    outputs=[{"rank":p["rank"],"text":fake_text(p["rank"],p["target_words"]),"atom_ids":[a["id"] for a in stories[p["rank"]-1]["fact_atoms"]]} for p in plan["stories"]]
    outputs[0]["atom_ids"]=outputs[0]["atom_ids"][:3]
    with pytest.raises(v.EditorialHold,match="narration_depth"):v.check_narration(stories,plan,outputs,now=NOW)

def test_model_atom_review_rejects_missing_or_false_support():
    stories=newsroom()
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            import json
            atoms=json.loads(payload[0]["text"])
            return {"results":[{"id":a["id"],"supported":False} for a in atoms]}
    with pytest.raises(v.EditorialHold,match="atom_support_rejected"):v.verify_fact_atoms(Model(),stories,now=NOW)
