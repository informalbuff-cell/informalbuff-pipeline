import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import source_enrichment_summary as s

def test_allowlist_rejects_raw_source_model_text_and_ids():
    out=s.sanitize({"passed":False,"phase":"atom_review","hold":"in_progress","counts":{"api_requests":1,"raw_claim":"bad","atom123":99},"raw_source":"bad","model_reply":"bad","atom_ids":["bad"],"model":"unapproved"})
    assert out=={"passed":False,"phase":"atom_review","hold":"in_progress","counts":{"api_requests":1}}

def test_atomic_timeout_checkpoint_preserves_safe_partial_counts(tmp_path):
    path=tmp_path/"summary.json"
    s.atomic_write(path,{"passed":False,"hold":"in_progress","phase":"atom_review","counts":{"atoms_independently_supported":3}})
    assert s.read_safe(path)["counts"]=={"atoms_independently_supported":3}
    s.synthetic_write(path)
    result=s.read_safe(path)
    assert result["hold"]=="offline_deadline" and result["error_type"]=="TimeoutError"
    assert result["counts"]["atoms_independently_supported"]==7
    assert path.stat().st_mode&0o777==0o600
    assert not list(tmp_path.glob(".summary-*")) and "DO_NOT_EXPOSE" not in path.read_text()

def test_malformed_strings_cannot_be_exposed_or_break_sanitizer():
    out=s.sanitize({"hold":{"raw":"bad"},"phase":["bad"],"error_type":{"bad":"raw"},"counts":{"structural_hold_duplicate_fact":1,"structural_hold_private_title":2}})
    assert out=={"counts":{"structural_hold_duplicate_fact":1}}

def test_registry_diagnostic_allowlist_is_numeric_only():
    result=s.sanitize({"counts":{"potential_category_slots":8,"primary_publishers_with_3_plus":2,"diagnostic_without_category_cap":1,"diagnostic_actual_constraints":0,"diagnostic_raw_title":99,"publisher_names":"secret"}})
    assert result=={"counts":{"potential_category_slots":8,"primary_publishers_with_3_plus":2,"diagnostic_without_category_cap":1,"diagnostic_actual_constraints":0}}

def test_secondary_reserve_summary_only_numeric_counts():
    out=s.sanitize({"counts":{"initial_listing_requests":14,"targeted_distinct_primary_titles":12,"secondary_detail_attempts":14,"secondary_candidate_groups":6,"official_feed_requests":5,"official_raw_entry":"hidden","secondary_title":"hidden"}})
    assert out=={"counts":{"initial_listing_requests":14,"targeted_distinct_primary_titles":12,"secondary_detail_attempts":14,"secondary_candidate_groups":6,"official_feed_requests":5}}
