import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from proof_metrics import metrics_from_qa

def test_private_report_metrics_only():
    report={"duration_seconds":67.3,"captions_count":12,"source":"UNRELEASED HEADLINE",
            "probe":{"video":{"width":1080,"height":1920,"r_frame_rate":"30/1","path":"private"}},
            "audio_measure":{"integrated_lufs":-16.2,"true_peak_dbfs":-3.8,"raw":"private"},
            "facts_count":"private"}
    assert metrics_from_qa(report)=={"duration_seconds":67.3,"captions_count":12,"width":1080,"height":1920,"fps":30,"integrated_lufs":-16.2,"true_peak_dbfs":-3.8}
