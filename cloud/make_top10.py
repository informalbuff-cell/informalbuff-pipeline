#!/usr/bin/env python3
"""Daily Top-10 vertical news roundup, cloud-only, using the free news API."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from make_reel import (
    CSS, FPS, H, W, VOICE, chunk, detail, download_clip, fetch_candidates,
    find_article_image, find_article_video, kw_of, sh, tts, upgrade_image,
)

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"
HIGH_SOURCES = (
    "reuters", "associated press", "ap news", "bbc", "the guardian", "al jazeera",
    "the new york times", "the washington post", "financial times", "bloomberg",
    "cnbc", "npr", "cnn", "sky news", "dw", "france 24", "the hindu",
    "indian express", "times of india", "rte", "abc news", "cbs news",
)
IMPACT = frozenset(
    "war ceasefire strike missile attack killed dead protest election president "
    "prime minister parliament court ruling ban resign resigns arrest sanction "
    "tariff inflation rate economy trade deal crash earthquake flood wildfire "
    "storm hostage nuclear border summit treaty oil chip ban law police explosion".split()
)
STOP = frozenset(
    "the a an and or of to in for on at by from with is are was were after "
    "over into as its it this that new says say said amid versus vs".split()
)
BORING_RE = re.compile(
    r"\b(mall|shoppers|shopping|retail|stores?|restaurants?|recipes?|horoscope|weather|"
    r"forecast|deals?|sales?|black friday|cyber monday|super saturday|holiday shopping|"
    r"gift guide|box office|k-drama|celebrity|red carpet|actress|actor|singer|rapper|"
    r"winter sale|holiday binge|worth your|review|steam winter sale|kat dennings|"
    r"nick & norah|reality tv|kardashian|taylor swift|dating|relationship)\b", re.I
)


def download_image(url: str, dest: Path) -> Path | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        data = urllib.request.urlopen(req, timeout=30).read(12 * 1024 * 1024)
        if len(data) < 2000:
            return None
        dest.write_bytes(data)
        return dest
    except Exception:
        return None


TOPICS = ("world", "politics", "business", "technology", "science", "health", "environment", "sports", "entertainment")


def score_story(it: dict) -> int:
    title = (it.get("title") or "").lower()
    pub = (it.get("publisher") or "").lower()
    score = 6 if any(p in pub for p in HIGH_SOURCES) else (1 if pub else 0)
    words = set(re.findall(r"[a-z]+", title))
    score += min(5, len(words & IMPACT))
    try:
        when = datetime.fromisoformat(it.get("published_at", "").replace("Z", "+00:00"))
        age_h = (datetime.now(timezone.utc) - when).total_seconds() / 3600
        if age_h <= 18:
            score += 2
        elif age_h <= 36:
            score += 1
    except Exception:
        pass
    return score


def title_tokens(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in STOP and len(w) > 2}


def too_similar(title: str, chosen: list[dict]) -> bool:
    a = title_tokens(title)
    if not a:
        return False
    for it in chosen:
        b = title_tokens(it.get("title") or "")
        if b and len(a & b) >= 4 and len(a & b) / max(1, min(len(a), len(b))) >= 0.55:
            return True
    return False


def select_top10() -> list[dict]:
    pool, seen = [], set()
    for topic in TOPICS:
        items = []
        for off in (0, 10):
            try:
                items += fetch_candidates(topic, use_topic=True, offset=off)
            except Exception as e:
                print("topic failed", topic, off, str(e)[:120])
            time.sleep(1.25)
        for it in items:
            if it["uuid"] in seen:
                continue
            seen.add(it["uuid"])
            title_l = (it.get("title") or "").strip()
            if len(title_l.split()) < 4 or BORING_RE.search(title_l):
                continue
            if "project tracking" in title_l.lower() or "procurement" in title_l.lower():
                continue
            pool.append(it)
        time.sleep(1.25)
    pool.sort(key=score_story, reverse=True)
    chosen = []
    by_topic = defaultdict(int)
    by_pub = defaultdict(int)
    for it in pool:
        if len(chosen) >= 10:
            break
        topic = it.get("topic") or "world"
        pub = (it.get("publisher") or "unknown").strip().lower()
        if by_topic[topic] >= 2 or by_pub[pub] >= 2 or too_similar(it.get("title") or "", chosen):
            continue
        chosen.append(it)
        by_topic[topic] += 1
        by_pub[pub] += 1
    for it in pool:
        if len(chosen) >= 10:
            break
        if it not in chosen and not too_similar(it.get("title") or "", chosen):
            chosen.append(it)
    return chosen[:10]


def story_line(story: dict) -> str:
    title = (story.get("title") or "").strip().rstrip(".")
    inc = (story.get("incipit") or "").strip()
    first = re.split(r"(?<=[.!?])\s+", inc)[0] if inc else ""
    extra = " ".join(first.split()[:10])
    text = title + "." + (" " + extra if extra else "")
    return " ".join(text.split()[:28])


def make_html(beats: list[dict], durs: list[float], out: Path, date_label: str) -> float:
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d + 0.4
    total = t
    blocks = [
        f'<div class="bug" data-start="0" data-duration="{total:.2f}">BUFF · DAILY TOP 10</div>',
        '<div class="rail"><i id="rl"></i></div>',
    ]
    for i, b in enumerate(beats):
        a, z = starts[i], starts[i] + durs[i] + 0.4
        clip = b.get("clip")
        if clip:
            blocks.append(
                f'<video id="clip{i}" class="fg clip" src="assets/{clip.name}" '
                f'data-start="{a:.2f}" data-duration="{z-a:.2f}" data-media-start="0" '
                'muted playsinline preload="auto"></video>'
            )
            blocks.append(f'<div class="scrim clip" data-start="{a:.2f}" data-duration="{z-a:.2f}"></div>')
            blocks.append(f'<div class="vig clip" data-start="{a:.2f}" data-duration="{z-a:.2f}"></div>')
        else:
            img = b.get("image")
            imgsrc = f"assets/{img.name}" if img else "assets/oldpaper.jpg"
            blocks.append(
                f'<div class="shot" data-start="{a:.2f}" data-duration="{z-a:.2f}">'
                f'<img class="bg" src="{imgsrc}" alt=""><img class="fg" src="{imgsrc}" alt="">'
                '<div class="scrim"></div><div class="vig"></div><div class="grain"></div></div>'
            )
        blocks.append(f'<div class="count" data-start="{a:.2f}" data-duration="{z-a:.2f}">{i+1:02d} / 10</div>')
        blocks.append(f'<div class="label" data-start="{a:.2f}" data-duration="{z-a:.2f}">{b["label"]}</div>')
        words = b["text"].split()
        kwset = {k.lower().strip(".,;:") for k in b.get("kw", [])}
        cursor = a + 0.05
        total_w = max(1, len(words))
        for ch in chunk(words, 6):
            wc = len(ch)
            cdur = (durs[i] + 0.3) * wc / total_w
            html_text = " ".join(
                f'<span class="{"kw" if w.lower().strip(".,;:") in kwset else "w"}">{w}</span>' for w in ch
            )
            blocks.append(f'<div class="cap" data-start="{cursor:.2f}" data-duration="{max(0.45, cdur):.2f}">{html_text}</div>')
            cursor += cdur
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width={W}, height={H}">
<style>{CSS}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total:.2f}" data-width="{W}" data-height="{H}" data-fps="{FPS}">
{chr(10).join(blocks)}
<svg width="0" height="0" style="position:absolute"><defs></defs></svg>
</div>
<script>
(()=>{{const rail=document.getElementById('rl');if(rail){{rail.style.width='100%';}}}})();
</script></body></html>'''
    out.write_text(html)
    return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    args = ap.parse_args()
    out = Path(args.out)
    proj = out / "proj"
    (proj / "assets").mkdir(parents=True, exist_ok=True)
    for asset_name in ("concrete.jpg", "oldpaper.jpg", "paper_hp_mult.png"):
        src = Path(__file__).resolve().parent / "fern" / "assets" / asset_name
        if src.exists():
            shutil.copy2(src, proj / "assets" / asset_name)

    chosen = select_top10()
    if len(chosen) < 3:
        raise SystemExit("not enough stories for top 10")
    stories: list[dict] = []
    for i, it in enumerate(chosen, 1):
        try:
            det = detail(it["uuid"])
        except Exception as e:
            print("detail failed", it.get("title", "")[:60], str(e)[:80])
            det = {}
        copy: dict = dict(it)
        copy["incipit"] = (det.get("incipit") or "").strip()
        copy["image"] = det.get("thumbnail")
        copy["url"] = det.get("original_url") or ""
        stories.append(copy)
        time.sleep(1.25)

    beats: list[dict] = []
    for i, st in enumerate(stories, 1):
        pub = (st.get("publisher") or "Source").replace("The ", "").strip()
        pub = " ".join(pub.split()[:2]).upper()[:14]
        beats.append({
            "id": i, "text": story_line(st), "kw": kw_of(story_line(st), 2),
            "label": f"TOP {i:02d} · {pub}", "image": None, "clip": None,
            "story": st,
        })
    durs = tts(beats, out / "tts", rate="+2%")
    if sum(durs) + 0.4 * len(beats) >= 117:
        print("top10 duration estimate too long; retrying faster voice")
        durs = tts(beats, out / "tts", rate="+7%")

    for i, b in enumerate(beats, 1):
        st = b["story"]
        image_url = st.get("image") or ""
        if st.get("url"):
            hi = find_article_image(st["url"])
            if hi:
                image_url = hi
        if image_url:
            raw = proj / "assets" / f"story_{i:02d}.src"
            pth = proj / "assets" / f"story_{i:02d}.jpg"
            if download_image(image_url, raw) and upgrade_image(raw, pth):
                b["image"] = pth
            raw.unlink(missing_ok=True)

    clips_used = 0
    for i, b in enumerate(beats):
        st = b["story"]
        if clips_used >= 2 or not st.get("url"):
            continue
        video = find_article_video(st["url"])
        if not video:
            continue
        pth = proj / "assets" / f"clip_{i+1:02d}.mp4"
        if download_clip(video["url"], st["url"], pth, seconds=10):
            b["clip"] = pth
            clips_used += 1
            print("top10 clip:", st.get("publisher"), "->", i + 1)

    date_label = datetime.now(timezone.utc).strftime("%d %b %Y").upper()
    total = make_html(beats, durs, proj / "index.html", date_label)
    (proj / "hyperframes.json").write_text(json.dumps({
        "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
        "paths": {"assets": "assets"},
    }))

    segs = []
    for i, d in enumerate(durs):
        wav = out / f"tts/{i:02d}.wav"
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(out / f"tts/{i+1:02d}.mp3"), "-af",
            f"apad=whole_dur={d+0.4}", "-t", f"{d+0.4}", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)])
        segs.append(wav)
    lst = out / "list.txt"
    lst.write_text("\n".join(f"file '{p.resolve()}'" for p in segs))
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out / "vo.wav")])
    music = Path("reel/public/music/library/love.m4a")
    silent = out / "silent.mp4"
    r = sh(["npx", "--yes", "hyperframes@0.10.36", "render", str(proj), "-o", str(silent),
            "--fps", str(FPS), "-q", "delivery"])
    print(r.stdout[-500:])
    if not silent.exists() or silent.stat().st_size < 10000:
        raise SystemExit("render failed")
    final = out / "reel.mp4"
    if music.exists():
        flt = (f"[0:a]volume=1.0[v];[1:a]volume=0.10,afade=t=in:st=0:d=0.8,afade=t=out:st={max(0,total-1.2):.2f}:d=1.2[m];"
               "[v][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[a]")
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(out / "vo.wav"), "-stream_loop", "-1", "-i", str(music),
            "-i", str(silent), "-filter_complex", flt, "-map", "2:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", str(final)])
    else:
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(out / "vo.wav"),
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
            "-shortest", str(final)])
    q = out / "reel_quality.mp4"
    qr = sh(["ffmpeg", "-y", "-v", "error", "-i", str(final), "-c:v", "libx264", "-preset", "medium",
             "-crf", "18", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p",
             "-profile:v", "high", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
             "-movflags", "+faststart", str(q)])
    if qr.returncode == 0 and q.exists() and q.stat().st_size > 10000:
        q.replace(final)
    meta = {
        "kind": "top10", "total": total, "clips_used": sum(1 for b in beats if b.get("clip")),
        "stories": [{"rank": i + 1, "title": b["story"]["title"], "publisher": b["story"].get("publisher") or "",
                     "url": b["story"].get("url") or "", "clip": bool(b.get("clip"))} for i, b in enumerate(beats)],
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    print("wrote", final, final.stat().st_size, "bytes", "total", round(total, 2), "s", "clips", meta["clips_used"])


if __name__ == "__main__":
    main()
