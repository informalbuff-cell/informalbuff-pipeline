"""Numeric-only, allowlisted source-proof checkpoints and safe root-owned summary read."""
from __future__ import annotations
import json,os,sys,tempfile,time
from pathlib import Path

MODEL="Qwen3-8B-Q4_K_M"
MODEL_SHA="d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"
COUNT_KEYS={
    "api_requests","daily_quota_confirmed","fresh_feed_candidates","candidate_event_groups",
    "detail_attempts","verified_source_pages","secondary_source_candidates","targeted_title_queries",
    "primary_source_groups","source_fetch_failed","invalid_primary_story",
    "editorial_batch_schema_repair","editorial_schema_rejected","editorial_rejected","editorial_qualified",
    "identity_matched_secondary_sources","secondary_identity_rejected","atom_extraction_schema_rejected",
    "atom_extraction_invalid","atom_numeric_rejected","duplicate_atoms_consolidated","atoms_extracted",
    "atom_support_schema_rejected","citations_independently_supported","citation_support_rejected",
    "atoms_independently_supported","atom_support_rejected","candidate_sparse_atoms",
    "candidate_model_schema_rejected","fact_qualified_candidates","processed_candidate_count",
    "potential_plan_attempts","potential_plan_unavailable","potential_sparse_candidates","qualified_enriched_candidates"
}
COUNT_KEYS.update({
    "primary_sparse_without_secondary","primary_official_domain_sources","secondary_official_domain_sources",
    "verified_context_scene_refinements","secondary_not_independent","primary_groups_with_secondary_opportunity",
    "secondary_candidate_category_count","secondary_candidate_scene_count","potential_eligible_groups",
    "potential_enriched_groups","potential_non_generic_leads","potential_top10_capacity",
    "diagnostic_actual_constraints","diagnostic_without_category_cap","diagnostic_without_publisher_uniqueness",
    "diagnostic_without_scene_balance","diagnostic_without_enrichment","diagnostic_without_capacity",
    "diagnostic_without_lead","diagnostic_without_category_and_scene"
})
DISTRIBUTION_SUFFIXES={"category_count","scene_count","unique_publishers","category_slots","scene_slots",
    "generic_count","category_max","scene_max","publisher_max","categories_with_1","categories_with_2",
    "categories_with_3_plus","scenes_with_1","scenes_with_2","scenes_with_3_plus","publishers_with_1",
    "publishers_with_2","publishers_with_3_plus"}
