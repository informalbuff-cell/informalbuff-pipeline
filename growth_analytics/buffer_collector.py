"""Optional independent read-only Buffer GraphQL collector; never posts or uploads.
Live access requires owner's personal API key with insightsRead, postsRead,
and account/channel read permission. API is experimental. Public output is
operational status only; do not expose private numbers in public CI logs.
"""
import argparse, json, os, statistics, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path
from growth_agent import analyze, stamp, num

ENDPOINT="https://api.buffer.com"
ORG="query AccountOrgs { account { organizations { id } } }"
CHANNELS="query Channels($org: OrganizationId!) { channels(input:{organizationId:$org}) {id name displayName service} }"
POSTS="query PostMetrics($input:PostsInput!,$after:String){posts(first:50,after:$after,input:$input){edges{node{id channelId sentAt metrics{type value unit} metricsUpdatedAt}} pageInfo{endCursor hasNextPage}}}"
EXPECTED={"instagram":{"informalbuff"},"facebook":{"informalbuff"},"youtube":{"informalbuff"}}
COUNT_KEYS={"views","reach","impressions","likes","comments","shares","saves","reactions","reposts","clicks","follows"}
class CollectorError(Exception): pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def norm(s): return "".join(c for c in str(s or "").lower() if c.isalnum())

