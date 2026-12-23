#!/usr/bin/env python3
"""Original code-generated cinematic Top 10 renderer for live news.

No fixture headlines, hook, story order, publisher images, archive clips, or
paid generation APIs are used. Every visual is drawn in code.
"""
from __future__ import annotations

import json
import math
import os
import pathlib
import random
import subprocess
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

P = pathlib.Path(__file__).resolve().parent
W, H, FPS = 720, 1280, 30
WHITE = (246, 246, 239)
MUTED = (171, 194, 201)
GOLD = (255, 198, 104)
TEAL = (113, 221, 210)
BG = (4, 14, 23)
ACC = [(100, 221, 194), (254, 190, 81), (118, 218, 161), (247, 128, 98), (250, 193, 91),
       (107, 181, 255), (137, 214, 239), (241, 199, 114), (137, 198, 249), (91, 221, 194)]
FONT_ROOT = os.environ.get("V2_FONT_ROOT", str(P.parent / "fonts" / "artifacts") + "/")


@lru_cache(maxsize=160)
def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    names = {
        "display": "barlow-condensed/BarlowCondensed_700Bold.ttf",
        "body": "inter/Inter_400Regular.ttf",
        "bold": "inter/Inter_700Bold.ttf",
        "mono": "dm-mono/DMMono_400Regular.ttf",
        "serif": "playfair-display/PlayfairDisplay_400Regular.ttf",
    }
    return ImageFont.truetype(FONT_ROOT + names[kind], size)