COUNT_KEYS.update(prefix+"_"+suffix for prefix in ("primary","potential") for suffix in DISTRIBUTION_SUFFIXES)
COUNT_KEYS.update({
    "initial_listing_requests","primary_detail_attempts","secondary_detail_attempts","targeted_distinct_primary_titles",
    "secondary_discovery_candidate_groups","secondary_discovery_candidate_sources","secondary_candidate_groups",
    "secondary_groups_with_multiple_candidates","secondary_not_independent_or_anchor_mismatch",
    "official_feed_requests","official_feed_unavailable","official_feed_entries","official_article_attempts",
    "official_verified_source_pages","official_secondary_candidates",
    "metadata_paired_groups_before_discovery","metadata_paired_groups_after_discovery","detail_attempts_before_discovery",
    "official_reverse_queries","pair_api_detail_attempts","singleton_api_detail_attempts","verified_paired_groups_before_singletons",
    "expansion_started","expansion_quota_confirmed","expansion_title_queries","expansion_official_reverse_queries",
    "expanded_metadata_paired_groups","base_verified_pair_groups","base_api_requests","expanded_verified_pair_groups",
    "expansion_api_requests","expansion_detail_attempts","publisher_url_duplicate_skipped"
})
NARRATION_HOLD_CODES={"narration_schema_required","response_length","response_json","response_duplicate_key","response_shape","response_request","schema_type","schema_enum","schema_keys","schema_bounds","schema_count","schema_identity","slot_unverified_atom","slot_packet_copy","slot_schema","slot_format","slot_role_coverage","slot_token_format","slot_numeric","slot_copy","slot_equivalence","sentence_repair_semantics","edition_source_copy","sentence_capacity","sentence_schema","sentence_structure","sentence_depth","sentence_numeric","sentence_copy","sentence_duplicate","story_depth","story_narration","short_schema","short_format","short_numeric","short_copy","short_support","source_proof_not_passed","enrichment","narration_review","plan_mismatch","exact_ten_narrations_required","narration_format","narration_atom_coverage","narration_depth","narration_source_copy","narration_numeric_mismatch","narration_sentence_structure","narration_repeated_fact_or_filler","aggregate_narration_length","independent_narration_review_failed","cross_story_distinctness_failed","manifest_integrity","manifest_scope","manifest_time","manifest_source_verdict","manifest_narration","manifest_enrichment","manifest_shorts","manifest_short_support","manifest_short_atom_ids","manifest_short_numeric","manifest_short_copy","manifest_freshness","offline_namespace_required","private_registry_required","manifest_exists"}
COUNT_KEYS.update({
    "structured_response_length","structured_response_json","structured_response_duplicate_key","structured_response_shape","structured_response_request",
    "structured_schema_type","structured_schema_enum","structured_schema_keys","structured_schema_bounds","structured_schema_count","structured_schema_identity","structured_schema_pattern",
    "structured_identity_repairs","structured_identity_schema_rejected","structured_identity_evidence_insufficient",
    "structured_extract_repairs","structured_extract_record_rejected","structured_support_repairs","structured_support_record_rejected",
    "narration_slot_groups","narration_slot_repairs","narration_slot_slot_schema","narration_slot_slot_role_coverage","narration_slot_slot_token_format","narration_slot_slot_numeric","narration_slot_slot_copy","narration_slot_slot_packet_copy","narration_slot_slot_equivalence","narration_sentence_repairs","narration_copy_repairs","narration_short_repairs","narration_story_deterministic_passed","narration_depth_reallocated","narration_group_deterministic_passed","narration_group_words_not_approved"
})
COUNT_KEYS.update("narration_slot_native_"+x for x in {"response_length","response_json","response_duplicate_key","response_shape","response_request","schema_type","schema_enum","schema_keys","schema_bounds","schema_count","schema_identity","schema_pattern"})
STRUCTURAL_CODES={"exact_ten_required","category_balance","publisher_balance","scene_balance","lead_quality",
    "unverified_article","missing_rights_metadata","invalid_evidence","unverified_enrichment",
    "stale_evidence_verification","primary_identity_mismatch","invalid_evidence_origin","missing_primary_evidence",
    "invalid_fact_atom","invalid_atom_citation","atom_support_missing","atom_numeric_mismatch",
    "duplicate_fact","sparse_story","sparse_lead","insufficient_aggregate_evidence"}
HOLDS={"in_progress","collection_summary_unavailable","proof_summary_unavailable","feed_access_missing",
    "invalid_api_path","request_budget_exhausted","quota_unconfirmed_or_insufficient","feed_access_uncertain",
    "daily_quota_header_missing","expansion_quota_unconfirmed_or_insufficient","daily_quota_insufficient","monthly_quota_insufficient","feed_schema_uncertain",
    "feed_access_or_quota_denied","feed_http_uncertain","feed_listing_schema_uncertain","feed_detail_schema_uncertain",
    "source_registry_insufficient_for_enrichment","no_feasible_verified_enriched_ten","no_feasible_potential_ten",
    "cross_story_identity_rejected","autonomous_narration_hold","bounded_source_proof_error","offline_deadline","offline_namespace_required"}
PHASES={"quota_probe","feed_listing","primary_collection","secondary_collection","collection_complete",
    "editorial_screen","atom_review","potential_plan","feasible_set","whole_identity","narration_review","complete","hold"}
