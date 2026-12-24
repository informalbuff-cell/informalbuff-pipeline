import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from live_news import adjust_short_script_for_duration

def test_duration_retry_removes_optional_source_context_not_headline():
    doc={"items":[{"head":"City issues flood warning","publisher":"Source","spoken":"City issues flood warning. More optional source context."}]}
    assert adjust_short_script_for_duration(doc,77.133)
    assert doc["items"][0]["spoken"]=="City issues flood warning."
    assert not adjust_short_script_for_duration(doc,77.133)
    assert not adjust_short_script_for_duration(doc,65.0)
