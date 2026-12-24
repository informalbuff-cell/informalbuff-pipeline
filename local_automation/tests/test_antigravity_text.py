"""Synthetic protocol tests only; no live agy call."""
from pathlib import Path
import json,sys,copy
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import antigravity_text as a
C1="f7950edf-ceed-4ab2-9806-cacdb0a7808d"
C2="2b1faabc-ccbb-45e4-82a9-c6bc10bc0040"
U={"input_tokens":17341,"output_tokens":1242,"thinking_tokens":1179,"cache_read_tokens":0,"total_tokens":18583}
GEN={"atom_ids":["a1","a2","a3"],"sentence":"Larkhaven council granted temporary approval for a four-month pilot ferry service funded with 3 million credits, not approval for permanent service."}
REV={"approved":True,"accepted_atom_ids":["a1","a2","a3"],"supported":True,"original":True,"numeric_exact":True,"errors":[]}
def fixture():
    claims=[("a1","Larkhaven council approved a four-month pilot ferry service.",["four-month pilot ferry service"]),("a2","Pilot funding is 3 million credits.",["3 million credits"]),("a3","Approval is temporary, not approval for permanent service.",["temporary","not approval for permanent service"])]
    facts=[{"atom_id":aid,"claim":c,"evidence":[{"excerpt_id":"e"+aid,"source_id":"s"+aid,"url":"https://example.invalid/"+aid,"excerpt":c}],"must_preserve":pr} for aid,c,pr in claims]
    return {"kind":"synthetic_test","ledger_sha256":"a"*64,"review_sha256":"b"*64,"story_rank":1,"facts":facts,"min_words":14,"max_words":27}
def result(schema,cid,obj):
    return {"conversation_id":cid,"status":"SUCCESS","response":json.dumps(obj),"duration_seconds":7.36,"num_turns":1,"structured_output":obj,"json_schema":schema,"usage":U}
def events(schema,cwd,cid,obj):
    v=result(schema,cid,obj)
    return [{"event":"init","conversation_id":cid,"init":{"model":a.MODEL,"cwd":str(Path(cwd).resolve()),"tools":["run_command","view_file","finish"],"permission_mode":"request-review","json_schema":schema}},
    {"event":"step_update","step_update":{"conversation_id":cid,"step_index":0,"state":"DONE","step_type":"user_input"}},
    {"event":"step_update","step_update":{"conversation_id":cid,"step_index":1,"state":"DONE","step_type":"agent_response","text_delta":v["response"],"duration_seconds":6.6,"usage":U}},
    {"event":"step_update","step_update":{"conversation_id":cid,"step_index":2,"state":"DONE","step_type":"finish","duration_seconds":.3}},
    {"event":"result","result":v}]
def parse(ev,schema,cwd,prior=(),stderr=a.WARNING,rc=0):
    s=a.Stream(schema,cwd,prior)
    for e in ev:s.feed(json.dumps(e))
    return s.finish(rc,stderr)
def test_exact_observed_generation(tmp_path):
    p=fixture();ids=a.validate_packet(p,a.digest(p));schema=a.generation_schema(ids)
    v=parse(events(schema,tmp_path,C1,GEN),schema,tmp_path)
    assert a.validate_narration(p,ids,v["structured_output"])==GEN["sentence"]
def test_independent_reviewer(tmp_path):
    p=fixture();ids=a.validate_packet(p,a.digest(p));schema=a.reviewer_schema(ids)
    v=parse(events(schema,tmp_path,C2,REV),schema,tmp_path,[a.digest(C1)])
    assert a.validate_review(ids,v["structured_output"])
    with pytest.raises(a.Hold,match="conversation_reuse"):parse(events(schema,tmp_path,C1,REV),schema,tmp_path,[a.digest(C1)])
def test_any_tool_event_fails_closed(tmp_path):
    p=fixture();schema=a.generation_schema(a.validate_packet(p,a.digest(p)))
    for typ in ("run_command","view_file","tool_call","browser_click_element","permission_denied","ask_permission","call_mcp_tool","unknown"):
        ev=events(schema,tmp_path,C1,GEN);ev[2]["step_update"]["step_type"]=typ
        with pytest.raises(a.Hold):parse(ev,schema,tmp_path)
    ev=events(schema,tmp_path,C1,GEN);ev.insert(2,{"event":"tool_call","name":"run_command"})
    with pytest.raises(a.Hold):parse(ev,schema,tmp_path)
