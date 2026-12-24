import json
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quality_model as q

class FakeModel:
    def __init__(self, raw): self.raw=raw
    def complete(self, system, payload, **kwargs): return self.raw

def brief():
    return {"hook":"A verified update", "items":[
        {"rank":1,"head":"Verified A","spoken":"Verified A","verification":{"verified":True}},
        {"rank":2,"head":"Verified B","spoken":"Verified B","verification":{"verified":True}},
    ]}

def test_editor_reorders_only_verified_existing_text():
    doc=brief()
    verdict=q.editorial_review(FakeModel({"score":90,"rank_order":[2,1],"issues":[]}),doc)
    assert verdict["passed"]
    edited=q.apply_editorial_order(doc,verdict)
    assert [i["head"] for i in edited["items"]]==["Verified B","Verified A"]
    assert [i["rank"] for i in edited["items"]]==[1,2]

def test_fabricated_story_rank_and_blocking_issue_rejected():
    with pytest.raises(ValueError):
        q.editorial_review(FakeModel({"score":90,"rank_order":[7,1],"issues":[]}),brief())
    verdict=q.editorial_review(FakeModel({"score":90,"rank_order":[2,1],"issues":[{"code":"fact_mismatch","severity":"blocking","scene_rank":1}]}),brief())
    assert not verdict["passed"]
    assert q.apply_editorial_order(brief(),verdict)["items"][0]["head"]=="Verified A"

def test_malformed_model_response_rejected():
    with pytest.raises(ValueError):
        q.validate_review({"score":True,"issues":[]},q.EDITOR_CODES,{1})
    with pytest.raises(ValueError):
        q.validate_review({"score":99,"issues":[{"code":"raw_story_text","severity":"warning","scene_rank":1}]},q.EDITOR_CODES,{1})

def test_visual_gate_real_image_payload(tmp_path):
    p=tmp_path/"frame.jpg";from PIL import Image;Image.new("RGB",(100,100),"white").save(p)
    model=FakeModel(dict(edge_clipping=False,text_overlap=True,topic_mismatch=False,unreadable=False,misleading=False))
    result=q.vision_review(model,[(1,p)],brief())
    assert not result["passed"]

def test_disabled_model_never_reports_pass(tmp_path):
    disabled=q.review_with_model("editorial",brief(),enabled=False)
    report=q.write_summary(tmp_path/"qa.json","short",True,disabled,disabled,1)
    assert report["gates"]=={"technical":True,"editorial":False,"visual":False}
    assert report["publication"]=={"enabled":False}
    assert not report["model"]["passed"]

def test_public_summary_strips_model_extras(tmp_path):
    x={"enabled":True,"passed":False,"score":77,"issues":[{"code":"text_overlap","severity":"blocking","scene_rank":1,"raw":"DO NOT SHARE"}]}
    q.write_summary(tmp_path/"qa.json","short",True,x,x,1)
    assert "DO NOT SHARE" not in (tmp_path/"qa.json").read_text()

def test_numeric_claim_unit_and_value_must_be_source_bound():
    doc=brief()
    doc["items"][0]["head"]="Winds could reach 100 km/h"
    doc["items"][0]["spoken"]="Winds could reach 100 km/h"
    assert q.numeric_source_issues(doc)==[]
    doc["items"][0]["spoken"]="Winds reached 200 km/h"
    assert q.numeric_source_issues(doc)[0]["code"]=="fact_mismatch"
    class NoModel:
        def complete(self,*args): raise AssertionError("Unverified numeric claims must be rejected before model")
    assert not q.editorial_review(NoModel(),doc)["passed"]
    doc["items"][0]["spoken"]="Winds reached 100 km"
    assert q.numeric_source_issues(doc)

def test_compact_per_story_ranking_and_hard_rejection():
    class Compact:
        def __init__(self, results): self.results=iter(results)
        def complete(self, system, payload, max_tokens, schema=None):
            assert max_tokens==64 and schema["additionalProperties"] is False
            return next(self.results)
    doc=brief()
    verdict=q.editorial_review_compact(Compact([{"supported":True,"importance":72},{"supported":True,"importance":93}]),doc)
    assert verdict["passed"] and verdict["rank_order"]==[2,1]
    verdict=q.editorial_review_compact(Compact([{"supported":False,"importance":90},{"supported":True,"importance":93}]),doc)
    assert not verdict["passed"] and verdict["issues"][0]["code"]=="source_mismatch"
    with pytest.raises(ValueError): q.editorial_review_compact(Compact([{"supported":"true","importance":90},{"supported":"true","importance":90}]),doc)

