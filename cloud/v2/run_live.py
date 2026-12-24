#!/usr/bin/env python3
"""End-to-end live-news v2 test renderer (private, no publishing).

Pipeline: live feed -> article verification -> 10-story brief -> Kokoro af_heart
narration + original score -> original code-generated picture -> mux -> QA gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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
import live_news  # noqa: E402
import live_rights  # noqa: E402
import media_resolver  # noqa: E402

MODEL_SHA = {
    "kokoro-v1.0.int8.onnx": "ae315a79b623f244700e4afb9246c46a26066782e049ba174bf3ba433970ee9c",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def run(cmd: list[str], cwd: Path, env: dict | None = None, label: str = "") -> float:
    t0 = time.time()
    print(f"[live] {label or cmd[0]} starting", flush=True)
    p = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True)
    dt = time.time() - t0
    if p.returncode != 0:
        print(p.stdout[-2000:], file=sys.stderr)
        print(p.stderr[-4000:], file=sys.stderr)
        raise RuntimeError(f"{label or cmd[0]} failed rc={p.returncode}")
    print(f"[live] {label or cmd[0]} done {dt:.1f}s", flush=True)
    return dt


def loudnorm_two_pass(src: Path, dst: Path) -> dict:
    first = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(src),
        "-af", "loudnorm=I=-16:TP=-4.0:LRA=8:print_format=json", "-f", "null", "-"
    ], capture_output=True, text=True)
    if first.returncode != 0:
        raise RuntimeError("loudnorm analysis failed: " + first.stderr[-1200:])
    matches = re.findall(r"\{\s*\"input_i\".*?\}", first.stderr, re.S)
    if not matches:
        raise RuntimeError("loudnorm analysis JSON missing")
    m = json.loads(matches[-1])
    af = (
        "loudnorm=I=-16:TP=-4.0:LRA=8"
        f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
        f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true"
    )
    second = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(src), "-af", af + ",aresample=48000",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dst)
    ], capture_output=True, text=True)
    if second.returncode != 0:
        raise RuntimeError("loudnorm second pass failed: " + second.stderr[-1200:])
    return {"input_i": m.get("input_i"), "input_tp": m.get("input_tp"), "input_lra": m.get("input_lra")}


def measure_audio(path: Path) -> dict:
    p = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
        "-filter_complex", "ebur128=peak=true", "-f", "null", "-"
    ], capture_output=True, text=True)
    out = p.stderr or ""
    i = re.findall(r"Integrated loudness:\s*I:\s*([-\d.]+)\s*LUFS", out)
    tp = re.findall(r"True peak:\s*Peak:\s*([-\d.]+)\s*dBFS", out)
    return {"integrated_lufs": float(i[-1]) if i else None, "true_peak_dbfs": float(tp[-1]) if tp else None}


def probe(path: Path) -> dict:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    d = json.loads(p.stdout)
    v = next((s for s in d["streams"] if s.get("codec_type") == "video"), {})
    a = next((s for s in d["streams"] if s.get("codec_type") == "audio"), {})
    return {
        "format": d.get("format", {}),
        "video": {k: v.get(k) for k in ("codec_name", "width", "height", "r_frame_rate", "avg_frame_rate", "nb_frames", "pix_fmt", "duration")},
        "audio": {k: a.get(k) for k in ("codec_name", "sample_rate", "channels", "duration")},
    }


def parse_srt(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    out = []
    for block in re.split(r"\n\s*\n", raw):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        m = re.match(r"(\d\d):(\d\d):(\d\d),(\d\d\d)\s*-->\s*(\d\d):(\d\d):(\d\d),(\d\d\d)", lines[1])
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        out.append({"start": a, "end": b, "text": " ".join(lines[2:])})
    return out


import quality_model as quality
from caption_policy import cover_tagline


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/live")
    ap.add_argument("--quality-model", action="store_true", help="Require local Qwen editorial and visual QA")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    work = out / "work"
    work.mkdir()
    timings: dict[str, float] = {}

    # 1. Fresh live feed + article verification + dynamic brief.
    t0 = time.time()
    print("[live] build live brief starting", flush=True)
    brief = quality.preflight_live_brief(live_news.build_live_brief,work / "live-brief.json") if args.quality_model else live_news.build_live_brief(work / "live-brief.json")
    timings["live_news_and_verification_s"] = round(time.time() - t0, 2)
    editorial = quality.review_with_model("editorial", brief, enabled=args.quality_model)
    if editorial.get("passed"):
        brief = quality.apply_editorial_order(brief, editorial)
        # Select a high-importance, visually meaningful lead; never promote low-value filler for a cover.
        if brief["items"][0].get("visual_scene")=="generic":
            lead=next((i for i in brief["items"] if i.get("visual_scene")!="generic" and i.get("editorial_importance",0)>=70),None)
            if lead:
                order=[lead]+[i for i in brief["items"] if i is not lead]
                brief["items"]=[dict(i,rank=n) for n,i in enumerate(order,1)]
        brief["hook"] = f"{live_news._hook_phrase(str(brief['items'][0]['head']))}. Ten stories in one minute."
        (work / "live-brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2)+"\n")
    cover_verdict=quality.review_cover_hook(brief["items"][0],enabled=args.quality_model)
    if cover_verdict.get("passed"):
        brief["items"][0]["cover_hook"]=cover_verdict["hook"]
        brief["items"][0]["cover_hook_verified"]=True
    if args.quality_model:
        editorial["passed"]=bool(editorial.get("passed") and cover_verdict.get("passed"))
        editorial["issues"]+=cover_verdict.get("issues",[])
        editorial["elapsed_seconds"]+=cover_verdict.get("elapsed_seconds",0)
    (work / "live-brief.json").write_text(json.dumps(brief,ensure_ascii=False,indent=2)+"\n")
    if args.quality_model and not editorial.get("passed"):
        quality.write_summary(out/"qa-summary-public.json",out.name,False,editorial,{"enabled":True,"passed":False,"issues":[]},0)
        return 1
    rights_summary = live_rights.validate_live_brief(brief)
    ledger = live_rights.build_live_rights_ledger(brief)
    (out / "rights-ledger.json").write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n")
    # Rights-cleared real photo search; fall back per story to original scenes.
    t_media = time.time()
    brief = media_resolver.resolve_media(brief, work, out, out / "rights-ledger.json")
    timings["media_resolution_s"] = round(time.time() - t_media, 2)
    rights_summary = live_rights.validate_live_brief(brief)
    ledger = live_rights.build_live_rights_ledger(brief)
    (out / "rights-ledger.json").write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n")
    print("[live] live brief verified:", rights_summary, "photos", len(ledger.get("media") or []), flush=True)

    # 2. Verify approved Kokoro model before narration.
    model_dir = Path(os.environ.get("KOKORO_MODEL_DIR", "/workspace/shared/adam-voice-models"))
    for name, expected in MODEL_SHA.items():
        p = model_dir / name
        if not p.exists():
            raise SystemExit(f"missing model file {p}")
        got = sha256(p)
        if got != expected:
            raise SystemExit(f"model checksum mismatch {name}: {got}")
    print("[live] Kokoro model hashes verified", flush=True)

    for name in ("audio_live.py", "render_live.py", "approved_audio.py", "caption_policy.py", "visual_evidence_plan.py"):
        shutil.copy2(ROOT / name, work / name)
    shutil.copy2(APPROVED / "voice_runtime.py", work / "voice_runtime.py")
    env = os.environ.copy()
    env["KOKORO_MODEL_DIR"] = str(model_dir)
    env["INFORMALBUFF_APPROVED_MUSIC_PATH"] = str(ROOT / "assets" / "approved-music.wav")
    env["V2_FONT_ROOT"] = str(FONTS) + "/"
    env["V2_MAP_DATA"] = str(ROOT / "assets" / "ne_110m_admin_0_countries.geojson")
    env["PYTHONPATH"] = str(work)

    # 3. Audio + captions.
    timings["audio_s"] = round(run([sys.executable, "audio_live.py"], work, env, "Kokoro af_heart narration + approved existing soundtrack"), 2)
    audio_retry=0
    initial_total=float(json.loads((work / "live-timing.json").read_text())["total"])
    if live_news.adjust_short_script_for_duration(brief,initial_total):
        audio_retry=1
        (work / "live-brief.json").write_text(json.dumps(brief,ensure_ascii=False,indent=2)+"\n")
        editorial=quality.review_with_model("editorial",brief,enabled=args.quality_model)
        if args.quality_model:
            editorial["passed"]=bool(editorial.get("passed") and cover_verdict.get("passed"))
            editorial["issues"]+=cover_verdict.get("issues",[])
            editorial["elapsed_seconds"]+=cover_verdict.get("elapsed_seconds",0)
        if args.quality_model and not editorial.get("passed"):
            quality.write_summary(out/"qa-summary-public.json",out.name,False,editorial,{"enabled":True,"passed":False,"issues":[]},1)
            return 1
        timings["audio_s"] += round(run([sys.executable,"audio_live.py"],work,env,"bounded script-duration retry; no speedup"),2)
    # 4. Picture + cover.
    timings["picture_s"] = round(run([sys.executable, "render_live.py"], work, env, "original code-generated picture render"), 2)
    picture = work / "Live-Picture.mp4"
    visual = {"enabled":False,"passed":False,"score":None,"issues":[],"elapsed_seconds":0}
    attempts = 1+audio_retry
    qa_brief=dict(brief,qa_cover_title="TOP 10 NEWS TODAY",qa_cover_hook=cover_tagline(brief["items"][0]))
    if args.quality_model:
        local_timing = json.loads((work / "live-timing.json").read_text())
        timestamps = [float(a)+float(b)*0.5 for a,b in zip(local_timing["starts"][1:11],local_timing["durations"][1:11])]
        frames = quality.sample_frames(picture, work / "live-cover.jpg", timestamps, work / "model-qa-frames")
        visual = quality.review_with_model("visual", frames, qa_brief, None, enabled=True)
        changed=quality.apply_irrelevant_media_fallback(brief,visual)
        if changed:
            attempts += 1
            (work / "live-brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2)+"\n")
            ledger = live_rights.build_live_rights_ledger(brief)
            (out / "rights-ledger.json").write_text(json.dumps(ledger, indent=2, ensure_ascii=False)+"\n")
            timings["picture_s"] += round(run([sys.executable, "render_live.py"], work, env, "bounded model-guided picture retry"), 2)
            frames = quality.sample_frames(picture, work / "live-cover.jpg", timestamps, work / "model-qa-frames")
            qa_brief=dict(brief,qa_cover_title="TOP 10 NEWS TODAY")
            retry = quality.review_with_model("visual", frames, qa_brief, None, enabled=True)
            retry["elapsed_seconds"] += visual.get("elapsed_seconds",0)
            visual = retry
    mix = work / "live-mix.wav"
    if not picture.exists() or not mix.exists():
        raise SystemExit("renderer did not produce picture or mix")

    # 5. Master + mux.
    t0 = time.time()
    master = out / "master.wav"
    norm = loudnorm_two_pass(mix, master)
    final = out / "InformalBuff-Top10-v2-live-test.mp4"
    p = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(picture), "-i", str(master),
        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-ar", "48000", "-ac", "2", "-shortest", "-movflags", "+faststart", str(final)
    ], capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("mux failed: " + p.stderr[-1500:])
    timings["master_and_mux_s"] = round(time.time() - t0, 2)

    timing = json.loads((work / "live-timing.json").read_text())
    total = float(timing["total"])
    shutil.copy2(work / "Captions.srt", out / "Captions.srt")
    shutil.copy2(work / "live-cover.jpg", out / "InformalBuff-Top10-v2-live-cover.jpg")

    # 6. Mandatory QA gate.
    t0 = time.time()
    info = probe(final)
    decode = subprocess.run(["ffmpeg", "-v", "error", "-i", str(final), "-f", "null", "-"], capture_output=True, text=True)
    audio = measure_audio(final)
    captions = parse_srt(work / "Captions.srt")
    cover_probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out / "InformalBuff-Top10-v2-live-cover.jpg")], capture_output=True, text=True)
    cover_dims = cover_probe.stdout.strip() if cover_probe.returncode == 0 else ""
    cap_ok = len(captions) == 12 and all(c["text"] and c["start"] >= 0 and c["end"] > c["start"] and c["end"] <= total + 0.75 for c in captions)
    times_ok = all(captions[i]["start"] <= captions[i + 1]["start"] for i in range(len(captions) - 1)) if len(captions) > 1 else False
    now = datetime.now(timezone.utc)
    fresh_hours = []
    for item in brief["items"]:
        try:
            when = datetime.fromisoformat(item["published_at"].replace("Z", "+00:00"))
            fresh_hours.append(round((now - when).total_seconds() / 3600, 2))
        except Exception:
            fresh_hours.append(None)
    voice_ratio = timing.get("voice_to_music_dB")
    scenes = [str(i.get("visual_scene") or "generic") for i in brief["items"]]
    map_items = [i for i in brief["items"] if not i.get("media") and i.get("visual_scene") in ("map_tanker", "map_weather", "trade_chip", "map_geo") and i.get("map_countries")]
    media_items = [i for i in brief["items"] if i.get("media")]
    media_ok = all((i["media"].get("license") or "").lower() in {"cc0", "pdm", "by", "by-sa"} and len(str(i["media"].get("sha256") or "")) == 64 for i in media_items)
    all_facts = [f for i in brief["items"] for f in (i.get("facts") or [])]
    facts_ok = all(isinstance(f, dict) and f.get("verified") is True and str(f.get("value") or "").lower() in str(f.get("context") or "").lower() for f in all_facts)
    map_data_ok = bool((ledger.get("map_data") or {}).get("license")) if map_items else False
    natural_voice_ok = timing.get("speed") == 0.86 and timing.get("maxdur_forced") is False
    qa = {
        "test": "live_news_v2_private",
        "file": final.name,
        "decoded_ok": decode.returncode == 0,
        "duration_seconds": round(total, 3),
        "duration_ok": 50.0 <= total <= 72.0,
        "loudnorm_analysis": norm,
        "audio_measure": audio,
        "probe": info,
        "sample_rate_ok": str(info["audio"].get("sample_rate")) == "48000",
        "resolution_ok": info["video"].get("width") == 1080 and info["video"].get("height") == 1920,
        "fps_ok": info["video"].get("r_frame_rate") in ("30/1", "30"),
        "codec_ok": info["video"].get("codec_name") == "h264" and info["audio"].get("codec_name") == "aac",
        "loudness_target_ok": audio.get("integrated_lufs") is not None and abs(audio["integrated_lufs"] + 16) <= 1.0,
        "peak_target_ok": audio.get("true_peak_dbfs") is not None and audio["true_peak_dbfs"] <= -1.0,
        "clipping_ok": audio.get("true_peak_dbfs") is not None and audio["true_peak_dbfs"] <= -1.0,
        "voice_to_music_dB": voice_ratio,
        "voice_music_balance_ok": isinstance(voice_ratio, (int, float)) and 7.0 <= voice_ratio <= 16.0,
        "voice_speed": timing.get("speed"),
        "maxdur_forced": timing.get("maxdur_forced"),
        "natural_voice_ok": natural_voice_ok,
        "captions_count": len(captions),
        "captions_ok": bool(cap_ok and times_ok),
        "captions_end_last": round(captions[-1]["end"], 3) if captions else None,
        "thumbnail_ok": cover_dims == "1080,1920",
        "thumbnail_dims": cover_dims,
        "rights_ok": bool(live_rights.validate_live_brief(brief)["stories"] == 10),
        "sources_verified": sum(1 for i in brief["items"] if (i.get("verification") or {}).get("verified") is True),
        "stories": len(brief["items"]),
        "freshness_hours": fresh_hours,
        "freshness_ok": all(h is not None and 0 <= h <= 48.5 for h in fresh_hours),
        "visuals": "rights-cleared real photos + original code-generated illustrations + Natural Earth public-domain maps",
        "visual_types": sorted({str(i.get("visual_type") or "") for i in brief["items"]}),
        "media_photos": len(media_items),
        "media_verified_ok": bool(media_ok),
        "media_license_list": sorted({str((i.get("media") or {}).get("license") or "") for i in media_items}),
        "visual_scenes": scenes,
        "visual_scene_count": len(set(scenes)),
        "visual_diversity_ok": len(set(scenes)) >= 4 and (not args.quality_model or (scenes[0]!="generic" and scenes.count("generic")<=2 and max(scenes.count(x) for x in set(scenes))<=3)),
        "map_scenes": [i["visual_scene"] for i in map_items],
        "maps_ok": bool(map_data_ok) if map_items else True,
        "map_data": ledger.get("map_data"),
        "facts_count": len(all_facts),
        "facts_verified_ok": bool(facts_ok),
        "displayed_facts": [f.get("value") for f in all_facts],
        "min_font_internal": 18,
        "reference_comparison": {
            "reference": "approved_top10_2026-12-23",
            "full_bleed_scene_compositions": True,
            "distinct_scene_types": len(set(scenes)),
            "map_scenes": len(map_items),
            "verified_facts_only": bool(facts_ok),
            "repetitive_globe_motif": False,
            "tiny_text": "raised minimum interior font to 18 px (27 px at 1080 output)",
        },
        "publisher_media_used": False,
        "voice": "Kokoro af_heart",
        "music": timing.get("music"),
        "music_source_sha256": timing.get("music_source_sha256"),
        "not_published": True,
        "publishing_disabled": True,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    hard_gates = ("decoded_ok", "duration_ok", "sample_rate_ok", "resolution_ok", "fps_ok", "codec_ok",
                  "loudness_target_ok", "peak_target_ok", "clipping_ok", "voice_music_balance_ok",
                  "natural_voice_ok", "captions_ok", "thumbnail_ok", "rights_ok", "freshness_ok",
                  "visual_diversity_ok", "maps_ok", "facts_verified_ok", "media_verified_ok")
    qa["gates"] = {g: bool(qa[g]) for g in hard_gates}
    qa["passed"] = all(qa["gates"].values()) and qa["sources_verified"] == 10 and qa["stories"] == 10
    qa["technical_passed"] = qa["passed"]
    qa["media_sha256"] = sha256(final)
    model_summary = quality.write_summary(out / "qa-summary-public.json", out.name, qa["technical_passed"], editorial, visual, attempts)
    if "preselection_counts" in brief:
        model_summary["preselection_counts"]=brief["preselection_counts"]
        (out/"qa-summary-public.json").write_text(json.dumps(model_summary,indent=2)+"\n")
    qa["release_ready"] = qa["technical_passed"] and model_summary["model"]["passed"]
    if args.quality_model:
        qa["passed"] = qa["release_ready"]
    (out / "render-qa.json").write_text(json.dumps(qa, indent=2) + "\n")
    timings["qa_s"] = round(time.time() - t0, 2)
    (out / "timings.json").write_text(json.dumps(timings, indent=2) + "\n")

    # 7. Companion metadata (private test; no publishing fields set to live).
    meta = {
        "kind": "top10_live_v2",
        "edition": brief["edition"],
        "format": "vertical_1080x1920_30fps_h264_aac",
        "hook": brief["hook"],
        "outro": brief["outro"],
        "story_order_zero_based": timing.get("story_order_zero_based"),
        "stories": len(brief["items"]),
        "feed_source": brief.get("feed_source"),
        "sources": [{"rank": i["rank"], "publisher": i["publisher"], "title": i["head"], "url": i["url"], "published_at": i["published_at"]} for i in brief["items"]],
        "voice": "af_heart",
        "model": {"voice": "af_heart", "hashes": MODEL_SHA},
        "duration_seconds": round(total, 3),
        "source_fixture": None,
        "live_news": True,
        "published": False,
        "private_test": True,
        "publishing_disabled": True,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
    (out / "live-news-sources.json").write_text(json.dumps(ledger["story_sources"], indent=2, ensure_ascii=False) + "\n")
    (out / "transcript.txt").write_text("\n".join(timing.get("script") or []) + "\n")
    (out / "platform-captions.json").write_text(json.dumps({
        "instagram": brief["hook"] + " Ten stories, cited. PRIVATE TEST — not for publishing.",
        "facebook": brief["hook"] + " Ten stories, cited. PRIVATE TEST — not for publishing.",
        "youtube": brief["hook"] + " Ten stories, cited. PRIVATE TEST — not for publishing. #InformalBuff",
        "telegram": brief["hook"] + " Ten stories, cited. PRIVATE TEST — not for publishing.",
        "private_test": True, "not_published": True, "publishing_disabled": True,
    }, indent=2, ensure_ascii=False) + "\n")
    print("[live] TIMINGS", json.dumps(timings), flush=True)
    print("[live] FINAL", final, final.stat().st_size, "bytes", "QA_PASSED", qa["passed"], flush=True)
    if not qa["passed"]:
        print("[live] QA_GATES", json.dumps(qa["gates"]), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"[live] FAILED: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        raise
