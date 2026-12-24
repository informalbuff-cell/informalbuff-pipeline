"""Synthetic only. These tests verify frozen handoff and deterministic guards, not actual model prose."""
import copy
from datetime import datetime,timezone,timedelta
import json
import os
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import autonomous_ephemeral as a
import source_enrichment_proof as source
import variable_depth_newsroom as v
from test_variable_depth_newsroom import newsroom,fake_text

def fixture():
    now=datetime.now(timezone.utc)
    stories=newsroom()
    for n,s in enumerate(stories,1):
        s.update(head=f"Synthetic public report number {n}",source=s["publisher"],published_at=(now-timedelta(hours=1)).isoformat(),published_label="synthetic",
                 verification={"verified":True,"title_match":1.0},visual_attribution="Synthetic original diagram",map_countries=[],facts=[])
        for evidence in s["evidence"]:evidence["verified_at"]=(now-timedelta(minutes=10)).isoformat()
        if n<=3:
            ev=copy.deepcopy(s["evidence"][0]);ev.update(id=f"secondary{n}",url=f"https://independent{n}.example/article",publisher=f"Independent {n}",origin="enrichment")
            s["evidence"].append(ev);s["fact_atoms"][0]["evidence_ids"].append(ev["id"])
    plan=v.allocate_depth(stories,now=now)
    longs=[{"rank":p["rank"],"text":fake_text(p["rank"],p["target_words"]),"atom_ids":[x["id"] for x in stories[p["rank"]-1]["fact_atoms"]]} for p in plan["stories"]]
    shorts=[{"rank":s["rank"],"text":" ".join(f"shortsynthetic{s['rank']}word{k}" for k in range(10))+".","atom_ids":[s["fact_atoms"][0]["id"]],"support_verified":True} for s in stories]
    source_verdict={"passed":True,"selected_story_count":10,"selected_enriched_stories":3,"verified_atom_word_capacity":sum(source.capacity(s) for s in stories)}
    body={"kind":"autonomous_ephemeral_verified_manifest","verified_at":now.isoformat(),"manifest_created_at":now.isoformat(),"stories":stories,"plan":plan,"longs":longs,"shorts":shorts,
          "source_verdict":source_verdict,"narration_verdict":{"independent_review_passed":True,"word_count":sum(len(x["text"].split()) for x in longs)},"publishing_disabled":True}
    return {"body":body,"manifest_sha256":a.seal(body)}

def test_small_clusters_preserve_all_atoms_and_target():
    body=fixture()["body"]
    for story,budget in zip(body["stories"],body["plan"]["stories"]):
        groups=a.sentence_plan(story["fact_atoms"],budget["target_words"])
        assert sum(x["target_words"] for x in groups)==budget["target_words"]
        assert all(1<=len(x["atom_ids"])<=2 for x in groups)
        assert {i for x in groups for i in x["atom_ids"]}=={x["id"] for x in story["fact_atoms"]}

def test_sentence_generation_small_bounded_calls_and_exact_length():
    body=fixture()["body"];story=body["stories"][0];budget=body["plan"]["stories"][0]
    class Fake:
        def complete(self,system,payload,max_tokens,schema):
            groups=json.loads(payload[0]["text"])
            assert len(groups)<=2 and max_tokens<=256
            return {"sentences":[{"group":g["group"],"sentence":" ".join(f"opaque{g['group']}word{i}" for i in range(g["target_words"]))+"."} for g in groups]}
    result=a.one_story(Fake(),story,budget,v.stamp(body["verified_at"]))
    assert len(result["text"].split())==budget["target_words"]
    assert set(result["atom_ids"])=={x["id"] for x in story["fact_atoms"]}

def test_sentence_generation_rejects_unsupported_number():
    body=fixture()["body"];story=body["stories"][0];budget=body["plan"]["stories"][0]
    class Fake:
        def complete(self,system,payload,max_tokens,schema):
            groups=json.loads(payload[0]["text"])
            return {"sentences":[{"group":g["group"],"sentence":"Synthetic extra unsupported 987 facts that cannot be accepted."} for g in groups]}
    with pytest.raises(a.NarrationHold,match="sentence_numeric"):a.one_story(Fake(),story,budget,v.stamp(body["verified_at"]))

def test_source_hold_blocks_narration_before_model():
    class NoModel:
        def complete(self,*args,**kwargs):pytest.fail("held source cannot enter narrator")
    b=fixture()["body"]
    with pytest.raises(a.NarrationHold,match="source_proof_not_passed"):
        a.create_manifest(NoModel(),b["stories"],b["plan"],dict(b["source_verdict"],passed=False),now=v.stamp(b["verified_at"]))