def test_vision_schema_binds_rank_and_one_repair(tmp_path):
    p=tmp_path/"frame.jpg";from PIL import Image;Image.new("RGB",(100,100),"white").save(p)
    class Repairs:
        def __init__(self): self.calls=0
        def complete(self,system,payload,**kwargs):
            self.calls+=1
            assert kwargs["schema"]["additionalProperties"] is False
            if self.calls==1: return {"unknown":False}
            return dict(edge_clipping=False,text_overlap=True,topic_mismatch=False,unreadable=False,misleading=False)
    m=Repairs()
    result=q.vision_review(m,[(1,p)],brief())
    assert m.calls==2 and result["schema_repairs"]==1 and not result["passed"]
    assert result["issues"][0]["scene_rank"]==1
    class Invalid:
        def complete(self,*args,**kwargs): return {"score":90,"issue":"unknown","blocking":False}
    with pytest.raises(ValueError):q.vision_review(Invalid(),[(1,p)],brief())

def test_source_dossier_modality_is_explicit_not_fake_photo(tmp_path):
    from PIL import Image
    p=tmp_path/"frame.jpg";Image.new("RGB",(100,100),"white").save(p)
    doc=brief();doc["items"][0]["visual_scene"]="generic"
    class Capture:
        def complete(self,system,payload,**kwargs):
            data=json.loads(payload[0]["text"])
            assert data["expected_modality"]=="documentary source dossier using verified story text; no map or photo expected"
            return dict(edge_clipping=False,text_overlap=False,topic_mismatch=False,unreadable=False,misleading=False)
    assert q.vision_review(Capture(),[(1,p)],doc)["passed"]

def test_binary_visual_ground_truth_score_and_blocking():
    good=dict(edge_clipping=False,text_overlap=False,topic_mismatch=False,unreadable=False,misleading=False)
    assert q.validate_frame_review(good,q.VISUAL_CODES|{"fact_mismatch"},1)["score"]==100
    bad=dict(good,text_overlap=True)
    v=q.validate_frame_review(bad,q.VISUAL_CODES|{"fact_mismatch"},1)
    assert v["score"]==75 and not v["passed"] and v["issues"][0]["code"]=="text_overlap"
    with pytest.raises(ValueError):q.validate_frame_review(dict(good,text_overlap="false"),q.VISUAL_CODES,1)

def test_editorial_response_exact_schema_one_repair():
    class Model:
        def __init__(self):self.calls=0
        def complete(self,system,payload,max_tokens,schema):
            self.calls+=1
            assert schema["required"]==["supported","importance"]
            if self.calls==1:return {"supported":"true","importance":95}
            return {"supported":True,"importance":90}
    doc=brief();doc["items"]=doc["items"][:1]
    m=Model();v=q.editorial_review_compact(m,doc)
    assert v["passed"] and v["schema_repairs"]==1 and m.calls==2

def test_cover_expected_title_not_unrelated_reference(tmp_path):
    from PIL import Image
    p=tmp_path/"frame.jpg";Image.new("RGB",(100,100),"white").save(p)
    doc=brief();doc["qa_cover_title"]="THE DAY IN 10 STORIES"
    class Capture:
        def complete(self,system,payload,**kwargs):
            data=json.loads(payload[0]["text"])
            assert data["title"]=="THE DAY IN 10 STORIES" and data["first_story"]=="Verified A"
            assert len(payload)==2 # only candidate, not prior edition reference image
            return dict(edge_clipping=False,text_overlap=False,topic_mismatch=False,unreadable=False,misleading=False)
    assert q.vision_review(Capture(),[(0,p)],doc,p)["passed"]

def test_flagged_media_fallback_preserves_story_text():
    doc=brief();item=doc["items"][0];item.update(media={"path":"sample"},visual_scene="map_geo",map_countries=["India"])
    orig=item["spoken"]
    assert q.apply_irrelevant_media_fallback(doc,{"issues":[{"code":"irrelevant_media","severity":"blocking","scene_rank":1}]})
    assert "media" not in item and item["visual_scene"]=="generic" and not item["map_countries"] and item["spoken"]==orig

def test_original_long_paraphrase_no_body_copy_or_numeric_invention():
    item={"rank":1,"head":"City issues a flood warning","publisher":"Synthetic","verification":{"verified":True},"context_sentences":[{"verified":True,"text":"The local emergency agency announced a warning after rainfall raised river levels. Forecasters said winds may reach 100 km/h. Officials asked residents near the river to watch updates and avoid flooded roads."}]}
    original="Residents close to the river have been asked to monitor updates following a local warning. Rising water levels after rain prompted the emergency agency to act, and officials advised against using roads covered by water. Weather forecasts for the area suggest wind speeds could reach 100 km/h."
    assert q.original_summary_valid(original,item)
    assert not q.original_summary_valid(original.replace("100 km/h","200 km/h"),item)
    assert not q.original_summary_valid(item["context_sentences"][0]["text"]+" This is an additional line of detail about the situation.",item)
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            return {"summary":original} if "summary" in schema["required"] else {"supported":True}
    result=q.paraphrase_long(Model(),{"items":[item]})
    assert result["passed"] and result["summaries"][1]==original

