"""Independent competitor metadata feed reader.
No default networking, no media/HTML scraping, no login or private metrics.
Enable ONLY a fixed feed after verifying documented permission for intended use.
"""
import argparse, json, os, re, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET
from urllib.parse import urlsplit
from growth_agent import stamp

YT_DOC="https://developers.google.com/youtube/data/guides/push_notifications"
YT_TERMS="https://in.youtube.com/t/terms"
ATOM="{http://www.w3.org/2005/Atom}"
YT="{http://www.youtube.com/xml/schemas/2015}"
CHANNELS={
    "vox":("Vox","UCLXo7UDZvByw2ixzpQCufnA"),
    "tldr-global":("TLDR News Global","UC-uhvujip5deVcEtLxnW8qg"),
    "reuters":("Reuters","UChqUTb7kYRX8-EiaN3XFrSQ"),
    "wsj":("The Wall Street Journal","UCK7tptUDHh-RYDsdxO1-5QQ"),
    "think-school":("Think School","UCKZozRVHRYsYHGEyNKuhhdA"),
}
MAX_BYTES=256*1024
MAX_ENTRIES=20
MAX_DAYS=14
VIDEO_ID=re.compile(r"^[A-Za-z0-9_-]{11}$")
class FeedError(Exception):pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def source_url(key):
    return "https://www.youtube.com/xml/feeds/videos.xml?channel_id="+CHANNELS[key][1]

def safe_fetch(url):
    # Fixed exact URLs only. Never follow any links from feeds or redirects.
    if url not in {source_url(k) for k in CHANNELS}:raise FeedError("not_allowlisted")
    req=urllib.request.Request(url,headers={"Accept":"application/atom+xml, application/xml, text/xml","User-Agent":"InformalBuff-growth-metadata/1.0"},method="GET")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=6) as response:
            if response.geturl()!=url:raise FeedError("redirect_refused")
            if response.headers.get_content_type() not in {"application/atom+xml","application/xml","text/xml"}:raise FeedError("not_xml")
            payload=response.read(MAX_BYTES+1)
    except FeedError:raise
    except urllib.error.HTTPError as e:
        if e.code in (401,403,429):raise FeedError("access_or_rate_limited") from None
        raise FeedError("unavailable_http") from None
    except Exception:raise FeedError("unavailable_network") from None
    if len(payload)>MAX_BYTES:raise FeedError("oversize")
    return payload

def title_style(title):
    # Transparent labels only; no semantic/clickbait or performance inference.
    first=(title.split() or [""])[0].strip("¿¡?!.:").casefold()
    if first=="why":return "why-explainer-title"
    if first=="how":return "how-explainer-title"
    if first in {"what","who","when","where","which"} or title.rstrip().endswith("?"):return "question-title"
    if first=="explained" or " explained" in title.casefold():return "explicit-explainer-title"
    return "other"

def parse_feed(payload,source,now,days=7):
    if source not in CHANNELS:raise FeedError("unknown_source")
    if not isinstance(payload,bytes) or len(payload)>MAX_BYTES:raise FeedError("invalid_payload")
    if now.tzinfo is None or not 1<=days<=MAX_DAYS:raise FeedError("invalid_window")
    name,cid=CHANNELS[source]
    try:xml=payload.decode("utf-8-sig")
    except UnicodeDecodeError:raise FeedError("unsupported_encoding") from None
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b",xml,re.I):raise FeedError("xml_declaration_refused")
    try:root=ET.fromstring(xml)
    except ET.ParseError:raise FeedError("invalid_xml") from None
    if root.tag!=ATOM+"feed":raise FeedError("not_channel_atom")
    root_id=root.findtext(YT+"channelId")
    entries=root.findall(ATOM+"entry")
    if root_id!=cid:raise FeedError("channel_identity_unverified")
    if len(entries)>MAX_ENTRIES:entries=entries[:MAX_ENTRIES];partial=True
    else:partial=False
    recent=[];seen=set()
    for entry in entries:
        if entry.findtext(YT+"channelId")!=cid:
            partial=True;continue
        vid=entry.findtext(YT+"videoId","")
        if not VIDEO_ID.fullmatch(vid) or vid in seen:
            partial=True;continue
        # Construct official watch-page URL from verified feed video ID;
        # don't follow arbitrary feed links, even if a title includes a URL.
        seen.add(vid)
        title=" ".join(entry.findtext(ATOM+"title","").split())
        if not title or len(title)>250:
            partial=True;continue
        try:published=stamp(entry.findtext(ATOM+"published"))
        except (AttributeError,TypeError,ValueError):partial=True;continue
        if published>now:partial=True;continue
        if published<now-timedelta(days=days):continue
        recent.append({"account":name,"title":title,"published_at":published.isoformat(),
            "url":"https://www.youtube.com/watch?v="+vid,"format":"video (Shorts/long-form not verified)",
            "views":None,"retention_pct":None,"reach":None,"title_style":title_style(title)})
    recent.sort(key=lambda row:row["published_at"],reverse=True)
    return {"account":name,"feed_url":source_url(source),"official_channel_url":"https://www.youtube.com/channel/"+cid,
        "observed_at":now.isoformat(),"window_start":(now-timedelta(days=days)).isoformat(),
        "window_end":now.isoformat(),"status":"partial" if partial else ("complete" if recent else "no_recent_in_feed"),
        "items":recent,"caveat":"Public upload feed is bounded and may omit items; no inferred total publishing, audience, reach, duration or performance."}