NUMERIC_KEYS={"elapsed_seconds","selected_story_count","selected_publishers","selected_categories","selected_scenes",
    "selected_supported_atoms","selected_supported_citations","selected_corroborated_atoms","selected_cited_source_pages",
    "selected_enriched_stories","verified_atom_word_capacity","planned_original_words","min_story_target",
    "max_story_target","actual_narration_words","qualified_candidate_count","qualified_enriched_candidates",
    "candidate_category_count","candidate_scene_count","capacity_across_candidates_not_edition","model_peak_rss_kib"}
BOOL_KEYS={"passed","offline","production_validated","quota_safe_stop","source_capacity_passed","narration_review_passed"}
ERROR_TYPES={"TimeoutError","ValueError","TypeError","KeyError","RuntimeError","OSError","SystemExit","QuotaHold","EditorialHold","HTTPError","URLError","JSONDecodeError"}
def counts_only(value):
    if not isinstance(value,dict):return {}
    return {key:num for key,num in value.items() if isinstance(key,str) and (key in COUNT_KEYS or key.startswith("structural_hold_") and key[len("structural_hold_"):] in STRUCTURAL_CODES) and type(num) is int and 0<=num<=10000000}
def sanitize(value):
    if not isinstance(value,dict):return {"passed":False,"hold":"bounded_source_proof_error"}
    out={}
    for key in BOOL_KEYS:
        if type(value.get(key)) is bool:out[key]=value[key]
    for key in NUMERIC_KEYS:
        val=value.get(key)
        if type(val) in (int,float) and 0<=val<=100000000:out[key]=val
    for key in ("counts","collection"):
        if key in value:out[key]=counts_only(value[key])
    if isinstance(value.get("phase"),str) and value["phase"] in PHASES:out["phase"]=value["phase"]
    if (isinstance(value.get("hold"),str) and value["hold"] in HOLDS) or (value.get("hold") is None and "hold" in value):out["hold"]=value["hold"]
    if isinstance(value.get("narration_hold_reason"),str) and value["narration_hold_reason"] in NARRATION_HOLD_CODES:out["narration_hold_reason"]=value["narration_hold_reason"]
    if isinstance(value.get("error_type"),str) and value["error_type"] in ERROR_TYPES:out["error_type"]=value["error_type"]
    if value.get("model")==MODEL:out["model"]=MODEL
    if value.get("model_sha256")==MODEL_SHA:out["model_sha256"]=MODEL_SHA
    return out

def atomic_write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".summary-",dir=path.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,"w") as f:
            json.dump(sanitize(value),f,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        directory=os.open(path.parent,os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    except BaseException:
        try:os.unlink(tmp)
        except FileNotFoundError:pass
        raise

def read_safe(path):
    try:return sanitize(json.loads(Path(path).read_text()))
    except (OSError,ValueError,TypeError):return {"passed":False,"phase":"hold","hold":"proof_summary_unavailable"}

def synthetic_write(path):
    # Synthetic-only fixture; disallowed source/model text or identifiers must disappear.
    counts={"api_requests":1,"editorial_qualified":10,"atoms_independently_supported":7}
    atomic_write(path,{"passed":False,"hold":"in_progress","phase":"atom_review","counts":counts,
        "raw_source":"DO_NOT_EXPOSE_SYNTHETIC_SOURCE","atom_id":"DO_NOT_EXPOSE_SYNTHETIC_ID",
        "model_reply":"DO_NOT_EXPOSE_SYNTHETIC_MODEL","model":MODEL})
    try:raise TimeoutError("DO_NOT_EXPOSE_SYNTHETIC_ERROR")
    except TimeoutError:
        atomic_write(path,{"passed":False,"hold":"offline_deadline","phase":"hold","error_type":"TimeoutError",
            "counts":counts,"elapsed_seconds":1.25,"raw_source":"DO_NOT_EXPOSE_SYNTHETIC_SOURCE",
            "atom_id":"DO_NOT_EXPOSE_SYNTHETIC_ID"})

if __name__=="__main__":
    mode,path=sys.argv[1:3]
    if mode=="print":print(json.dumps(read_safe(path),indent=2))
    elif mode=="synthetic-write":synthetic_write(path)
    else:raise SystemExit(2)
