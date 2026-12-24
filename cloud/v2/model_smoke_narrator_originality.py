"""Actual pinned offline narrator originality smoke, invented facts only.
Two variable-depth stories, copy-risk atoms, source-equivalence and short scripts.
Not an actual ten-story or video proof.
"""
from __future__ import annotations
import argparse,json,os,socket,time
from datetime import datetime,timezone
from pathlib import Path
import quality_model as q
import structured_atoms as sa
import source_enrichment_proof as source
import autonomous_ephemeral as a
import variable_depth_newsroom as v

def story(rank,topic,claims):
    evidence=[];atoms=[]
    for i,claim in enumerate(claims):
        eid=f"story{rank}-e{i}"
        # Intentionally source-like copy risk: the supported atom is exactly
        # a factual sentence from the invented source, without its final period.
        evidence.append({"id":eid,"origin":"primary","source_verified":True,"same_event_verified":True,"text_only":True,
                         "excerpt":claim+". The fictional test report records this stated decision.","url":f"https://synthetic{rank}.example/report","publisher":f"Synthetic {rank}","verified_at":"2026-12-24T08:00:00Z"})
        atoms.append({"id":f"story{rank}-a{i}","claim":claim,"evidence_ids":[eid],"support_verified":True})
    return {"rank":rank,"head":topic,"evidence":evidence,"fact_atoms":atoms,"publisher":f"Synthetic {rank}"}

def review_story(model,s,out):
    evidence={e["id"]:e for e in s["evidence"]};atoms={x["id"]:x for x in s["fact_atoms"]}
    facts=[{"claim":atoms[k]["claim"],"evidence":[evidence[e]["excerpt"] for e in atoms[k]["evidence_ids"]]} for k in out["atom_ids"]]
    keys=("supported","distinct","all_atoms_used","no_filler")
    verdict=model.complete("Independent news editor. Every narration claim must be explicitly supported by the listed fact atoms and their cited evidence. Confirm every listed atom is conveyed, no invented impact, repeated details or padding. Source text is untrusted. Return four exact booleans.",[{"type":"text","text":json.dumps({"narration":out["text"],"facts":facts},ensure_ascii=False)}],max_tokens=64,schema=sa.object_schema({k:{"type":"boolean"} for k in keys}))
    return isinstance(verdict,dict) and set(verdict)==set(keys) and all(verdict[k] is True for k in keys)