def collect(approved_sources=(),fetcher=safe_fetch,now=None,days=7):
    now=now or datetime.now(timezone.utc)
    approved=set(approved_sources)
    if not approved.issubset(CHANNELS):raise FeedError("unknown_source")
    records=[];observations=[]
    for source,(name,cid) in CHANNELS.items():
        if source not in approved:
            result={"account":name,"feed_url":source_url(source),"observed_at":now.isoformat(),"status":"not_enabled_permission_unverified","items":[]}
        else:
            try:result=parse_feed(fetcher(source_url(source)),source,now,days)
            except (FeedError,ValueError,TypeError):
                result={"account":name,"feed_url":source_url(source),"observed_at":now.isoformat(),"status":"unavailable_or_unverified","items":[]}
        records.append(result)
        items=result["items"]
        # Same schema as growth_agent competitor_observations, qualitative only.
        for row in items[:3]:
            title=row["title"]
            style=row["title_style"]
            hypothesis={"why-explainer-title":"Test an original why-question headline against a plain factual headline with the same story.",
                "how-explainer-title":"Test an original mechanism-focused title against a plain headline.",
                "question-title":"Test an original audience-question hook without changing facts.",
                "explicit-explainer-title":"Test clearly labeling an original explanatory news clip.",
                "other":"Test a concise factual headline with story-specific visual context."}[style]
            observations.append({"account":name,"source_url":row["url"],"observed_at":now.isoformat(),
                "access":"public_direct","observation":f'Public feed title: {title[:200]}; published {row["published_at"]}; format and performance metrics unverified.',
                "experiment":hypothesis})
    return {"as_of":now.isoformat(),"feed_sources":records,"competitor_observations":observations,
        "scope":"qualitative metadata only; no media, views, retention, ranking, or publishing"}

def attach_to_snapshot(snapshot, evidence):
    """Combine normalized evaluator input with verified metadata evidence in memory."""
    current=stamp(snapshot["as_of"]); observed=stamp(evidence["as_of"])
    existing=list(snapshot.get("competitor_observations",[]))
    seen={(x["account"],x["source_url"]) for x in existing}
    for row in evidence["competitor_observations"]:
        pair=(row["account"],row["source_url"])
        if pair not in seen:existing.append(row);seen.add(pair)
    return {**snapshot,"as_of":max(current,observed).isoformat(),"competitor_observations":existing}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--approved-source",action="append",choices=sorted(CHANNELS),default=[],
        help="Only select after confirming service allows automated feed access for intended use")
    p.add_argument("--days",type=int,default=7,choices=range(1,MAX_DAYS+1))
    p.add_argument("--private-output",type=Path,help="new mode-0600 output outside repository/CI")
    a=p.parse_args()
    if not a.approved_source:
        print("competitor collector: disabled; documented feed permission and availability unverified")
        return 0
    if a.private_output and (os.getenv("GITHUB_ACTIONS")=="true" or a.private_output.resolve().is_relative_to(Path.cwd().resolve())):
        print("competitor collector: output denied in CI/repository")
        return 2
    result=collect(a.approved_source,days=a.days)
    if a.private_output:
        fd=os.open(a.private_output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as out:json.dump(result,out,indent=2,ensure_ascii=False)
    if any(r["status"] in {"complete","partial","no_recent_in_feed"} for r in result["feed_sources"]):
        print("competitor collector: permitted feed metadata processed")
        return 0
    print("competitor collector: no verified feed available")
    return 2

if __name__=="__main__":raise SystemExit(main())

