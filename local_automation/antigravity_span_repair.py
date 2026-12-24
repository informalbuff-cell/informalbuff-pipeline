"""Pure exact, private-plan local span repair; no writer call, no fallback or publication.
Use private reviewed plan only. Public repository contains hashes, no historical narration.
The independent auditor and unchanged native q/vdn checks remain mandatory before review.
"""
from __future__ import annotations
import copy
from antigravity_text import exact,digest,hold,clean_text,strict_json
import antigravity_historical_v4 as h
import antigravity_atom_author as author

RAW_SHA="f327198e2442a1a0adbbfa9e7e0ae90cc5ee709a5e789f1fc0e7ea758f93468e"
PLAN_SHA="3f72613d4ea6e3fa318a14a5d381d45f7098fbd9dff0e37c620378b6ac35fe23"
OUTPUT_SHA="c7c32ef745f732d013fd7cd301f4d96325fc3af365b99923213156d0464c160b"
HELD_KEY="1f02079ecf1fe5241126ca23c90a6a96b6364a5f192643e70bb48bd0f4505f8e"
HELD_RAW_SHA="d55358f35409d37f083101bbe35b09ac9a6c3a55bdb5d170e644c8d5875db19d"
CONVERSATION_SHA="7937ff088914b5b25f0ed8961df7f31d5866e08e446741c0ffd800d61ec6ad08"
POLICY="exact-held-atom-author-local-span-repair-v1"
CHANGED=(1,3,4,5,6,8,9,10)
def _apply(packet,raw,plan,*,raw_sha,plan_sha,out_sha,changed,span_count):
    if digest(raw)!=raw_sha or digest(plan)!=plan_sha:hold("span_repair_exact_input")
    if not exact(plan,("policy","raw_candidate_sha256","output_sha256","ledger_sha256","review_sha256","changed_ranks","edits")) or plan["policy"]!=POLICY or plan["raw_candidate_sha256"]!=raw_sha or plan["output_sha256"]!=out_sha or plan["ledger_sha256"]!=packet["ledger_sha256"] or plan["review_sha256"]!=packet["review_sha256"] or plan["changed_ranks"]!=list(changed):hold("span_repair_plan_binding")
    if not exact(raw,("stories",)):hold("span_repair_raw_shape")
    original=h.valid_rows(raw,("rank","short","long","atom_ids"))
    result=copy.deepcopy(original)
    edits=plan["edits"]
    if not isinstance(edits,list) or len(edits)!=span_count or not 1<=span_count<=30:hold("span_repair_count")
    actual=set()
    for e in edits:
        if not exact(e,("rank","field","before","after","why")) or type(e["rank"]) is not int or e["rank"] not in changed or e["field"] not in ("short","long") or not all(clean_text(e[k],650) for k in ("before","after","why")) or e["before"]==e["after"]:hold("span_repair_edit_shape")
        r=result[e["rank"]-1];field=e["field"]
        # Exact, unique literal match only; no regex or approximate substitutions.
        if not isinstance(r[field],str) or r[field].count(e["before"])!=1:hold("span_repair_unique_match")
        r[field]=r[field].replace(e["before"],e["after"],1);actual.add(e["rank"])
    candidate={"stories":result}
    if actual!=set(changed) or any(x["atom_ids"]!=y["atom_ids"] or (x["rank"] not in changed and x!=y) for x,y in zip(original,result)) or digest(candidate)!=out_sha:hold("span_repair_result_binding")
    h.validate_author(packet,candidate)
    return candidate
def prepare_exact_local_repair(ledger_bytes,review_bytes,raw,plan,held_author_receipt_bytes):
    """Pure preflight; no CLI/side effects, exact actual input and approved correction plan."""
    packet=h.load_exact_v4(ledger_bytes,review_bytes)
    if not isinstance(held_author_receipt_bytes,bytes) or len(held_author_receipt_bytes)>8192 or h.file_sha(held_author_receipt_bytes)!=HELD_RAW_SHA:hold("span_repair_held_hash")
    r=strict_json(held_author_receipt_bytes)
    expected={"receipt_key":HELD_KEY,"stage":author.STAGE,"state":"held","error_code":"historical_source_copy","candidate_sha256":RAW_SHA,"conversation_sha256":CONVERSATION_SHA,"packet_sha256":author.PACKET_SHA,"published":False}
    if not isinstance(r,dict) or any(r.get(k)!=v for k,v in expected.items()):hold("span_repair_held_binding")
    return _apply(packet,raw,plan,raw_sha=RAW_SHA,plan_sha=PLAN_SHA,out_sha=OUTPUT_SHA,changed=CHANGED,span_count=22)
