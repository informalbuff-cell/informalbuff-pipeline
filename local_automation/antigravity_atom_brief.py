"""No-inference preflight for a distinct atom-only historical writer.
Exact historical archive only. The source evidence is never sent to the writer.
Independent normalized-atom review receipt is a prerequisite, not generated here.
No CLI entrypoint, retry, production activation, or auto-publishing.
"""
from __future__ import annotations
import re
from antigravity_text import exact, clean_text, digest, hold, numeric_tokens, words, HEX, canonical
import antigravity_historical_v4 as h

POLICY="historical-v4-atom-brief-v1"
MODAL=("NEGATED","LIMITED","PLANNED","FORECAST","REPORTED","CONDITIONAL","APPROVED","ONGOING","PAST")
def flags(text):
    patterns={
        "NEGATED":r"\b(?:not|no|never|without|doesn't|didn't|cannot)\b",
        "LIMITED":r"\b(?:up to|at most|maximum|only|limited|temporary)\b",
        "PLANNED":r"\b(?:plan(?:s|ned|ning)?|prepar(?:e|es|ed|ing)|propos(?:e|es|ed|al)|intend(?:s|ed)?|will)\b",
        "FORECAST":r"\b(?:forecast|expect(?:s|ed|ation)?|predict(?:s|ed|ion)?|project(?:s|ed|ion)?)\b",
        "REPORTED":r"\b(?:said|report(?:ed|s)?|according to|announc(?:ed|es))\b",
        "CONDITIONAL":r"\b(?:if|subject to|pending|before|after|unless)\b",
        "APPROVED":r"\b(?:approved|approval|authoriz(?:ed|ation)|authoris(?:ed|ation))\b",
        "ONGOING":r"\b(?:ongoing|continues|still|remains)\b",
        "PAST":r"\b(?:formerly|previously|already|completed)\b",
    }
    return [k for k in MODAL if re.search(patterns[k],text,re.I)]
def _numbers(text):return [list(v) for v in sorted(numeric_tokens(text))]
def _rows(packet):
    out={}
    for story in packet["stories"]:
        excerpts=[e["text"] for src in story["sources"] for e in src["excerpts"]]
        for a in story["atoms"]:
            out[a["atom_id"]]=(story,a,excerpts)
    return out
def normalization_requirements(packet):
    """Only IDs/digests/flags and counts; never exact snippets or article excerpts."""
    result=[]
    for aid,(_,a,ex) in sorted(_rows(packet).items()):
        claim=a["claim"];qual=a.get("qualification","")
        combined=claim+" "+qual if isinstance(qual,str) else claim
        result.append({"atom_id":aid,"atom_sha256":digest(a),"source_ids":a["source_ids"],
                       "numeric_tokens":_numbers(claim),"modality_flags":flags(combined),
                       "requires_rewording":not h.original(combined,ex)})
    return result
def _build(packet,normalization,expected_sha):
    if not isinstance(expected_sha,str) or not HEX.fullmatch(expected_sha) or digest(normalization)!=expected_sha:hold("atom_brief_normalization_hash")
    if not exact(normalization,("policy","ledger_sha256","review_sha256","packet_sha256","atoms")) or normalization["policy"]!=POLICY or normalization["ledger_sha256"]!=packet["ledger_sha256"] or normalization["review_sha256"]!=packet["review_sha256"] or normalization["packet_sha256"]!=digest(packet):hold("atom_brief_binding")
    rows=normalization["atoms"]
    if not isinstance(rows,list) or len(rows)!=50 or any(not exact(r,("atom_id","atom_sha256","fact","qualifier","source_ids","modality_flags")) or not isinstance(r["atom_id"],str) for r in rows) or {r["atom_id"] for r in rows}!=h.ACCEPTED:hold("atom_brief_shape")
    records={r["atom_id"]:r for r in rows};out=[]
    for story in packet["stories"]:
        ex=[e["text"] for q in story["sources"] for e in q["excerpts"]];facts=[]
        for a in story["atoms"]:
            r=records[a["atom_id"]];oldq=a.get("qualification","")
            if r["atom_sha256"]!=digest(a) or r["source_ids"]!=a["source_ids"]:hold("atom_brief_atom_binding")
            f,q=r["fact"],r["qualifier"]
            if not clean_text(f,320) or not isinstance(q,str) or len(q)>180 or re.search(r"https?://|[<>]|[\x00-\x1f]",f+" "+q):hold("atom_brief_text")
            if not h.original(f,ex) or (q and not h.original(q,ex)) or not h.original(f+" "+q,ex):hold("atom_brief_source_copy")
            if numeric_tokens(f)!=numeric_tokens(a["claim"]):hold("atom_brief_numeric")
            if numeric_tokens(q)-(numeric_tokens(a["claim"]) | numeric_tokens(oldq if isinstance(oldq,str) else "")):hold("atom_brief_qualifier_numeric")
            required=flags(a["claim"]+" "+(oldq if isinstance(oldq,str) else ""))
            if r["modality_flags"]!=required or set(required)-set(flags(f+" "+q)):hold("atom_brief_modality")
            # Exact numeric/modality checks are necessary, not a semantic equivalence proof.
            # An independently reviewed private normalization hash must be supplied by controller.
            facts.append({"atom_id":a["atom_id"],"fact":f,"qualifier":q,"source_ids":r["source_ids"],
                          "allowed_numeric_tokens":_numbers(a["claim"]),"required_modalities":required})
        # Also reject an overlap reconstructed when facts are concatenated in the writer packet.
        if not h.original(" ".join(f["fact"]+" "+f["qualifier"] for f in facts),ex):hold("atom_brief_source_copy")
        out.append({"rank":story["rank"],"long_min":story["long_min"],"long_max":story["long_max"],"facts":facts,
                    "attribution":[{"source_id":s["source_id"],"publisher":s["publisher"]} for s in story["sources"]]})
    return {"policy":POLICY,"packet_sha256":digest(packet),"normalization_sha256":expected_sha,
            "date_label":packet["date_label"],"edition_min":packet["edition_min"],"edition_max":packet["edition_max"],"stories":out}
def prepare_exact_writer(ledger_bytes,review_bytes,normalization,*,expected_normalization_sha):
    """Preflight only. expected_normalization_sha must come from independent local semantic sign-off."""
    return _build(h.load_exact_v4(ledger_bytes,review_bytes),normalization,expected_normalization_sha)
def writer_prompt(projection):
    instructions="""Historical review-only writing. No tools, network, commands, browser, files, edits, plugins, MCP, or other agent. Only normalized approved facts below. Write original prose; do not repeat supplied fact strings verbatim. One clear logical progression per story, integrate each of five facts into 2–6 complete sentences, varying syntax and fact order; preserve source attribution, qualifiers, exact numeric units, enumerate each supplied ordinal, planned/forecast/limited distinctions. Short 8–13 words with final period; long within story bounds, target 660 words aggregate 620–760. No new knowledge, filler, copied phrases, URLs, quotations or current-news claims. JSON only, all ten rank/short/long/atom_ids. A separate reviewer will verify against exact source excerpts; no authority to publish."""
    text=instructions+"\n"+canonical(projection).decode()
    if len(text)>h.MAX_HIST_PROMPT:hold("atom_brief_prompt_cap")
    return text
def validate_postwriter(ledger_bytes,review_bytes,candidate):
    """Actual unmodified deterministic original evidence gate. Native vdn/q remains mandatory."""
    return h.validate_author(h.load_exact_v4(ledger_bytes,review_bytes),candidate)
