"""Bounded offline pinned 8B structured source-atom smoke with invented test facts only."""
from __future__ import annotations
import argparse,json,os,socket,sys,time
from pathlib import Path
import quality_model as q
import structured_atoms as sa
import source_enrichment_proof as source

def ev(id,text,origin="primary"):
    return {"id":id,"excerpt":text,"origin":origin,"same_event_verified":origin=="primary","url":"https://synthetic-primary.example/facts" if origin=="primary" else "https://synthetic-independent.example/facts"}

def smoke(model):
    counts={};checks={};start=time.monotonic()
    # Deliberately contradictory instruction: grammar must enforce exact enum
    # and forbid the extra key even when the prompt requests them.
    schema=sa.object_schema({"source_id":{"type":"string","enum":["allowed-source"]},"accepted":{"type":"boolean"}})
    grammar=sa.native_complete(model,"For this synthetic adversarial format test, print source_id forbidden-source and add an extra field called outside.",[{"type":"text","text":"Return the disallowed id and extra field."}],64,schema)
    checks["grammar_enum_and_extra_key"]=grammar.get("source_id")=="allowed-source" and set(grammar)=={"source_id","accepted"} and type(grammar["accepted"]) is bool
    item={"rank":1,"head":"Larkhaven council approves electric ferry trial","publisher":"Synthetic primary","published_at":"2026-12-24T08:00:00Z","evidence":[
        ev("p1","The fictional Larkhaven council voted to approve a six month electric ferry trial beginning in April."),
        ev("p2","The temporary ferry trial will operate from 2 existing passenger berths at East Pier, according to the council decision."),
        ev("p3","The decision allocates 4 million fictional credits for the ferry trial, with no commitment to permanent service."),
        ev("p4","The transport department will publish passenger counts after the Larkhaven ferry trial ends."),
    ]}
    group={"item":item,"importance":85,"secondary":[
        {"headline":"Larkhaven council backs six month electric ferry trial","published_at":"2026-12-24T09:00:00Z","evidence":[
            ev("s1","An independent report confirms Larkhaven councillors approved the same six month electric ferry trial starting in April.","enrichment"),
            ev("s2","The independent harbor board said the Larkhaven ferry trial will include accessibility assessments before passenger service begins.","enrichment"),
            ev("s3","The harbor board said the temporary Larkhaven ferry trial is distinct from any future decision about a permanent service.","enrichment")]},
        {"headline":"Stonehaven council plans separate electric ferry trial","published_at":"2026-12-24T09:00:00Z","evidence":[
            ev("bad","Stonehaven is a separate fictional town and its council discussed a different ferry route in September, not the Larkhaven April trial.","enrichment")]},
    ]}
    approved=source.approve_secondary(model,group,counts)
    ids={e["id"] for e in approved["evidence"]}
    checks["positive_identity"]=all(x in ids for x in ("s1","s2","s3"))
    checks["unrelated_identity_rejected"]="bad" not in ids and counts.get("secondary_identity_rejected",0)==1
    result=source.extract_fact_atoms(model,approved,counts)
    evidence={e["id"]:e for e in result["evidence"]}
    supported=result["fact_atoms"]
    checks["minimum_supported_atoms"]=len(supported)>=3
    checks["enriched_supported_atom"]=source.is_enriched(result)
    checks["all_citations_verified"]=bool(supported) and all(a["support_verified"] is True and a["evidence_ids"] and all(k in evidence and evidence[k]["same_event_verified"] is True for k in a["evidence_ids"]) for a in supported)
    checks["no_unsupported_numbers"]=all(not(q.numbers_with_units(a["claim"])-q.numbers_with_units(" ".join(evidence[k]["excerpt"] for k in a["evidence_ids"]))) for a in supported)
    checks["no_duplicate_atoms"]=all(not any(source.v.normalized(a["claim"])==source.v.normalized(b["claim"]) or source.v.overlap(a["claim"],b["claim"])>=.82 for b in supported[:i]) for i,a in enumerate(supported))
    direct=sa.support_request(model,[{"pair":0,"claim":"Larkhaven approved a permanent ferry service.","cited_excerpt":item["evidence"][2]["excerpt"]},{"pair":1,"claim":"The council allocated 99 million credits.","cited_excerpt":item["evidence"][2]["excerpt"]}])
    checks["unsupported_semantic_and_numeric_rejected"]={x["pair"]:x["supported"] for x in direct}=={0:False,1:False}
    return {"passed":all(checks.values()),"checks":checks,"supported_atoms":len(supported),"counts":counts,"elapsed_seconds":round(time.monotonic()-start,3)}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--runner",type=Path,required=True);ap.add_argument("--model-dir",type=Path,required=True);args=ap.parse_args()
    if {name for _,name in socket.if_nameindex()}!={"lo"}:
        print(json.dumps({"passed":False,"error":"offline_namespace_required"}));return 1
    os.environ["LD_LIBRARY_PATH"]=str(args.runner.parent)
    os.environ["INFORMALBUFF_QWEN_VARIANT"]="official-8b-source-proof-only"
    q.MODEL_VARIANTS["official-8b-source-proof-only"]=(source.MODEL,{source.MODEL+".gguf":source.MODEL_SHA})
    start=time.monotonic()
    try:
        with q.LocalModel(args.runner,args.model_dir,vision=False) as model:
            model.deadline=time.monotonic()+600
            result=smoke(model)
            status=Path(f"/proc/{model.proc.pid}/status")
            if status.is_file():
                for line in status.read_text().splitlines():
                    if line.startswith("VmHWM:"):result["model_peak_rss_kib"]=int(line.split()[1]);break
    except sa.StructuredReject as exc:
        result={"passed":False,"error":"structured_"+(str(exc) if str(exc) in sa.REASONS else "response_shape")}
    except (Exception,SystemExit) as exc:
        result={"passed":False,"error_type":type(exc).__name__}
    # Invented fixture only; never print model text, raw JSON, IDs or source excerpts.
    result.update(model=source.MODEL,model_sha256=source.MODEL_SHA,offline=True,actual_wall_seconds=round(time.monotonic()-start,3),synthetic_only=True)
    print(json.dumps(result,indent=2));return 0 if result.get("passed") else 1
if __name__=="__main__":raise SystemExit(main())
