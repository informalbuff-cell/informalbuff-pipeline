"""One explicit structurally distinct, exact reviewed v4 atom-only author call.
No general retry, no live/news publishing, no provider changes.
Precondition: exact two prior held receipt files + independent semantic approval bytes.
Caller must verify quota reset/reserve and explicit authorization, then native QA before a separate reviewer.
"""
from __future__ import annotations
import copy,tempfile
from pathlib import Path
from antigravity_text import MODEL,POLICY,Hold,hold,exact,digest,strict_json,usage,_run_cli
import antigravity_historical_v4 as h
import antigravity_atom_writer_safe as safe

NORMALIZATION_SHA="56565fd13965e77324aa9d68537fc71b922a16ff3aae75b946777619ded83d57"
OVERRIDE_SHA="c2da8e4ab4bcdb8e15f8c312f94adcebf8dc361de855f1a8f32cee89613beda6"
PROJECTION_SHA="ad71a94d42db64ad77a41c768bc33d2dcaac5323e0f9382e51b2274cddf8b469"
SEMANTIC_SHA="4fd948afd5686579e272d051887a0b1fc2c8aad7aa6142798094d359692345f2"
PACKET_SHA="deeb40aaea6bfabbb87cdc398efb3cbad7f3b68f1da905af023f479ec01cf7f4"
AUTHOR_KEY="db0c8d016342a12d6537b55218afe6bc6991fa27890ae5b411cb52b05f853dde"
AUTHOR_RAW_SHA="56e3e7011b195a5f9a5c1e24fc179538e639902c4727d5aeded5d69077d0156d"
REPAIR_KEY="e9d014ba9b3fdec6c6617c8515666b59d0637a2fd24afe3e5147664ca246b5d3"
REPAIR_RAW_SHA="4ebe4046d641dd2ea184076d14ea9cd2c98f5a0c418fef162ae3724cbe102c45"
ORIGINAL_CANDIDATE="4994cfca81dd93cdf6a091c3e44b7003b524c51c780917bfefdacc0ca0d98408"
STAGE="historical-atom-only-author-v1"
def verify_semantic_review(raw):
    if not isinstance(raw,bytes) or len(raw)>8192 or h.file_sha(raw)!=SEMANTIC_SHA:hold("atom_author_semantic_receipt_hash")
    x=strict_json(raw)
    expected={"normalization_sha256":NORMALIZATION_SHA,"override_sha256":OVERRIDE_SHA,"projection_sha256":PROJECTION_SHA,"accepted_atom_ids":[f"a{i}_{j}" for i in h.RANKS for j in range(1,6)],"approved":True,"decision":"independent_semantic_review"}
    if x!=expected:hold("atom_author_semantic_receipt")
    return x
def _prior_receipt(journal,key,raw_sha,expected):
    p=journal.root/(key+".json")
    if not p.is_file() or p.is_symlink() or p.stat().st_size>8192:hold("atom_author_prior_hold")
    raw=p.read_bytes()
    if h.file_sha(raw)!=raw_sha:hold("atom_author_prior_receipt_hash")
    r=strict_json(raw)
    common={"receipt_key":key,"packet_sha256":PACKET_SHA,"ledger_sha256":h.LEDGER_SHA,"review_sha256":h.REVIEW_SHA,"model":MODEL,"policy":POLICY,"historical_review_only":True,"published":False,"state":"held",**expected}
    if not isinstance(r,dict) or any(r.get(k)!=v for k,v in common.items()):hold("atom_author_prior_hold")
