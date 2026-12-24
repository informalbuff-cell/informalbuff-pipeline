"""Synthetic deterministic copy-risk slots and targeted repair contracts."""
import json
from datetime import datetime,timezone
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import autonomous_ephemeral as a
import quality_model as q

def test_story():
    evidence=[];atoms=[]
    for i in range(4):
        k=f"atom{i}";e=f"e{i}";topic=chr(65+i)
        evidence.append({"id":e,"source_verified":True,"same_event_verified":True,
            "excerpt":f"The synthetic record confirms public matter topic{topic} for local residents. The deliberately copied source sentence contains precisely these distinctive words for review."})
        atoms.append({"id":k,"claim":f"Agency confirmed distinct topic{topic} public matter","evidence_ids":[e],"support_verified":True})
    return {"rank":1,"fact_atoms":atoms,"evidence":evidence}

def test_targeted_copy_repair_preserves_already_passing_group():
    story=test_story();calls=[];stats={}
    copied="The deliberately copied source sentence contains precisely these distinctive words for review."
    def fresh(group,n):return " ".join(f"originalgroup{group}word{x}" for x in range(n))+"."
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            data=json.loads(payload[0]["text"])
            if "sentences" in schema["required"]:
                ids=[g["group"] for g in data];calls.append(ids)
                if ids==[1]:return {"sentences":[{"group":1,"sentence":fresh(1,data[0]["target_words"])}]}
                assert ids==[2]
                if not data[0]["previous_failed_sentence"]:return {"sentences":[{"group":2,"sentence":copied}]}
                assert data[0]["previous_failed_sentence"]==copied and data[0]["avoid_sequences"]
                assert all("semantic_fields" in x for x in data[0]["facts"])
                return {"sentences":[{"group":2,"sentence":fresh(2,data[0]["target_words"])}]}
            if "roles" in schema["required"]:
                roles={k:[] for k in a.SLOT_ROLES};roles["actor"]=["Distinct","actor",data["atom_id"]];roles["action"]=["Separate","verified","action"]
                return {"atom_id":data["atom_id"],"roles":roles}
            if "results" in schema["required"]:
                return {"results":[{"atom_id":x["atom_id"],"equivalent":True,"source_supported":True,"attribution_preserved":True} for x in data]}
            return {"supported":True,"all_atoms_used":True,"attribution_preserved":True,"no_filler":True}
    result=a.one_story(Model(),story,{"target_words":40,"min_words":38,"max_words":44},datetime.now(timezone.utc),stats)
    assert calls==[[1],[2],[2]]
    assert result["text"].startswith(fresh(1,20))
    assert len(result["text"].split())==40 and len(result["atom_ids"])==4
    assert stats["narration_copy_repairs"]==1 and stats["narration_slot_groups"]==1
    assert not q._word_ngrams(result["text"],8)&q._word_ngrams(" ".join(e["excerpt"] for e in story["evidence"]),8)

def test_slots_refuse_unverified_atom_before_model():
    story=test_story();atoms={x["id"]:x for x in story["fact_atoms"]};evidence={x["id"]:x for x in story["evidence"]}
    atoms["atom0"]["support_verified"]=False
    class NoModel:
        def complete(self,*args,**kwargs):pytest.fail("unverified atom entered paraphraser")
    with pytest.raises(a.NarrationHold,match="slot_unverified_atom"):a.source_safe_slots(NoModel(),["atom0"],atoms,evidence,"",stats={})

def test_slot_semantic_equivalence_is_not_inferred_from_shape():
    story=test_story();atoms={x["id"]:x for x in story["fact_atoms"]};evidence={x["id"]:x for x in story["evidence"]}
    calls=[]
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            calls.append(schema["required"])
            if "roles" in schema["required"]:
                roles={k:[] for k in a.SLOT_ROLES};roles["actor"]=["Original","compact","subject"];roles["action"]=["Different","unsupported","action"]
                return {"atom_id":"atom0","roles":roles}
            return {"results":[{"atom_id":"atom0","equivalent":False,"source_supported":False,"attribution_preserved":True}]}
    with pytest.raises(a.NarrationHold,match="slot_equivalence"):a.source_safe_slots(Model(),["atom0"],atoms,evidence,"",stats={})
    assert calls==[["atom_id","roles"],["results"],["atom_id","roles"],["results"]]

def test_exact_numeric_omission_rejected_not_only_hallucination():
    story=test_story();atoms={x["id"]:x for x in story["fact_atoms"]};evidence={x["id"]:x for x in story["evidence"]}
    atoms["atom0"]["claim"]="The agency allocated 4 million credits"
    evidence["e0"]["excerpt"]="The agency allocated 4 million credits for the temporary program."
    group={"atom_ids":["atom0"],"min_words":6,"max_words":16}
    reason,_=a.check_sentence("The agency approved funding for the temporary program.",group,atoms,evidence,evidence["e0"]["excerpt"],[])
    assert reason=="sentence_numeric"

def test_cross_story_boundary_source_copy_held():
    stories=[{"evidence":[{"excerpt":"alpha beta gamma delta epsilon zeta eta theta"}]},{"evidence":[{"excerpt":"Different factual content appears in the separate synthetic report."}]}]
    outputs=[{"rank":1,"text":"alpha beta gamma delta."},{"rank":2,"text":"epsilon zeta eta theta."}]
    with pytest.raises(a.NarrationHold,match="edition_source_copy"):a.edition_copy_check(stories,outputs)

