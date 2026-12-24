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

def synthetic_qa(root,kind):
    import hashlib
    directory=root/("evening" if kind=="short" else "evening-long")
    (directory/"work").mkdir(parents=True)
    final=directory/("InformalBuff-Top10-v2-live-test.mp4" if kind=="short" else "InformalBuff-Longform-v2-evening-qa.mp4")
    final.write_bytes(b"synthetic-test-only-not-a-real-video")
    cover=directory/("InformalBuff-Top10-v2-live-cover.jpg" if kind=="short" else "InformalBuff-Longform-v2-cover.jpg")
    cover.write_bytes(b"synthetic-test-only-not-a-real-cover")
    timing=directory/"work"/("live-timing.json" if kind=="short" else "long-timing.json")
    timing.write_text(json.dumps({"voice":"af_heart","music":"Omitted: narration-only autonomous review","music_source_sha256":None}))
    gates={g:True for g in (a.SHORT_GATES if kind=="short" else a.LONG_GATES)}
    gates["voice_music_balance_ok"]=False
    qa={"gates":gates,"stories":10,"sources_verified":10,"not_published":True,"publishing_disabled":True,"voice_to_music_dB":None,"voice_speed":0.86,"maxdur_forced":False,"word_count":660,"media_sha256":hashlib.sha256(final.read_bytes()).hexdigest(),"duration_seconds":60 if kind=="short" else 380}
    summary={"model":{"enabled":True,"passed":True,"backend":"Qwen3.5-4B-Q4_K_M"},"gates":{"editorial":True,"visual":True,"technical":False},"publication":{"enabled":False},"issues":[]}
    qa_file=directory/("render-qa.json" if kind=="short" else "long-render-qa.json")
    summary_file=directory/"qa-summary-public.json"
    qa_file.write_text(json.dumps(qa));summary_file.write_text(json.dumps(summary))
    return qa_file,summary_file,final,qa,summary

@pytest.mark.parametrize("kind",["short","long"])
def test_review_eligible_only_soundtrack_gate_held(tmp_path,kind):
    qa_file,summary_file,final,qa,summary=synthetic_qa(tmp_path,kind)
    body=fixture()["body"]
    verdict=a.review_eligibility(tmp_path,kind,body)
    assert verdict["review_ready"] is True and verdict["release_ready"] is False and verdict["failed_gates"]==["voice_music_balance_ok"]
    qa["gates"]["duration_ok"]=False;qa_file.write_text(json.dumps(qa))
    assert not a.review_eligibility(tmp_path,kind,body)["review_ready"]
    qa["gates"]["duration_ok"]=True;qa_file.write_text(json.dumps(qa))
    summary["gates"]["visual"]=False;summary_file.write_text(json.dumps(summary))
    assert not a.review_eligibility(tmp_path,kind,body)["review_ready"]

def test_review_rejects_missing_gate_voice_or_hash(tmp_path):
    qa_file,summary_file,final,qa,summary=synthetic_qa(tmp_path,"short")
    body=fixture()["body"]
    qa["gates"].pop("rights_ok");qa_file.write_text(json.dumps(qa))
    assert a.review_eligibility(tmp_path,"short",body)["reason"]=="qa_gate_schema_mismatch"
    qa["gates"]["rights_ok"]=True;qa["voice_speed"]=1;qa_file.write_text(json.dumps(qa))
    assert a.review_eligibility(tmp_path,"short",body)["reason"]=="approved_voice_hold"
    qa["voice_speed"]=0.86;qa_file.write_text(json.dumps(qa))
    final.write_bytes(b"tampered")
    assert a.review_eligibility(tmp_path,"short",body)["reason"]=="media_hash_mismatch"

def test_wikimedia_only_media_allowlist_no_publisher_or_unverified_license():
    permitted={"source_api":"Wikimedia Commons","license":"by","foreign_landing_url":"https://commons.wikimedia.org/wiki/File:Test.jpg","url":"https://upload.wikimedia.org/wikipedia/commons/abc/Test.jpg","license_url":"https://creativecommons.org/licenses/by/4.0/"}
    rows=[permitted,dict(permitted,url="https://publisher.example/photo.jpg"),dict(permitted,license="by-sa"),dict(permitted,source_api="Openverse"),dict(permitted,license_url="https://unknown.example/license")]
    assert a.commons_rows(lambda terms:rows,["test"])==[permitted]

def test_public_review_summary_only_fixed_metrics(tmp_path):
    path=tmp_path/"summary.json"
    path.write_text(json.dumps({"edition":"short","review_ready":False,"reason":"RAW_SOURCE_DO_NOT_EXPOSE","failed_gates":["duration_ok","RAW_MODEL"],"audio_lufs":-16.2,"stories":"RAW_PRIVATE","raw_source":"secret"}))
    value=a.sanitize_review_summary(path)
    assert value=={"edition":"short","review_ready":False,"failed_gates":["duration_ok"],"audio_lufs":-16.2,"stories":None}

def test_public_receiver_fingerprint_exact_and_ciphertext_only_workflow():
    import hashlib
    from cryptography.hazmat.primitives.serialization import load_pem_public_key,Encoding,PublicFormat
    root=Path(__file__).resolve().parents[1]
    key=load_pem_public_key((root/"qa_requests/autonomous-review-recipient.pem").read_bytes())
    assert key.key_size==3072
    assert hashlib.sha256(key.public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).hexdigest()=="632c23b7189c374d22245dbfab2158923803017a58c9c81c7280c3cc522cb73e"
    workflow=(root.parents[1]/".github/workflows/v2-autonomous-integrated-review.yml").read_text()
    assert workflow.count("source_enrichment_proof.py collect")==1 and workflow.count("autonomous_ephemeral.py\" narrate")==1
    assert workflow.count("FREENEWSAPI_KEY:")==1
    assert workflow.count("uses: actions/upload-artifact@v4")==2
    uploads=[line.strip() for line in workflow.splitlines() if "path: " in line and "informalbuff-encrypted-export" in line]
    assert len(uploads)==2 and all(line.endswith(".enc") for line in uploads)
    assert "timeout-minutes: 120" in workflow and "INFORMALBUFF_PUBLISHING_ENABLED: \"false\"" in workflow
