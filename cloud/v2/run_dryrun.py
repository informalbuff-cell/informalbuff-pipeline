#!/usr/bin/env python3
"""Isolated cloud dry-run renderer for InformalBuff 2.0.

Uses the approved Top 10 fixture, approved Kokoro af_heart model hash, approved
renderer scripts, and approved official archive URLs. No publishing or live
network news calls. Outputs private fixture artifacts under --out.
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
FIXTURE = ROOT / "fixtures" / "top10"
FONTS = ROOT / "fonts" / "artifacts"
sys.path.insert(0, str(ROOT))
from rights import build_rights_ledger, validate_fixture  # noqa: E402
from select_news import select_stories  # noqa: E402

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


def run(cmd: list[str], cwd: Path, env: dict | None = None, label: str = "") -> str:
    t0 = time.time()
    print(f"[v2] {label or cmd[0]} starting", flush=True)
    p = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True)
    dt = time.time() - t0
    if p.returncode != 0:
        print(p.stdout[-2000:], file=sys.stderr)
        print(p.stderr[-3000:], file=sys.stderr)
        raise RuntimeError(f"{label or cmd[0]} failed rc={p.returncode}")
    print(f"[v2] {label or cmd[0]} done {dt:.1f}s", flush=True)
    return (p.stdout or "") + (p.stderr or "")


def loudnorm_two_pass(src: Path, dst: Path, work: Path) -> dict:
    first = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(src),
        "-af", "loudnorm=I=-16:TP=-2.1:LRA=8:print_format=json", "-f", "null", "-"
    ], capture_output=True, text=True)
    if first.returncode != 0:
        raise RuntimeError("loudnorm analysis failed: " + first.stderr[-1200:])
    matches = re.findall(r"\{\s*\"input_i\".*?\}", first.stderr, re.S)
    if not matches:
        raise RuntimeError("loudnorm analysis JSON missing")
    m = json.loads(matches[-1])
    af = (
        "loudnorm=I=-16:TP=-2.1:LRA=8"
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
        "ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-filter_complex", "ebur128=peak=true", "-f", "null", "-"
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


def write_outputs(out: Path, work: Path, total: float, model_meta: dict) -> dict:
    brief = json.loads((work / "revised-brief.json").read_text())
    timing = json.loads((work / "revised-timing.json").read_text())
    asset_urls = json.loads((FIXTURE / "asset_urls.json").read_text())
    asset_hashes = {}
    for name in asset_urls:
        p = work / f"{name}.mp4"
        if p.exists():
            asset_hashes[name] = sha256(p)
    briefing = json.loads((FIXTURE / "briefing.json").read_text())
    ledger = build_rights_ledger(briefing, asset_urls, asset_hashes)
    (out / "rights-ledger.json").write_text(json.dumps(ledger, indent=2, ensure_ascii=False))
    shutil.copy2(work / "Captions.srt", out / "Captions.srt")
    shutil.copy2(work / "Top10-Thumbnail.jpg", out / "InformalBuff-Top10-v2-cover.jpg")
    captions = {
        "instagram": brief.get("intro", "") + " Ten stories, cited. Private dry-run preview.",
        "facebook": brief.get("intro", "") + " Ten stories, cited. Private dry-run preview.",
        "youtube": brief.get("intro", "") + " Ten stories, cited. Private dry-run preview. #InformalBuff #Top10",
        "private_dry_run": True,
        "not_published": True,
    }
    (out / "platform-captions.json").write_text(json.dumps(captions, indent=2, ensure_ascii=False))
    meta = {
        "kind": "top10_v2",
        "edition": brief.get("edition"),
        "format": "vertical_1080x1920_30fps_h264_aac",
        "hook": timing.get("script", [""])[0],
        "story_order_zero_based": timing.get("story_order_zero_based"),
        "stories": len(brief.get("items") or []),
        "voice": model_meta.get("voice"),
        "model": model_meta,
        "duration_seconds": round(total, 3),
        "source_fixture": "approved_top10_2026-12-23",
        "published": False,
        "private_dry_run": True,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (out / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    (out / "transcript.txt").write_text("\n".join(timing.get("script") or []) + "\n")
    return meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/v2")
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    work = out / "work"
    work.mkdir()
    briefing = json.loads((FIXTURE / "briefing.json").read_text())
    asset_urls = json.loads((FIXTURE / "asset_urls.json").read_text())
    print("[v2] fixture validation:", validate_fixture(briefing, asset_urls), flush=True)
    # Rule-based selector smoke check on the fixture (selection order itself is fixed by approved fixture).
    selected = select_stories(briefing["items"], limit=10)
    if len(selected) != 10:
        raise SystemExit(f"selector returned {len(selected)} stories; expected 10")

    for p in APPROVED.glob("*.py"):
        shutil.copy2(p, work / p.name)
    for p in FIXTURE.iterdir():
        if p.is_file():
            shutil.copy2(p, work / p.name)

    model_dir = Path(os.environ.get("KOKORO_MODEL_DIR", "/workspace/shared/adam-voice-models"))
    for name, expected in MODEL_SHA.items():
        p = model_dir / name
        if not p.exists():
            raise SystemExit(f"missing model file {p}")
        got = sha256(p)
        if got != expected:
            raise SystemExit(f"model checksum mismatch {name}: {got}")
    print("[v2] Kokoro model hashes verified", flush=True)

    env = os.environ.copy()
    env["KOKORO_MODEL_DIR"] = str(model_dir)
    env["V2_FONT_ROOT"] = str(FONTS) + "/"
    env["PYTHONPATH"] = str(work)
    run([sys.executable, "download_assets.py"], work, env, "download approved archive clips")
    run([sys.executable, "audio_full.py"], work, env, "Kokoro af_heart narration + original score")
    run([sys.executable, "render_full.py"], work, env, "approved cinematic picture render")
    picture = work / "Top10-Picture.mp4"
    mix = work / "revised-mix.wav"
    if not picture.exists() or not mix.exists():
        raise SystemExit("approved renderer did not produce picture or mix")
    master = out / "master.wav"
    norm = loudnorm_two_pass(mix, master, work)
    final = out / "InformalBuff-Top10-v2-dryrun.mp4"
    p = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostats", "-y", "-i", str(picture), "-i", str(master),
        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-ar", "48000", "-ac", "2", "-shortest", "-movflags", "+faststart", str(final)
    ], capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("mux failed: " + p.stderr[-1500:])
    timing = json.loads((work / "revised-timing.json").read_text())
    total = float(timing["total"])
    meta = write_outputs(out, work, total, {"voice": "af_heart", "hashes": MODEL_SHA})
    info = probe(final)
    decode = subprocess.run(["ffmpeg", "-v", "error", "-i", str(final), "-f", "null", "-"], capture_output=True, text=True)
    audio = measure_audio(final)
    qa = {
        "decoded_ok": decode.returncode == 0,
        "duration_seconds": round(total, 3),
        "loudnorm_analysis": norm,
        "audio_measure": audio,
        "probe": info,
        "sample_rate_ok": str(info["audio"].get("sample_rate")) == "48000",
        "resolution_ok": info["video"].get("width") == 1080 and info["video"].get("height") == 1920,
        "fps_ok": info["video"].get("r_frame_rate") in ("30/1", "30"),
        "codec_ok": info["video"].get("codec_name") == "h264" and info["audio"].get("codec_name") == "aac",
        "loudness_target_ok": audio.get("integrated_lufs") is not None and abs(audio["integrated_lufs"] + 16) <= 1.0,
        "peak_target_ok": audio.get("true_peak_dbfs") is not None and audio["true_peak_dbfs"] <= -1.0,
        "not_published": True,
    }
    (out / "render-qa.json").write_text(json.dumps(qa, indent=2))
    print("[v2] FINAL", final, final.stat().st_size, "bytes", "duration", total, "QA", json.dumps(qa), flush=True)
    if not qa["decoded_ok"] or not qa["resolution_ok"] or not qa["fps_ok"] or not qa["codec_ok"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