def eas(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def mix(a, b, p: float):
    p = max(0.0, min(1.0, p))
    return tuple(int(a[i] + (b[i] - a[i]) * p) for i in range(3))


def rounded(d, box, r, fill, outline=None, width=1):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def make_bg(accent, ix):
    y, x = np.mgrid[0:H, 0:W]
    rad = ((x - W * 0.5) / (W * 0.86)) ** 2 + ((y - H * 0.47) / (H * 0.7)) ** 2
    g = np.maximum(0, 1 - np.sqrt(rad)) ** 1.7
    rng = np.random.default_rng(90 + ix)
    grain = rng.normal(0, 1.4, (H, W))
    arr = np.empty((H, W, 3), np.uint8)
    for j, b in enumerate((6, 13, 23)):
        arr[:, :, j] = np.clip(b + g * (accent[j] * 0.18) + grain, 0, 255)
    im = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(im)
    for i in range(25):
        px = (i * 117 + ix * 67) % W
        py = (i * 227 + ix * 53) % H
        if 150 < py < 1010:
            d.ellipse((px, py, px + 2, py + 2), fill=(44, 65, 81))
    return im


BGS = [make_bg(a, i) for i, a in enumerate(ACC)]


def text(d, x, y, s, size, kind="body", color=WHITE, maxw=645, anchor=None):
    while font(kind, size).getlength(s) > maxw and size > 11:
        size -= 1
    d.text((x, y), s, font=font(kind, size), fill=color, anchor=anchor)


def wrap_lines(d, s, kind, size, maxw, max_lines=4):
    words = str(s).split()
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = (cur + " " + word).strip()
        if font(kind, size).getlength(trial) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,;: ") + "…"
    return lines


def block(d, x, y, s, kind, size, color, maxw, max_lines=4, line_gap=1.08):
    # Shrink a little if wrapping would exceed the requested line budget.
    while size > 13:
        lines = wrap_lines(d, s, kind, size, maxw, max_lines)
        if len(lines) <= max_lines and (len(lines) < max_lines or "\n" not in "\n".join(lines)):
            break
        size -= 2
    lines = wrap_lines(d, s, kind, size, maxw, max_lines)
    lh = int(size * line_gap)
    for i, line in enumerate(lines):
        d.text((x, y + i * lh), line, font=font(kind, size), fill=color)
    return y + len(lines) * lh


def header(d, rank, category, date_label, accent):
    text(d, 36, 35, "INFORMALBUFF", 25, "bold", WHITE, 300)
    text(d, 684, 40, date_label, 15, "mono", MUTED, 230, "ra")
    d.line((36, 84, 684, 84), fill=(100, 130, 142), width=1)
    text(d, 36, 101, category, 18, "mono", accent, 440)
    if rank:
        text(d, 684, 98, f"{rank:02d}/10", 22, "mono", GOLD, 130, "ra")


def progress(d, idx, p, source_label, accent):
    d.line((38, 1147, 682, 1147), fill=(91, 111, 121), width=1)
    text(d, 38, 1162, source_label, 14, "mono", MUTED, 638)
    for j in range(10):
        x = 38 + j * 65
        rounded(d, (x, 1210, x + 55, 1217), 3, (56, 73, 79))
        if j < idx - 1:
            rounded(d, (x, 1210, x + 55, 1217), 3, accent)
        elif j == idx - 1:
            rounded(d, (x, 1210, x + max(2, int(55 * max(0.02, p))), 1217), 3, GOLD)


def visual_box(im, d, item, p, accent, idx):
    box = (40, 350, 680, 655)
    rounded(d, box, 16, (8, 26, 34), outline=mix(accent, (20, 50, 60), 0.35), width=2)
    text(d, 56, 362, "ORIGINAL CODE GRAPHIC", 13, "mono", accent, 280)
    text(d, 664, 362, "NO EVENT FOOTAGE", 12, "mono", MUTED, 210, "ra")
    cat = (item.get("category") or "").upper()
    rng = random.Random(f"{item.get('head','')}|{idx}")
    cx, cy = 360, 510
    # Abstract category-themed vector motif; deliberately not a depiction of the event.
    if cat in ("SCIENCE", "HEALTH", "ENVIRONMENT"):
        for r in (48, 80, 116, 152):
            d.ellipse((cx - r, cy - r * 0.64, cx + r, cy + r * 0.64), outline=mix(accent, (10, 42, 54), 0.35), width=2)
        for k in range(8):
            ang = k * math.pi / 4 + p * 0.9
            px = cx + math.cos(ang) * (102 + (k % 3) * 18)
            py = cy + math.sin(ang) * (56 + (k % 2) * 12)
            d.ellipse((px - 3, py - 3, px + 3, py + 3), fill=accent if k % 2 == 0 else GOLD)
        for k in range(12):
            px = 84 + rng.randint(0, 540)
            py = 408 + rng.randint(0, 205)
            d.ellipse((px, py, px + 2, py + 2), fill=mix(accent, (120, 160, 170), 0.4))
    elif cat in ("BUSINESS",):
        base_y = 585
        for k in range(11):
            h = 42 + int((k * 37 + rng.randint(0, 22)) % 122)
            x = 102 + k * 44
            d.rounded_rectangle((x, base_y - h, x + 25, base_y), radius=4, fill=mix((27, 62, 78), accent, 0.25 + 0.035 * k))
        pts = [(100 + k * 49, 500 - int(20 * math.sin(k * 1.2 + p * 2))) for k in range(10)]
        d.line(pts, fill=GOLD, width=3)
        d.ellipse((pts[-1][0] - 5, pts[-1][1] - 5, pts[-1][0] + 5, pts[-1][1] + 5), fill=WHITE)
    elif cat in ("TECHNOLOGY",):
        nodes = [(150 + k * 70, 430 + (k % 2) * 132) for k in range(8)]
        for i, a in enumerate(nodes):
            for b in nodes[i + 1:]:
                if abs(a[0] - b[0]) <= 80 and abs(a[1] - b[1]) <= 140:
                    d.line((a[0], a[1], b[0], b[1]), fill=mix(accent, (15, 42, 61), 0.35), width=2)
        for i, (x, y) in enumerate(nodes):
            r = 7 + (i + int(p * 10)) % 4
            d.ellipse((x - r, y - r, x + r, y + r), fill=accent if i % 3 == 0 else GOLD, outline=(8, 25, 36), width=2)
    else:
        # world / politics: abstract globe + meridians, no map claim
        for r in (150, 112, 72):
            d.ellipse((cx - r, cy - r * 0.62, cx + r, cy + r * 0.62), outline=mix(accent, (16, 48, 62), 0.35), width=2)
        for k in range(1, 5):
            r = 150 - k * 27
            d.arc((cx - r, cy - r * 0.62, cx + r, cy + r * 0.62), 20 + k * 12, 160 - k * 9, fill=mix(accent, (100, 150, 160), 0.3), width=1)
        for k in range(5):
            px = cx - 120 + k * 60 + int(8 * math.sin(p * 2 + k))
            py = cy - 34 + (k % 2) * 68
            d.ellipse((px - 4, py - 4, px + 4, py + 4), fill=accent if k % 2 == 0 else GOLD)
    text(d, 56, 626, "InformalBuff original • project-owned license", 11, "mono", MUTED, 560)


def caption_panel(d, item, accent):
    rounded(d, (40, 688, 680, 1118), 16, (5, 18, 28), outline=(75, 105, 117), width=1)
    d.rectangle((58, 707, 63, 742), fill=accent)
    text(d, 76, 709, "LIVE NARRATION", 14, "mono", accent, 300)
    text(d, 664, 709, item.get("category", ""), 14, "mono", MUTED, 190, "ra")
    block(d, 58, 757, item.get("spoken", ""), "body", 27, WHITE, 604, max_lines=5)
    d.line((58, 1045, 662, 1045), fill=(44, 66, 78), width=1)
    text(d, 58, 1061, f"{item.get('publisher','')}  •  {item.get('published_label','')}", 14, "mono", MUTED, 400)
    text(d, 664, 1061, "SOURCE-LINKED", 12, "mono", GOLD, 190, "ra")


def story_frame(idx: int, item: dict, p: float, brief: dict):
    i = idx - 1
    accent = ACC[i % len(ACC)]
    im = BGS[i % len(BGS)].copy()
    d = ImageDraw.Draw(im)
    header(d, idx, item.get("category", "NEWS"), brief.get("date_label", ""), accent)
    if idx % 2 == 1:
        text(d, 38, 132, item.get("category", "NEWS"), 78, "display", accent, 640)
        block(d, 38, 218, item.get("head", ""), "bold", 37, WHITE, 644, max_lines=2, line_gap=1.06)
    else:
        block(d, 38, 137, item.get("head", ""), "display", 55, WHITE, 644, max_lines=3, line_gap=1.02)
    visual_box(im, d, item, p, accent, idx)
    caption_panel(d, item, accent)
    # short entrance sweep; no white flash
    if p < 0.07:
        q = eas(p / 0.07)
        d.rectangle((40, 132, 40 + max(2, int(180 * q)), 136), fill=accent)
    progress(d, idx, p, f"{item.get('publisher','')}  •  {item.get('published_label','')}", accent)
    return im


def opening_frame(brief: dict, p: float):
    accent = (86, 211, 204)
    im = make_bg(accent, 99)
    d = ImageDraw.Draw(im)
    header(d, 0, "LIVE NEWS EDITION", brief.get("date_label", ""), TEAL)
    text(d, 38, 142, "FRESH FEED • VERIFIED SOURCES", 19, "mono", TEAL, 560)
    text(d, 34, 196, "TOP 10", 164, "display", WHITE, 650)
    text(d, 38, 353, "LIVE NEWS", 88, "display", GOLD, 640)
    rounded(d, (40, 498, 680, 930), 16, (5, 18, 28), outline=(80, 112, 124), width=2)
    text(d, 60, 516, "TODAY'S HOOK", 14, "mono", accent, 250)
    block(d, 60, 552, brief.get("hook", ""), "bold", 31, WHITE, 598, max_lines=6, line_gap=1.2)
    text(d, 40, 974, "10 STORIES  •  SOURCE-LINKED  •  ORIGINAL CODE GRAPHICS", 16, "mono", MUTED, 640)
    rounded(d, (40, 1030, 680, 1096), 10, (8, 26, 36), outline=(59, 96, 108), width=1)
    text(d, 60, 1049, "PRIVATE LIVE TEST  •  NOT FOR PUBLISHING", 19, "bold", GOLD, 590)
    progress(d, 1, 0.04 + 0.08 * p, f"{brief.get('date_label','')}  •  LIVE FEED", accent)
    return im


def ending_frame(brief: dict, p: float):
    accent = (92, 203, 194)
    im = make_bg(accent, 42)
    d = ImageDraw.Draw(im)
    header(d, 0, "LIVE NEWS EDITION", brief.get("date_label", ""), TEAL)
    text(d, 36, 225, "BRIEFING", 112, "display", WHITE, 650)
    text(d, 36, 342, "COMPLETE.", 112, "display", GOLD, 650)
    text(d, 40, 500, "10 / 10  •  LIVE FEED", 22, "mono", TEAL, 640)
    for j in range(10):
        x = 40 + j * 63
        rounded(d, (x, 566, x + 52, 575), 3, ACC[j])
    text(d, 40, 650, "Every story is cited.", 44, "display", WHITE, 640)
    text(d, 40, 724, "Sources, dates, licences and attribution are recorded in the rights ledger.", 23, "body", MUTED, 630)
    rounded(d, (40, 830, 680, 898), 10, (8, 26, 36), outline=(63, 98, 108), width=1)
    text(d, 60, 850, "PRIVATE LIVE TEST  •  NOT FOR PUBLISHING", 19, "bold", GOLD, 590)
    text(d, 40, 950, brief.get("date_label", ""), 22, "mono", MUTED, 640)
    progress(d, 10, 1.0, "ALL TEN STORIES  •  SOURCES IN RIGHTS LEDGER", accent)
    return im


def cover(brief: dict):
    accent = (86, 211, 204)
    im = make_bg(accent, 77)
    d = ImageDraw.Draw(im)
    text(d, 36, 36, "INFORMALBUFF", 28, "bold", WHITE, 300)
    text(d, 684, 43, brief.get("date_label", ""), 16, "mono", MUTED, 220, "ra")
    d.line((36, 92, 684, 92), fill=(150, 187, 193), width=1)
    text(d, 36, 116, "LIVE NEWS EDITION", 19, "mono", TEAL, 400)
    text(d, 34, 170, "TOP 10", 162, "display", WHITE, 650)
    text(d, 36, 330, "NEWS TODAY", 100, "display", GOLD, 650)
    hook = brief.get("hook", "")
    size = 36
    lines = wrap_lines(d, hook, "bold", size, 600, 7)
    while len(lines) > 7 and size > 26:
        size -= 2
        lines = wrap_lines(d, hook, "bold", size, 600, 7)
    card_bottom = min(1050, max(850, 566 + len(lines) * int(size * 1.2) + 90))
    rounded(d, (38, 504, 682, card_bottom), 16, (5, 18, 28), outline=(95, 125, 132), width=2)
    text(d, 58, 524, "TODAY'S LIVE FEED", 15, "mono", accent, 300)
    block(d, 58, 566, hook, "bold", size, WHITE, 600, max_lines=7, line_gap=1.2)
    text(d, 58, card_bottom - 54, "10 STORIES • 60 SECONDS • SOURCE-LINKED", 18, "mono", TEAL, 580)
    text(d, 38, 1104, "ORIGINAL CODE-GENERATED GRAPHICS  •  NO EVENT FOOTAGE", 14, "mono", MUTED, 645)
    text(d, 38, 1164, "PRIVATE TEST  •  NOT FOR PUBLISHING", 18, "bold", GOLD, 640)
    im.resize((1080, 1920), Image.Resampling.LANCZOS).save(P / "live-cover.jpg", quality=95)


def main() -> None:
    brief = json.loads((P / "live-brief.json").read_text())
    timing = json.loads((P / "live-timing.json").read_text())
    items = brief["items"]
    durations = timing["durations"]
    nums = [round(d * FPS) for d in durations]
    qa = P / "qa_frames"
    qa.mkdir(exist_ok=True)
    cover(brief)
    out = P / "Live-Picture.mp4"
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-vf", "scale=1080:1920:flags=lanczos", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-threads", "4",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE,
    )
    for s, num in enumerate(nums):
        for i in range(num):
            p = i / max(1, num - 1)
            if s == 0:
                frame = opening_frame(brief, p)
            elif s == 11:
                frame = ending_frame(brief, p)
            else:
                frame = story_frame(s, items[s - 1], p, brief)
            proc.stdin.write(frame.tobytes())
            if i == num // 2:
                frame.resize((360, 640)).save(qa / f"live-{s:02}.jpg", quality=92)
        print("SCENE", s, num, flush=True)
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0 or not out.exists() or out.stat().st_size < 10000:
        raise SystemExit(f"picture render failed rc={rc}")
    print("PICTURE_READY", out.stat().st_size, flush=True)


if __name__ == "__main__":
    main()