def test_cover_hook_is_original_and_supported():
    item={"rank":1,"head":"City issues flood warning after heavy rain","publisher":"Synthetic","verification":{"verified":True},"context_sentences":[{"verified":True,"text":"Forecasters expect additional rain."}]}
    assert q.cover_hook_valid("Flood alert for city residents",item)
    assert not q.cover_hook_valid("City issues flood warning after heavy rain",item)
    assert not q.cover_hook_valid("City faces 200 km/h winds",item)
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            return {"hook":"Flood alert for city residents"} if "hook" in schema["required"] else {"supported":True}
    assert q.propose_cover_hook(Model(),item)["passed"]

def test_cover_repair_changes_prompt_and_preserves_gates():
    item={"rank":1,"head":"City issues flood warning after heavy rain","publisher":"Synthetic","verification":{"verified":True},"context_sentences":[{"verified":True,"text":"Forecasters expect additional rain."}]}
    class Model:
        def __init__(self):self.calls=[]
        def complete(self,system,payload,max_tokens,schema):
            if "hook" not in schema["required"]:return {"supported":True}
            self.calls.append(system)
            return {"hook":"City issues flood warning after heavy rain" if len(self.calls)==1 else "Flood alert for city residents"}
    m=Model()
    result=q.propose_cover_hook(m,item)
    assert result["passed"] and result["rejections"]==["source_copy"]
    assert len(m.calls)==2 and "source_copy" in m.calls[1] and m.calls[0]!=m.calls[1]

def test_cover_rejects_unverified_claim_twice():
    item={"rank":1,"head":"City issues flood warning after heavy rain","publisher":"Synthetic","verification":{"verified":True},"context_sentences":[]}
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            return {"hook":"Entire city evacuated before flood"} if "hook" in schema["required"] else {"supported":False}
    result=q.propose_cover_hook(Model(),item)
    assert not result["passed"] and result["rejections"]==["unsupported_claim","unsupported_claim"]

def test_candidate_filter_never_admits_low_value_or_short_context():
    item={"rank":1,"head":"City flood warning follows rainfall","spoken":"City flood warning follows rainfall","publisher":"Synthetic","verification":{"verified":True},"context_sentences":[{"verified":True,"text":"The local agency warned residents about the rising river after heavy rainfall. Officials asked people near low-lying areas to follow updates and avoid roads covered by water. The forecast includes more rain and emergency responders are monitoring the situation. The city published its warning on the municipal website. Residents can check official information before traveling. Local officials said authorities would continue reviewing conditions throughout the day."}]}
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            return {"supported":True,"importance":10}
    counts={}
    assert q.approve_live_candidate(Model(),item,counts) is None and counts=={"editorial_rejected":1}
    item["context_sentences"]=[]
    assert q.approve_live_candidate(Model(),item,counts) is None and counts["insufficient_verified_context"]==1

def test_long_approved_set_rejects_unverified_text():
    item={"rank":1,"head":"City flood warning follows rainfall","verification":{"verified":True},"context_sentences":[],"approved_long_summary":"Unverified words"}
    result=q.approved_long_paraphrases({"items":[item]})
    assert not result["passed"] and not result["summaries"]

def test_batch_editor_rejects_low_value_before_long_summary(monkeypatch):
    context="The local agency warned residents about the rising river after heavy rainfall. Officials asked people near low-lying areas to follow updates and avoid roads covered by water. The forecast includes more rain and emergency responders are monitoring the situation. The city published its warning on the municipal website. Residents can check official information before traveling. Local officials said authorities would continue reviewing conditions throughout the day."
    def item(rank,publisher,scene):
        return {"rank":rank,"head":"City flood warning follows rainfall","spoken":"City flood warning follows rainfall","publisher":publisher,"category":"WEATHER","feed_topic":"environment","visual_scene":scene,"verification":{"verified":True},"context_sentences":[{"verified":True,"text":context}]}
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            assert "results" in schema["required"]
            return {"results":[{"rank":1,"supported":True,"importance":90},{"rank":2,"supported":True,"importance":10}]}
    calls=[]
    def paraphrase(model,brief,min_words):
        rank=brief["items"][0]["rank"];calls.append(rank)
        return {"passed":False,"summaries":{},"rejection_counts":{"length":1}}
    monkeypatch.setattr(q,"paraphrase_long",paraphrase)
    counts={}
    assert q.select_approved_candidates(Model(),[item(1,"A","weather"),item(2,"B","health")],counts,target=1)==[]
    assert calls==[1] and counts["editorial_rejected"]==1 and counts["paraphrase_length"]==1

