"""One-shot read-only Buffer insights scope proof. Public output is booleans only."""
import json, os
from buffer_collector import ORG, CHANNELS, POSTS, EXPECTED, norm, http_graph

def scope_probe(graph):
    result={"identity_verified":False,"analytics_scope_verified":False,"metric_coverage_verified":False}
    try:
        orgs=graph(ORG,{}).get("account",{}).get("organizations",[])
        if not isinstance(orgs,list) or len(orgs)!=1: return result
        org=orgs[0]["id"]
        channels=graph(CHANNELS,{"org":org}).get("channels",[])
        found={p:[] for p in EXPECTED}
        for c in channels:
            p=str(c.get("service") or "").lower()
            if p in found and (norm(c.get("name")) in EXPECTED[p] or norm(c.get("displayName")) in EXPECTED[p]):
                found[p].append(c["id"])
        if not all(len(v)==1 for v in found.values()): return result
        result["identity_verified"]=True
        coverage=False
        for p, matches in found.items():
            channel=matches[0]
            response=graph(POSTS,{"after":None,"input":{"organizationId":org,"filter":{"status":["sent"],"channelIds":[channel]},"sort":[{"field":"dueAt","direction":"desc"}]}}).get("posts")
            if not isinstance(response,dict) or not isinstance(response.get("edges"),list): return result
            for edge in response["edges"]:
                row=edge["node"]
                if row.get("channelId")!=channel: return result
                metrics=row.get("metrics")
                if not isinstance(metrics,list): return result
                if row.get("metricsUpdatedAt") and any(type(m.get("value")) in (int,float) for m in metrics):
                    coverage=True
        result["analytics_scope_verified"]=True
        result["metric_coverage_verified"]=coverage
    except Exception:
        # Do not print exception details, response data, channel IDs, or data counts.
        pass
    return result

def main():
    key=os.environ.get("BUFFER_API_KEY")
    result=scope_probe(lambda q,v:http_graph(key,q,v)) if key else {"identity_verified":False,"analytics_scope_verified":False,"metric_coverage_verified":False}
    print(json.dumps(result,separators=(",",":")))
    return 0 if result["analytics_scope_verified"] and result["metric_coverage_verified"] else 1

if __name__=="__main__":
    raise SystemExit(main())