def preflight(ledger_bytes,review_bytes,normalization,overrides,semantic_review_bytes,journal):
    packet=h.load_exact_v4(ledger_bytes,review_bytes)
    if digest(packet)!=PACKET_SHA or digest(normalization)!=NORMALIZATION_SHA or digest(overrides)!=OVERRIDE_SHA:hold("atom_author_exact_manifest_hash")
    verify_semantic_review(semantic_review_bytes)
    _prior_receipt(journal,AUTHOR_KEY,AUTHOR_RAW_SHA,{"stage":"historical-generate","error_code":"historical_narration_format","candidate_sha256":ORIGINAL_CANDIDATE})
    _prior_receipt(journal,REPAIR_KEY,REPAIR_RAW_SHA,{"stage":"historical-single-repair","error_code":"historical_source_copy","held_author_key":AUTHOR_KEY,"original_candidate_sha256":ORIGINAL_CANDIDATE})
    projection=safe.prepare_exact_writer_safe(ledger_bytes,review_bytes,normalization,overrides,expected_normalization_sha=NORMALIZATION_SHA,expected_override_sha=OVERRIDE_SHA)
    if digest(projection)!=PROJECTION_SHA:hold("atom_author_projection_hash")
    prompt="Rank 1 long narration is strictly 70–75 words, overriding its wider range. Each other rank must satisfy its displayed long budget. End all shorts and longs with punctuation.\n"+safe.writer_prompt(projection)
    if len(prompt)>h.MAX_HIST_PROMPT:hold("atom_author_prompt_cap")
    return packet,prompt
def _normalize_terminal(raw):
    """Punctuation-only short normalization; no content repair or model substitution."""
    if not exact(raw,("stories",)):hold("atom_author_output_shape")
    rows=h.valid_rows(raw,("rank","short","long","atom_ids"));out=copy.deepcopy(rows);changed=[]
    for r in out:
        if not isinstance(r["short"],str) or not r["short"]:hold("atom_author_short_shape")
        if not r["short"].endswith((".","!","?")):
            r["short"]+=".";changed.append(r["rank"])
    return {"stories":out},changed
def run_exact_atom_writer(ledger_bytes,review_bytes,normalization,overrides,semantic_review_bytes,journal,*,candidate_callback=None,runner=_run_cli):
    packet,prompt=preflight(ledger_bytes,review_bytes,normalization,overrides,semantic_review_bytes,journal)
    key=digest({"policy":POLICY,"model":MODEL,"stage":STAGE,"packet":PACKET_SHA,"normalization":NORMALIZATION_SHA,"overrides":OVERRIDE_SHA,"projection":PROJECTION_SHA,"semantic":SEMANTIC_SHA,"prior_holds":[AUTHOR_KEY,REPAIR_KEY]})
    path=journal.claim(key)
    row={"receipt_key":key,"packet_sha256":PACKET_SHA,"ledger_sha256":h.LEDGER_SHA,"review_sha256":h.REVIEW_SHA,"normalization_sha256":NORMALIZATION_SHA,"override_sha256":OVERRIDE_SHA,"projection_sha256":PROJECTION_SHA,"semantic_sha256":SEMANTIC_SHA,"stage":STAGE,"model":MODEL,"policy":POLICY,"historical_review_only":True,"published":False,"prior_hold_keys":[AUTHOR_KEY,REPAIR_KEY]}
    try:
        with tempfile.TemporaryDirectory(prefix="ib-v4-atom-only-author-") as cwd:
            result,wall=runner(prompt,h.author_schema(),cwd,(),historical=True)
            if any(Path(cwd).iterdir()):hold("unexpected_task_files")
        row.update(conversation_sha256=digest(result["conversation_id"]),wall_seconds=wall,usage=usage(result["usage"]))
        raw=result["structured_output"];candidate,changes=_normalize_terminal(raw)
        row["candidate_sha256"]=digest(raw);row["normalized_sha256"]=digest(candidate);row["short_terminal_punctuation_added_ranks"]=changes
        # Caller may retain strict structured candidate privately for objective diagnosis; it is NOT approved.
        if candidate_callback is not None:candidate_callback(raw,row["candidate_sha256"])
        h.validate_author(packet,candidate)
        if not 70<=h.word_count(candidate["stories"][0]["long"])<=75:hold("atom_author_rank1_native_budget")
        row.update(state="passed",output_sha256=digest(candidate),conversation_sha256=digest(result["conversation_id"]),wall_seconds=wall,usage=usage(result["usage"]))
        journal.finish(path,row);return candidate,row
    except Hold as e:
        row.update(state="held",error_code=e.code);journal.finish(path,row);raise
    except Exception:
        row.update(state="held",error_code="adapter_error");journal.finish(path,row);hold("adapter_error")
