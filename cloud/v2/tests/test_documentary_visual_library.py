"""No internet, audio, source collection, or publishing. All evidence fixtures fictional."""
from pathlib import Path
import os,sys,copy,hashlib
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1]
os.environ["V2_FONT_ROOT"]=str(ROOT/"fonts/artifacts")+"/"
os.environ["V2_MAP_DATA"]=str(ROOT/"assets/ne_110m_admin_0_countries.geojson")
sys.path.insert(0,str(ROOT))
import documentary_visual_library as doc
import render_live as r

def fixture(kind):
    # Fictional technical proof: numbers intentionally differ from real stories.
    data={
       "winter_storm":("Minnesota winter storm prompts Twin Cities road advice.",[
           "A winter storm affected Minnesota and the Twin Cities.",
           "Officials advised travelers to stay off roads.",
           "The fictional report counted 7 jackknifed semis and 31 vehicles off the road.",
           "Twin Cities snow emergencies were announced."]),
       "supermoon":("Final full Moon forecast as largest supermoon.",[
           "The largest supermoon was predicted for this fictional test.",
           "The full Moon is expected at its closest approach.",
           "The forecast suggests possible clearer spells."]),
       "iss_cooling":("Station spacewalk planned for external cooling loop.",[
           "A station spacewalk was planned to restore one of two external cooling loops.",
           "The crew will prepare a pump module replacement.",
           "A second spacewalk was planned."])
    }
    head,claims=data[kind];atoms=[];sources=[]
    for i,t in enumerate(claims):
        sid=f"s{i}"
        atoms.append({"id":f"a{i}","claim":t,"support_verified":False,"evidence_ids":[sid]})
        sources.append({"id":sid,"url":f"https://example.invalid/{kind}/{i}","raw_html_sha256":"a"*64,"excerpts":[{"excerpt_id":f"e{i}","text":t,"exact_substring_verified":True}]})
    return {"head":head,"fact_atoms":atoms,"sources":sources,"spoken":head}, {a["id"] for a in atoms}

def test_v4_binding_and_immutable_flags():
    for kind in doc.RULES:
        story,accepted=fixture(kind);old=copy.deepcopy(story)
        plan=doc.derive_plan(story,accepted)
        assert plan and plan["motif"]==kind and plan["illustration_only"]
        assert plan["motif_proof"]["atom_id"] in accepted
        assert plan["motif_proof"]["source_id"]=="s0"
        assert plan["motif_proof"]["evidence_id"]=="e0"
        assert story==old and all(not a["support_verified"] for a in story["fact_atoms"])
    story,accepted=fixture("winter_storm")
    p=doc.derive_plan(story,accepted)
    assert p["details"]["semis"]["value"]=="7" and p["details"]["offroad"]["value"]=="31"

def test_unapproved_and_mismatched_scene_are_held():
    story,accepted=fixture("iss_cooling")
    assert doc.derive_plan(story,set()) is None
    assert doc.derive_plan(story,accepted-{"a0"}) is None
    mod=copy.deepcopy(story);mod["sources"][0]["excerpts"][0]["exact_substring_verified"]=False
    assert doc.derive_plan(mod,accepted) is None
    mod=copy.deepcopy(story);mod["sources"][0]["raw_html_sha256"]="invalid"
    assert doc.derive_plan(mod,accepted) is None
    mod=copy.deepcopy(story);mod["head"]="Illustrative snowstorm in Minnesota"
    assert doc.derive_plan(mod,accepted) is None

def test_numbers_must_agree_and_be_accepted():
    story,accepted=fixture("winter_storm")
    mod=copy.deepcopy(story);mod["sources"][2]["excerpts"][0]["text"]="The report counted 70 jackknifed semis and 310 vehicles off the road."
    assert "semis" not in doc.derive_plan(mod,accepted)["details"]
    assert "offroad" not in doc.derive_plan(mod,accepted)["details"]
    assert "semis" not in doc.derive_plan(story,accepted-{"a2"})["details"]
    # Source URL and excerpt ID are explicitly traceable.
    p=doc.derive_plan(story,accepted)
    assert p["details"]["semis"]["source_url"].endswith("/2")
    assert p["details"]["semis"]["evidence_id"]=="e2"

