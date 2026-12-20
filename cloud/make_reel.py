#!/usr/bin/env python3
"""Cloud reel generator v2 — locked news-account style, runs on GitHub Actions.

Upgrades over v1:
  * 6-beat script shape (hook / context / detail / why / source card / CTA)
  * captions chunked to <=6 words with one yellow keyword block per chunk
  * counter, yellow bug, bottom progress rail, vignette + grain
  * source card (white, date + claim) between detail and why
  * music bed from the repo's rotation track, voice mastered to -16 LUFS
  * 30 fps, uncropped images on a blurred backdrop
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

W, H, FPS = 1080, 1920, 30
VOICE = os.environ.get("REEL_VOICE", "en-US-AndrewNeural")


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


SPORT_RE = re.compile(
    r"\b(football|soccer|nfl|nba|mlb|nhl|cricket|ipl|t20|odi|tennis|golf|boxing|ufc|f1|formula\s*1|"
    r"premier\s+league|la\s+liga|serie\s+a|bundesliga|champions\s+league|world\s+cup|"
    r"depth\s+chart|touchdown|playoff|playoffs|wicket|innings|grand\s+prix|knockout|semi-?final|"
    r"vs\.?|defeats|beats|scoreline|hat-?trick|transfer\s+window|draft\s+pick|olympic|olympics)\b",
    re.I,
)


SPORT_PUBLISHERS = (
    "sports illustrated", "espn", "bleacher report", "the athletic", "yahoo sports",
    "sky sports", "bbc sport", "goal.com", "90min", "marca", "as.com", "nfl", "nba", "mlb",
)

def fetch_candidates(topic: str | None, use_topic: bool = False, offset: int = 0) -> list[dict]:
    key = os.environ.get("FREENEWSAPI_KEY", "")
    if not key:
        raise SystemExit("FREENEWSAPI_KEY missing")
    q = {"language": "en", "offset": offset}
    if topic and use_topic:
        q["topic"] = topic
    elif topic:
        q["in_title"] = topic
    else:
        q["topic"] = "world"
    url = "https://api.freenewsapi.io/v1/news?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "X-Api-Key": key})
    data = []
    for attempt in range(3):
        try:
            data = json.load(urllib.request.urlopen(req, timeout=45)).get("data", [])
            break
        except urllib.error.HTTPError as e:
            print(f"news API HTTP {e.code} (attempt {attempt+1}/3)")
            if e.code == 429 and attempt < 2:
                time.sleep(8 * (attempt + 1))
                continue
            raise SystemExit(f"news API unavailable: HTTP {e.code}")
    out = []
    for it in data:
        title = (it.get("title") or "").strip()
        if not title:
            continue
        pub = it.get("publisher")
        pub_name = (pub.get("name") if isinstance(pub, dict) else pub) or ""
        if not topic and (SPORT_RE.search(title) or any(x in pub_name.lower() for x in SPORT_PUBLISHERS)):
            continue
        out.append({"uuid": it["uuid"], "title": title, "publisher": pub_name,
                    "published_at": it.get("published_at") or "", "topic": topic if use_topic else ""})
    if not out:
        raise SystemExit("no story found")
    return out


def fetch_story(topic: str | None) -> dict:
    return fetch_candidates(topic)[0]


def detail(uuid: str) -> dict:
    key = os.environ.get("FREENEWSAPI_KEY", "")
    url = "https://api.freenewsapi.io/v1/details?" + urllib.parse.urlencode({"uuid": uuid})
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "X-Api-Key": key})
    for attempt in range(3):
        try:
            return json.load(urllib.request.urlopen(req, timeout=45)).get("data", {})
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                time.sleep(8 * (attempt + 1))
                continue
            raise
    return {}


UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"


def fetch_page(url: str, referer: str = "") -> str:
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace")


def brightcove_mp4(embed_url: str, page_url: str) -> dict | None:
    m = re.search(r"players\.brightcove\.net/(\d+)/([^/?#\"']+?)/index\.html", embed_url)
    v = re.search(r"[?&]videoId=(\d+)", embed_url)
    if not (m and v):
        return None
    account, player, vid = m.group(1), m.group(2), v.group(1)
    embed = f"https://players.brightcove.net/{account}/{player}/index.html?videoId={vid}"
    try:
        player_html = fetch_page(embed, page_url)
    except Exception:
        return None
    pk = re.search(r"BCpk[A-Za-z0-9._-]+", player_html)
    if not pk:
        return None
    req = urllib.request.Request(
        f"https://edge.api.brightcove.com/playback/v1/accounts/{account}/videos/{vid}",
        headers={"User-Agent": UA, "Accept": "application/json;pk=" + pk.group(0),
                 "Origin": "https://" + urllib.parse.urlparse(page_url).netloc},
    )
    try:
        data = json.load(urllib.request.urlopen(req, timeout=25))
    except Exception:
        return None
    sources = [s for s in data.get("sources", [])
               if s.get("container") == "MP4" and str(s.get("src", "")).startswith("https://")]
    if not sources:
        return None
    src = max(sources, key=lambda s: int(s.get("height") or 0))
    return {"url": src["src"], "provider": "brightcove", "name": data.get("name") or ""}


def find_article_video(page_url: str) -> dict | None:
    if not page_url:
        return None
    try:
        raw = fetch_page(page_url)
    except Exception:
        return None
    candidates = []
    patterns = [
        r'<meta[^>]+(?:property|name)=["\']og:video(?::url|:secure_url)?["\'][^>]+content=["\']([^"\']+)',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:video',
        r'"contentUrl"\s*:\s*"([^"]+)"',
        r'"embedUrl"\s*:\s*"([^"]+)"',
        r'<video[^>]+src=["\']([^"\']+)',
        r'<source[^>]+src=["\']([^"\']+)',
        r'https?://[^"\'\s<>]+/players\.brightcove\.net/[^"\'\s<>]+',
        r'https?://[^"\'\s<>]+youtube(?:-nocookie)?\.com/embed/[^"\'\s<>]+',
        r'https?://[^"\'\s<>]+\.(?:mp4|webm)(?:\?[^"\'\s<>]*)?',
    ]
    for pat in patterns:
        for u in re.findall(pat, raw, re.I):
            u = html_lib.unescape(u).replace("\\/", "/").replace("&amp;", "&").strip()
            if u.startswith("//"):
                u = "https:" + u
            elif u.startswith("/"):
                u = urllib.parse.urljoin(page_url, u)
            if u and u not in candidates:
                candidates.append(u)
    for u in candidates:
        if "players.brightcove.net" in u:
            r = brightcove_mp4(u, page_url)
            if r:
                return r
        if "youtube" in u or "youtu.be" in u:
            continue
        if ".mp4" in u.lower() or ".webm" in u.lower():
            return {"url": u, "provider": "direct", "name": ""}
    return None


def find_article_image(page_url: str) -> str:
    if not page_url:
        return ""
    try:
        raw = fetch_page(page_url)
    except Exception:
        return ""
    for pat in (
        r'<meta[^>]+(?:property|name)=["\']og:image(?::url|:secure_url)?["\'][^>]+content=["\']([^"\']+)',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image',
        r'<meta[^>]+(?:property|name)=["\']twitter:image[^>]+content=["\']([^"\']+)',
        r'"image"\s*:\s*\{[^}]*?"url"\s*:\s*"([^"]+)"',
    ):
        m = re.search(pat, raw, re.I)
        if m:
            u = html_lib.unescape(m.group(1)).replace("\\/", "/")
            if u.startswith("//"):
                u = "https:" + u
            elif u.startswith("/"):
                u = urllib.parse.urljoin(page_url, u)
            return u
    return ""


def upgrade_image(src: Path, dest: Path) -> bool:
    r = sh(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf",
            "scale=1920:-2:flags=lanczos,unsharp=5:5:0.8:3:3:0.4,eq=contrast=1.06:saturation=1.12:brightness=0.01",
            "-frames:v", "1", "-q:v", "2", str(dest)])
    if r.returncode == 0 and dest.exists() and dest.stat().st_size > 2000:
        return True
    try:
        shutil.copy2(src, dest)
        return True
    except Exception:
        return False


def download_clip(video_url: str, page_url: str, dest: Path, seconds: float = 5) -> bool:
    try:
        req = urllib.request.Request(video_url, headers={"User-Agent": UA, "Referer": page_url})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = b""
            while len(data) < 30 * 1024 * 1024:
                chunk = r.read(1024 * 1024)
                if not chunk:
                    break
                data += chunk
        if len(data) < 15000:
            return False
        src = dest.with_suffix(".source")
        src.write_bytes(data)
        r = sh(["ffmpeg", "-y", "-v", "error", "-ss", "0.15", "-i", str(src), "-t", str(seconds), "-an",
                "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=contrast=1.06:saturation=1.12:brightness=0.01,unsharp=5:5:0.6:3:3:0.3",
                "-r", "30", "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                "-pix_fmt", "yuv420p", str(dest)])
        src.unlink(missing_ok=True)
        return r.returncode == 0 and dest.exists() and dest.stat().st_size > 20000
    except Exception as e:
        print("clip download/resize failed:", str(e)[:140])
        return False


def select_story(topic: str | None) -> tuple[dict, dict | None]:
    candidates = fetch_candidates(topic)
    first = None
    for idx, cand in enumerate(candidates[:4]):
        try:
            det = detail(cand["uuid"])
        except Exception as e:
            print("detail failed:", str(e)[:120])
            det = {}
        story = dict(cand)
        story["incipit"] = (det.get("incipit") or "").strip()
        story["image"] = det.get("thumbnail")
        story["url"] = det.get("original_url") or ""
        video = find_article_video(story["url"]) if story["url"] else None
        if first is None:
            first = (story, video)
        if video:
            print("video story selected:", story.get("publisher"), story["title"][:90])
            return story, video
        if idx < min(len(candidates), 4) - 1:
            time.sleep(1.0)
    if first:
        return first
    raise SystemExit("no story found")


def kw_of(text: str, limit: int = 2) -> list[str]:
    stop = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "as", "at", "by", "with", "is", "are",
            "was", "were", "has", "have", "from", "that", "this", "its", "it", "be", "will", "after", "over"}
    words = [w for w in re.findall(r"[A-Za-z₹$][A-Za-z0-9'’\-]*|\d[\d,.]*%?", text) if w.lower() not in stop]
    ranked = sorted(enumerate(words), key=lambda p: (-len(p[1]), p[0]))
    return [w for _, w in ranked[:limit]]


def build_beats(story: dict) -> list[dict]:
    title = re.sub(r"\s+", " ", story["title"]).strip()
    summary = re.sub(r"\s+", " ", story.get("incipit") or "").strip()
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", summary) if len(s.strip().split()) > 5]
    s1 = sents[0] if sents else (summary or title)
    s2 = sents[1] if len(sents) > 1 else ""
    s3 = sents[2] if len(sents) > 2 else ""
    s4 = sents[3] if len(sents) > 3 else ""
    figs = re.findall(r"(?:₹|\$)?\d[\d,.]*\s?(?:%|percent|million|billion|crore|lakh|tonnes?|people)?", summary + " " + title)
    fig = next((f.strip() for f in figs if any(c.isdigit() for c in f) and len(f) > 1), None)
    title_words = title.split()
    hair = " ".join(title_words[:14]) + ("…" if len(title_words) > 14 else "")
    beats = [
        {"kind": "cap", "text": hair, "kw": kw_of(hair, 2), "label": "HOOK"},
        {"kind": "cap", "text": s1, "kw": kw_of(s1, 2), "label": "WHAT HAPPENED"},
    ]
    if s2:
        beats.append({"kind": "cap", "text": s2, "kw": kw_of(s2, 2), "label": "THE DETAIL"})
    claim = s3 or s2 or s1
    beats.append({"kind": "card", "text": claim if len(claim.split()) <= 22 else " ".join(claim.split()[:22]) + "…",
                  "kw": [fig] if fig else kw_of(claim, 1), "label": "SOURCE"})
    why = " ".join(s4.split()[:18]) if s4 else (
        f"If {fig} is right, the next move changes for everyone watching." if fig else "Here is why it matters."
    )
    beats.append({"kind": "cap", "text": why, "kw": [fig] if fig else kw_of(why, 1), "label": "WHY IT MATTERS"})
    beats.append({"kind": "cap", "text": "Follow BUFF Daily News for the next one.", "kw": ["Follow"], "label": "NEXT"})
    for i, b in enumerate(beats, 1):
        b["id"] = i
    return beats


def tts(beats: list[dict], outdir: Path, rate: str = "-3%") -> list[float]:
    import asyncio, edge_tts
    outdir.mkdir(parents=True, exist_ok=True)

    async def one(b):
        p = outdir / f"{b['id']:02d}.mp3"
        await edge_tts.Communicate(b["text"], VOICE, rate=rate, pitch="-2Hz").save(str(p))

    async def main():
        await asyncio.gather(*[one(b) for b in beats])

    asyncio.run(main())
    durs = []
    for b in beats:
        p = outdir / f"{b['id']:02d}.mp3"
        d = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).stdout.strip())
        durs.append(d)
    return durs


CSS = """@import url('https://fonts.googleapis.com/css2?family=Archivo:wght@800;900&family=IBM+Plex+Mono:wght@500&family=Playfair+Display:wght@700&family=Special+Elite&display=block');
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1920px;overflow:hidden;background:#080809}
#root{position:relative;width:1080px;height:1920px;overflow:hidden;background:#080809;font-family:'Archivo',Helvetica,Arial,sans-serif}
.shot{position:absolute;inset:0;overflow:hidden}
.bg{position:absolute;inset:-6%;width:112%;height:112%;object-fit:cover;filter:blur(26px) brightness(.42) saturate(.9)}
.fg{position:absolute;left:0;right:0;top:50%;transform:translateY(-50%);width:100%;max-height:84%;object-fit:contain}
.scrim{position:absolute;inset:0;background:linear-gradient(180deg,rgba(6,7,8,.55) 0%,rgba(6,7,8,.08) 36%,rgba(6,7,8,.7) 62%,rgba(6,7,8,.92) 100%)}
.vig{position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,transparent 45%,rgba(0,0,0,.5) 100%);pointer-events:none}
.grain{position:absolute;inset:0;opacity:.09;background-image:radial-gradient(rgba(255,255,255,.5) 1px,transparent 1px);background-size:3px 3px;pointer-events:none}
.bug{position:absolute;left:6%;top:4.2%;background:#F5C518;color:#0b0b0b;font-weight:900;font-size:28px;letter-spacing:.1em;padding:12px 18px;z-index:20}
.count{position:absolute;left:6.4%;top:9.2%;font-family:'IBM Plex Mono',monospace;font-size:30px;letter-spacing:.18em;color:rgba(255,255,255,.8);text-shadow:0 2px 8px rgba(0,0,0,.8);z-index:20}
.rail{position:absolute;left:6%;right:6%;bottom:4%;height:5px;background:rgba(255,255,255,.18);z-index:30}
.rail i{position:absolute;left:0;top:0;height:5px;background:linear-gradient(90deg,#F5C518,#fff);border-radius:3px;width:0}
.cap{position:absolute;left:6%;right:6%;bottom:22%;text-align:center;font-weight:900;font-size:84px;line-height:1.07;color:#fff;letter-spacing:-.01em;text-shadow:0 4px 18px rgba(0,0,0,.85),0 2px 4px rgba(0,0,0,.9);z-index:10}
.cap .kw{color:#0b0b0b;background:#F5C518;padding:0 .1em;-webkit-box-decoration-break:clone;box-decoration-break:clone}
.card{position:absolute;left:7%;right:7%;top:28%;background:#f4f2ec;border-radius:22px;padding:52px 46px;box-shadow:0 30px 70px rgba(0,0,0,.55);z-index:12}
.card .src{font-family:'IBM Plex Mono',monospace;font-size:26px;letter-spacing:.16em;color:#5a5751;margin-bottom:22px}
.card .hl{font-family:'Playfair Display',Georgia,serif;font-weight:700;font-size:52px;line-height:1.14;color:#121314}
.card .fig{margin-top:26px;font-family:'IBM Plex Mono',monospace;font-size:30px;color:#b3121b}
.label{position:absolute;left:6.4%;top:13.5%;font-family:'IBM Plex Mono',monospace;font-size:22px;letter-spacing:.2em;color:#F5C518;z-index:20}
/* Fern-style free layer: concrete/old-paper textures, framed evidence photo, typewriter labels. */
#root{background:#080809 url("assets/concrete.jpg") center/cover no-repeat}
.shot{z-index:2}
.bg{display:none}
.scrim{background:linear-gradient(180deg,rgba(5,6,7,.22) 0%,rgba(5,6,7,.02) 28%,rgba(5,6,7,.62) 58%,rgba(5,6,7,.98) 100%);z-index:5}
.vig{background:radial-gradient(ellipse at 50% 42%,transparent 38%,rgba(0,0,0,.66) 100%);z-index:6}
.grain{display:none}
.fg{left:6%;right:6%;top:13.5%;width:88%;height:50%;transform:none;object-fit:cover;background:#0d0d0d;padding:0;border:10px solid #e8dfce;box-shadow:0 26px 70px rgba(0,0,0,.78);z-index:2}
.bug{font-family:'Special Elite',Courier,monospace;box-shadow:0 10px 26px rgba(0,0,0,.5)}
.count,.label,.card .src{font-family:'Special Elite',Courier,monospace}
.label{left:auto;right:6.4%;top:9.5%;color:#f5c518;text-align:right;text-shadow:0 2px 10px rgba(0,0,0,.9)}
.cap{bottom:11%;font-size:82px;line-height:1.05}
.rail{bottom:3.2%;height:4px}
.card{top:27%;background:#f1ead9 url("assets/oldpaper.jpg") center/cover;background-blend-mode:multiply;border:1px solid rgba(53,37,24,.4);box-shadow:0 28px 80px rgba(0,0,0,.7)}
.card .hl{font-family:'Playfair Display',Georgia,serif}
"""


def chunk(words: list[str], n: int = 6) -> list[list[str]]:
    if not words:
        return []
    # Balance chunks so a 13-word line becomes 5/5/3, not 6/6/1.
    groups = (len(words) + n - 1) // n
    size = (len(words) + groups - 1) // groups
    return [words[i:i + size] for i in range(0, len(words), size)]


def write_html(beats: list[dict], durs: list[float], img: Path | None, out: Path, date_label: str, clip: Path | None = None) -> float:
    starts, t = [], 0.0
    for d in durs:
        starts.append(t)
        t += d + 0.4
    total = t
    blocks = [f'<div class="bug" data-start="0" data-duration="{total:.2f}">BUFF · DAILY NEWS</div>',
              f'<div class="rail"><i id="rl"></i></div>']
    for i, b in enumerate(beats):
        a, z = starts[i], starts[i] + durs[i] + 0.4
        imgsrc = f"assets/{img.name}" if img else "assets/oldpaper.jpg"
        if clip and i == 0:
            blocks.append(f'<video id="sourceclip" class="fg clip" src="assets/{clip.name}" data-start="{a:.2f}" data-duration="{z-a:.2f}" data-media-start="0" muted playsinline preload="auto"></video>')
            blocks.append(f'<div class="scrim clip" data-start="{a:.2f}" data-duration="{z-a:.2f}"></div>')
            blocks.append(f'<div class="vig clip" data-start="{a:.2f}" data-duration="{z-a:.2f}"></div>')
        else:
            blocks.append(f'<div class="shot" data-start="{a:.2f}" data-duration="{z-a:.2f}">'
                          f'<img class="bg" src="{imgsrc}" alt=""><img class="fg" src="{imgsrc}" alt="">'
                          f'<div class="scrim"></div><div class="vig"></div><div class="grain"></div></div>')
        blocks.append(f'<div class="count" data-start="{a:.2f}" data-duration="{z-a:.2f}">{i+1:02d} / {len(beats):02d}</div>')
        blocks.append(f'<div class="label" data-start="{a:.2f}" data-duration="{z-a:.2f}">{b["label"]}</div>')
        if b["kind"] == "card":
            kwset = {k.lower().strip(".,;:") for k in b.get("kw", [])}
            claim = b["text"]
            fig = b["kw"][0] if b.get("kw") else ""
            blocks.append(f'<div class="card" data-start="{a:.2f}" data-duration="{z-a:.2f}">'
                          f'<div class="src">SOURCE · {date_label}</div>'
                          f'<div class="hl">{claim}</div><div class="fig">{fig}</div></div>')
        else:
            words = b["text"].split()
            kwset = {k.lower().strip(".,;:") for k in b.get("kw", [])}
            chunks = chunk(words, 6)
            total_w = max(1, len(words))
            cursor = a + 0.05
            for ch in chunks:
                wc = len(ch)
                cdur = (durs[i] + 0.3) * wc / total_w
                html_text = " ".join(
                    f'<span class="{"kw" if w.lower().strip(".,;:") in kwset else "w"}">{w}</span>' for w in ch)
                blocks.append(f'<div class="cap" data-start="{cursor:.2f}" data-duration="{max(0.45, cdur):.2f}">{html_text}</div>')
                cursor += cdur
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width={W}, height={H}">
<style>{CSS}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total:.2f}" data-width="{W}" data-height="{H}" data-fps="{FPS}">
{chr(10).join(blocks)}
<svg width="0" height="0" style="position:absolute"><defs></defs></svg>
</div>
<script>
(()=>{{const rail=document.getElementById('rl');if(rail){{rail.style.width='100%';}}}})();
</script></body></html>"""
    out.write_text(html)
    return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default=os.environ.get("REEL_TOPIC", ""))
    ap.add_argument("--out", default="out")
    ap.add_argument("--fps", type=int, default=FPS)
    args = ap.parse_args()

    out = Path(args.out)
    proj = out / "proj"
    (proj / "assets").mkdir(parents=True, exist_ok=True)
    for asset_name in ("concrete.jpg", "oldpaper.jpg", "paper_hp_mult.png"):
        asset_src = Path(__file__).resolve().parent / "fern" / "assets" / asset_name
        if asset_src.exists():
            shutil.copy2(asset_src, proj / "assets" / asset_name)
    story, video = select_story(args.topic or None)
    beats = build_beats(story)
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

    clip = None
    clip_source = ""
    if video:
        clip_path = proj / "assets" / "source_clip.mp4"
        if download_clip(video["url"], story.get("url") or "", clip_path):
            clip = clip_path
            clip_source = story.get("publisher") or "publisher"
            print("source video used:", video.get("provider"), "from", story.get("url", "")[:120])
    from datetime import datetime
    date_label = datetime.utcnow().strftime("%d %b %Y").upper()
    total = write_html(beats, durs, img, proj / "index.html", date_label, clip)
    (proj / "hyperframes.json").write_text(json.dumps({
        "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json", "paths": {"assets": "assets"}}))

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
    has_music = music.exists()

    silent = out / "silent.mp4"
    r = sh(["npx", "--yes", "hyperframes@0.10.36", "render", str(proj), "-o", str(silent), "--fps", str(args.fps), "-q", "delivery"])
    print(r.stdout[-500:]); print(r.stderr[-500:], file=sys.stderr)
    if not silent.exists() or silent.stat().st_size < 10000:
        raise SystemExit("render failed")

    final = out / "reel.mp4"
    if has_music:
        flt = (f"[0:a]volume=1.0[v];[1:a]volume=0.10,afade=t=in:st=0:d=0.8,afade=t=out:st={max(0,total-1.2):.2f}:d=1.2[m];"
               f"[v][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[a]")
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(out / "vo.wav"),
            "-stream_loop", "-1", "-i", str(music), "-i", str(silent),
            "-filter_complex", flt, "-map", "2:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", str(final)])
    else:
        sh(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(out / "vo.wav"), "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", str(final)])
    print("wrote", final, final.stat().st_size, "bytes", "total", round(total, 2), "s")
    quality = out / "reel_quality.mp4"
    q = sh(["ffmpeg", "-y", "-v", "error", "-i", str(final),
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-maxrate", "8M", "-bufsize", "16M",
            "-pix_fmt", "yuv420p", "-profile:v", "high",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(quality)])
    if q.returncode == 0 and quality.exists() and quality.stat().st_size > 10000:
        quality.replace(final)
        print("quality-encoded", final, final.stat().st_size, "bytes")
    (out / "meta.json").write_text(json.dumps({"title": story["title"], "uuid": story["uuid"], "publisher": story.get("publisher") or "", "url": story.get("url") or "", "clip_used": bool(clip), "clip_source": clip_source, "total": total}, indent=2))


if __name__ == "__main__":
    main()
