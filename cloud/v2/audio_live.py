#!/usr/bin/env python3
"""Live-news Kokoro af_heart narration + original score + captions."""
from __future__ import annotations

import json
import math
import pathlib

import numpy as np

import voice_runtime as vr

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

    # Original clean tonal score, 112 BPM: warm sub-bass, soft pulse,
    # left/right mallet and gentle chord movement. No sampled or copyrighted music.
    music = np.zeros((N, 2), np.float64)
    beat = 60 / 112
    chords = [[38, 57, 62, 65, 69], [34, 53, 58, 62, 65], [41, 57, 60, 65, 69], [36, 55, 60, 64, 67]]

    def hz(m):
        return 440 * 2 ** ((m - 69) / 12)

    def add(pos, length, kind, note, amp, pan=0):
        a = round(pos * SR)
        count = min(round(length * SR), N - a)
        if a < 0 or count <= 0:
            return
        z = np.arange(count) / SR
        f = hz(note)
        taper = np.clip((length - z) / 0.15, 0, 1)
        if kind == "pad":
            sig = (np.sin(2 * np.pi * f * z) + 0.28 * np.sin(2 * np.pi * f * 1.002 * z + 0.4) + 0.19 * np.sin(2 * np.pi * 2 * f * z)) * (1 - np.exp(-z * 7)) * taper
        elif kind == "pluck":
            sig = (np.sin(2 * np.pi * f * z) + 0.20 * np.sin(2 * np.pi * 2 * f * z) * np.exp(-z * 4) + 0.08 * np.sin(2 * np.pi * 3 * f * z)) * (1 - np.exp(-z * 90)) * np.exp(-z * 4.8) * taper
        elif kind == "bass":
            sig = (np.sin(2 * np.pi * f * z) + 0.14 * np.sin(2 * np.pi * 2 * f * z)) * (1 - np.exp(-z * 36)) * np.exp(-z * 2.6) * taper
        elif kind == "kick":
            sig = np.sin(2 * np.pi * (48 * z + 30 * (1 - np.exp(-z * 28)) / 28)) * np.exp(-z * 14) * (1 - np.exp(-z * 160)) * taper
        else:
            sig = (np.sin(2 * np.pi * f * z) + 0.25 * np.sin(2 * np.pi * 1.5 * f * z)) * np.exp(-z * 12) * (1 - np.exp(-z * 130)) * taper
        music[a:a + count, 0] += sig * amp * (1 - pan * 0.33)
        music[a:a + count, 1] += sig * amp * (1 + pan * 0.33)

    for bar in range(math.ceil(now / (beat * 4))):
        st = bar * beat * 4
        c = chords[bar % 4]
        for j, n in enumerate(c[1:]):
            add(st, beat * 4 + 0.3, "pad", n, 0.022, (-1) ** j * 0.7)
        for j in range(4):
            add(st + j * beat, beat * 0.88, "bass", c[0], 0.07)
            add(st + j * beat, 0.24, "kick", 33, 0.07 if j % 2 == 0 else 0.045)
            if j % 2 == 1:
                add(st + j * beat, 0.18, "tom", 49, 0.022, 0.25)
        for j, ix in enumerate([1, 2, 3, 2, 4, 3, 2, 3]):
            add(st + j * beat / 2, beat * 1.2, "pluck", c[ix] + 12, 0.035, (-1) ** j * 0.65)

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
        "music": "Original clean tonal score, 112 BPM; no sampled/copyrighted music",
    }
    (P / "live-timing.json").write_text(json.dumps(timing, indent=2))
    (P / "Captions.srt").write_text(
        "\n\n".join(f"{j + 1}\n{stamp(a)} --> {stamp(b)}\n{line}" for j, ((a, b), line) in enumerate(zip(speech, lines))) + "\n"
    )
    print("AUDIO_READY", round(now, 3), "voice_to_music_dB", round(ratio, 2), flush=True)


if __name__ == "__main__":
    main()
