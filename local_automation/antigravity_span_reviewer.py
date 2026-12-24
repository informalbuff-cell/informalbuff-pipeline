"""One bounded fresh independent reviewer after exact local span correction.
No writer call or retry; no production or publication. Actual native receipt and
independent human/agent semantic acceptance are required, distinct from model reviewer.
"""
from __future__ import annotations
import tempfile
from pathlib import Path
from antigravity_text import MODEL,POLICY,Hold,hold,digest,strict_json,usage,_run_cli
import antigravity_historical_v4 as h
import antigravity_span_repair as span
import antigravity_atom_author as author

NATIVE_SHA="6ea20475af850f8676fb9ee4350532f8f0ade2ebf04a1c7e644069b2cff6e077"
SIGNOFF_SHA="a6c3ea99a9a6a82ff18a268ae27cb482e05902e30e1344a7ae4fbf37fd1785da"
STAGE="historical-exact-span-fresh-review-v1"
def verify_signoff(raw):
    if not isinstance(raw,bytes) or len(raw)>8192 or h.file_sha(raw)!=SIGNOFF_SHA:hold("span_review_signoff_hash")
    expected={"decision":"independent_candidate_semantic_review","approved":True,"raw_candidate_sha256":span.RAW_SHA,"repair_plan_sha256":span.PLAN_SHA,"candidate_sha256":span.OUTPUT_SHA,"ledger_sha256":h.LEDGER_SHA,"review_sha256":h.REVIEW_SHA,"accepted_atom_ids":[f"a{i}_{j}" for i in h.RANKS for j in range(1,6)]}
    if strict_json(raw)!=expected:hold("span_review_signoff_binding")
def verify_native(raw):
    if not isinstance(raw,bytes) or len(raw)>8192 or h.file_sha(raw)!=NATIVE_SHA:hold("span_review_native_hash")
    v=strict_json(raw)
    expected={"native_deterministic_passed":True,"total_words":711,"all_ten":True,"accepted_ids":50,"no_source_copy":True,"numeric_gate":True,"negative_controls":{"numeric_mutation_rejected":True,"source_copy_mutation_rejected":True},"source_ledger_sha256":h.LEDGER_SHA,"review_binding_sha256":h.REVIEW_SHA,"production_release_authorized":False,"published":False,"requires_fresh_independent_author_output_review":True}
    if not isinstance(v,dict) or any(v.get(k)!=val for k,val in expected.items()):hold("span_review_native_binding")
def preflight(ledger_bytes,review_bytes,raw,plan,candidate,signoff_bytes,native_bytes,journal):
    held=journal.root/(span.HELD_KEY+".json")
    if not held.is_file() or held.is_symlink() or held.stat().st_size>8192:hold("span_review_held_absent")
    verify_signoff(signoff_bytes);verify_native(native_bytes)
    reconstructed=span.prepare_exact_local_repair(ledger_bytes,review_bytes,raw,plan,held.read_bytes())
    if digest(candidate)!=span.OUTPUT_SHA or candidate!=reconstructed:hold("span_review_candidate_binding")
    packet=h.load_exact_v4(ledger_bytes,review_bytes)
    if digest(packet)!=author.PACKET_SHA:hold("span_review_packet_binding")
    # The same exact source-backed reviewer prompt/strict independent criteria as the original protocol.
    prompt=h.prompt(packet,"review",candidate)
    return packet,prompt
def run_exact_span_reviewer(ledger_bytes,review_bytes,raw,plan,candidate,signoff_bytes,native_bytes,journal,*,response_callback=None,runner=_run_cli):
    packet,prompt=preflight(ledger_bytes,review_bytes,raw,plan,candidate,signoff_bytes,native_bytes,journal)
    key=digest({"policy":POLICY,"model":MODEL,"stage":STAGE,"packet":author.PACKET_SHA,"candidate":span.OUTPUT_SHA,"plan":span.PLAN_SHA,"native":NATIVE_SHA,"signoff":SIGNOFF_SHA,"held":span.HELD_KEY})
    path=journal.claim(key)
    row={"receipt_key":key,"stage":STAGE,"policy":POLICY,"model":MODEL,"packet_sha256":author.PACKET_SHA,"ledger_sha256":h.LEDGER_SHA,"review_sha256":h.REVIEW_SHA,"candidate_sha256":span.OUTPUT_SHA,"plan_sha256":span.PLAN_SHA,"native_sha256":NATIVE_SHA,"signoff_sha256":SIGNOFF_SHA,"held_author_key":span.HELD_KEY,"prior_author_conversation_sha256":span.CONVERSATION_SHA,"historical_review_only":True,"published":False}
    try:
        with tempfile.TemporaryDirectory(prefix="ib-v4-span-fresh-review-") as cwd:
            result,wall=runner(prompt,h.review_schema(),cwd,(span.CONVERSATION_SHA,),historical=True)
            if any(Path(cwd).iterdir()):hold("unexpected_task_files")
        response=result["structured_output"];conversation_hash=digest(result["conversation_id"])
        if conversation_hash==span.CONVERSATION_SHA:hold("span_review_not_fresh")
        row.update(conversation_sha256=conversation_hash,wall_seconds=wall,usage=usage(result["usage"]),response_sha256=digest(response))
        if response_callback is not None:response_callback(response,row["response_sha256"])
        h.validate_review(packet,candidate,response)
        row.update(state="passed",output_sha256=digest(response),production_release_authorized=False)
        journal.finish(path,row);return response,row
    except Hold as e:
        row.update(state="held",error_code=e.code);journal.finish(path,row);raise
    except Exception:
        row.update(state="held",error_code="adapter_error");journal.finish(path,row);hold("adapter_error")
