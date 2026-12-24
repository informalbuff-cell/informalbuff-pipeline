import sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from live_news import verified_map_countries,classify_scene,sensitive_mass_attack
from media_resolver import _scene_relevant
from caption_policy import cover_tagline
from long_form import build_long_brief

def test_map_subject_not_incidental_country():
    title="New health study reports updated guidance in Australia"
    scene=classify_scene(title,["Australia"])
    assert verified_map_countries(title,"Canadian researchers also commented",scene)==[]
    assert verified_map_countries("Flood warning in Australia","Canada had rain last month","map_weather")==["Australia"]
    assert verified_map_countries("Flood warning","Canada and Australia both reported weather","map_weather")==[]

def test_visual_metadata_rejects_generic_cloud_and_wrong_country():
    solar={"head":"Geomagnetic storm expected to produce auroras","visual_scene":"space"}
    assert not _scene_relevant(solar,["solar","storm"],{"title":"Dark cloud thunderstorm","tags":[{"name":"solar"}]})
    assert _scene_relevant(solar,["solar","storm"],{"title":"Solar storm and aurora illustration"})
    weather={"head":"Flood warning in Australia","visual_scene":"map_weather","map_countries":["Australia"]}
    assert not _scene_relevant(weather,["flood","road"],{"title":"Flood road in Canada"})
    assert _scene_relevant(weather,["flood","road"],{"title":"Flood road in Australia"})
    assert sensitive_mass_attack("Authorities investigate school shooting")

def test_cover_no_body_paragraph_and_long_fallback_not_literal_copy(tmp_path):
    item={"rank":1,"head":"City library extends weekday hours","category":"CIVIC","visual_scene":"generic","publisher":"Synthetic","context_sentences":[{"verified":True,"text":"This is a long synthetic source sentence that must never be copied into an unvalidated long-form narration."}]}
    assert len(cover_tagline(item).split())<=8 and "sentence" not in cover_tagline(item)
    doc=build_long_brief({"items":[item],"hook":"Library update"},tmp_path/"brief.json")
    assert "long synthetic source sentence" not in " ".join(x["text"] for x in doc["lines"])

def test_cover_uses_only_validated_short_hook():
    item={"category":"HEALTH","visual_scene":"generic","cover_hook":"New health guidance sparks interest"}
    assert "New health" not in cover_tagline(item)
    item["cover_hook_verified"]=True
    assert cover_tagline(item)=="New health guidance sparks interest"

def test_illustration_topic_without_false_geography():
    assert classify_scene("Hospital announces new medical guidance",[])=="health"
    assert classify_scene("Electricity network power outage reported",[])=="energy"
    assert classify_scene("Airport transport disruption reported",[])=="transport"
    assert verified_map_countries("Hospital announces new medical guidance","Australia experts commented","health")==[]

def test_category_is_source_scene_not_feed_topic():
    from live_news import scene_category
    assert scene_category(classify_scene("Hospice announces patient care changes",[]))=="HEALTH"
    assert scene_category(classify_scene("Parliament passes new bill",[]))=="POLITICS"
    solar={"head":"Geomagnetic storm expected to produce auroras","visual_scene":"space"}
    assert not _scene_relevant(solar,["solar","storm"],{"title":"Solar storm cloud photograph"})
