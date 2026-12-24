#!/usr/bin/env python3
"""16:9 1920x1080 long-form briefing renderer (5-8 min documentary style)."""
from __future__ import annotations

import json
import math
import os
import pathlib
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageOps

import render_live as r
from caption_policy import cover_tagline

P = pathlib.Path(__file__).resolve().parent
W, H, FPS = 1280, 720, 30
WHITE, MUTED, GOLD, TEAL = r.WHITE, r.MUTED, r.GOLD, r.TEAL


def text(d, x, y, s, size, kind="body", color=WHITE, maxw=600, anchor=None, minsize=18):
    while r.font(kind, size).getlength(s) > maxw and size > minsize:
        size -= 1
    d.text((x, y), s, font=r.font(kind, size), fill=color, anchor=anchor)


def block(d, x, y, s, kind, size, color, maxw, max_lines=4, line_gap=1.1, minsize=20):
    while size > minsize and len(r.wrapped(s, kind, size, maxw)) > max_lines:
        size -= 2
    lines = r.wrapped(s, kind, size, maxw)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" ,;:") + "…"
    lh = int(size * line_gap)
    for i, line in enumerate(lines):
        d.text((x, y + i * lh), line, font=r.font(kind, size), fill=color)
    return y + len(lines) * lh


def wide_bg(accent, seed):
    y, x = np.mgrid[0:H, 0:W]
    rad = ((x - W * 0.67) / (W * 0.55)) ** 2 + ((y - H * 0.5) / (H * 0.75)) ** 2
    g = np.maximum(0, 1 - np.sqrt(rad)) ** 1.6
    arr = np.empty((H, W, 3), np.uint8)
    for j, base in enumerate((4, 12, 21)):
        arr[:, :, j] = np.clip(base + g * accent[j] * 0.22, 0, 255)
    return Image.fromarray(arr, "RGB")


def media_bg(seg):
    m = seg.get("media") or {}
    rel = m.get("path")
    if not rel:
        return None
    p = P / rel
    if not p.exists():
        return None
    try:
        im = ImageOps.fit(Image.open(p).convert("RGB"), (W, H), method=Image.Resampling.LANCZOS)
    except Exception:
        return None
    arr = np.asarray(im).astype(np.float32)
    xx = np.linspace(0, 1, W)[None, :]
    alpha = 0.30 + 0.60 * np.clip((0.50 - xx) / 0.50, 0, 1)
    arr = arr * (1 - alpha[:, :, None]) + np.array([4, 13, 22], dtype=np.float32) * alpha[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")


def draw_wide_map(im, d, seg, p, accent, box=None):
    x0, y0, x1, y1 = box or (680, 110, 1235, 610)
    d.rectangle((x0, y0, x1, y1), fill=(4, 22, 32))
    selected = [r.MAP_BY_NAME[c] for c in (seg.get("map_countries") or []) if c in r.MAP_BY_NAME][:2]
    if not selected:
        return
    minlon = min(f["bbox"][0] for f in selected)
    minlat = min(f["bbox"][1] for f in selected)
    maxlon = max(f["bbox"][2] for f in selected)
    maxlat = max(f["bbox"][3] for f in selected)
    if maxlon - minlon < 20:
        c = (minlon + maxlon) / 2
        minlon, maxlon = c - 11, c + 11
    if maxlat - minlat < 16:
        c = (minlat + maxlat) / 2
        minlat, maxlat = c - 9, c + 9
    mx, my = (maxlon - minlon) * .2 + 2, (maxlat - minlat) * .2 + 2
    bounds = (max(-180, minlon - mx), max(-60, minlat - my), min(180, maxlon + mx), min(85, maxlat + my))

    def proj(lon, lat):
        return (x0 + (lon - bounds[0]) / (bounds[2] - bounds[0]) * (x1 - x0),
                y0 + (bounds[3] - lat) / (bounds[3] - bounds[1]) * (y1 - y0))

    sel = {f["name"] for f in selected}
    for feat in r.MAP_FEATURES:
        if feat["name"] == "Antarctica":
            continue
        for ring in feat["rings"]:
            pts = [proj(lon, lat) for lon, lat in ring]
            if not any(x0 - 80 <= x <= x1 + 80 and y0 - 80 <= y <= y1 + 80 for x, y in pts):
                continue
            if feat["name"] in sel:
                d.polygon(pts, fill=r.mix(accent, (12, 42, 54), .2), outline=accent)
                d.line(pts + [pts[0]], fill=accent, width=2)
            else:
                d.polygon(pts, fill=(10, 35, 46), outline=(24, 61, 76))
    for feat in selected:
        cx, cy = proj(*feat["centroid"])
        rad = 8 + 10 * ((p * 2) % 1)
        d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=accent, width=2)
        d.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=GOLD)
        text(d, cx, cy + 16, r.SHORT_NAMES.get(feat["name"], feat["name"]).upper(), 20, "bold", WHITE, 240, "ma")
    text(d, x0 + 14, y1 - 24, "MAP: NATURAL EARTH (PUBLIC DOMAIN)", 17, "mono", MUTED, 520)


