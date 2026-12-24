#!/usr/bin/env python3
"""Build a 5-8 minute 16:9 documentary-style script from the live brief.

Only literal sentences already verified in the fetched article body are used for
added context; no invented facts. Segment order follows the live brief.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def build_long_brief(brief: dict, out_path: Path) -> dict:
    segments = []
    lines = []

    def add_seg(kind, title, item, texts):
        idx = len(segments)
        seg = {"index": idx, "kind": kind, "title": title, "texts": texts}
        if item:
            seg.update({k: item.get(k) for k in ("rank", "category", "head", "publisher", "url", "published_label",
                                                  "visual_scene", "map_countries", "facts", "media", "visual_type",
                                                  "visual_license", "visual_attribution", "verification")})
            seg["segment_sources"] = item.get("context_sentences") or []
            seg["context_sentences"] = seg["segment_sources"]
        segments.append(seg)
        for t in texts:
            lines.append({"text": t, "segment": idx})

    add_seg("intro", "InformalBuff evening briefing", None, [
        "This is the InformalBuff evening briefing. Ten verified stories, with context, sources, and rights-cleared visuals."
    ])
    for i, item in enumerate(brief.get("items") or [], 1):
        title = " ".join((item.get("head") or "").split()).strip().rstrip(".")
        texts = [title + "."]
        ctx = item.get("context_sentences") or []
        chosen = [c.get("text") for c in ctx if c.get("text") and c.get("verified")]
        # keep total segment narration around 55-85 words
        used = 0
        for s in chosen:
            if used >= 2 and len(" ".join(texts).split()) > 58:
                break
            texts.append(s)
            used += 1
            if len(texts) >= 4:
                break
        if len(texts) == 1:
            texts.append(f"Reporting by {item.get('publisher') or 'the source'}.")
        add_seg("story", f"Story {i:02d} • {item.get('category', 'NEWS')}", item, texts)
    add_seg("outro", "Briefing complete", None, [
        "That is the briefing. Every story, source, and licence is recorded in the companion rights ledger. Stay curious."
    ])
    long_brief = {
        "kind": "long_v2",
        "edition": brief.get("edition"),
        "date_label": brief.get("date_label"),
        "generated_at": brief.get("generated_at"),
        "hook": brief.get("hook"),
        "segments": segments,
        "lines": lines,
        "word_count": sum(len(l["text"].split()) for l in lines),
    }
    out_path.write_text(json.dumps(long_brief, indent=2, ensure_ascii=False) + "\n")
    return long_brief


if __name__ == "__main__":
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    print(json.dumps(build_long_brief(json.loads(src.read_text()), dst), indent=2)[:1200])
