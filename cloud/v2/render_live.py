#!/usr/bin/env python3
"""Cinematic story-specific Top 10 renderer for live news.

All illustrations are original code-drawn artwork. Map scenes use Natural Earth
1:110m country geometry (public domain) for rights-cleared animated maps.
Only figures extracted verbatim from the fetched article are displayed as data.
No fixture headlines, publisher thumbnails, footage or paid generation APIs.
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
from PIL import Image, ImageDraw, ImageFont, ImageOps
from caption_policy import cover_tagline
from visual_evidence_plan import derive_plan, draw_illustration

P = pathlib.Path(__file__).resolve().parent
W, H, FPS = 720, 1280, 30
WHITE = (246, 246, 239)
MUTED = (177, 199, 205)
GOLD = (255, 198, 104)
TEAL = (113, 221, 210)
BG = (4, 14, 23)
ACC = [(100, 221, 194), (254, 190, 81), (118, 218, 161), (247, 128, 98), (250, 193, 91),
       (107, 181, 255), (137, 214, 239), (241, 199, 114), (137, 198, 249), (91, 221, 194)]
FONT_ROOT = os.environ.get("V2_FONT_ROOT", str(P.parent / "fonts" / "artifacts") + "/")
MAP_PATH = pathlib.Path(os.environ.get("V2_MAP_DATA", str(P.parent / "assets" / "ne_110m_admin_0_countries.geojson")))
MAP_BOX = (0, 285, 720, 725)
ART_TOP, ART_BOTTOM = 285, 725
MIN_FONT = 18
SHORT_NAMES = {
    "United States of America": "UNITED STATES",
    "United Arab Emirates": "UAE",
    "United Kingdom": "UNITED KINGDOM",
    "Democratic Republic of the Congo": "DR CONGO",
    "Republic of the Congo": "CONGO",
    "South Korea": "SOUTH KOREA",
    "North Korea": "NORTH KOREA",
    "South Sudan": "SOUTH SUDAN",
    "United Republic of Tanzania": "TANZANIA",
}


@lru_cache(maxsize=180)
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
    rad = ((x - W * 0.5) / (W * 0.9)) ** 2 + ((y - H * 0.42) / (H * 0.62)) ** 2
    g = np.maximum(0, 1 - np.sqrt(rad)) ** 1.8
    rng = np.random.default_rng(90 + ix)
    grain = rng.normal(0, 1.2, (H, W))
    arr = np.empty((H, W, 3), np.uint8)
    for j, b in enumerate((4, 12, 21)):
        arr[:, :, j] = np.clip(b + g * (accent[j] * 0.20) + grain, 0, 255)
    return Image.fromarray(arr, "RGB")


BGS = [make_bg(a, i) for i, a in enumerate(ACC)]


def text(d, x, y, s, size, kind="body", color=WHITE, maxw=650, anchor=None, minsize=MIN_FONT):
    while font(kind, size).getlength(s) > maxw and size > minsize:
        size -= 1
    d.text((x, y), s, font=font(kind, size), fill=color, anchor=anchor)


def wrapped(s, kind, size, maxw):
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
    return lines or [""]


def block(d, x, y, s, kind, size, color, maxw, max_lines=3, line_gap=1.08, minsize=21):
    while size > minsize and len(wrapped(s, kind, size, maxw)) > max_lines:
        size -= 2
    lines = wrapped(s, kind, size, maxw)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" ,;:") + "…"
    lh = int(size * line_gap)
    for i, line in enumerate(lines):
        d.text((x, y + i * lh), line, font=font(kind, size), fill=color)
    return y + len(lines) * lh


# ---------------- rights-cleared Natural Earth geometry ----------------

def load_map_features():
    if not MAP_PATH.exists():
        return []
    data = json.loads(MAP_PATH.read_text())
    feats = []
    for f in data.get("features", []):
        props = f.get("properties") or {}
        name = props.get("ADMIN") or props.get("NAME")
        if not name:
            continue
        geom = f.get("geometry") or {}
        typ = geom.get("type")
        coords = geom.get("coordinates") or []
        rings = []
        if typ == "Polygon":
            rings = [coords[0]] if coords else []
        elif typ == "MultiPolygon":
            rings = [poly[0] for poly in coords if poly]
        rings = [r for r in rings if len(r) >= 3]
        if not rings:
            continue
        xs = [pt[0] for ring in rings for pt in ring]
        ys = [pt[1] for ring in rings for pt in ring]
        if not xs:
            continue
        big = max(rings, key=len)
        cx = sum(pt[0] for pt in big) / len(big)
        cy = sum(pt[1] for pt in big) / len(big)
        feats.append({"name": name, "rings": rings, "bbox": (min(xs), min(ys), max(xs), max(ys)), "centroid": (cx, cy)})
    return feats


MAP_FEATURES = load_map_features()
MAP_BY_NAME = {f["name"]: f for f in MAP_FEATURES}
MAP_SCENES = {"map_tanker", "map_weather", "trade_chip", "map_geo"}


def _proj(lon, lat, bounds, box):
    x0, y0, x1, y1 = box
    minlon, minlat, maxlon, maxlat = bounds
    px = x0 + (lon - minlon) / max(1e-6, maxlon - minlon) * (x1 - x0)
    py = y0 + (maxlat - lat) / max(1e-6, maxlat - minlat) * (y1 - y0)
    return px, py


def _map_bounds(selected):
    if selected:
        minlon = min(f["bbox"][0] for f in selected)
        minlat = min(f["bbox"][1] for f in selected)
        maxlon = max(f["bbox"][2] for f in selected)
        maxlat = max(f["bbox"][3] for f in selected)
    else:
        minlon, minlat, maxlon, maxlat = -180, -55, 180, 80
    if maxlon - minlon < 20:
        c = (minlon + maxlon) / 2
        minlon, maxlon = c - 11, c + 11
    if maxlat - minlat < 16:
        c = (minlat + maxlat) / 2
        minlat, maxlat = c - 9, c + 9
    mx = (maxlon - minlon) * 0.18 + 2
    my = (maxlat - minlat) * 0.18 + 2
    return max(-180, minlon - mx), max(-60, minlat - my), min(180, maxlon + mx), min(85, maxlat + my)


def draw_map(im, d, item, p, accent, idx):
    x0, y0, x1, y1 = MAP_BOX
    layer = Image.new("RGB", (W, H), (4, 21, 31))
    d = ImageDraw.Draw(layer)
    d.rectangle((x0, y0, x1, y1), fill=(4, 21, 31))
    for gy in range(y0 + 55, y1, 70):
        d.line((x0, gy, x1, gy), fill=(11, 38, 50), width=1)
    for gx in range(x0 + 80, x1, 100):
        d.line((gx, y0, gx, y1), fill=(11, 38, 50), width=1)
    selected = [MAP_BY_NAME[c] for c in (item.get("map_countries") or []) if c in MAP_BY_NAME][:2]
    bounds = _map_bounds(selected)
    sel_names = {f["name"] for f in selected}
    for feat in MAP_FEATURES:
        if feat["name"] == "Antarctica":
            continue
        hit = False
        for ring in feat["rings"]:
            pts = [_proj(lon, lat, bounds, MAP_BOX) for lon, lat in ring]
            if not any(x0 - 80 <= x <= x1 + 80 and y0 - 80 <= y <= y1 + 80 for x, y in pts):
                continue
            hit = True
            if feat["name"] in sel_names:
                d.polygon(pts, fill=mix(accent, (12, 42, 54), 0.22), outline=accent)
                d.line(pts + [pts[0]], fill=accent, width=2)
            else:
                d.polygon(pts, fill=(10, 35, 46), outline=(24, 61, 76))
        if hit and feat["name"] in sel_names:
            cx, cy = _proj(feat["centroid"][0], feat["centroid"][1], bounds, MAP_BOX)
            r = 10 + 10 * eas((p * 1.8) % 1.0)
            d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=accent, width=2)
            d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=GOLD)
            label = SHORT_NAMES.get(feat["name"], feat["name"]).upper()
            text(d, cx, cy + 18, label, 19, "bold", WHITE, maxw=220, anchor="ma")
    if len(selected) == 2:
        a = _proj(selected[0]["centroid"][0], selected[0]["centroid"][1], bounds, MAP_BOX)
        b = _proj(selected[1]["centroid"][0], selected[1]["centroid"][1], bounds, MAP_BOX)
        ctrl = ((a[0] + b[0]) / 2, min(a[1], b[1]) - 75)
        pts = []
        for t in np.linspace(0, 1, 36):
            px = (1 - t) ** 2 * a[0] + 2 * (1 - t) * t * ctrl[0] + t ** 2 * b[0]
            py = (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * ctrl[1] + t ** 2 * b[1]
            pts.append((px, py))
        d.line(pts, fill=mix(accent, (20, 55, 65), 0.25), width=2)
        q = pts[int((len(pts) - 1) * eas(p))]
        d.ellipse((q[0] - 5, q[1] - 5, q[0] + 5, q[1] + 5), fill=GOLD)
    if item.get("visual_scene") == "map_weather":
        for k in range(3):
            yy = y0 + 290 + k * 22 + int(5 * math.sin(p * 3 + k))
            d.arc((x0 + 30, yy, x0 + 140, yy + 45), 190, 350, fill=mix(accent, (20, 70, 80), 0.25), width=3)
    text(d, 38, y1 - 30, "MAP: NATURAL EARTH (PUBLIC DOMAIN)  •  SCHEMATIC HIGHLIGHT", 18, "mono", MUTED, 650)
    d.line((0, y0 + 2, W, y0 + 2), fill=mix(accent, (15, 42, 52), 0.5), width=2)
    im.paste(layer.crop((0, y0, W, y1)), (0, y0))


# ---------------- original code illustrations ----------------

def _stars(d, seed, y0=ART_TOP + 10, y1=ART_BOTTOM - 140, n=38, color=(120, 150, 170)):
    rng = random.Random(seed)
    for _ in range(n):
        x, y = rng.randint(18, W - 18), rng.randint(y0, y1)
        r = 1 if rng.random() < 0.8 else 2
        d.ellipse((x, y, x + r, y + r), fill=color)


def _scene_label(d, s, accent=TEAL):
    # The fact block carries the single readable "original illustration" label.
    d.line((0, ART_BOTTOM - 4, W, ART_BOTTOM - 4), fill=mix(accent, (15, 42, 52), 0.35), width=1)


def draw_space(im, d, item, p, accent):
    _stars(d, item.get("head", ""))
    t = (item.get("head") or "").lower()
    if any(w in t for w in ("rover", "mars", "curiosity")):
        d.ellipse((-160, 620, 880, 920), fill=(57, 31, 24))
        d.ellipse((-160, 606, 880, 880), fill=(91, 49, 32))
        d.ellipse((536, 342, 604, 410), fill=mix(GOLD, WHITE, 0.3))
        bob = int(3 * math.sin(p * math.pi))
        d.line((150, 710, 280, 650), fill=(35, 22, 18), width=5)
        d.line((300, 650, 520, 650), fill=(35, 22, 18), width=5)
        d.rounded_rectangle((230, 530 + bob, 470, 630 + bob), 18, fill=(166, 108, 70), outline=(238, 199, 142), width=3)
        d.rounded_rectangle((252, 548 + bob, 362, 600 + bob), 8, fill=(38, 32, 30), outline=accent, width=2)
        d.line((410, 530 + bob, 410, 445 + bob), fill=(224, 188, 139), width=5)
        d.rounded_rectangle((372, 425 + bob, 450, 467 + bob), 8, fill=(210, 217, 213), outline=(35, 40, 42), width=3)
        d.ellipse((384, 438 + bob, 398, 452 + bob), fill=(16, 24, 30))
        for wx in (268, 346, 424):
            d.ellipse((wx - 28, 642 + bob, wx + 28, 698 + bob), fill=(27, 25, 24), outline=accent, width=3)
            d.ellipse((wx - 9, 661 + bob, wx + 9, 679 + bob), fill=(100, 90, 78))
        for k in range(4):
            d.line((150 + k * 28, 690 + k * 4, 230 + k * 28, 690 + k * 4), fill=(38, 24, 18), width=3)
        _scene_label(d, "ORIGINAL ILLUSTRATION  •  CURIOSITY / MARS SURFACE", accent)
    elif any(w in t for w in ("molecule", "tweezer", "quantum", "spin", "atom")):
        for sx in (80, 640):
            d.polygon([(sx, 330), (sx - 26, 330), (360, 520), (360, 492)], fill=mix(accent, (10, 35, 45), 0.45))
            d.polygon([(sx, 330), (sx + 26, 330), (360, 520), (360, 492)], fill=mix(accent, (10, 35, 45), 0.22))
        for k in range(6):
            yy = 372 + k * 42
            pts = [(60 + x * 4, yy + int(8 * math.sin(x * 0.4 + p * 8 + k))) for x in range(150)]
            d.line(pts, fill=mix(accent, (10, 35, 45), 0.3 + k * 0.04), width=2)
        for j in range(5):
            for i in range(5):
                x = 300 + (i - 2) * 34 + (j % 2) * 17
                y = 520 + (j - 2) * 26
                r = 9 + 2 * math.sin(p * 4 + i + j)
                d.ellipse((x - r, y - r, x + r, y + r), fill=mix(accent, GOLD, (i + j) % 5 / 4), outline=(7, 22, 30), width=2)
        d.ellipse((260, 470, 460, 610), outline=accent, width=2)
        _scene_label(d, "ORIGINAL ILLUSTRATION  •  OPTICAL TWEEZERS / MOLECULES", accent)
    else:
        for r in range(120, 0, -4):
            c = mix((8, 26, 44), accent, (1 - r / 120) ** 2 * 0.7)
            d.ellipse((470 - r, 500 - r, 470 + r, 500 + r), fill=c)
        d.ellipse((420, 380, 580, 560), fill=(20, 42, 64), outline=mix(accent, (80, 130, 150), 0.3), width=2)
        for k in range(4):
            d.arc((300 - k * 22, 420 - k * 12, 640 + k * 22, 680 + k * 12), 200, 340, fill=mix(accent, (40, 80, 95), 0.35), width=2)
        _scene_label(d, "ORIGINAL ILLUSTRATION  •  SPACE / SCIENCE", accent)


def draw_phone(im, d, item, p, accent):
    d.rounded_rectangle((230, 315, 490, 700), 38, fill=(10, 30, 40), outline=(150, 190, 198), width=4)
    d.rounded_rectangle((252, 356, 468, 650), 20, fill=mix((10, 38, 54), accent, 0.18), outline=(51, 100, 117), width=2)
    d.rounded_rectangle((322, 328, 398, 340), 6, fill=(5, 16, 22))
    shield = [(360, 420), (432, 450), (418, 548), (360, 590), (302, 548), (288, 450)]
    d.polygon(shield, fill=mix((15, 58, 66), accent, 0.22), outline=accent)
    d.line((360, 448, 360, 530), fill=WHITE, width=10)
    d.polygon([(332, 512), (360, 552), (388, 512)], fill=WHITE)
    d.arc((270, 390, 450, 590), -60 + 20 * math.sin(p * 3), 220, fill=GOLD, width=4)
    d.rounded_rectangle((282, 610, 438, 630), 8, fill=(8, 24, 34), outline=(62, 105, 118))
    d.rounded_rectangle((288, 616, 288 + int(144 * eas(p)), 624), 4, fill=accent)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  SECURITY UPDATE / DEVICE", accent)


def draw_parliament(im, d, item, p, accent):
    d.rounded_rectangle((120, 650, 600, 674), 4, fill=(48, 73, 86))
    d.rectangle((150, 646, 570, 658), fill=(66, 92, 104))
    for k in range(6):
        x = 160 + k * 77
        d.rectangle((x, 430, x + 30, 646), fill=mix((42, 72, 86), accent, 0.15), outline=(130, 165, 174), width=2)
        d.rectangle((x - 8, 420, x + 38, 434), fill=mix((66, 103, 116), accent, 0.15))
        d.rectangle((x - 8, 644, x + 38, 654), fill=(66, 103, 116))
    d.polygon([(126, 420), (360, 300), (594, 420)], fill=(24, 55, 70), outline=accent)
    d.polygon([(216, 420), (360, 340), (504, 420)], fill=mix((25, 64, 77), accent, 0.12))
    d.rounded_rectangle((420, 505, 590, 672), 8, fill=(234, 226, 207))
    for k in range(4):
        d.line((444, 538 + k * 25, 566, 538 + k * 25), fill=(80, 96, 100), width=5)
    d.ellipse((502, 588, 552, 638), outline=(170, 111, 64), width=5)
    ang = -24 + 14 * math.sin(p * math.pi * 1.3)
    d.line((520, 520, 520 + 70 * math.cos(math.radians(ang)), 520 + 70 * math.sin(math.radians(ang))), fill=(224, 180, 122), width=9)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  PARLIAMENT / BILL / COURT", accent)


def draw_tanker(im, d, item, p, accent):
    for k in range(4):
        yy = 620 + k * 18
        pts = [(0 + x * 6, yy + int(7 * math.sin(x * 0.3 + p * 5 + k))) for x in range(121)]
        d.line(pts, fill=mix((27, 74, 91), accent, 0.15 + k * 0.05), width=4)
    bob = int(6 * math.sin(p * math.pi * 2))
    d.polygon([(120, 585 + bob), (570, 585 + bob), (520, 665 + bob), (170, 665 + bob)], fill=(170, 80, 58), outline=(244, 170, 132))
    d.rectangle((410, 522 + bob, 506, 588 + bob), fill=(224, 229, 222), outline=(54, 78, 88), width=2)
    d.rectangle((446, 500 + bob, 474, 534 + bob), fill=(39, 65, 77), outline=accent, width=2)
    for k in range(4):
        d.rectangle((438 + k * 18, 545 + bob, 450 + k * 18, 562 + bob), fill=(64, 96, 108))
    for k in range(3):
        r = 50 + k * 30 + int(12 * (p * 3 % 1))
        d.arc((330 - r, 500 - r, 330 + r, 500 + r), 260, 350, fill=mix(accent, (15, 45, 55), 0.25), width=3)
    d.line((360, 450, 360, 520 + bob), fill=accent, width=4)
    d.ellipse((356, 447, 364, 455), fill=GOLD)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  TANKER / PORT / SHIPPING", accent)


def draw_documents(im, d, item, p, accent):
    for k in range(3):
        x = 130 + k * 36
        y = 370 + k * 24
        d.rounded_rectangle((x, y, x + 320, y + 330), 8, fill=mix((220, 218, 205), (30, 45, 55), k * 0.16), outline=(123, 143, 148), width=2)
    for k in range(7):
        d.line((170, 448 + k * 30, 500 - (k % 3) * 55, 448 + k * 30), fill=(84, 101, 105), width=6)
    d.rectangle((196, 520, 360, 542), fill=(17, 32, 42))
    d.rectangle((218, 566, 410, 588), fill=(17, 32, 42))
    d.rounded_rectangle((528, 420, 590, 560), 30, fill=(36, 63, 76), outline=accent, width=3)
    d.line((559, 560, 559, 620), fill=(190, 200, 197), width=7)
    d.line((520, 620, 598, 620), fill=(190, 200, 197), width=7)
    for k in range(14):
        h = 18 + int(42 * abs(math.sin(p * 6 + k * 0.7)))
        d.line((68 + k * 13, 560, 68 + k * 13, 560 + h), fill=mix(accent, GOLD, k % 2 * 0.4), width=3)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  DOCUMENTS / REPORTING", accent)


def draw_crypto(im, d, item, p, accent):
    for i in range(4):
        x = 90 + i * 138
        y = 420 + (i % 2) * 55
        d.rounded_rectangle((x, y, x + 118, y + 108), 12, fill=(13, 41, 55), outline=accent, width=3)
        d.line((x + 22, y + 50, x + 96, y + 50), fill=mix(accent, WHITE, 0.3), width=4)
        if i < 3:
            d.line((x + 118, y + 54, x + 138, y + 54 + (55 if i % 2 == 0 else -55)), fill=GOLD, width=3)
    d.ellipse((274, 540, 448, 714), fill=(32, 69, 80), outline=GOLD, width=5)
    d.ellipse((304, 570, 418, 684), outline=accent, width=3)
    text(d, 360, 590, "₿", 58, "display", WHITE, maxw=100, anchor="ma")
    d.line((484, 566, 580, 648), fill=(205, 218, 216), width=8)
    d.ellipse((548, 600, 628, 680), outline=GOLD, width=5)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  CRYPTO / VENTURE / PROBE", accent)


def draw_console(im, d, item, p, accent):
    d.rounded_rectangle((126, 445, 594, 655), 70, fill=(18, 42, 56), outline=(132, 170, 181), width=4)
    d.rounded_rectangle((150, 472, 286, 628), 62, fill=mix((20, 55, 68), accent, 0.16), outline=(73, 116, 130), width=2)
    d.rounded_rectangle((434, 472, 570, 628), 62, fill=mix((20, 55, 68), accent, 0.16), outline=(73, 116, 130), width=2)
    d.ellipse((362, 490, 448, 576), fill=(12, 33, 45), outline=accent, width=3)
    for dx, dy, col in ((45, -12, GOLD), (88, -8, accent), (67, -40, WHITE), (67, 18, GOLD)):
        d.ellipse((382 + dx - 10, 532 + dy - 10, 382 + dx + 10, 532 + dy + 10), fill=col)
    d.line((176, 560, 256, 560), fill=WHITE, width=8)
    d.line((216, 520, 216, 600), fill=WHITE, width=8)
    for k in range(4):
        x = 478 + (k % 2) * 34
        y = 548 + (k // 2) * 34
        d.ellipse((x, y, x + 16, y + 16), fill=accent if k == int(p * 4) % 4 else (179, 201, 207))
    for k in range(7):
        x = 80 + k * 90
        y = 350 + int(25 * math.sin(k + p * 3))
        d.ellipse((x - 5, y - 5, x + 5, y + 5), fill=accent)
        if k:
            d.line((x - 90, 350 + int(25 * math.sin(k - 1 + p * 3)), x, y), fill=mix(accent, (25, 65, 80), 0.4), width=2)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  GAMING / AI", accent)


def draw_finance(im, d, item, p, accent):
    d.rectangle((160, 470, 560, 684), fill=(11, 37, 49), outline=(85, 122, 135), width=3)
    d.polygon([(130, 470), (360, 365), (590, 470)], fill=(20, 53, 67), outline=accent)
    for k in range(5):
        x = 185 + k * 78
        d.rectangle((x, 488, x + 28, 684), fill=(42, 75, 88), outline=(120, 156, 166), width=2)
        d.rectangle((x - 8, 472, x + 36, 486), fill=(65, 100, 113))
    d.rectangle((160, 670, 560, 690), fill=(121, 153, 160))
    r = 80
    cy = 450 - int(14 * math.sin(p * math.pi))
    d.ellipse((560 - r, cy - r, 560 + r, cy + r), fill=(154, 112, 55), outline=GOLD, width=4)
    d.ellipse((582 - r, cy - r, 582 + r, cy + r), fill=(188, 141, 73), outline=WHITE, width=2)
    text(d, 582, cy - 34, "$", 76, "display", WHITE, maxw=100, anchor="ma")
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  ECONOMY / INSTITUTIONS", accent)


def draw_trade_chip(im, d, item, p, accent):
    d.rounded_rectangle((248, 405, 472, 629), 16, fill=(12, 36, 49), outline=accent, width=4)
    d.rounded_rectangle((286, 443, 434, 591), 8, fill=(20, 58, 72), outline=(131, 184, 198), width=2)
    text(d, 360, 484, "RE", 52, "display", GOLD, maxw=100, anchor="ma")
    for k in range(7):
        off = 272 + k * 24
        d.line((off, 385, off, 405), fill=(166, 190, 194), width=4)
        d.line((off, 629, off, 649), fill=(166, 190, 194), width=4)
        d.line((228, 427 + k * 25, 248, 427 + k * 25), fill=(166, 190, 194), width=4)
        d.line((472, 427 + k * 25, 492, 427 + k * 25), fill=(166, 190, 194), width=4)
    for k in range(5):
        x = 86 + k * 34
        y = 480 + (k % 2) * 70
        hexpts = [(x + 22 * math.cos(a), y + 22 * math.sin(a)) for a in [math.pi / 6 + i * math.pi / 3 for i in range(6)]]
        d.polygon(hexpts, fill=mix(accent, GOLD, k / 4), outline=(220, 236, 230))
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  RARE EARTH / SEMICONDUCTORS", accent)


def draw_generic(im, d, item, p, accent):
    """Editorial evidence card: never draw non-data as a chart."""
    rounded(d, (40, 325, 680, 706), 18, (7, 24, 34), outline=(72, 111, 124), width=2)
    d.rectangle((40, 325, 50, 706), fill=accent)
    text(d, 66, 350, "SOURCE DOSSIER", 19, "mono", accent, 580)
    text(d, 66, 388, str(item.get("publisher") or "Verified source"), 30, "bold", WHITE, 580)
    d.line((66, 440, 650, 440), fill=(65, 105, 120), width=2)
    evidence = cover_tagline(item)
    block(d, 66, 470, evidence, "body", 30, WHITE, 570, max_lines=4, line_gap=1.13, minsize=22)
    text(d, 66, 655, "SOURCE CONTEXT  •  NO EVENT FOOTAGE", 18, "mono", MUTED, 570)
    _scene_label(d, "DOCUMENTARY SOURCE CARD", accent)

def draw_data_breach(im, d, item, p, accent):
    for k in range(3):
        x = 80 + k * 104
        y = 390 + (k % 2) * 34
        d.rounded_rectangle((x, y, x + 80, y + 230), 8, fill=(13, 38, 51), outline=(70, 109, 123), width=2)
        for r in range(4):
            d.rounded_rectangle((x + 12, y + 20 + r * 42, x + 68, y + 44 + r * 42), 4, fill=(21, 53, 67), outline=accent if r == int(p * 4) % 4 else (45, 80, 94))
        for r in range(3):
            px = x + 76 + int(6 * math.sin(p * 6 + r + k))
            d.ellipse((px - 4, y + 28 + r * 56, px + 4, y + 36 + r * 56), fill=GOLD)
    # ATM kiosk + warning lock, original illustration
    d.rounded_rectangle((468, 360, 640, 700), 16, fill=(12, 34, 47), outline=(131, 165, 174), width=3)
    d.rounded_rectangle((490, 392, 618, 502), 8, fill=mix((12, 40, 55), accent, 0.18), outline=accent, width=2)
    text(d, 554, 414, "ATM", 42, "display", WHITE, maxw=100, anchor="ma")
    for r in range(3):
        for c in range(3):
            d.rounded_rectangle((500 + c * 38, 530 + r * 34, 524 + c * 38, 550 + r * 34), 4, fill=(47, 81, 96), outline=(110, 142, 151))
    d.rounded_rectangle((500, 636, 606, 670), 6, fill=(5, 17, 24), outline=GOLD, width=2)
    d.rounded_rectangle((276, 520, 444, 682), 26, fill=(13, 33, 44), outline=GOLD, width=4)
    d.arc((300, 470, 420, 600), 180, 360, fill=(203, 216, 214), width=9)
    d.ellipse((342, 588, 378, 624), fill=(8, 24, 34), outline=accent, width=3)
    d.line((360, 610, 360, 646), fill=accent, width=5)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  DATA BREACH / CASH MACHINE SECURITY", accent)


def draw_screen(im, d, item, p, accent):
    # television + app tiles, no brand logos
    d.rounded_rectangle((96, 340, 624, 650), 18, fill=(9, 27, 38), outline=(143, 175, 183), width=4)
    d.rounded_rectangle((118, 364, 602, 626), 8, fill=mix((10, 35, 52), accent, 0.14), outline=(48, 89, 105), width=2)
    for r in range(2):
        for c in range(4):
            x = 146 + c * 112
            y = 392 + r * 104
            d.rounded_rectangle((x, y, x + 86, y + 76), 8, fill=mix((18, 55, 72), accent, 0.10 + (r * 4 + c) * 0.04), outline=(65, 108, 124), width=2)
            d.line((x + 14, y + 28, x + 68, y + 28), fill=accent if (c + r) % 3 == 0 else (149, 177, 185), width=4)
    d.line((360, 650, 360, 686), fill=(173, 187, 186), width=10)
    d.line((276, 686, 444, 686), fill=(173, 187, 186), width=10)
    d.arc((250, 330, 470, 560), -45, 45, fill=GOLD, width=4)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  SMART TV / INTERFACE", accent)


def draw_protest(im, d, item, p, accent):
    # crowd silhouettes + placards, no real persons depicted
    for k in range(8):
        x = 80 + k * 76
        y = 560 + (k % 3) * 24
        d.ellipse((x - 20, y - 64, x + 20, y - 24), fill=(16, 37, 48), outline=(74, 105, 116), width=2)
        d.rounded_rectangle((x - 28, y - 20, x + 28, y + 95), 16, fill=(16, 37, 48), outline=(74, 105, 116), width=2)
        d.line((x - 18, y - 64 - 46, x - 18, y - 64), fill=(190, 200, 190), width=4)
        sign = (x - 72, y - 142, x + 36, y - 84)
        d.rounded_rectangle(sign, 6, fill=mix((224, 220, 205), accent, 0.12), outline=(55, 80, 90), width=2)
        d.line((x - 58, y - 126, x + 20, y - 126), fill=(50, 68, 78), width=5)
        d.line((x - 58, y - 108, x + 4, y - 108), fill=(50, 68, 78), width=5)
    for k in range(6):
        x = 100 + k * 104
        d.line((x, 716, x + 90, 716), fill=(23, 55, 68), width=4)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  PROTEST / PUBLIC REACTION", accent)


def draw_culture(im, d, item, p, accent):
    # stage lights, curtain and microphone; no national symbols used
    for k in range(4):
        d.polygon([(80 + k * 190, 300), (100 + k * 190, 300), (360 + (k - 1.5) * 100, 710), (360 + (k - 1.5) * 100 - 70, 710)], fill=mix((29, 72, 90), accent, 0.1 + k * 0.04))
    d.rounded_rectangle((290, 390, 430, 600), 28, fill=(22, 55, 68), outline=accent, width=4)
    d.rounded_rectangle((284, 430, 300, 560), 8, fill=GOLD)
    d.rounded_rectangle((420, 430, 436, 560), 8, fill=GOLD)
    d.line((360, 600, 360, 680), fill=(190, 200, 197), width=9)
    d.line((300, 680, 420, 680), fill=(190, 200, 197), width=9)
    for k in range(5):
        d.arc((120 + k * 14, 470 + k * 12, 600 - k * 14, 700 + k * 12), 200, 340, fill=mix(accent, (30, 65, 80), 0.35), width=2)
    _scene_label(d, "ORIGINAL ILLUSTRATION  •  CULTURE / BROADCAST", accent)


def draw_topic_symbol(im,d,item,p,accent,kind):
    """Original, labeled conceptual icon with no event depiction, numeric chart or geography."""
    box=(100,347,620,714)
    rounded(d,box,25,(9,28,40),outline=(67,109,124),width=3)
    cx,cy=360,520
    if kind=="health":
        radius=120+int(15*math.sin(math.pi*p))
        d.ellipse((cx-radius,cy-radius,cx+radius,cy+radius),outline=(91,125,137),width=4)
        d.rounded_rectangle((cx-35,cy-96,cx+35,cy+96),radius=12,fill=accent)
        d.rounded_rectangle((cx-96,cy-35,cx+96,cy+35),radius=12,fill=accent)
        label="HEALTH / MEDICAL NEWS"
    elif kind=="energy":
        radius=120+int(15*math.sin(math.pi*p))
        d.ellipse((cx-radius,cy-radius,cx+radius,cy+radius),outline=(91,125,137),width=4)
        d.polygon([(cx+12,cy-112),(cx-74,cy+10),(cx-10,cy+10),(cx-25,cy+112),(cx+78,cy-20),(cx+10,cy-20)],fill=accent)
        label="ENERGY / POWER"
    elif kind=="transport":
        d.line((cx-144,cy+76,cx+144,cy-76),fill=(100,134,143),width=12)
        for j in range(4):
            x=cx-144+j*96;y=cy+76-j*50
            d.ellipse((x-14,y-14,x+14,y+14),fill=accent if j<=int(p*4) else (85,117,132),outline=WHITE,width=2)
        label="TRANSPORT / MOBILITY"
    else:
        d.arc((cx-155,cy-155,cx+2,cy+2),180,355,fill=accent,width=10)
        d.arc((cx-22,cy-120,cx+155,cy+57),180,355,fill=accent,width=10)
        for j in range(4):
            x=cx-120+j*75
            dy=int(20*((p*2+j*.25)%1))
            d.line((x,cy+35+dy,x-14,cy+78+dy),fill=(105,158,177),width=7)
        label="WEATHER / CONDITIONS"
    _scene_label(d,label+"  •  ILLUSTRATION",accent)

SCENE_DRAW = {
    "space": draw_space,
    "science": draw_space,
    "phone": draw_phone,
    "parliament": draw_parliament,
    "map_tanker": draw_tanker,
    "map_weather": draw_generic,
    "trade_chip": draw_trade_chip,
    "documents": draw_documents,
    "crypto": draw_crypto,
    "console": draw_console,
    "finance": draw_finance,
    "data_breach": draw_data_breach,
    "screen": draw_screen,
    "protest": draw_protest,
    "culture": draw_culture,
    "generic": draw_generic,
    **{k:(lambda im,d,item,p,accent,k=k:draw_topic_symbol(im,d,item,p,accent,k)) for k in ("health","energy","transport","weather")},
}
SCENE_LABEL = {
    "map_tanker": "TANKER / PORT / SHIPPING",
    "map_weather": "FLOOD / ROUTE",
    "trade_chip": "RARE EARTH / CHIPS",
    "space": "SPACE / SCIENCE",
    "science": "SCIENCE / RESEARCH",
    "phone": "SECURITY UPDATE",
    "parliament": "PARLIAMENT / BILL",
    "documents": "DOCUMENTS / REPORTING",
    "crypto": "CRYPTO / PROBE",
    "console": "GAMING / AI",
    "finance": "ECONOMY / INSTITUTIONS",
    "data_breach": "DATA BREACH / SECURITY",
    "screen": "SMART TV / INTERFACE",
    "protest": "PROTEST / PUBLIC REACTION",
    "culture": "CULTURE / BROADCAST",
    "generic": "LIVE NEWS",
    "health":"HEALTH / MEDICAL NEWS", "energy":"ENERGY / POWER", "transport":"TRANSPORT / MOBILITY", "weather":"WEATHER / CONDITIONS",
}


def draw_scene(im, d, item, p, accent, idx):
    plan=derive_plan(item)
    if plan:
        import sys
        draw_illustration(im,d,item,p,accent,sys.modules[__name__],plan)
        return
    scene = item.get("visual_scene") or "generic"
    countries = item.get("map_countries") or []
    if scene in MAP_SCENES and countries and MAP_FEATURES:
        draw_map(im, d, item, p, accent, idx)
        return
    if scene == "map_weather":
        draw_generic(im, d, item, p, accent)
    elif scene == "map_tanker":
        draw_tanker(im, d, item, p, accent)
    elif scene == "trade_chip":
        draw_trade_chip(im, d, item, p, accent)
    else:
        SCENE_DRAW.get(scene, draw_generic)(im, d, item, p, accent)


# ---------------- frame composition ----------------

def media_background(item):
    """Load an allowlisted real photo and put a cinematic dark scrim over it."""
    m = item.get("media") or {}
    rel = m.get("path")
    if not rel:
        return None
    p = P / rel
    if not p.exists():
        return None
    try:
        img = Image.open(p).convert("RGB")
        img = ImageOps.fit(img, (W, H), method=Image.Resampling.LANCZOS)
    except Exception:
        return None
    arr = np.asarray(img).astype(np.float32)
    y = np.linspace(0, 1, H)[:, None]
    # strong top/bottom scrims, slightly tinted toward the brand navy
    alpha = 0.42 + 0.33 * np.clip((0.30 - y) / 0.30, 0, 1) + 0.28 * np.clip((y - 0.56) / 0.36, 0, 1)
    arr = arr * (1 - alpha[:, :, None]) + np.array([4, 13, 22], dtype=np.float32) * alpha[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")


def header(d, rank, category, date_label, accent):
    text(d, 36, 31, "INFORMALBUFF", 27, "bold", WHITE, 320)
    text(d, 684, 38, date_label, 18, "mono", MUTED, 250, "ra")
    d.line((36, 82, 684, 82), fill=(104, 132, 143), width=1)
    text(d, 36, 97, category, 20, "mono", accent, 430)
    if rank:
        text(d, 684, 94, f"{rank:02d}/10", 24, "mono", GOLD, 130, "ra")


def progress(d, idx, p, source_label, accent):
    d.line((38, 1150, 682, 1150), fill=(91, 111, 121), width=1)
    text(d, 38, 1162, source_label, 18, "mono", MUTED, 644)
    for j in range(10):
        x = 38 + j * 65
        d.rounded_rectangle((x, 1208, x + 55, 1215), 3, fill=(56, 73, 79))
        if j < idx - 1:
            d.rounded_rectangle((x, 1208, x + 55, 1215), 3, fill=accent)
        elif j == idx - 1:
            d.rounded_rectangle((x, 1208, x + max(2, int(55 * max(0.03, p))), 1215), 3, fill=GOLD)


def fact_block(d, item, accent):
    plan=derive_plan(item)
    if plan:
        label="ELECTRIC FERRY" if plan["motif"]=="electric_ferry" else "READING ROOM"
        text(d,38,742,label,68,"display",accent,644,minsize=40)
        text(d,40,826,"SOURCE-GROUNDED ILLUSTRATION  •  NOT EVENT FOOTAGE",18,"mono",MUTED,640)
        return
    facts = item.get("facts") or []
    if facts:
        f = facts[0]
        text(d, 38, 730, f.get("value", ""), 100, "display", GOLD, maxw=644, minsize=50)
        text(d, 40, 834, f"VERIFIED FIGURE  •  {item.get('publisher','')}", 18, "mono", accent, 640)
        block(d, 40, 858, f.get("context", ""), "body", 22, MUTED, 630, max_lines=2, line_gap=1.12, minsize=19)
        return
    label = SCENE_LABEL.get(item.get("visual_scene") or "generic", "LIVE NEWS")
    text(d, 38, 742, label, 68, "display", accent, 644, minsize=40)
    if item.get("media"):
        m = item["media"]
        text(d, 40, 826, f"ILLUSTRATIVE RIGHTS-CLEARED PHOTO  •  {m.get('license','').upper()} {m.get('license_version','')}  •  NOT EVENT FOOTAGE", 18, "mono", MUTED, 640)
    else:
        text(d, 40, 826, "ORIGINAL ILLUSTRATION  •  NO EVENT FOOTAGE", 18, "mono", MUTED, 640)


def caption_block(d, item, accent):
    d.rectangle((40, 930, 45, 966), fill=accent)
    text(d, 58, 929, "LIVE NARRATION", 18, "mono", accent, 300)
    block(d, 58, 960, item.get("spoken", ""), "body", 28, WHITE, 616, max_lines=3, line_gap=1.12, minsize=23)


def story_frame(idx: int, item: dict, p: float, brief: dict):
    accent = ACC[(idx - 1) % len(ACC)]
    media = media_background(item)
    im = media if media is not None else BGS[(idx - 1) % len(BGS)].copy()
    d = ImageDraw.Draw(im)
    header(d, idx, item.get("category", "NEWS"), brief.get("date_label", ""), accent)
    block(d, 38, 132, item.get("head", ""), "display", 48, WHITE, 644, max_lines=3, line_gap=0.99, minsize=34)
    if media is not None:
        m = item.get("media") or {}
        text(d, 38, ART_BOTTOM - 32, f"PHOTO: {m.get('attribution','')}  •  NOT EVENT FOOTAGE", 18, "mono", MUTED, 644)
    else:
        draw_scene(im, d, item, p, accent, idx)
    fact_block(d, item, accent)
    caption_block(d, item, accent)
    if p < 0.07:
        q = eas(p / 0.07)
        d.rectangle((0, 137, 2 + int(190 * q), 141), fill=accent)
    progress(d, idx, p, f"{item.get('publisher','')}  •  {item.get('published_label','')}", accent)
    return im


def opening_frame(brief: dict, p: float):
    accent = (86, 211, 204)
    im = make_bg(accent, 99)
    d = ImageDraw.Draw(im)
    header(d, 0, "LIVE NEWS EDITION", brief.get("date_label", ""), TEAL)
    text(d, 38, 136, "FRESH FEED  •  VERIFIED SOURCES  •  ORIGINAL MAPS + ILLUSTRATIONS", 18, "mono", TEAL, 644)
    text(d, 32, 180, "TOP 10", 166, "display", WHITE, 650)
    text(d, 36, 330, "LIVE NEWS", 88, "display", GOLD, 640)
    rounded(d, (40, 458, 680, 818), 16, (5, 18, 28), outline=(80, 112, 124), width=2)
    text(d, 58, 476, "TODAY'S HOOK", 17, "mono", accent, 280)
    block(d, 58, 512, brief.get("hook", ""), "bold", 29, WHITE, 604, max_lines=6, line_gap=1.17, minsize=23)
    text(d, 40, 856, "10 STORIES IN ONE MINUTE", 30, "display", TEAL, 640)
    cats = "  •  ".join(str(i.get("category", "")) for i in brief.get("items", [])[:5])
    text(d, 40, 902, cats, 18, "mono", MUTED, 644)
    cats2 = "  •  ".join(str(i.get("category", "")) for i in brief.get("items", [])[5:])
    text(d, 40, 932, cats2, 18, "mono", MUTED, 644)
    rounded(d, (40, 1000, 680, 1066), 10, (8, 26, 36), outline=(59, 96, 108), width=1)
    text(d, 60, 1019, "PRIVATE LIVE TEST  •  NOT FOR PUBLISHING", 19, "bold", GOLD, 590)
    progress(d, 1, 0.04 + 0.08 * p, f"{brief.get('date_label','')}  •  LIVE FEED", accent)
    return im


def ending_frame(brief: dict, p: float):
    accent = (92, 203, 194)
    im = make_bg(accent, 42)
    d = ImageDraw.Draw(im)
    header(d, 0, "LIVE NEWS EDITION", brief.get("date_label", ""), TEAL)
    text(d, 36, 210, "BRIEFING", 114, "display", WHITE, 650)
    text(d, 36, 328, "COMPLETE.", 116, "display", GOLD, 650)
    text(d, 40, 492, "10 / 10  •  LIVE FEED", 25, "mono", TEAL, 640)
    for j in range(10):
        x = 40 + j * 63
        d.rounded_rectangle((x, 558, x + 52, 568), 3, fill=ACC[j])
    text(d, 40, 638, "Every story is cited.", 48, "display", WHITE, 640)
    block(d, 40, 712, "Sources, dates, licences and attribution are recorded in the rights ledger.", "body", 25, MUTED, 630, max_lines=2)
    rounded(d, (40, 850, 680, 920), 10, (8, 26, 36), outline=(63, 98, 108), width=1)
    text(d, 60, 870, "PRIVATE LIVE TEST  •  NOT FOR PUBLISHING", 20, "bold", GOLD, 590)
    text(d, 40, 968, brief.get("date_label", ""), 23, "mono", MUTED, 640)
    progress(d, 10, 1.0, "ALL TEN STORIES  •  SOURCES IN RIGHTS LEDGER", accent)
    return im


def cover(brief: dict):
    item = brief["items"][0]
    accent = ACC[0]
    im = media_background(item)
    if im is None:
        im = BGS[0].copy()
        tmp = ImageDraw.Draw(im)
        if item.get("visual_scene")=="generic":
            rounded(tmp,(40,325,680,706),20,(8,25,35),outline=(70,110,120),width=2)
            text(tmp,62,370,"TODAY’S LEAD",23,"mono",accent,590)
            text(tmp,62,445,str(item.get("category") or "NEWS").upper(),96,"display",WHITE,590,minsize=50)
            text(tmp,62,630,"VERIFIED BRIEFING  •  NO EVENT FOOTAGE",18,"mono",MUTED,590)
        else:
            draw_scene(im, tmp, item, 0.42, accent, 1)
    d = ImageDraw.Draw(im)
    for yy in range(0, 330, 4):
        d.line((0, yy, W, yy), fill=mix((4, 14, 23), (6, 18, 27), yy / 330))
    text(d, 36, 31, "INFORMALBUFF", 28, "bold", WHITE, 300)
    text(d, 684, 38, brief.get("date_label", ""), 17, "mono", MUTED, 240, "ra")
    d.line((36, 84, 684, 84), fill=(150, 187, 193), width=1)
    text(d, 36, 104, "LIVE NEWS EDITION", 19, "mono", TEAL, 430)
    text(d, 34, 112, "TOP 10", 104, "display", WHITE, 650)
    text(d, 36, 238, "NEWS TODAY", 52, "display", GOLD, 650)
    hook = cover_tagline(item)
    size = 36
    lines = wrapped(hook, "bold", size, 600)
    while len(lines) > 3 and size > 22:
        size -= 1
        lines = wrapped(hook, "bold", size, 600)
    card_bottom = min(1050, max(930, 800 + len(lines) * int(size * 1.16) + 96))
    rounded(d, (38, 742, 682, card_bottom), 16, (5, 18, 28), outline=(95, 125, 132), width=2)
    text(d, 58, 762, "TODAY'S LIVE FEED", 18, "mono", accent, 300)
    block(d, 58, 800, hook, "bold", size, WHITE, 600, max_lines=3, line_gap=1.16, minsize=22)
    text(d, 58, card_bottom - 46, "10 STORIES  •  VERIFIED SOURCES  •  SOURCE-LINKED", 18, "mono", TEAL, 590)
    text(d, 38, 1110, "ORIGINAL MAPS + ILLUSTRATIONS  •  RIGHTS LEDGER RECORDED", 17, "mono", MUTED, 644)
    text(d, 38, 1162, "PRIVATE TEST  •  NOT FOR PUBLISHING", 19, "bold", GOLD, 640)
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
