#!/usr/bin/env python3
"""Live-news Kokoro af_heart narration + existing approved soundtrack + captions."""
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
    data = json.loads((P / "live-brief.json").read_text())
    items = data["items"]
    lines = [data["hook"]] + [item["spoken"] for item in items] + [data["outro"]]
    if len(items) != 10 or len(lines) != 12:
        raise SystemExit(f"live brief must have 10 items; got {len(items)}")

    k = vr.init()
    starts: list[float] = []
    durations: list[float] = []
    voice_parts: list[tuple[np.ndarray, float]] = []
    speech: list[tuple[float, float]] = []
    now = 0.0
    for j, line in enumerate(lines):
        a = vr.synth(k, line, None, speed=0.86)
        lead = 0.12 if j else 0.10
        tail = 0.17 if j else 0.15
        d = math.ceil((lead + len(a) / SR + tail) * 30) / 30
        starts.append(now)
        durations.append(d)
        voice_parts.append((a, lead))
        speech.append((round(now + lead, 3), round(now + lead + len(a) / SR, 3)))
        now += d
        print("VOICE", j, round(d, 3), line, flush=True)

    N = round(now * SR)
    v = np.zeros(N)
    for st, (a, offset) in zip(starts, voice_parts):
        x = round((st + offset) * SR)
        v[x:x + len(a)] += a

    music = approved_music(N, SR)

    z = np.arange(N) / SR
    music *= np.clip(z / 0.19, 0, 1)[:, None] * np.clip((now - z) / 0.65, 0, 1)[:, None]
    chunk = 480
    env = np.mean(np.abs(np.pad(v, (0, (-N) % chunk))).reshape(-1, chunk), axis=1)
    smooth = np.interp(np.arange(N), np.arange(len(env)) * chunk, np.convolve(env, np.ones(13) / 13, "same"))
    mask = smooth > 0.025
    if not mask.any():
        raise SystemExit("voice activity mask empty; refusing to balance score")
    music *= np.sqrt(np.mean(v[mask] ** 2)) * 10 ** (-10 / 20) / max(0.001, np.sqrt(np.mean(music[mask] ** 2)))
    music *= 1 - 0.15 * np.clip(smooth / 0.075, 0, 1)[:, None]
    mix = np.column_stack([v, v]) + music
    mix *= min(1, 0.89 / np.max(abs(mix)))

    vr.write(P / "live-narration.wav", v)
    vr.write(P / "live-music.wav", music)
    vr.write(P / "live-mix.wav", mix)
    ratio = float(20 * np.log10(np.sqrt(np.mean(v[mask] ** 2)) / np.sqrt(np.mean(music[mask] ** 2))))
    timing = {
        "voice": vr.VOICE,
        "total": round(now, 6),
        "starts": starts,
        "durations": durations,
        "script": lines,
        "speech_intervals": speech,
        "story_order_zero_based": list(range(len(items))),
        "voice_to_music_dB": round(ratio, 2),
        "speed": 0.86,
        "maxdur_forced": False,
        "natural_pacing": True,
        "music": "Existing owner-approved soundtrack, trimmed or repeated; no newly generated score",
        "music_source_sha256": MUSIC_SHA256,
    }
    (P / "live-timing.json").write_text(json.dumps(timing, indent=2))
    (P / "Captions.srt").write_text(
        "\n\n".join(f"{j + 1}\n{stamp(a)} --> {stamp(b)}\n{line}" for j, ((a, b), line) in enumerate(zip(speech, lines))) + "\n"
    )
    print("AUDIO_READY", round(now, 3), "voice_to_music_dB", round(ratio, 2), flush=True)


if __name__ == "__main__":
    main()