def test_batch_missing_rank_falls_back_to_individual_guard():
    context="The local agency warned residents about the rising river after heavy rainfall. Officials asked people near low-lying areas to follow updates and avoid roads covered by water. The forecast includes more rain and emergency responders are monitoring the situation. The city published its warning on the municipal website. Residents can check official information before traveling. Local officials said authorities would continue reviewing conditions throughout the day."
    item={"rank":1,"head":"City flood warning follows rainfall","spoken":"City flood warning follows rainfall","publisher":"A","category":"WEATHER","verification":{"verified":True},"context_sentences":[{"verified":True,"text":context}]}
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            return {"results":[{"rank":99,"supported":True,"importance":90}]} if "results" in schema["required"] else {"supported":False,"importance":90}
    counts={}
    assert q.batch_screen_candidates(Model(),[item],counts)==[]
    assert counts["batch_schema_fallback"]==1 and counts["editorial_rejected"]==1

def test_diverse_set_planner_resolves_greedy_publisher_trap():
    def candidate(rank,score,category,scene,publisher):
        return (score,{"rank":rank,"category":category,"visual_scene":scene,"publisher":publisher})
    pool=[candidate(1,99,"A","one","X"),candidate(2,90,"A","one","Y"),
          candidate(3,85,"B","two","P"),candidate(4,80,"C","three","Q"),
          candidate(5,75,"D","four","X")]
    plan=q.plan_diverse_candidates(pool,target=4)
    assert {i["rank"] for _,i in plan}=={2,3,4,5}

def test_failed_summary_replans_and_replaces_without_consuming_quota(monkeypatch):
    def candidate(rank,score,category,scene,publisher):
        return (score,{"rank":rank,"category":category,"visual_scene":scene,"publisher":publisher,"context_sentences":[]})
    pool=[candidate(1,99,"A","one","X"),candidate(2,95,"B","two","P"),
          candidate(3,90,"C","three","Q"),candidate(4,85,"D","four","R"),
          candidate(5,84,"A","one","Y")]
    monkeypatch.setattr(q,"batch_screen_candidates",lambda model,items,counts:list(pool))
    calls=[]
    def paraphrase(model,brief,min_words):
        rank=brief["items"][0]["rank"];calls.append(rank)
        return {"passed":rank!=1,"summaries":{rank:"verified summary"} if rank!=1 else {},"rejection_counts":{}}
    monkeypatch.setattr(q,"paraphrase_long",paraphrase)
    counts={}
    result=q.select_approved_candidates(None,[],counts,target=4)
    assert {i["rank"] for i in result}=={2,3,4,5}
    assert len(calls)==len(set(calls))==5 and counts["accepted"]==4 and counts["paraphrase_rejected"]==1

def test_structured_summary_rejects_repeat_and_short_text():
    item={"rank":1,"head":"City flood warning","verification":{"verified":True},"publisher":"Synthetic","context_sentences":[{"verified":True,"text":"The local agency warned residents about the rising river after heavy rainfall. Officials asked people near low-lying areas to follow updates and avoid roads covered by water. The forecast includes more rain and emergency responders are monitoring the situation. The city published its warning on the municipal website. Residents can check official information before traveling. Local officials said authorities would continue reviewing conditions throughout the day."}]}
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            sentence="Residents should follow official information about the river and avoid flooded roads."
            return {"sentences":[sentence]*5} if "sentences" in schema["required"] else {"summary":" ".join([sentence]*5)}
    result=q.paraphrase_long(Model(),{"items":[item]},min_words=62)
    assert not result["passed"] and result["rejection_counts"]["repeated_sentence"]==2

def test_summary_rejection_identifies_source_copy_and_new_number():
    item={"rank":1,"head":"Agency issues flood warning","verification":{"verified":True},"context_sentences":[{"verified":True,"text":"The agency warned residents that rising water levels may affect roads near the city. Officials asked people to follow the forecast."}]}
    copied="The agency warned residents that rising water levels may affect roads near the city. Officials asked people to follow the forecast. Residents can obtain official updates and assess travel arrangements using current advice from local authorities while the weather warning remains active and officials continue monitoring changing conditions in the region."
    assert q.original_summary_rejection(copied,item)=="source_copy"
    # Rejection order is explicit and never emits raw source text.
    assert q.original_summary_rejection("Too short",item)=="length"
