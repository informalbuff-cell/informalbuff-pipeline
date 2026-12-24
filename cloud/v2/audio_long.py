#!/usr/bin/env python3
"""Long-form Kokoro af_heart narration + existing approved soundtrack + captions (0.86 natural)."""
from __future__ import annotations

import json
import math
import pathlib

import numpy as np

import voice_runtime as vr
from approved_audio import approved_music, MUSIC_SHA256

P = pathlib.Path(__file__).resolve().parent
SR = vr.SR


def stamp(x: float) -> str:
    ms = round(x * 1000)
    s, ms = divmod(ms, 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def main() -> None:
    data = json.loads((P / "long-brief.json").read_text())
    lines = data["lines"]
    texts = [l["text"] for l in lines]
    k = vr.init()
    starts, durations, voice_parts, speech = [], [], [], []
    now = 0.0
    for j, line in enumerate(texts):
        a = vr.synth(k, line, None, speed=0.86)
        lead = 0.12 if j else 0.10
        tail = 0.17 if j else 0.15
        d = math.ceil((lead + len(a) / SR + tail) * 30) / 30
        starts.append(now)
        durations.append(d)
        voice_parts.append((a, lead))
        speech.append((round(now + lead, 3), round(now + lead + len(a) / SR, 3)))
        now += d
        print("VOICE", j, round(d, 3), line[:90], flush=True)

    N = round(now * SR)
    v = np.zeros(N, dtype=np.float64)
    for st, (a, off) in zip(starts, voice_parts):
        x = round((st + off) * SR)
        v[x:x + len(a)] += a

    music = approved_music(N, SR)

    z = np.arange(N) / SR
    music *= np.clip(z / 0.25, 0, 1)[:, None] * np.clip((now - z) / 0.8, 0, 1)[:, None]
    chunk = 960
    env = np.mean(np.abs(np.pad(v, (0, (-N) % chunk))).reshape(-1, chunk), axis=1)
    smooth = np.interp(np.arange(N), np.arange(len(env)) * chunk, np.convolve(env, np.ones(25) / 25, "same"))
    mask = smooth > 0.02
    if not mask.any():
        raise SystemExit("voice activity mask empty")
    music *= np.sqrt(np.mean(v[mask] ** 2)) * 10 ** (-10 / 20) / max(0.001, np.sqrt(np.mean(music[mask] ** 2)))
    mix = np.column_stack([v, v]) + music
    mix *= min(1, 0.89 / np.max(abs(mix)))

    vr.write(P / "long-narration.wav", v)
    vr.write(P / "long-music.wav", music)
    vr.write(P / "long-mix.wav", mix)
    ratio = float(20 * np.log10(np.sqrt(np.mean(v[mask] ** 2)) / np.sqrt(np.mean(music[mask] ** 2))))

    seg_starts, seg_ends = [], []
    for seg in data["segments"]:
        idxs = [j for j, l in enumerate(lines) if l["segment"] == seg["index"]]
        seg_starts.append(starts[idxs[0]] if idxs else 0)
        seg_ends.append(starts[idxs[-1]] + durations[idxs[-1]] if idxs else 0)
    timing = {
        "voice": vr.VOICE,
        "total": round(now, 6),
        "starts": starts,
        "durations": durations,
        "script": texts,
        "speech_intervals": speech,
        "line_segments": [l["segment"] for l in lines],
        "segment_starts": seg_starts,
        "segment_ends": seg_ends,
        "voice_to_music_dB": round(ratio, 2),
        "speed": 0.86,
        "maxdur_forced": False,
        "natural_pacing": True,
        "music": "Existing owner-approved soundtrack, trimmed or repeated; no newly generated score",
        "music_source_sha256": MUSIC_SHA256,
    }
    (P / "long-timing.json").write_text(json.dumps(timing, indent=2))
    (P / "Long-Captions.srt").write_text(
        "\n\n".join(f"{j + 1}\n{stamp(a)} --> {stamp(b)}\n{t}" for j, ((a, b), t) in enumerate(zip(speech, texts))) + "\n"
    )
    print("LONG_AUDIO_READY", round(now, 2), "voice_to_music_dB", round(ratio, 2), flush=True)


if __name__ == "__main__":
    main()