def test_manifest_seal_depth_and_short_support():
    value=fixture();body=a.validate_private_manifest(value)
    assert len(body["stories"])==10 and body["narration_verdict"]["word_count"]>=620
    value["body"]["shorts"][0]["text"]="tampered"
    with pytest.raises(a.NarrationHold,match="manifest_integrity"):a.validate_private_manifest(value)
    value=fixture();value["body"]["shorts"][0]["support_verified"]=False;value["manifest_sha256"]=a.seal(value["body"])
    with pytest.raises(a.NarrationHold,match="manifest_short_support"):a.validate_private_manifest(value)
    value=fixture();value["body"]["source_verdict"]["passed"]=False;value["manifest_sha256"]=a.seal(value["body"])
    with pytest.raises(a.NarrationHold,match="manifest_source_verdict"):a.validate_private_manifest(value)

def test_frozen_long_same_source_and_exact_script():
    body=a.validate_private_manifest(fixture())
    brief=a.render_brief(body)
    assert a.frozen_long_check(brief,body)["passed"]
    brief["items"][0]["url"]="https://different.example/story"
    assert not a.frozen_long_check(brief,body)["passed"]
    brief=a.render_brief(body);brief["items"][0]["approved_long_summary"]+=" Extra claim."
    assert not a.frozen_long_check(brief,body)["passed"]
    brief=a.render_brief(body);brief["items"][0]["context_sentences"][0]["text"]="Unverified inserted claim."
    assert not a.frozen_long_check(brief,body)["passed"]

def test_private_manifest_file_mode_and_no_overwrite(tmp_path):
    p=tmp_path/"manifest.json"
    a.write_private(p,fixture())
    assert p.stat().st_mode&0o777==0o600
    with pytest.raises(a.NarrationHold,match="manifest_exists"):a.write_private(p,fixture())

@pytest.mark.parametrize("passing",[True,False])
def test_source_callback_only_after_independent_whole_identity(monkeypatch,passing):
    body=fixture()["body"];stories=body["stories"];calls=[]
    dummy=[{"item":s,"secondary":[],"importance":s["editorial_importance"]} for s in stories]
    monkeypatch.setattr(source,"screen_candidate_groups",lambda *args:dummy)
    monkeypatch.setattr(source,"diagnose_registry",lambda *args:{})
    monkeypatch.setattr(source,"plan_potential",lambda *args:[{"actual":s} for s in stories])
    monkeypatch.setattr(source,"select_feasible",lambda *args:stories)
    class Model:
        def complete(self,*args,**kwargs):return {"distinct":passing}
    result=source.proof(Model(),{"counts":{},"groups":dummy},verified_callback=lambda *args:calls.append(args))
    assert result["passed"] is passing
    assert len(calls)==int(passing)
    if passing:assert calls[0][0]==stories and result["selected_story_count"]==10 and result["selected_enriched_stories"]==3

def test_narration_hold_does_not_create_manifest(monkeypatch,tmp_path):
    registry=tmp_path/"registry.json";registry.write_text('{"groups":[],"counts":{}}');registry.chmod(0o600)
    manifest=tmp_path/"manifest.json";summary=tmp_path/"summary.json"
    monkeypatch.setattr(a.socket,"if_nameindex",lambda:[(1,"lo")])
    monkeypatch.setenv("LD_LIBRARY_PATH","synthetic")
    monkeypatch.setenv("INFORMALBUFF_QWEN_VARIANT","synthetic")
    monkeypatch.setattr(a.q,"MODEL_VARIANTS",copy.deepcopy(a.q.MODEL_VARIANTS))
    class Model:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def complete(self,*args,**kwargs):pytest.fail("held source cannot enter narrator")
    monkeypatch.setattr(a.q,"LocalModel",Model)
    monkeypatch.setattr(source,"proof",lambda *args,**kwargs:{"passed":False,"hold":"no_feasible_verified_enriched_ten","phase":"hold","counts":{}})
    rc=a.narrate(registry,manifest,Path("/synthetic/runner"),Path("/synthetic/model"),summary)
    assert rc==1 and not manifest.exists()
    assert json.loads(summary.read_text())["passed"] is False

def test_output_stamp_no_publication_or_soundtrack_claim(tmp_path):
    p=tmp_path/"metadata.json"
    p.write_text('{"release_ready":true,"published":false}')
    (tmp_path/"platform-captions.json").write_text("{}")
    a.stamp_review_output(tmp_path)
    d=json.loads(p.read_text())
    assert d["autonomous_input"] is True and d["manual_curated"] is False
    assert d["release_ready"] is False and d["soundtrack_gate_held"] is True
    assert not (tmp_path/"platform-captions.json").exists()
