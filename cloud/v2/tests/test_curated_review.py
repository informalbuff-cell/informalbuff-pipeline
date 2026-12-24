import copy
from datetime import datetime, timezone
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from curated_review import prepare, narration_only_script, stamp

NOW=datetime(2026,12,24,12,tzinfo=timezone.utc)
SCENES=("transport","finance","finance","health","space","science","weather","culture","energy","parliament")
CATEGORIES=("TRANSPORT","BUSINESS","BUSINESS","HEALTH","SCIENCE","SCIENCE","ENVIRONMENT","CULTURE","ENERGY","POLITICS")
NARRATION=("Officials described an administrative decision after reviewing an existing proposal. "
           "The published documents explain the scope of the action and distinguish the decision from later implementation. "
           "The designated department will oversee the process, while further information is expected in its regular communications. "
           "The decision does not itself establish an outcome, and the supporting documents give readers the relevant context for evaluating the announcement.")
def fixture():
    items=[]
    for n,(scene,cat) in enumerate(zip(SCENES,CATEGORIES),1):
        url=f"https://publisher{n}.example/story"
        context=[
            dict(text="An official review considered the administrative proposal.",verified=True,source_url=url),
            dict(text="The action authorizes a process rather than reporting an outcome.",verified=True,source_url=url),
            dict(text="The relevant department oversees the process and issued the supporting document.",verified=True,source_url=url)]
        for c in context:c["text"]+=f" Reference {chr(64+n)}."
        evidence=[dict(url=url,publisher=f"Publisher {n}",verified=True,checked_at=NOW.isoformat(),same_event_confirmed=True)]
        if n<=3:
            evidence.append(dict(url=f"https://independent{n}.example/story",publisher=f"Independent {n}",verified=True,checked_at=NOW.isoformat(),same_event_confirmed=True,independent=True))
            context.append(dict(text=f"The separate record confirms the decision for project {chr(64+n)}.",verified=True,source_url=evidence[-1]["url"]))
        items.append(dict(head=f"Administrative decision for public project {chr(64+n)}",spoken="Officials announce a public administrative decision and outline its future process.",publisher=f"Publisher {n}",
            published_at="2026-12-24T00:00:00+00:00",url=url,category=cat,visual_scene=scene,
            verification=dict(verified=True,title_match=1,incipit_match=1,verified_at=NOW.isoformat(),source_title=f"Administrative decision for public project {chr(64+n)}",final_url=url),
            source_evidence=evidence,context_sentences=context,facts=[],approved_long_summary=NARRATION.replace('administrative decision',f'administrative decision for project {chr(64+n)}',1)))
    return dict(review_only=True,autonomous=False,research_reviewed=True,items=items)

def test_fixture_review_only():
    brief=prepare(fixture(),NOW)
    assert len(brief["items"])==10
    assert brief["selection"]["corroborated_stories"]==3
    assert brief["kind"]=="curated_review_only"
    assert all(i["media"] is None for i in brief["items"])

@pytest.mark.parametrize("mutate,reason",[
    (lambda x:x["items"].pop(),"exact_ten"),
    (lambda x:x["items"][0].update(media={"path":"forbidden"}),"media_not_allowed"),
    (lambda x:x["items"][0]["verification"].update(verified=False),"source_verification_missing"),
    (lambda x:x["items"][0]["verification"].update(title_match=0,incipit_match=0),"source_title_mismatch"),
    (lambda x:x["items"][0].update(published_at="2026-12-18"),"source_freshness_hold"),
    (lambda x:x["items"][0]["source_evidence"][1].update(independent=False),"independent_corroboration"),
    (lambda x:x["items"][0].update(approved_long_summary="Too short."),"long_originality_or_numeric"),
    (lambda x:x["items"][0].update(spoken="Officials announce a public decision involving 55 unverified projects."),"short_numeric"),
    (lambda x:x["items"][0].update(map_countries=["USA"]),"unverified_map"),
    (lambda x:x.update(autonomous=True),"review_scope"),
])
def test_fail_closed(mutate,reason):
    f=fixture()
    mutate(f)
    with pytest.raises(ValueError,match=reason):prepare(f,NOW)

def test_date_precision_conservative():
    f=fixture()
    f["items"][0].update(published_at="2026-12-23",publication_utc_offset_minutes=330,publication_timezone_verified=True)
    b=prepare(f,NOW)["items"][0]
    assert b["publication_precision"]=="date" and b["published_date"]=="2026-12-23"
    assert b["published_label"]=="2026-12-23"

@pytest.mark.parametrize("name",["audio_live.py","audio_long.py"])
def test_review_copy_omits_music(tmp_path,name):
    src=Path(__file__).resolve().parents[1]/name
    p=tmp_path/name
    p.write_text(src.read_text())
    narration_only_script(p)
    changed=p.read_text()
    assert "approved_music(" not in changed and "music.wav" not in changed and "MUSIC_SHA256" not in changed
    assert "ratio = None" in changed and "speed=0.86" in changed and "vr.synth(" in changed
    assert "approved_music(N, SR)" in src.read_text()

def test_review_output_stamped(tmp_path):
    p=tmp_path/"metadata.json"
    p.write_text('{"release_ready":true,"published":false}')
    (tmp_path/"platform-captions.json").write_text('{}')
    stamp(tmp_path)
    import json
    d=json.loads(p.read_text())
    assert d["release_ready"] is False and d["soundtrack_gate_held"] is True and d["autonomous_proof"] is False
    assert not (tmp_path/"platform-captions.json").exists()
