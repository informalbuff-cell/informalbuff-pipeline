#!/usr/bin/env python3
"""Render the evening 16:9 5-8 minute documentary briefing from a completed live run."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APPROVED = ROOT / "approved"
FONTS = ROOT / "fonts" / "artifacts"
sys.path.insert(0, str(ROOT))
import long_form  # noqa: E402
import live_rights  # noqa: E402
from run_live import loudnorm_two_pass, measure_audio, parse_srt, probe, sha256  # noqa: E402

MODEL_SHA = {
    "kokoro-v1.0.int8.onnx": "ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def run(cmd, cwd, env=None, label=""):
    t0 = time.time()
    print(f"[long] {label or cmd[0]} starting", flush=True)
    p = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True)
    if p.returncode != 0:
        print(p.stdout[-2000:], file=sys.stderr)
        print(p.stderr[-4000:], file=sys.stderr)
        raise RuntimeError(f"{label or cmd[0]} failed rc={p.returncode}")
    print(f"[long] {label or cmd[0]} done {time.time()-t0:.1f}s", flush=True)
    return time.time() - t0


import quality_model as quality
from caption_policy import cover_tagline


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-live", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--quality-model", action="store_true", help="Require local editorial + vision quality QA")
    args = ap.parse_args()
    live = Path(args.from_live).resolve()
    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    work = out / "work"
    work.mkdir()
    live_work = live / "work"
    live_brief_path = live_work / "live-brief.json"
    if not live_brief_path.exists():
        raise SystemExit("live brief missing from --from-live/work/live-brief.json")
    live_brief = json.loads(live_brief_path.read_text())
    shutil.copy2(live_brief_path, work / "live-brief.json")
    if (live_work / "media").exists():
        shutil.copytree(live_work / "media", work / "media")
    # Copy any final short metadata rights ledger for context.
    if (live / "rights-ledger.json").exists():
        shutil.copy2(live / "rights-ledger.json", out / "rights-ledger.json")
    paraphrase=quality.approved_long_paraphrases(live_brief) if args.quality_model else quality.review_long_paraphrases(live_brief,enabled=False)
    if args.quality_model and (not paraphrase["passed"] or live_brief["items"][0].get("cover_hook_verified") is not True):
        editorial={"enabled":True,"passed":False,"issues":paraphrase["issues"],"elapsed_seconds":0}
        quality.write_summary(out/"qa-summary-public.json",out.name,False,editorial,{"enabled":True,"passed":False,"issues":[]},0)
        return 1
    long_brief = long_form.build_long_brief(live_brief, work / "long-brief.json",paraphrase.get("summaries"))
    print("[long] segments", len(long_brief["segments"]), "lines", len(long_brief["lines"]), "words", long_brief["word_count"], flush=True)
    def qa_brief_for_long():
        spoken={seg["rank"]:" ".join(seg.get("texts",[])) for seg in long_brief["segments"] if seg["kind"]=="story"}
        return dict(live_brief,qa_cover_title="THE DAY IN 10 STORIES",qa_cover_hook=cover_tagline(live_brief["items"][0]),items=[dict(item,spoken=spoken[item["rank"]]) for item in live_brief["items"]])
    editorial=quality.review_with_model("editorial",qa_brief_for_long(),enabled=args.quality_model)
    editorial["passed"]=bool(editorial.get("passed") and paraphrase.get("passed") and live_brief["items"][0].get("cover_hook_verified") is True)
    if args.quality_model and live_brief["items"][0].get("cover_hook_verified") is not True:
        editorial["issues"].append({"code":"weak_hook","severity":"blocking","scene_rank":0})
    editorial["issues"]+=paraphrase.get("issues",[])
    editorial["elapsed_seconds"]+=paraphrase.get("elapsed_seconds",0)

    if args.quality_model and not editorial.get("passed"):
        quality.write_summary(out/"qa-summary-public.json",out.name,False,editorial,{"enabled":True,"passed":False,"issues":[]},0)
        return 1
    model_dir = Path(os.environ.get("KOKORO_MODEL_DIR", "/workspace/shared/adam-voice-models"))
    for name, expected in MODEL_SHA.items():
        p = model_dir / name
        if not p.exists() or sha256(p) != expected:
            raise SystemExit(f"model check failed: {name}")
    for name in ("audio_long.py", "render_long.py", "render_live.py", "approved_audio.py", "caption_policy.py", "visual_evidence_plan.py"):
        shutil.copy2(ROOT / name, work / name)
    shutil.copy2(APPROVED / "voice_runtime.py", work / "voice_runtime.py")
    env = os.environ.copy()
    env.update({
        "KOKORO_MODEL_DIR": str(model_dir),
        "INFORMALBUFF_APPROVED_MUSIC_PATH": str(ROOT / "assets" / "approved-music.wav"),
        "V2_FONT_ROOT": str(FONTS) + "/",
        "V2_MAP_DATA": str(ROOT / "assets" / "ne_110m_admin_0_countries.geojson"),
        "PYTHONPATH": str(work),
    })
    timings = {}
    timings["audio_s"] = round(run([sys.executable, "audio_long.py"], work, env, "long Kokoro narration + approved existing soundtrack"), 2)
    timings["picture_s"] = round(run([sys.executable, "render_long.py"], work, env, "16:9 long-form picture"), 2)
    picture = work / "Long-Picture.mp4"
    visual={"enabled":False,"passed":False,"score":None,"issues":[],"elapsed_seconds":0}
    visual_attempts=1
    if args.quality_model:
        local_timing=json.loads((work / "long-timing.json").read_text())
        stamps=[(float(a)+float(b))*.5 for a,b in zip(local_timing["segment_starts"][1:11],local_timing["segment_ends"][1:11])]
        frames=quality.sample_frames(picture,work / "long-cover.jpg",stamps,work/"model-qa-frames")
        visual=quality.review_with_model("visual",frames,qa_brief_for_long(),None,enabled=True)
        if quality.apply_irrelevant_media_fallback(live_brief,visual):
            visual_attempts+=1
            by_rank={item["rank"]:item for item in live_brief["items"]}
            for seg in long_brief["segments"]:
                if seg["kind"]!="story":continue
                item=by_rank[seg["rank"]]
                for key in ("visual_scene","map_countries","facts","fact_atoms","evidence","media","visual_type","visual_license","visual_attribution","context_sentences"):
                    seg[key]=item.get(key)
            (work/"live-brief.json").write_text(json.dumps(live_brief,ensure_ascii=False,indent=2)+"\n")
            (work/"long-brief.json").write_text(json.dumps(long_brief,ensure_ascii=False,indent=2)+"\n")
            (out/"rights-ledger.json").write_text(json.dumps(live_rights.build_live_rights_ledger(live_brief),ensure_ascii=False,indent=2)+"\n")
            timings["picture_s"]+=round(run([sys.executable,"render_long.py"],work,env,"bounded long picture fallback"),2)
            frames=quality.sample_frames(picture,work/"long-cover.jpg",stamps,work/"model-qa-frames")
            retry=quality.review_with_model("visual",frames,qa_brief_for_long(),None,enabled=True)
            retry["elapsed_seconds"]+=visual.get("elapsed_seconds",0)
            visual=retry
    mix = work / "long-mix.wav"
    if not picture.exists() or not mix.exists():
        raise SystemExit("long renderer output missing")
    t0 = time.time()
    master = out / "long-master.wav"
    norm = loudnorm_two_pass(mix, master)
    final = out / "InformalBuff-Longform-v2-evening-qa.mp4"
    p = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(picture), "-i", str(master),
        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", "-movflags", "+faststart", str(final)
    ], capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("long mux failed: " + p.stderr[-1200:])
    timings["master_and_mux_s"] = round(time.time() - t0, 2)
    timing = json.loads((work / "long-timing.json").read_text())
    total = float(timing["total"])
    shutil.copy2(work / "Long-Captions.srt", out / "Long-Captions.srt")
    shutil.copy2(work / "long-cover.jpg", out / "InformalBuff-Longform-v2-cover.jpg")
    info = probe(final)
    decode = subprocess.run(["ffmpeg", "-v", "error", "-i", str(final), "-f", "null", "-"], capture_output=True, text=True)
    audio = measure_audio(final)
    captions = parse_srt(work / "Long-Captions.srt")
    cover_probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out / "InformalBuff-Longform-v2-cover.jpg")], capture_output=True, text=True)
    cover_dims = cover_probe.stdout.strip() if cover_probe.returncode == 0 else ""
    cap_ok = len(captions) == len(long_brief["lines"]) and all(c["text"] and c["start"] >= 0 and c["end"] > c["start"] and c["end"] <= total + 0.75 for c in captions)
    voice_ratio = timing.get("voice_to_music_dB")
    context_ok = all(c.get("verified") is True and c.get("text") for it in live_brief["items"] for c in (it.get("context_sentences") or []))
    qa = {
        "test": "long_news_v2_private",
        "file": final.name,
        "decoded_ok": decode.returncode == 0,
        "duration_seconds": round(total, 3),
        "duration_ok": 300.0 <= total <= 480.0,
        "loudnorm_analysis": norm,
        "audio_measure": audio,
        "probe": info,
        "sample_rate_ok": str(info["audio"].get("sample_rate")) == "48000",
        "resolution_ok": info["video"].get("width") == 1920 and info["video"].get("height") == 1080,
        "fps_ok": info["video"].get("r_frame_rate") in ("30/1", "30"),
        "codec_ok": info["video"].get("codec_name") == "h264" and info["audio"].get("codec_name") == "aac",
        "loudness_target_ok": audio.get("integrated_lufs") is not None and abs(audio["integrated_lufs"] + 16) <= 1.0,
        "peak_target_ok": audio.get("true_peak_dbfs") is not None and audio["true_peak_dbfs"] <= -1.0,
        "clipping_ok": audio.get("true_peak_dbfs") is not None and audio["true_peak_dbfs"] <= -1.0,
        "voice_to_music_dB": voice_ratio,
        "voice_music_balance_ok": isinstance(voice_ratio, (int, float)) and 7.0 <= voice_ratio <= 16.0,
        "voice_speed": timing.get("speed"),
        "maxdur_forced": timing.get("maxdur_forced"),
        "natural_voice_ok": timing.get("speed") == 0.86 and timing.get("maxdur_forced") is False,
        "captions_count": len(captions),
        "captions_ok": bool(cap_ok),
        "thumbnail_ok": cover_dims == "1920,1080",
        "thumbnail_dims": cover_dims,
        "rights_ok": bool(live_rights.validate_live_brief(live_brief)["stories"] == 10),
        "sources_verified": sum(1 for i in live_brief["items"] if (i.get("verification") or {}).get("verified") is True),
        "stories": len(live_brief["items"]),
        "segments": len(long_brief["segments"]),
        "word_count": long_brief["word_count"],
        "context_sentences_ok": bool(context_ok),
        "visual_scenes": [s.get("visual_scene") for s in long_brief["segments"]],
        "media_photos": sum(1 for i in live_brief["items"] if i.get("media")),
        "not_published": True,
        "publishing_disabled": True,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    hard = ("decoded_ok", "duration_ok", "sample_rate_ok", "resolution_ok", "fps_ok", "codec_ok", "loudness_target_ok",
            "peak_target_ok", "clipping_ok", "voice_music_balance_ok", "natural_voice_ok", "captions_ok", "thumbnail_ok",
            "rights_ok", "context_sentences_ok")
    qa["gates"] = {g: bool(qa[g]) for g in hard}
    qa["passed"] = all(qa["gates"].values()) and qa["sources_verified"] == 10 and qa["stories"] == 10
    qa["technical_passed"] = qa["passed"]
    qa["media_sha256"] = sha256(final)
    model_summary = quality.write_summary(out / "qa-summary-public.json", out.name, qa["technical_passed"], editorial, visual, visual_attempts)
    qa["release_ready"] = qa["technical_passed"] and model_summary["model"]["passed"]
    if args.quality_model:
        qa["passed"] = qa["release_ready"]
    (out / "long-render-qa.json").write_text(json.dumps(qa, indent=2) + "\n")
    timings["qa_s"] = 0.0
    (out / "long-timings.json").write_text(json.dumps(timings, indent=2) + "\n")
    meta = {
        "kind": "long_v2", "edition": live_brief.get("edition"), "format": "16:9_1920x1080_30fps_h264_aac",
        "duration_seconds": round(total, 3), "segments": len(long_brief["segments"]), "stories": 10,
        "word_count": long_brief["word_count"], "voice": "af_heart", "model": {"voice": "af_heart", "hashes": MODEL_SHA},
        "live_news": True, "published": False, "private_test": True, "publishing_disabled": True,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / "long-metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
    print("[long] TIMINGS", json.dumps(timings), flush=True)
    print("[long] FINAL", final, final.stat().st_size, "QA_PASSED", qa["passed"], flush=True)
    if not qa["passed"]:
        print("[long] QA_GATES", json.dumps(qa["gates"]), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[long] FAILED: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        raise