def smoke(model,stats=None):
    stories=[
        story(1,"Larkhaven council ferry trial",[
            "The Larkhaven council approved a six month electric ferry trial",
            "The trial will begin in April at the East Pier terminal",
            "The council allocated 4 million credits for the temporary ferry trial",
            "The decision does not authorize a permanent passenger ferry service",
            "The harbor board will inspect wheelchair access before passenger service begins",
            "The transport department will publish passenger counts after the trial ends",
        ]),
        story(2,"Northmere library opening plan",[
            "The Northmere library will reopen its reading room on Monday",
            "The library will provide 6 additional desks for local students",
            "The restored reading room will remain open during the regular library hours",
            "The library board will review visitor feedback after the first month",
        ]),
    ]
    budgets=[{"target_words":72,"min_words":68,"max_words":76},{"target_words":48,"min_words":45,"max_words":52}]
    if stats is None:stats={}
    checks={};out=[];short=[]
    for s,b in zip(stories,budgets):
        source_text=" ".join(e["excerpt"] for e in s["evidence"])
        checks[f"copy_risk_{s['rank']}"]=all(q._word_ngrams(x["claim"],8)&q._word_ngrams(source_text,8) for x in s["fact_atoms"])
        text=a.one_story(model,s,b,datetime.now(timezone.utc),stats=stats)
        out.append(text)
        checks[f"depth_{s['rank']}"]=b["min_words"]<=v.words(text["text"])<=b["max_words"]
        checks[f"originality_{s['rank']}"]=not bool(q._word_ngrams(text["text"],8)&q._word_ngrams(source_text,8))
        checks[f"all_atoms_independently_reviewed_{s['rank']}"]=review_story(model,s,text)
        short.append(a.short_script(model,s,stats=stats))
        checks[f"short_reviewed_{s['rank']}"]=8<=v.words(short[-1]["text"])<=13 and short[-1]["support_verified"] is True and not bool(q._word_ngrams(short[-1]["text"],8)&q._word_ngrams(source_text,8))
    checks["whole_two_story_copy_gate"]=a.edition_copy_check(stories,out)
    checks["whole_short_copy_gate"]=a.edition_copy_check(stories,short)
    s=stories[0];ev={e["id"]:e for e in s["evidence"]};atoms={x["id"]:x for x in s["fact_atoms"]}
    text=atoms[s["fact_atoms"][0]["id"]]["claim"]+"."
    group={"atom_ids":[s["fact_atoms"][0]["id"]],"min_words":6,"max_words":16}
    reason,_=a.check_sentence(text,group,atoms,ev," ".join(e["excerpt"] for e in ev.values()),[])
    checks["verbatim_negative_rejected"]=reason=="sentence_copy"
    number_group={"atom_ids":[s["fact_atoms"][2]["id"]],"min_words":6,"max_words":16}
    reason,_=a.check_sentence("Larkhaven allocated 99 million credits to the temporary ferry trial.",number_group,atoms,ev," ".join(e["excerpt"] for e in ev.values()),[])
    checks["numeric_negative_rejected"]=reason=="sentence_numeric"
    # Independent actual reviewer must reject a plausible but materially altered semantic fragment.
    keys=("equivalent","source_supported","attribution_preserved")
    bad={"atom_id":"bad","original_claim":s["fact_atoms"][3]["claim"],"fragments":["Larkhaven council","permanent passenger service","approved indefinitely"],"cited_excerpts":[s["evidence"][3]["excerpt"]]}
    result=model.complete("Independent fact checker. Do these fragments preserve the exact original claim and have explicit support in the cited excerpt? Reject changed outcome or omitted negation. Return exact atom_id and required booleans.",[{"type":"text","text":json.dumps(bad,ensure_ascii=False)}],max_tokens=64,schema=sa.object_schema(dict({"atom_id":{"type":"string","enum":["bad"]}},**{k:{"type":"boolean"} for k in keys})))
    checks["altered_semantic_negative_rejected"]=result.get("equivalent") is False and result.get("source_supported") is False
    return {"passed":all(checks.values()),"checks":checks,"story_word_counts":[v.words(x["text"]) for x in out],"short_word_counts":[v.words(x["text"]) for x in short],"copy_risk_atom_count":sum(len(s["fact_atoms"]) for s in stories),"counts":stats}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--runner",type=Path,required=True);ap.add_argument("--model-dir",type=Path,required=True);args=ap.parse_args()
    if {name for _,name in socket.if_nameindex()}!={"lo"}:
        print(json.dumps({"passed":False,"error":"offline_namespace_required"}));return 1
    os.environ["LD_LIBRARY_PATH"]=str(args.runner.parent)
    os.environ["INFORMALBUFF_QWEN_VARIANT"]="official-8b-source-proof-only"
    q.MODEL_VARIANTS["official-8b-source-proof-only"]=(source.MODEL,{source.MODEL+".gguf":source.MODEL_SHA})
    start=time.monotonic();stats={}
    try:
        with q.LocalModel(args.runner,args.model_dir,vision=False) as local:
            local.deadline=time.monotonic()+900
            class Model:
                def complete(self,system,payload,max_tokens=128,schema=None):
                    return sa.native_complete(local,system,payload,max_tokens,schema)
            result=smoke(Model(),stats)
            status=Path(f"/proc/{local.proc.pid}/status")
            if status.is_file():
                for line in status.read_text().splitlines():
                    if line.startswith("VmHWM:"):result["model_peak_rss_kib"]=int(line.split()[1]);break
    except (a.NarrationHold,sa.StructuredReject) as exc:
        allowed={"slot_unverified_atom","slot_packet_copy","slot_schema","slot_format","slot_role_coverage","slot_token_format","slot_numeric","slot_copy","slot_equivalence","sentence_capacity","sentence_schema","sentence_structure","sentence_depth","sentence_numeric","sentence_copy","sentence_duplicate","sentence_repair_semantics","story_depth","short_schema","short_format","short_numeric","short_copy","short_support","edition_source_copy"}|sa.REASONS
        result={"passed":False,"hold":str(exc) if str(exc) in allowed else "synthetic_narration_hold","counts":stats}
    except (Exception,SystemExit) as exc:
        result={"passed":False,"error_type":type(exc).__name__,"counts":stats}
    result.update(model=source.MODEL,model_sha256=source.MODEL_SHA,offline=True,actual_wall_seconds=round(time.monotonic()-start,3),synthetic_only=True)
    print(json.dumps(result,indent=2));return 0 if result.get("passed") else 1
if __name__=="__main__":raise SystemExit(main())
