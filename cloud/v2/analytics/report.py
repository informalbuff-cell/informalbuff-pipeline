"""Compute age-normalized fixture analytics; never calls Buffer Insights."""
from __future__ import annotations

import json
from pathlib import Path


def normalized_metrics(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        age = r.get("age_hours")
        views = r.get("views")
        engagements = r.get("engagements")
        missing = age is None or views is None or engagements is None
        out.append({
            **r,
            "missing": missing,
            "engagement_rate": (engagements / views) if (not missing and views) else None,
            "views_per_day": (views / (age / 24)) if (not missing and age) else None,
            "stale": bool(r.get("stale")),
            "metric_timestamp": r.get("captured_at"),
        })
    return out


def variant_summary(rows: list[dict]) -> dict:
    by = {}
    for r in normalized_metrics(rows):
        if r["missing"] or r["engagement_rate"] is None:
            continue
        key = (r.get("variant"), r.get("channel"))
        by.setdefault(key, {"variant": key[0], "channel": key[1], "samples": 0, "engagement_rate_sum": 0.0})
        by[key]["samples"] += 1
        by[key]["engagement_rate_sum"] += r["engagement_rate"]
    result = []
    for v in by.values():
        result.append({
            "variant": v["variant"], "channel": v["channel"], "samples": v["samples"],
            "mean_engagement_rate": round(v["engagement_rate_sum"] / v["samples"], 6),
        })
    return {"by_variant_channel": sorted(result, key=lambda x: -x["mean_engagement_rate"]),
            "note": "Fixture/mock only. Buffer Insights free retention is 30 days; do not assume revenue or full retention."}


def load_fixture(path: Path) -> dict:
    return json.loads(Path(path).read_text())


if __name__ == "__main__":
    p = Path(__file__).resolve().parent / "fixtures" / "metrics-fixture.json"
    data = load_fixture(p)
    print(json.dumps({"normalized": normalized_metrics(data["editions"]), "summary": variant_summary(data["editions"])}, indent=2))
