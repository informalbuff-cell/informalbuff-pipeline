#!/usr/bin/env python3
"""Cloud reel generator — runs on a GitHub Actions runner, no GPU, no local repo.

Flow: pick a story (or use --topic) -> write beats -> Edge TTS -> HyperFrames HTML
-> render -> mux -> out/reel.mp4. The workflow uploads the file as a 2-day artifact
and sends it to Telegram for manual upload.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

W, H, FPS = 1080, 1920, 24
GOLD = "#F5C518"
VOICE = "en-GB-RyanNeural"


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def fetch_story(topic: str | None) -> dict:
    key = os.environ.get("FREENEWSAPI_KEY", "")
    if not key:
        raise SystemExit("FREENEWSAPI_KEY missing")
    q = {"language": "en", "offset": 0}
    if topic:
        q["in_title"] = topic
    url = "https://api.freenewsapi.io/v1/news?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "X-Api-Key": key})
    data = json.load(urllib.request.urlopen(req, timeout=45)).get("data", [])
    for it in data:
        if it.get("title"):
            return {"uuid": it["uuid"], "title": it["title"], "publisher": (it.get("publisher") or {}).get("name") if isinstance(it.get("publisher"), dict) else it.get("publisher"),
                    "incipit": (it.get("incipit") or "").strip(), "image": it.get("image")}
    raise SystemExit("no story found")


def detail(uuid: str) -> dict:
    key = os.environ.get("FREENEWSAPI_KEY", "")
    url = "https://api.freenewsapi.io/v1/details?" + urllib.parse.urlencode({"uuid": uuid})
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "X-Api-Key": key})
    return json.load(urllib.request.urlopen(req, timeout=45)).get("data", {})


def beats_from(story: dict) -> list[dict]:
    title = story["title"].strip()
    summary = re.sub(r"\s+", " ", story.get("incipit") or "").strip()
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", summary) if len(s.strip().split()) > 5]
    s1 = sents[0] if sents else summary or title
    s2 = sents[1] if len(sents) > 1 else ""
    words = re.findall(r"\b\d[\d,.]*\s?(?:%|percent|million|billion|crore|lakh|tonnes?|people)?\b", summary + " " + title)
    fig = next((w for w in words if any(c.isdigit() for c in w)), None)
    out = [
        {"text": f"{title}.", "kw": title.split()[:2]},
        {"text": s1, "kw": (s1.split()[:2] if s1 else [])},
    ]
    if s2:
        out.append({"text": s2, "kw": s2.split()[:2]})
    out.append({"text": "Here is why it matters, in one line.", "kw": ["why"]})
    if fig:
        out.append({"text": f"The number to remember is {fig}.", "kw": [fig]})
    out.append({"text": "Follow for the next one.", "kw": ["Follow"]})
    return [{"id": i + 1, "text": b["text"], "kw": b["kw"]} for i, b in enumerate(out)]


def tts(beats: list[dict], outdir: Path) -> list[float]:
    import asyncio, edge_tts
    outdir.mkdir(parents=True, exist_ok=True)

    async def one(b):
        p = outdir / f"{b['id']:02d}.mp3"
        await edge_tts.Communicate(b["text"], VOICE, rate="+8%").save(str(p))

    async def main():
        await asyncio.gather(*[one(b) for b in beats])

    asyncio.run(main())
    durs = []
    for b in beats:
        p = outdir / f"{b['id']:02d}.mp3"
        d = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).stdout.strip())
        durs.append(d)
    return durs


CSS = """*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1920px;overflow:hidden;background:#080809}
#root{position:relative;width:1080px;height:1920px;overflow:hidden;background:#080809;font-family:Arial,Helvetica,sans-serif}
.shot{position:absolute;inset:0;overflow:hidden}
.bg{position:absolute;inset:-6%;width:112%;height:112%;object-fit:cover;filter:blur(26px) brightness(.45)}
.fg{position:absolute;left:0;right:0;top:50%;transform:translateY(-50%);width:100%;max-height:86%;object-fit:contain}
.scrim{position:absolute;inset:0;background:linear-gradient(180deg,rgba(6,7,8,.6) 0%,rgba(6,7,8,.1) 35%,rgba(6,7,8,.88) 100%)}
.bug{position:absolute;left:6%;top:4%;background:#F5C518;color:#0b0b0b;font-weight:900;font-size:30px;letter-spacing:.1em;padding:12px 18px}
.cap{position:absolute;left:6%;right:6%;bottom:22%;text-align:center;font-weight:900;font-size:82px;line-height:1.07;color:#fff;text-shadow:0 4px 18px rgba(0,0,0,.85)}
.cap .kw{color:#0b0b0b;background:#F5C518;padding:0 .1em}
"""


def write_html(beats: list[dict], durs: list[float], img: Path | None, out: Path) -> float:
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d + 0.35
    total = t
    blocks = [f'<div class="bug" data-start="0" data-duration="{total:.2f}">BUFF · DAILY NEWS</div>']
    for i, b in enumerate(beats):
        a, z = starts[i], starts[i] + durs[i] + 0.35
        imgsrc = f"assets/{img.name}" if img else ""
        kw = {k.lower().strip(".,;:") for k in b.get("kw", [])}
        html_text = " ".join(
            f'<span class="{"kw" if w.lower().strip(".,;:") in kw else "w"}">{w}</span>' for w in b["text"].split())
        blocks.append(
            f'<div class="shot" data-start="{a:.2f}" data-duration="{z-a:.2f}">'
            f'<img class="bg" src="{imgsrc}" alt=""><img class="fg" src="{imgsrc}" alt="">'
            f'<div class="scrim"></div></div>')
        blocks.append(f'<div class="cap" data-start="{a+0.05:.2f}" data-duration="{max(0.4, z-a-0.1):.2f}">{html_text}</div>')
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total:.2f}" data-width="{W}" data-height="{H}" data-fps="{FPS}">
{chr(10).join(blocks)}
</div></body></html>"""
    out.write_text(html)
    return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default=os.environ.get("REEL_TOPIC", ""))
    ap.add_argument("--out", default="out")
    args = ap.parse_args()

    out = Path(args.out)
    proj = out / "proj"
    (proj / "assets").mkdir(parents=True, exist_ok=True)
    story = fetch_story(args.topic or None)
    det = detail(story["uuid"])
    story["incipit"] = story.get("incipit") or det.get("incipit") or ""
    story["image"] = story.get("image") or det.get("thumbnail")
    beats = beats_from(story)
    durs = tts(beats, out / "tts")
    img = None
    if story.get("image"):
        try:
            p = proj / "assets" / "lead.jpg"
            req = urllib.request.Request(story["image"], headers={"User-Agent": "Mozilla/5.0"})
            p.write_bytes(urllib.request.urlopen(req, timeout=45).read())
            img = p
        except Exception as e:
            print("image fetch failed:", e, file=sys.stderr)
    total = write_html(beats, durs, img, proj / "index.html")
    (proj / "hyperframes.json").write_text(json.dumps({
        "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json", "paths": {"assets": "assets"}}))
    # audio: concat beat mp3s padded with gaps
    segs = []
    for i, d in enumerate(durs):
        wav = out / f"tts/{i:02d}.wav"
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(out / f"tts/{i+1:02d}.mp3"), "-af",
            f"apad=whole_dur={d+0.35}", "-t", f"{d+0.35}", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)])
        segs.append(wav)
    lst = out / "list.txt"
    lst.write_text("\n".join(f"file '{(p.resolve())}'" for p in segs))
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out / "vo.wav")])
    # render
    silent = out / "silent.mp4"
    r = sh(["npx", "--yes", "hyperframes@0.10.36", "render", str(proj), "-o", str(silent), "--fps", "24", "-q", "delivery"])
    print(r.stdout[-400:]); print(r.stderr[-400:], file=sys.stderr)
    if not silent.exists() or silent.stat().st_size < 10000:
        raise SystemExit("render failed")
    final = out / "reel.mp4"
    sh(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(out / "vo.wav"), "-map", "0:v", "-map", "1:a",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", str(final)])
    print("wrote", final, final.stat().st_size, "bytes", "total", round(total, 2), "s")
    (out / "meta.json").write_text(json.dumps({"title": story["title"], "uuid": story["uuid"], "total": total}, indent=2))


if __name__ == "__main__":
    main()