def test_strict_stream_fields(tmp_path):
    p=fixture();schema=a.generation_schema(a.validate_packet(p,a.digest(p)))
    for mut in ("model","permission","cwd","extra","status","mismatch","missing","rc","stderr","unknown"):
        ev=events(schema,tmp_path,C1,GEN);rc=0;stderr=a.WARNING
        if mut=="model":ev[0]["init"]["model"]="gemini-hydrogen"
        if mut=="permission":ev[0]["init"]["permission_mode"]="auto"
        if mut=="cwd":ev[0]["init"]["cwd"]="/tmp/other"
        if mut=="extra":ev[2]["step_update"]["tool_name"]="anything"
        if mut=="status":ev[-1]["result"]["status"]="FAILED"
        if mut=="mismatch":ev[-1]["result"]["response"]='{"sentence":"different"}'
        if mut=="missing":ev.pop()
        if mut=="rc":rc=1
        if mut=="stderr":stderr="permission denied"
        if mut=="unknown":ev.append({"event":"unexpected"})
        with pytest.raises(a.Hold):parse(ev,schema,tmp_path,rc=rc,stderr=stderr)
    with pytest.raises(a.Hold,match="duplicate_json_key"):a.strict_json('{"x":1,"x":2}')
def test_packet_freeze_and_numeric_guards():
    p=fixture();ids=a.validate_packet(p,a.digest(p))
    for s in ("4 million credits","3.5 million credits","3 billion credits","13 million credits"):
        bad=dict(GEN,sentence=GEN["sentence"].replace("3 million credits",s))
        with pytest.raises(a.Hold,match="generation_numeric"):a.validate_narration(p,ids,bad)
    bad=dict(GEN,atom_ids=["a1","a2"])
    with pytest.raises(a.Hold):a.validate_narration(p,ids,bad)
    bad=dict(GEN,sentence=GEN["sentence"].replace("temporary ",""))
    with pytest.raises(a.Hold,match="generation_required_fact"):a.validate_narration(p,ids,bad)
    with pytest.raises(a.Hold,match="packet_hash_mismatch"):a.validate_packet(p,"f"*64)
    p=copy.deepcopy(p);p["kind"]="actual_news"
    with pytest.raises(a.Hold,match="real_source_not_enabled"):a.validate_packet(p,a.digest(p))
def test_source_copy_and_unsupported_atom():
    p=fixture();ids=a.validate_packet(p,a.digest(p))
    copied=dict(GEN,sentence="Larkhaven council approved a four-month pilot ferry service. Pilot funding is 3 million credits and approval is temporary, not approval for permanent service.")
    with pytest.raises(a.Hold):a.validate_narration(p,ids,copied)
    # Exactly one otherwise valid sentence but a literal eight-token source span.
    copied=dict(GEN,sentence="Larkhaven council approved a four-month pilot ferry service with 3 million credits, temporary only, not approval for permanent service.")
    with pytest.raises(a.Hold,match="generation_source_copy"):a.validate_narration(p,ids,copied)
    p["facts"][1]["evidence"][0]["excerpt"]="Pilot funding is 8 million credits."
    with pytest.raises(a.Hold,match="atom_numeric_support"):a.validate_packet(p,a.digest(p))
def test_reviewer_holds_any_error():
    p=fixture();ids=a.validate_packet(p,a.digest(p))
    for k in ("approved","supported","original","numeric_exact"):
        with pytest.raises(a.Hold):a.validate_review(ids,dict(REV,**{k:False}))
    with pytest.raises(a.Hold):a.validate_review(ids,dict(REV,errors=["unsupported_claim"]))
def test_journal_exactly_once_and_no_raw_text(tmp_path):
    p=fixture();packet_hash=a.digest(p);j=a.Journal(tmp_path)
    def mock(prompt,schema,cwd,prior):
        obj=REV if prior else GEN;cid=C2 if prior else C1
        return parse(events(schema,cwd,cid,obj),schema,cwd,prior),1.2
    gen,row=a.run_stage(p,packet_hash,"generate",j,runner=mock)
    assert gen==GEN and row["state"]=="passed"
    rev,rr=a.run_stage(p,packet_hash,"review",j,generated=gen,prior_hashes=[row["conversation_sha256"]],runner=mock)
    assert rev==REV and rr["conversation_sha256"]!=row["conversation_sha256"]
    with pytest.raises(a.Hold,match="duplicate_or_pending_receipt"):a.run_stage(p,packet_hash,"generate",j,runner=mock)
    assert len(list(tmp_path.glob("*.json")))==2
    for f in tmp_path.glob("*.json"):
        text=f.read_text();assert "Larkhaven" not in text and "source_url" not in text and GEN["sentence"] not in text
def test_held_receipt_not_replayed(tmp_path):
    p=fixture();j=a.Journal(tmp_path);h=a.digest(p)
    def bad(*args):a.hold("tool_or_action_attempt")
    with pytest.raises(a.Hold,match="tool_or_action_attempt"):a.run_stage(p,h,"generate",j,runner=bad)
    with pytest.raises(a.Hold,match="duplicate_or_pending_receipt"):a.run_stage(p,h,"generate",j,runner=bad)
    row=json.loads(next(tmp_path.glob("*.json")).read_text())
    assert row["state"]=="held" and row["error_code"]=="tool_or_action_attempt"