def test_planned_not_completed():
    story,accepted=fixture("iss_cooling")
    mod=copy.deepcopy(story)
    mod["fact_atoms"][1]["claim"]="The crew replaced the pump module."
    mod["sources"][1]["excerpts"][0]["text"]=mod["fact_atoms"][1]["claim"]
    assert "planned_pump" not in doc.derive_plan(mod,accepted)["details"]

def test_asset_provenance_fail_closed(tmp_path):
    story,accepted=fixture("supermoon");p=doc.derive_plan(story,accepted)
    assert doc.approved_still(p,{},tmp_path) is None
    file=tmp_path/"fake.png";Image.new("RGB",(400,400),(4,40,90)).save(file)
    sha=hashlib.sha256(file.read_bytes()).hexdigest()
    rec={"asset_id":"nasa_svs_supermoon_2020","asset_url":"https://science.nasa.gov/wp-content/uploads/2024/08/supermoon.png","source_page":"https://science.nasa.gov/moon/supermoons/","license_url":"https://science.nasa.gov/svs/svs-faq/","credit":"NASA Scientific Visualization Studio","archive_label":"NASA SVS / OCT 1 2020 ARCHIVE","rights_verified":True,"subject_match_verified":True,"third_party_clear":True,"contains_identifiable_person":False,"current_event_photo":False,"sha256":sha,"path":"fake.png"}
    # Test-only fixture bytes; production correctness depends on actual asset rights and subject inspection.
    assert doc.approved_still(p,rec,tmp_path)[1]=="NASA SVS / OCT 1 2020 ARCHIVE"
    for k,v in [("sha256","0"*64),("path","../fake.png"),("rights_verified",False),("current_event_photo",True),("subject_match_verified",False),("contains_identifiable_person",True),("asset_url","https://not-nasa.example/image.png")]:
        assert doc.approved_still(p,dict(rec,**{k:v}),tmp_path) is None
    # NASA Moon photo must not silently be applied to a space-station article.
    s,a=fixture("iss_cooling");assert doc.approved_still(doc.derive_plan(s,a),rec,tmp_path) is None

def test_scene_cuts_motion_and_render_contract():
    for kind in doc.RULES:
        s,a=fixture(kind);plan=doc.derive_plan(s,a)
        frames=[np.asarray(doc.render_panel(plan,p,r)) for p in (.03,.24,.45,.61,.73,.95)]
        assert all(f.shape==(440,720,3) for f in frames)
        # Story beats differ materially, and within-beat motion is not mere bottom progress.
        for i,j,limit in ((0,1,.012),(0,2,.10),(2,4,.10),(4,5,.012)):
            assert np.mean(np.any(frames[i][:-44]!=frames[j][:-44],axis=2))>limit,(kind,i,j)
        frame=r.BGS[0].copy();old=np.asarray(frame).copy()
        assert doc.draw_documentary(frame,ImageDraw.Draw(frame),s,.5,r.ACC[0],r,a)
        new=np.asarray(frame)
        assert np.array_equal(old[:285],new[:285]) and np.array_equal(old[725:],new[725:])
        assert not doc.draw_documentary(frame,ImageDraw.Draw(frame),s,.5,r.ACC[0],r,set())

def test_sample_sheet(tmp_path):
    out=os.environ.get("DOC_FRAME_PROOF_DIR")
    if not out:return
    dest=Path(out);dest.mkdir(parents=True,exist_ok=True)
    sheet=Image.new("RGB",(2160,3*480),(5,11,20));d=ImageDraw.Draw(sheet)
    for row,kind in enumerate(doc.RULES):
        s,a=fixture(kind);plan=doc.derive_plan(s,a)
        for col,p in enumerate((.12,.49,.84)):
            panel=doc.render_panel(plan,p,r);sheet.paste(panel,(col*720,row*480+40))
            d.text((col*720+16,row*480+9),f"FICTIONAL TECHNICAL PROOF • {kind.upper()} • SHOT {col+1}",font=r.font("mono",19),fill=(244,198,100))
    sheet.save(dest/"documentary-frame-samples.jpg",quality=92)
