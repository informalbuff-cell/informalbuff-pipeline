"""Synthetic structured-response fault isolation tests. No network or actual inference."""
import json,time
from pathlib import Path
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import structured_atoms as sa
import source_enrichment_proof as source
import quality_model as q

def envelope(content,reason="stop"):
    return {"choices":[{"finish_reason":reason,"message":{"content":content}}]}

@pytest.mark.parametrize("value,reason",[
    (envelope('{"id":"x"}',"length"),"response_length"),
    (envelope('{"id":"x","id":"y"}'),"response_duplicate_key"),
    (envelope('{\"id\":'),"response_json"),
    (envelope('{"id":NaN}'),"response_json"),
    (envelope('[]'),"response_shape"),
])
def test_strict_parser_never_repairs_malformed_json(value,reason):
    with pytest.raises(sa.StructuredReject,match=reason):sa.parse_response(value)

def test_schema_enum_keys_counts_and_bool_types():
    schema=sa.object_schema({"results":sa.array_schema(sa.object_schema({"pair":{"type":"integer","enum":[1,2]},"supported":{"type":"boolean"}}),1,2)})
    assert sa.validate({"results":[{"pair":1,"supported":False}]},schema)
    for data,reason in [
        ({"results":[{"pair":3,"supported":True}]},"schema_enum"),
        ({"results":[{"pair":1,"supported":True,"extra":2}]},"schema_keys"),
        ({"results":[{"pair":True,"supported":True}]},"schema_type"),
        ({"results":[]},"schema_count"),
        ({"results":[{"pair":1,"supported":1}]},"schema_type"),
    ]:
        with pytest.raises(sa.StructuredReject,match=reason):sa.validate(data,schema)

def test_native_request_exact_supported_json_schema_and_loopback():
    model=object.__new__(q.LocalModel);model.model="synthetic-local";model.port=18993;model.deadline=time.monotonic()+10
    schema=sa.object_schema({"source_id":{"type":"string","enum":["allowed"]}})
    class Response:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,*args):return json.dumps(envelope('{"source_id":"allowed"}')).encode()
    class Opener:
        def open(self,req,timeout):
            assert req.full_url=="http://127.0.0.1:18993/v1/chat/completions"
            body=json.loads(req.data)
            assert body["response_format"]["type"]=="json_schema"
            assert body["response_format"]["json_schema"]["schema"]==schema
            assert body["response_format"]["json_schema"]["strict"] is True
            assert body["max_tokens"]<=256 and body["chat_template_kwargs"]["enable_thinking"] is False
            return Response()
    model.opener=Opener()
    assert sa.native_complete(model,"synthetic",[{"type":"text","text":"test-only"}],999,schema)=={"source_id":"allowed"}

def source_item(n=4):
    return {"rank":1,"evidence":[{"id":f"p{i}","origin":"primary","excerpt":f"Verified synthetic agency record describes distinct event topic{chr(65+i)} and one unique factual claim."} for i in range(n)]}

def test_extract_malformed_chunk_isolated_without_erasing_other_atoms():
    calls=[]
    class Model:
        def complete_constrained(self,system,payload,max_tokens,schema):
            rows=json.loads(payload[0]["text"]);calls.append([r.get("id",r.get("pair")) for r in rows])
            if "atoms" in schema["required"]:
                ids=[r["id"] for r in rows]
                if "p3" in ids:return {"atoms":[{"claim":"Invented record outside the source","evidence_id":"illegal-id"}]}
                return {"atoms":[{"evidence_id":r["id"],"claim":f"Agency confirmed distinct public topic{chr(65+int(r['id'][-1]))} evidence in the record."} for r in rows]}
            return {"results":[{"pair":r["pair"],"supported":True} for r in rows]}
    counts={}
    result=source.extract_fact_atoms(Model(),source_item(),counts)
    assert len(result["fact_atoms"])==3 and {a["evidence_ids"][0] for a in result["fact_atoms"]}=={"p0","p1","p2"}
    assert counts["structured_extract_repairs"]==1 and counts["structured_extract_record_rejected"]==1 and counts["structured_schema_enum"]==2
    assert calls.count(["p3"])==1

def test_support_faults_only_reject_affected_citation_and_false_support():
    class Model:
        def complete_constrained(self,system,payload,max_tokens,schema):
            rows=json.loads(payload[0]["text"])
            if "atoms" in schema["required"]:
                return {"atoms":[{"evidence_id":r["id"],"claim":f"Agency confirmed distinct public topic{chr(65+int(r['id'][-1]))} evidence in the record."} for r in rows]}
            if any(x["pair"]==3 for x in rows):return {"results":[{"pair":99,"supported":True}]}
            return {"results":[{"pair":r["pair"],"supported":r["pair"]!=1} for r in rows]}
    counts={}
    result=source.extract_fact_atoms(Model(),source_item(),counts)
    assert {a["evidence_ids"][0] for a in result["fact_atoms"]}=={"p0","p2"}
    assert counts["structured_support_repairs"]==1 and counts["structured_support_record_rejected"]==1
    assert counts["citation_support_rejected"]==1 and counts["atom_support_rejected"]==2

def test_identity_schema_failure_does_not_approve_or_erase_other_source():
    item={"rank":1,"head":"Larkhaven council approves ferry trial","published_at":"2026-12-24T08:00:00Z",
        "evidence":[{"id":"p","origin":"primary","excerpt":"Larkhaven council voted to approve an electric ferry trial for the harbor."}],"publisher":"Primary"}
    group={"item":item,"importance":85,"secondary":[
        {"headline":"Uncertain ferry report","published_at":"2026-12-24T08:00:00Z","evidence":[{"id":"bad","origin":"enrichment","same_event_verified":False,"excerpt":"The article refers to a different harbor decision and does not identify the Larkhaven trial."}]},
        {"headline":"Larkhaven council electric ferry trial","published_at":"2026-12-24T09:00:00Z","evidence":[{"id":"good","origin":"enrichment","same_event_verified":False,"excerpt":"Larkhaven's council approved the same electric ferry trial after a public vote."}]}
    ]}
    class Model:
        def complete_constrained(self,system,payload,max_tokens,schema):
            body=json.loads(payload[0]["text"])
            if body["secondary_headline"]=="Uncertain ferry report":return {"same_event":"yes"}
            return {"same_event":True}
    counts={}
    result=source.approve_secondary(Model(),group,counts)
    assert {e["id"] for e in result["evidence"]}=={"p","good"}
    assert counts["structured_identity_schema_rejected"]==1 and counts["identity_matched_secondary_sources"]==1
    assert next(e for e in result["evidence"] if e["id"]=="good")["same_event_verified"]

def test_numeric_guard_survives_valid_grammar():
    class Model:
        def complete_constrained(self,system,payload,max_tokens,schema):
            rows=json.loads(payload[0]["text"])
            return {"atoms":[{"evidence_id":r["id"],"claim":"The agency approved 999 unverified contracts"} for r in rows]}
    counts={}
    out=source.extract_fact_atoms(Model(),source_item(2),counts)
    assert out["fact_atoms"]==[] and counts["atom_numeric_rejected"]==2

def test_timeout_propagates_not_schema_repaired():
    class Model:
        def complete_constrained(self,*args):raise TimeoutError("synthetic deadline")
    with pytest.raises(TimeoutError):sa.isolated_records(Model(),source_item()["evidence"],{},"extract")
