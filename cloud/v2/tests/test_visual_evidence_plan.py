"""Pure synthetic fixture and pixel-motion tests; no live network or media."""
from pathlib import Path
import os,sys,copy
import numpy as np
from PIL import ImageDraw
ROOT=Path(__file__).resolve().parents[1]
os.environ["V2_FONT_ROOT"]=str(ROOT/"fonts/artifacts")+"/"
os.environ["V2_MAP_DATA"]=str(ROOT/"assets/ne_110m_admin_0_countries.geojson")
sys.path.insert(0,str(ROOT))
import visual_evidence_plan as p
import render_live as r
import render_long as rl

def fixture(kind="ferry"):
    if kind=="ferry":
        claim="Council approved an electric ferry trial with 4 million credits."
        head="Council approved an electric ferry trial."
        val="4 million credits"
    else:
        claim="The library reading room reopens Monday with 6 desks."
        head="Library reading room reopens Monday."
        val="6 desks"
    return {"rank":1,"kind":"story","head":head,"category":"TEST","publisher":"FICTIONAL","published_label":"REVIEW","spoken":claim,"visual_scene":"transport" if kind=="ferry" else "documents","facts":[{"verified":True,"value":val,"source_url":"https://example.invalid/synthetic"}],"fact_atoms":[{"id":"a","claim":claim,"evidence_ids":["e"],"support_verified":True}],"evidence":[{"id":"e","excerpt":claim,"url":"https://example.invalid/synthetic"}],"texts":[head,claim]}

def test_pegged_motifs_and_provenance():
    for kind,motif in (("ferry","electric_ferry"),("library","library_reading")):
        item=fixture(kind);plan=p.derive_plan(item)
        assert plan["motif"]==motif and plan["motif_atom_id"]=="a" and plan["motif_evidence_id"]=="e"
        assert plan["figures"]==[{"value":item["facts"][0]["value"],"atom_id":"a","evidence_id":"e"}]
        assert plan["illustration_only"] is True
def test_unsupported_scene_fallback():
    for mut in ("support","wrong_excerpt","wrong_head","missing_eid","photo"):
        item=fixture()
        if mut=="support":item["fact_atoms"][0]["support_verified"]=False
        if mut=="wrong_excerpt":item["evidence"][0]["excerpt"]="Council announced a meeting."
        if mut=="wrong_head":item["head"]="Unrelated electric railway proposal."
        if mut=="missing_eid":item["fact_atoms"][0]["evidence_ids"]=["missing"]
        if mut=="photo":item["media"]={"path":"verified-photo.jpg"}
        assert p.derive_plan(item) is None
def test_wrong_number_units_never_displayed():
    for val in ("40 million credits","4 billion credits","4 million","4","4 million dollars"):
        item=fixture();item["facts"][0]["value"]=val
        figure=p.derive_plan(item)["figures"]
        if val=="4 million":
            # Partial value is not allowed: no meaningful terminal unit.
            assert not figure
        else:assert not figure
    item=fixture();item["facts"][0]["source_url"]="https://example.invalid/unlinked"
    assert not p.derive_plan(item)["figures"]
    item=fixture("library");item["facts"][0]["value"]="6 desks";item["evidence"][0]["excerpt"]="Library reading room reopens Monday with 16 desks."
    assert not p.derive_plan(item)["figures"]
def test_active_figure_timing():
    item=fixture();plan=p.derive_plan(item)
    assert p.active_figure(plan,.1) is None
    assert p.active_figure(plan,.6)["value"]=="4 million credits"
    assert p.active_figure(plan,.9) is None
    assert p.active_figure(plan,.1,"Budget: 4 million credits.")["value"]=="4 million credits"
def test_real_portrait_and_wide_renderer_motion():
    for kind in ("ferry","library"):
        item=fixture(kind)
        a=r.story_frame(1,item,.05,{"date_label":"FICTIONAL"});b=r.story_frame(1,item,.90,{"date_label":"FICTIONAL"})
        aa,bb=np.asarray(a),np.asarray(b)
        # Motion in actual art area, not just bottom progress.
        assert np.mean(np.any(aa[310:670]!=bb[310:670],axis=2))>.012
        assert np.array_equal(aa[:80],bb[:80])
        wa=rl.build_base(item,1,2,{"date_label":"FICTIONAL"});wb=wa.copy()
        rl.wide_illustration(wb,ImageDraw.Draw(wb),item,.95,r.ACC[0])
        assert np.array_equal(np.asarray(wa)[:,:700],np.asarray(wb)[:,:700])
        assert np.mean(np.any(np.asarray(wa)[120:600,710:1235]!=np.asarray(wb)[120:600,710:1235],axis=2))>.003
