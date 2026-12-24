"""Allowlist numeric QA metrics from private local reports; no raw source text."""
from __future__ import annotations
from pathlib import Path
import json

KEYS=("duration_seconds","captions_count","sources_verified","stories","visual_scene_count","facts_count","voice_to_music_dB")
def metrics_from_qa(qa: dict) -> dict:
    audio=qa.get("audio_measure") or {}
    video=(qa.get("probe") or {}).get("video") or {}
    values={k:qa.get(k) for k in KEYS}
    values.update({"integrated_lufs":audio.get("integrated_lufs"),"true_peak_dbfs":audio.get("true_peak_dbfs"),
                   "width":video.get("width"),"height":video.get("height"),
                   "fps":30 if video.get("r_frame_rate") in ("30/1","30") else None})
    return {k:v for k,v in values.items() if type(v) in (int,float,bool)}
def main():
    for directory,qa_name in ((Path("out/evening"),"render-qa.json"),(Path("out/evening-long"),"long-render-qa.json")):
        p=directory/"qa-summary-public.json"; q=directory/qa_name
        if not p.is_file() or not q.is_file():continue
        sanitized=json.loads(p.read_text())
        sanitized["technical_metrics"]=metrics_from_qa(json.loads(q.read_text()))
        p.write_text(json.dumps(sanitized,indent=2)+"\n")
if __name__=="__main__":main()