def test_per_group_bounds_preserve_whole_depth_budget():
    groups=a.sentence_plan(test_story()["fact_atoms"],48)
    bounds=a.group_bounds(groups,{"target_words":48,"min_words":45,"max_words":52})
    assert sum(x["min_words"] for x in bounds)==45
    assert sum(x["max_words"] for x in bounds)==52
    assert all(x["min_words"]<=x["target_words"]<=x["max_words"]<=16*len(x["atom_ids"]) for x in bounds)

def test_native_role_arrays_reject_packed_words_overflow_and_empty_roles():
    roles={k:[] for k in a.SLOT_ROLES};roles["actor"]=["The","council"];roles["action"]=["approved"]
    raw={"atom_id":"atom0","roles":roles}
    assert a.validated_roles(raw,"atom0")=={"actor":"The council","action":"approved"}
    roles["actor"]=["two words in one token"]
    with pytest.raises(a.NarrationHold,match="slot_token_format"):a.validated_roles(raw,"atom0")
    roles["actor"]=["word"]*8
    with pytest.raises(a.NarrationHold,match="slot_schema"):a.validated_roles(raw,"atom0")
    roles["actor"]=[]
    with pytest.raises(a.NarrationHold,match="slot_role_coverage"):a.validated_roles(raw,"atom0")

def test_nonprose_role_packet_reorders_copying_canonical_values_without_changing_fact():
    claim="The Larkhaven council approved a six month electric ferry trial"
    roles={"actor":"The Larkhaven council","action":"approved","object":"a six month electric ferry trial"}
    assert q._word_ngrams(" ".join(roles.values()),8)&q._word_ngrams(claim,8)
    cards=a.ordered_fact_cards({"x":roles},["x"],{"x":{"claim":claim}},claim)
    fields=cards[0]["semantic_fields"]
    assert {x["role"]:x["value"] for x in fields}==roles
    assert [x["role"] for x in fields]!=list(roles)
    assert not q._word_ngrams(" ".join(x["value"] for x in fields),8)&q._word_ngrams(claim,8)

def test_role_packet_exact_number_unit_reordering_not_numeric_rewriting():
    claim="The council allocated 4 million credits to the pilot"
    roles={"actor":"The council","action":"allocated","details":"4 million credits","object":"to the pilot"}
    cards=a.ordered_fact_cards({"x":roles},["x"],{"x":{"claim":claim}},claim)
    assert q.numbers_with_units(" ".join(x["value"] for x in cards[0]["semantic_fields"]))==q.numbers_with_units(claim)
    roles["details"]="99 million credits"
    with pytest.raises(a.NarrationHold,match="slot_numeric"):a.ordered_fact_cards({"x":roles},["x"],{"x":{"claim":claim}},claim)

def test_dynamic_depth_preserves_short_group_and_redistributes_remaining_words():
    s=test_story()
    for i in (4,5):
        eid=f"e{i}";k=f"atom{i}"
        s["evidence"].append({"id":eid,"source_verified":True,"same_event_verified":True,"excerpt":f"Synthetic committee confirmed public topic{chr(65+i)} in the decision document."})
        s["fact_atoms"].append({"id":k,"claim":f"Committee confirmed public topic{chr(65+i)}","evidence_ids":[eid],"support_verified":True})
    calls=[];stats={}
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            data=json.loads(payload[0]["text"]);assert "sentences" in schema["required"] and len(data)==1
            g=data[0];gid=g["group"];calls.append((gid,g["target_words"]))
            n={1:18,2:26,3:28}[gid]
            return {"sentences":[{"group":gid,"sentence":" ".join(f"syntheticgroup{gid}word{i}" for i in range(n))+"."}]}
    result=a.one_story(Model(),s,{"target_words":72,"min_words":68,"max_words":76},datetime.now(timezone.utc),stats)
    assert calls==[(1,24),(2,27),(3,28)]
    assert len(result["text"].split())==72 and stats["narration_depth_reallocated"]==2
    assert stats.get("narration_sentence_repairs",0)==0

def test_two_atom_group_can_have_two_distinct_complete_sentences_but_not_three():
    s=test_story();atoms={x["id"]:x for x in s["fact_atoms"]};evidence={x["id"]:x for x in s["evidence"]}
    g={"atom_ids":["atom0","atom1"],"min_words":10,"max_words":32}
    text="Original context discusses one decision in this synthetic narrative. Another distinct administrative action concerns separate residents in this example."
    reason,_=a.check_sentence(text,g,atoms,evidence," ".join(x["excerpt"] for x in s["evidence"]),[])
    assert reason is None
    reason,_=a.check_sentence(text+" Additional third statement.",g,atoms,evidence," ".join(x["excerpt"] for x in s["evidence"]),[])
    assert reason=="sentence_structure"

def test_last_group_must_meet_remaining_exact_story_floor():
    groups=a.sentence_plan([{"id":f"a{i}"} for i in range(6)],72)
    budget={"target_words":72,"min_words":68,"max_words":76}
    bound=a.dynamic_group_bounds(groups,2,budget,36)
    assert bound["min_words"]==32 and bound["target_words"]==32 and bound["max_words"]==32
    with pytest.raises(a.NarrationHold,match="sentence_capacity"):
        a.dynamic_group_bounds(groups,2,budget,35)