def http_graph(key,query,variables):
    if query not in (ORG,CHANNELS,POSTS): raise CollectorError("blocked_query")
    request=urllib.request.Request(ENDPOINT,data=json.dumps({"query":query,"variables":variables}).encode(),
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","User-Agent":"InformalBuff-growth-readonly/1"},method="POST")
    try:
        with urllib.request.build_opener(NoRedirect()).open(request,timeout=20) as response:
            body=response.read(2*1024*1024+1)
        if len(body)>2*1024*1024: raise CollectorError("oversize_response")
        result=json.loads(body)
    except urllib.error.HTTPError as e:
        if e.code in (401,403): raise CollectorError("auth_or_insights_scope_unavailable") from None
        if e.code==429: raise CollectorError("rate_limited") from None
        raise CollectorError("http_failure") from None
    except CollectorError: raise
    except Exception: raise CollectorError("connection_or_invalid_response") from None
    # Never serialize arbitrary response error text; it may contain identifiers.
    if result.get("errors"): raise CollectorError("graphql_error_or_insights_scope")
    if not isinstance(result.get("data"),dict): raise CollectorError("unexpected_schema")
    return result["data"]

def collect(graph,now=None,days=7,max_pages=10,labels=None):
    """graph is injectable for tests. Returns normalized private snapshot + reason codes."""
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None or not 1<=days<=31 or not 1<=max_pages<=10: raise ValueError("invalid collection window/budget")
    since=now-timedelta(days=days); labels=labels or {}
    sources=[];reasons=[]
    def source(platform,state,posts=None):
        sources.append({"name":"Buffer "+platform,"status":state,"observed_at":now.isoformat(),"window_start":since.isoformat(),"window_end":now.isoformat(),"posts":posts or []})
    matches={k:[] for k in EXPECTED}
    try:
        orgs=graph(ORG,{}).get("account",{}).get("organizations",[])
        if not isinstance(orgs,list):raise CollectorError("unexpected_schema")
        if len(orgs)>10:raise CollectorError("too_many_orgs")
        for org in orgs:
            o=org["id"]
            for c in graph(CHANNELS,{"org":o}).get("channels",[]):
                p=str(c.get("service") or "").lower()
                if p in EXPECTED and (norm(c.get("name")) in EXPECTED[p] or norm(c.get("displayName")) in EXPECTED[p]):
                    matches[p].append((o,c["id"]))
    except (CollectorError,KeyError,TypeError,AttributeError):
        reasons.append("channel_discovery_unavailable")
        for p in EXPECTED:source(p,"unavailable")
        return {"as_of":now.isoformat(),"sources":sources,"competitor_observations":[]},reasons
    for platform,found in matches.items():
        if len(found)!=1:
            reasons.append("missing_or_ambiguous_expected_channel");source(platform,"unavailable");continue
        org,channel=found[0];out=[];seen=set();cursor=None;partial=False;fetched=False
        try:
            for _ in range(max_pages):
                d=graph(POSTS,{"after":cursor,"input":{"organizationId":org,"filter":{"status":["sent"],"channelIds":[channel]},"sort":[{"field":"dueAt","direction":"desc"}]}}).get("posts")
                if not isinstance(d,dict) or not isinstance(d.get("edges"),list):raise CollectorError("unexpected_schema")
                fetched=True
                for edge in d["edges"]:
                    row=edge["node"]
                    if row.get("channelId")!=channel:raise CollectorError("unexpected_channel")
                    if not row.get("id") or row["id"] in seen:partial=True;continue
                    seen.add(row["id"])
                    if not row.get("sentAt"):partial=True;continue
                    try:published=stamp(row["sentAt"])
                    except (TypeError,AttributeError,ValueError):partial=True;continue
                    # 'dueAt' is scheduled time, NOT published time. Filter actual sentAt locally.
                    if not since<=published<=now:continue
                    metrics={};updated=None
                    if row.get("metricsUpdatedAt"):
                        try:updated=stamp(row["metricsUpdatedAt"])
                        except (TypeError,AttributeError,ValueError):partial=True
                    if updated and published<=updated<=now and (now-updated)<=timedelta(hours=48):
                        bad=set()
                        for metric in row.get("metrics") or []:
                            k=metric.get("type"); value=metric.get("value")
                            # Never silently map views to impressions; Instagram reactions are distinct from Facebook likes.
                            if k not in COUNT_KEYS or metric.get("unit")!="count":continue
                            if type(value) not in (int,float) or not 0<=value<=1e15 or int(value)!=value:partial=True;continue
                            if k in metrics and metrics[k]!=value:bad.add(k);partial=True
                            metrics[k]=value
                        for k in bad:metrics.pop(k,None)
                    else:
                        if row.get("metrics"):partial=True
                        updated=None
                    meta=labels.get(row["id"],{})
                    # Labels are owner-authored editorial records, not inferred from text.
                    out.append({"platform":platform,"post_id":row["id"],"published_at":published.isoformat(),
                        "metric_observed_at":updated.isoformat() if updated else None,
                        "measurement_window_hours":round((updated-published).total_seconds()/3600,3) if updated else None,
                        "format":meta.get("format"),"hook_variant":meta.get("hook_variant"),"metrics":metrics})
                info=d.get("pageInfo")
                if not isinstance(info,dict) or not isinstance(info.get("hasNextPage"),bool): raise CollectorError("unexpected_schema")
                if not info["hasNextPage"]:break
                new=info.get("endCursor")
                if not new or new==cursor:raise CollectorError("pagination_error")
                cursor=new
            else:partial=True;reasons.append("pagination_budget_reached")
        except (CollectorError,KeyError,TypeError,AttributeError,ValueError):
            if not fetched:source(platform,"unavailable");reasons.append("metrics_unavailable_or_scope");continue
            partial=True;reasons.append("incomplete_collection")
        # A complete traversal with zero rows is zero matched in Buffer only, not no publishing.
        source(platform,"partial" if partial else ("complete" if out else "zero_match"),out)
    return {"as_of":now.isoformat(),"sources":sources,"competitor_observations":[]},sorted(set(reasons))

def private_report(snapshot,reasons):
    report=analyze(snapshot)
    report["collector_warnings"]=reasons
    baseline=[]
    for s in snapshot["sources"]:
        values={}
        for row in s["posts"]:
            for k,v in row["metrics"].items():
                if v is not None:values.setdefault(k,[]).append(v)
        baseline.append({"source":s["name"],"metrics":{k:{"observed_posts":len(v),"median":statistics.median(v)} for k,v in sorted(values.items())},
            "caveat":"cumulative metrics at different elapsed post ages; descriptive only, no cross-channel comparison"})
    report["private_baselines"]=baseline
    return report

def write_private(path,data):
    # Explicit path, new file only, mode 0600; caller must choose private durable location.
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0)
    fd=os.open(path,flags,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as file:json.dump(data,file,ensure_ascii=False,indent=2)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live-read",action="store_true",help="explicitly enable known read-only API operations")
    p.add_argument("--allow-existing-key",action="store_true",help="owner approved use of existing BUFFER_API_KEY if dedicated key absent")
    p.add_argument("--private-output",type=Path,help="new mode-0600 report path outside public repository and logs")
    p.add_argument("--labels",type=Path,help="optional owner-curated private post-label JSON")
    a=p.parse_args()
    if not a.live_read:
        print("growth collector: disabled")
        return 0
    key=os.getenv("GROWTH_BUFFER_API_KEY") or (os.getenv("BUFFER_API_KEY") if a.allow_existing_key else None)
    if not key:
        print("growth collector: unavailable (authorized key not configured)")
        return 2
    if a.private_output and (os.getenv("GITHUB_ACTIONS")=="true" or a.private_output.resolve().is_relative_to(Path.cwd().resolve())):
        print("growth collector: private output denied in CI/repository; use an approved private sink")
        return 2
    try:
        labels=json.loads(a.labels.read_text()) if a.labels else {}
        snapshot,reasons=collect(lambda q,v:http_graph(key,q,v),labels=labels)
        report=private_report(snapshot,reasons)
        if a.private_output:write_private(a.private_output,report)
        available=any(s["status"] in {"complete","partial","zero_match"} for s in snapshot["sources"])
        print("growth collector: completed read-only analysis" if available else "growth collector: unavailable (permissions, channels or endpoint)")
        return 0 if available else 2
    except Exception:
        print("growth collector: controlled failure (no private details logged)")
        return 2
if __name__=="__main__":raise SystemExit(main())