def wide_illustration(im, d, seg, p, accent, box=(710,110,1235,610)):
    """Reuse real story-specific code scenes, or a verified-source dossier; no generic rings/charts."""
    scene=seg.get("visual_scene") or "generic"
    x0,y0,x1,y1=box
    d.rounded_rectangle(box,14,fill=(5,22,32),outline=(62,105,118),width=2)
    if scene=="generic" and not r.derive_plan(seg):
        text(d,x0+22,y0+20,"SOURCE DOSSIER",20,"mono",accent,x1-x0-44)
        text(d,x0+22,y0+60,str(seg.get("publisher") or "Verified source"),30,"bold",WHITE,x1-x0-44,minsize=19)
        d.line((x0+22,y0+105,x1-22,y0+105),fill=(65,105,120),width=2)
        ctx=str((seg.get("texts") or [seg.get("head") or "Verified briefing"])[0])
        block(d,x0+22,y0+128,ctx,"body",24,MUTED,x1-x0-44,max_lines=max(2,min(5,(y1-y0-174)//30)),line_gap=1.12,minsize=19)
        text(d,x0+22,y1-36,"VERIFIED CONTEXT  •  NO EVENT FOOTAGE",18,"mono",accent,x1-x0-44)
        return
    # Use the corresponding original short-form scene instead of a repeated abstract motif.
    portrait=r.BGS[(max(1,seg.get("rank") or 1)-1)%len(r.BGS)].copy()
    pd=ImageDraw.Draw(portrait)
    r.draw_scene(portrait,pd,seg,p,accent,seg.get("rank") or 1)
    strip=portrait.crop((0,r.ART_TOP,r.W,r.ART_BOTTOM))
    strip=ImageOps.contain(strip,(x1-x0-24,y1-y0-56),Image.Resampling.LANCZOS)
    im.paste(strip,(x0+(x1-x0-strip.width)//2,y0+10+(y1-y0-56-strip.height)//2))
    text(d,x0+20,y1-36,"ORIGINAL SCENE  •  NOT EVENT FOOTAGE",18,"mono",MUTED,x1-x0-40)


def segment_context(seg):
    texts = seg.get("texts") or []
    if len(texts) <= 1:
        return ""
    return " ".join(texts[1:])


def build_base(seg, idx, total_stories, brief):
    accent = r.ACC[(max(1, seg.get("rank") or 1) - 1) % len(r.ACC)]
    im = media_bg(seg)
    if im is None:
        im = wide_bg(accent, seg.get("rank") or 99)
        d0 = ImageDraw.Draw(im)
        if seg.get("map_countries") and seg.get("visual_scene") in {"map_weather","map_geo","map_tanker","trade_chip"}:
            draw_wide_map(im, d0, seg, 0.4, accent)
        else:
            # leave right side for illustration
            d0 = ImageDraw.Draw(im)
            draw_wide_ill = wide_illustration
            draw_wide_ill(im, d0, seg, 0.4, accent)
    d = ImageDraw.Draw(im)
    # left text panel scrim for readability (ends before the right inset so labels are never clipped)
    d.rectangle((0, 0, 700, H), fill=(4, 14, 23))
    text(d, 44, 28, "INFORMALBUFF", 28, "bold", WHITE, 320)
    text(d, 676, 36, brief.get("date_label", ""), 18, "mono", MUTED, 240, "ra")
    d.line((44, 82, 676, 82), fill=(94, 124, 136), width=1)
    if seg["kind"] == "story":
        text(d, 44, 98, f"{seg.get('category','NEWS')}  •  {seg['rank']:02d} OF {total_stories}", 20, "mono", accent, 620)
        y = block(d, 44, 140, seg.get("head", ""), "display", 50, WHITE, 630, max_lines=3, line_gap=1.0, minsize=34)
        ctx = segment_context(seg)
        if ctx:
            block(d, 44, max(300, y + 18), ctx, "body", 24, MUTED, 620, max_lines=8, line_gap=1.15, minsize=20)
    elif seg["kind"] == "intro":
        text(d, 44, 104, "EVENING DOCUMENTARY BRIEFING", 22, "mono", accent, 620)
        text(d, 44, 152, "THE DAY IN 10 STORIES", 76, "display", WHITE, 630, minsize=46)
        block(d, 44, 280, " ".join(seg.get("texts") or []), "body", 28, MUTED, 620, max_lines=6, line_gap=1.18)
    else:
        text(d, 44, 104, "BRIEFING COMPLETE", 22, "mono", accent, 620)
        text(d, 44, 160, "THE DAY IN 10 STORIES", 72, "display", WHITE, 630, minsize=44)
        block(d, 44, 300, " ".join(seg.get("texts") or []), "body", 28, MUTED, 620, max_lines=6, line_gap=1.18)
    # footer source line + progress
    d.line((44, 630, 1236, 630), fill=(84, 108, 120), width=1)
    src = seg.get("publisher") or ("InformalBuff" if seg["kind"] != "story" else "Source")
    lab = seg.get("published_label") or ""
    text(d, 44, 646, (f"{src}  •  {lab}" if lab else src), 18, "mono", MUTED, 760)
    text(d, 1236, 646, "PRIVATE QA  •  PUBLISHING DISABLED", 18, "bold", GOLD, 520, "ra")
    # progress segments (10 stories)
    for j in range(total_stories):
        x = 44 + j * 58
        d.rounded_rectangle((x, 690, x + 48, 698), 3, fill=(56, 73, 79))
        if seg["kind"] == "story":
            if j < seg["rank"] - 1:
                d.rounded_rectangle((x, 690, x + 48, 698), 3, fill=accent)
            elif j == seg["rank"] - 1:
                d.rounded_rectangle((x, 690, x + 48, 698), 3, fill=GOLD)
        elif seg["kind"] == "outro":
            d.rounded_rectangle((x, 690, x + 48, 698), 3, fill=accent)
    return im


def cover(long_brief):
    seg = next((s for s in long_brief["segments"] if s["kind"] == "story"), long_brief["segments"][0])
    accent = r.ACC[(max(1, seg.get("rank") or 1) - 1) % len(r.ACC)]
    im = media_bg(seg)
    if im is None:
        im = wide_bg(accent, 7)
        d0 = ImageDraw.Draw(im)
        if seg.get("map_countries"):
            draw_wide_map(im, d0, seg, .45, accent, box=(680, 310, 1235, 560))
        else:
            wide_illustration(im, d0, seg, .45, accent,box=(685,310,1235,555))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 1280, 300), fill=(4, 14, 23))
    d.rectangle((0, 560, 1280, 720), fill=(4, 14, 23))
    text(d, 48, 38, "INFORMALBUFF", 36, "bold", WHITE, 400)
    text(d, 1232, 48, long_brief.get("date_label", ""), 22, "mono", MUTED, 280, "ra")
    text(d, 48, 104, "EVENING DOCUMENTARY BRIEFING", 24, "mono", TEAL, 900)
    text(d, 46, 152, "THE DAY IN 10 STORIES", 84, "display", WHITE, 1180, minsize=56)
    d.rounded_rectangle((40,312,655,548),14,fill=(4,14,23),outline=(65,103,115),width=2)
    text(d,62,332,"TODAY’S LEAD STORY",22,"mono",TEAL,570)
    block(d,62,378,cover_tagline(seg),"display",45,WHITE,565,max_lines=3,line_gap=1.02,minsize=32)
    text(d, 48, 590, "CONTEXT  •  VERIFIED SOURCES  •  RIGHTS LEDGER", 24, "mono", TEAL, 1100)
    text(d, 48, 650, "PRIVATE QA  •  PUBLISHING DISABLED", 24, "bold", GOLD, 800)
    im.resize((1920, 1080), Image.Resampling.LANCZOS).save(P / "long-cover.jpg", quality=95)


def main():
    brief = json.loads((P / "long-brief.json").read_text())
    live = json.loads((P / "live-brief.json").read_text())
    timing = json.loads((P / "long-timing.json").read_text())
    total_stories = len([i for i in live.get("items") or []])
    cover(brief)
    out = P / "Long-Picture.mp4"
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-vf", "scale=1920:1080:flags=lanczos", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-threads", "4",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE,
    )
    previous=None
    for seg in brief["segments"]:
        idx=seg["index"]
        start,end=float(timing["segment_starts"][idx]),float(timing["segment_ends"][idx])
        num=max(1,round((end-start)*FPS))
        line_ids=[j for j,k in enumerate(timing["line_segments"]) if k==idx]
        bases={};views={}
        for j in line_ids:
            view=dict(seg)
            if seg["kind"]=="story":
                # Show the currently narrated sentence, not a dense wall of all article text.
                view["texts"]=[seg.get("head",""),timing["script"][j]]
                view["spoken"]=timing["script"][j]
            views[j]=view
            bases[j]=build_base(view,idx,total_stories,brief)
        base=build_base(seg,idx,total_stories,brief) if not bases else bases[line_ids[0]]
        for i in range(num):
            position=start+i/FPS
            eligible=[j for j in line_ids if float(timing["starts"][j])<=position+.02]
            if eligible:base=bases[eligible[-1]]
            frame=base.copy()
            # Animate only validated evidence-grounded motifs; other visual paths unchanged.
            if seg["kind"]=="story" and not seg.get("media") and r.derive_plan(seg):
                active=views[eligible[-1]] if eligible else (views[line_ids[0]] if line_ids else seg)
                q=i/max(1,num-1)
                accent=r.ACC[(max(1,seg.get("rank") or 1)-1)%len(r.ACC)]
                wide_illustration(frame,ImageDraw.Draw(frame),active,q,accent)
            # Short cross-dissolve between story compositions; no duplicated article media.
            if previous is not None and i<8:
                frame=Image.blend(previous,frame,(i+1)/8)
            d=ImageDraw.Draw(frame)
            q=i/max(1,num-1)
            d.rectangle((44,620,44+int(1220*q),624),fill=r.ACC[(max(1,seg.get("rank") or 1)-1)%len(r.ACC)])
            proc.stdin.write(frame.tobytes())
        previous=base
        print("SEG",idx,seg["kind"],num,round(end-start,1),flush=True)
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0 or not out.exists() or out.stat().st_size < 10000:
        raise SystemExit(f"long picture failed rc={rc}")
    print("LONG_PICTURE_READY", out.stat().st_size, flush=True)


if __name__ == "__main__":
    main()
