"""Read-only, offline growth analysis. Inputs are already-authorized connector exports.
No network, credentials, production imports or publisher calls. Python stdlib only.
"""
import argparse, json, statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

PLATFORMS = {"instagram", "facebook", "youtube", "telegram"}
STATES = {"complete", "partial", "zero_match", "unavailable"}
METRICS = ("views", "reach", "impressions", "likes", "comments", "shares", "saves", "avg_watch_seconds", "retention_pct")
MAX_BYTES = 1024 * 1024

def stamp(x):
    d = datetime.fromisoformat(x.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return d.astimezone(timezone.utc)

def num(x, field):
    if x is None:
        return None
    if type(x) not in (int, float) or not 0 <= x <= 1e15:
        raise ValueError("invalid metric: " + field)
    if field == "retention_pct" and x > 100:
        raise ValueError("retention percentage >100")
    return x

def analyze(data, as_of=None):
    now = stamp(as_of or data["as_of"])
    sources = []; groups = defaultdict(lambda: defaultdict(list)); seen = set()
    notes = []; research = []
    for source in data.get("sources", []):
        state = source["status"]
        if state not in STATES: raise ValueError("unknown source state")
        t = stamp(source["observed_at"]); start = stamp(source["window_start"]); end = stamp(source["window_end"])
        if not start <= end <= t <= now: raise ValueError("invalid source time range")
        rows = source.get("posts", [])
        if state in {"unavailable", "zero_match"} and rows: raise ValueError("source contradicts status")
        stale = (now-t).total_seconds() > 48*3600 or (now-end).total_seconds() > 48*3600
        usable = state in {"complete", "partial"} and not stale and bool(rows)
        summary={"source":source["name"],"status":state,"observed_at":t.isoformat(),"window_start":start.isoformat(),"window_end":end.isoformat(),"matched_rows":len(rows),"fresh_metrics":False,"stale":stale}; sources.append(summary)
        for row in rows:
            platform = row["platform"].lower()
            if platform not in PLATFORMS: raise ValueError("unknown platform")
            post_id = str(row["post_id"])
            if not post_id or (platform,post_id) in seen: raise ValueError("duplicate platform/post observation")
            seen.add((platform,post_id))
            published = stamp(row["published_at"])
            if not start <= published <= end: raise ValueError("post outside source window")
            hours = num(row.get("measurement_window_hours"),"measurement_window_hours")
            captured = stamp(row["metric_observed_at"]) if row.get("metric_observed_at") else None
            if captured and not published <= captured <= t: raise ValueError("metric capture outside publication/collection time")
            # Only equal, explicit elapsed windows and named source metrics can be compared.
            if captured and hours is not None and abs((captured-published).total_seconds()/3600-hours)>0.25:
                raise ValueError("measurement window inconsistent with timestamp")
            metrics = {k:num(row.get("metrics",{}).get(k),k) for k in METRICS}
            if usable and captured and any(value is not None for value in metrics.values()): summary["fresh_metrics"]=True
            if not usable or not captured or hours is None or hours <= 0: continue
            fmt = str(row.get("format") or "").strip()
            hook = str(row.get("hook_variant") or "").strip()
            if not fmt or not hook: continue
            for metric,value in metrics.items():
                if value is not None:
                    groups[(source["name"],platform,fmt,hours,metric)][hook].append(value)
    comparisons = []
    for (source,platform,fmt,hours,metric),variants in sorted(groups.items()):
        eligible = [{"variant":v,"n":len(xs),"median":statistics.median(xs)} for v,xs in sorted(variants.items()) if len(xs)>=3]
        if len(eligible)<2: continue
        eligible.sort(key=lambda x:(-x["median"],x["variant"]))
        comparisons.append({"source":source,"platform":platform,"format":fmt,"hours":hours,"metric":metric,"variants":eligible,"conclusion":"descriptive only; non-randomized and possible confounding"})
    for row in data.get("competitor_observations",[]):
        if row.get("access") not in {"public_direct","authorized_export"}: raise ValueError("unsupported competitor access")
        url = urlsplit(row["source_url"])
        if url.scheme!="https" or not url.hostname or url.username or url.password: raise ValueError("invalid evidence URL")
        observed=stamp(row["observed_at"])
        if observed>now: raise ValueError("future observation")
        for field in ("account","observation","experiment"):
            if not isinstance(row[field],str) or not row[field].strip() or len(row[field])>400:raise ValueError("invalid research field")
        research.append({"account":row["account"],"source_url":row["source_url"],"observed_at":observed.isoformat(),"access":row["access"],"observation":row["observation"],"experiment":row["experiment"],"confidence":"qualitative only; no reach/performance conclusion"})
    if not any(s["fresh_metrics"] for s in sources):
        notes.append({"priority":"P0","action":"Collect an authorized, timestamped export from each connected platform; verify publication count, post-level views, reach and retention availability. No performance trend is established."})
    if any(s["status"]=="zero_match" for s in sources):
        notes.append({"priority":"P0","action":"Check channel/date filters and connected account coverage; zero matched posts is a connector result, not zero reach, zero engagement or proof of no publishing."})
    if not comparisons:
        notes.append({"priority":"P1","action":"Run a labeled editorial test: compare two hook variants within the same platform, format and 24-hour measurement window. Collect at least three examples per arm; do not alter the publishing pipeline automatically."})
    else:
        notes.append({"priority":"P1","action":"Select the highest-priority within-platform metric (retention for video where available); retest observed better-performing hook in comparable conditions. Treat medians as descriptive, not causal."})
    notes.append({"priority":"P2","action":"Test one story-specific visual treatment at a time; keep topic, length and publication slot comparable. Request editorial approval before making production changes."})
    return {"as_of":now.isoformat(),"sources":sources,"comparisons":comparisons,"competitor_observations":research,"recommendations":notes,"scope":"advisory only; no publishing, production changes or private report sharing"}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--input",required=True,type=Path);p.add_argument("--as-of")
    a=p.parse_args()
    if a.input.stat().st_size>MAX_BYTES: raise ValueError("input too large")
    print(json.dumps(analyze(json.loads(a.input.read_text(encoding="utf-8")),a.as_of),ensure_ascii=False,indent=2))
if __name__=="__main__":main()

