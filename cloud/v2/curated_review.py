"""Curated public-facts-only review path. Never a production or autonomous proof.

The manifest must be independently researched and reviewed outside this process.
This path only replaces acquisition/ranking; ordinary editorial, vision, rights,
audio, duration and decode gates remain unchanged. It never calls a publisher.
"""
from __future__ import annotations
import argparse
import copy
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sys
from collections import Counter
from urllib.parse import urlsplit
from unittest.mock import patch

import live_news
import live_rights
import quality_model as quality

def reject(reason):
    raise ValueError(reason)

def source_domain(url):
    p=urlsplit(str(url))
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443):
        reject("source_url")
    return p.hostname.lower().removeprefix("www.")

def prepare(manifest, now=None):
    """Validate reviewer-supplied evidence; do not manufacture verification scores."""
    if manifest.get("review_only") is not True or manifest.get("autonomous") is not False:
        reject("review_scope")
    if manifest.get("research_reviewed") is not True:
        reject("review_missing")
    now=now or datetime.now(timezone.utc)
    items=copy.deepcopy(manifest.get("items",[]))
    if len(items)!=10:reject("exact_ten")
    corroborated=0
    all_context=set(); all_summaries=set()
    for n,i in enumerate(items,1):
        i["rank"]=n
        if i.get("media") or i.get("publisher_media_used") or i.get("thumbnail_used") or i.get("clip_used"):
            reject("media_not_allowed")
        if live_news.sensitive_mass_attack(str(i.get("head",""))):
            reject("sensitive_attack_review_hold")
        domain=source_domain(i.get("url"))
        verified=i.get("verification") or {}
        if verified.get("verified") is not True or not (verified.get("checked_at") or verified.get("verified_at")):
            reject("source_verification_missing")
        if verified.get("source_title") is None:reject("verified_title_missing")
        # Only an actual recorded title/incipit match passes the existing rights predicate.
        if max(float(verified.get("title_match",0)),float(verified.get("incipit_match",0)))<.5:
            reject("source_title_mismatch")
        if verified.get("final_url") and source_domain(verified["final_url"])!=domain:
            reject("source_domain_mismatch")
        original=str(i["published_at"])
        if len(original)==10:
            # Date precision is preserved. Use earliest possible UTC instant
            # (+14 timezone) as conservative QA bound, not actual timestamp.
            offset=i.get("publication_utc_offset_minutes",840)
            if type(offset) is not int or not -720<=offset<=840:reject("publication_timezone")
            if offset!=840 and not i.get("publication_timezone_verified"):reject("publication_timezone_unverified")
            when=datetime.fromisoformat(original).replace(tzinfo=timezone(timedelta(minutes=offset))).astimezone(timezone.utc)
            i["publication_precision"]="date"
            i["published_date"]=original
            i["published_at"]=when.isoformat()
        else:
            when=datetime.fromisoformat(original.replace("Z","+00:00"))
            if when.tzinfo is None:reject("source_timestamp_timezone")
            i["publication_precision"]="timestamp"
        if when>now:reject("source_future_date")
        # Stale input only allowed in held review path; hard gate stays false.
        i["freshness_hold"]=(now-when).total_seconds()/3600>48.5
        if i["freshness_hold"]:reject("source_freshness_hold")
        evid=i.get("source_evidence",[])
        if len(evid)<1:reject("source_evidence")
        source_urls=set()
        independent=set()
        for e in evid:
            url=e.get("url"); ed=source_domain(url)
            if e.get("verified") is not True or e.get("same_event_confirmed") is not True or not e.get("publisher") or not e.get("checked_at"):
                reject("evidence_not_verified")
            source_urls.add(url)
            if e.get("independent") is True and ed!=domain and str(e["publisher"]).casefold()!=str(i["publisher"]).casefold():
                independent.add(ed)
        if i["url"] not in source_urls:reject("primary_evidence_missing")
        ctx=i.get("context_sentences") or []
        if len(ctx)<3 or any(c.get("verified") is not True or c.get("source_url") not in source_urls or not str(c.get("text","")).strip() for c in ctx):
            reject("context_not_verified")
        keys={" ".join(c["text"].lower().split()) for c in ctx}
        if len(keys)!=len(ctx) or keys&all_context:reject("duplicate_context")
        all_context.update(keys)
        if any(source_domain(c["source_url"]) in independent for c in ctx):corroborated+=1
        if any(f.get("source_url") not in source_urls for f in i.get("facts",[])):reject("fact_source")
        # A factual original script, not article excerpt; same deterministic gate as production.
        if quality.original_summary_rejection(i.get("approved_long_summary"),i,min_words=62):
            reject("long_originality_or_numeric")
        summary_key=" ".join(i["approved_long_summary"].lower().split())
        if summary_key in all_summaries:reject("duplicate_narration")
        all_summaries.add(summary_key)
        i["approved_long_summary_verified"]=True  # independent curated factual review, subsequently model-reviewed
        if quality.numeric_source_issues({"items":[i]}):reject("short_numeric")
        if not 7<=len(str(i.get("spoken","")).split())<=18:reject("short_length")
        i["source"]=i["publisher"]
        i["visual_type"]="code_generated"
        i["visual_license"]="original_project_generated"
        i["visual_attribution"]="Original schematic and typography; not event footage."
        i.setdefault("map_countries",[])
        if i["map_countries"] and not i.get("map_location_verified"):
            reject("unverified_map")
        i["published_label"]=i.get("published_date") or live_news._published_label(i["published_at"])
        i["media"]=None
    if corroborated<3:reject("independent_corroboration")
    if len({i["publisher"].casefold() for i in items})!=10:reject("publisher_diversity")
    if max(Counter(i["category"] for i in items).values())>2:reject("category_diversity")
    scenes=Counter(i["visual_scene"] for i in items)
    if len(scenes)<4 or max(scenes.values())>3 or scenes["generic"]>2 or items[0]["visual_scene"]=="generic":reject("scene_diversity")
    if sum(len(i["approved_long_summary"].split()) for i in items)<620:reject("edition_depth")
    date_label=now.astimezone(live_news.IST).strftime("%d %b %Y").upper()
    brief={"kind":"curated_review_only","edition":date_label+" • CURATED REVIEW", "date_label":date_label,
           "generated_at":now.isoformat(),"feed_source":"independent reviewer-curated facts (not autonomous)",
           "selection":{"mode":"curated_review_only","corroborated_stories":corroborated,"requires_user_review":True},
           "hook":live_news._hook_phrase(items[0]["head"])+". Ten stories in one minute.",
           "outro":"That is your review briefing. Sources are linked.","items":items}
    live_rights.validate_live_brief(brief)
    return brief

def stamp(out):
    for name in ("metadata.json","long-metadata.json","render-qa.json","long-render-qa.json","qa-summary-public.json","platform-captions.json"):
        p=out/name
        if not p.exists():continue
        d=json.loads(p.read_text())
        d.update({"review_only":True,"autonomous_proof":False,"published":False,
                  "publishing_disabled":True,"release_ready":False,"live_news":False,
                  "source_fixture":"independently_curated_review","music_omitted":True,"soundtrack_gate_held":True})
        p.write_text(json.dumps(d,indent=2)+"\n")
    # Remove platform-publishing text altogether from review output.
    (out/"platform-captions.json").unlink(missing_ok=True)

def narration_only_script(path):
    """Modify only the copied scratch audio script, never production code."""
    src=path.read_text()
    a=src.index("    music = approved_music(N, SR)")
    b=src.index("    ratio = float(",a)
    end=src.index("\n",b)
    prefix="live" if path.name=="audio_live.py" else "long"
    replacement=f"""    if not np.any(np.abs(v)>0.025):
        raise SystemExit("voice activity empty")
    mix=np.column_stack([v,v])
    mix *= min(1, 0.89 / np.max(abs(mix)))
    vr.write(P / "{prefix}-narration.wav", v)
    vr.write(P / "{prefix}-mix.wav", mix)
    ratio = None"""
    src=src[:a]+replacement+src[end:]
    src=src.replace("from approved_audio import approved_music, MUSIC_SHA256","")
    src=src.replace("round(ratio, 2)", "ratio").replace('"Existing owner-approved soundtrack, trimmed or repeated; no newly generated score"','"Omitted: narration-only curated review"').replace("MUSIC_SHA256","None")
    compile(src,str(path),"exec")
    path.write_text(src)

def review_runner(original):
    def wrapped(cmd,cwd,env=None,label=""):
        if len(cmd)>1 and cmd[1] in ("audio_live.py","audio_long.py"):
            path=Path(cwd)/cmd[1]
            if "approved_music(N, SR)" in path.read_text():narration_only_script(path)
        return original(cmd,cwd,env,label)
    return wrapped

def run(manifest_path,out,recipient_key,execute=False):
    if not execute:reject("execute_confirmation_missing")
    if os.environ.get("INFORMALBUFF_PUBLISHING_ENABLED","false").lower()!="false":
        reject("publishing_must_be_disabled")
    brief=prepare(json.loads(manifest_path.read_text()))
    import run_live,run_long
    from encrypt_proof import encrypt_bundle
    from cryptography.hazmat.primitives.serialization import load_pem_public_key
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    public_pem=recipient_key.read_bytes()
    key=load_pem_public_key(public_pem)
    if not isinstance(key,RSAPublicKey) or key.key_size!=3072:reject("recipient_key")
    out=out.resolve()
    if out.exists():reject("output_exists")
    out.mkdir(mode=0o700,parents=True)
    def builder(path, **kwargs):
        result=copy.deepcopy(brief)
        path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
        return result
    # Only acquisition and external media search are replaced. The existing
    # editorial, cover, visual and technical QA still run with --quality-model.
    with patch.object(run_live,"run",review_runner(run_live.run)), patch.object(run_live.live_news,"build_live_brief",builder), patch.object(run_live.media_resolver,"resolve_media",lambda brief,*a,**kw:brief), patch.object(sys,"argv",["curated_review.py","--out",str(out/"evening"),"--quality-model"]):
        try: short=run_live.main()
        finally: stamp(out/"evening")
    if (out/"evening/work/live-brief.json").exists():
        with patch.object(run_long,"run",review_runner(run_long.run)), patch.object(sys,"argv",["curated_review.py","--from-live",str(out/"evening"),"--out",str(out/"evening-long"),"--quality-model"]):
            try: long=run_long.main()
            finally: stamp(out/"evening-long")
    else: long=2
    # Only existing encrypted allowlist (final MP4s/covers), never raw evidence.
    count=encrypt_bundle(out,out/"curated-review.enc",public_pem,kind="both")
    print(json.dumps({"review_only":True,"autonomous_proof":False,"publication":False,"short_exit":short,"long_exit":long,"encrypted_files":count}))
    # Narration-only necessarily holds soundtrack production gate. Never claim success.
    return 1

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--manifest",required=True,type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--recipient-key",type=Path)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    if not a.execute:
        brief=prepare(json.loads(a.manifest.read_text()))
        print(json.dumps({"review_only":True,"stories":len(brief["items"]),"validated":True}))
    elif not a.out or not a.recipient_key:reject("output_and_recipient_required")
    else: sys.exit(run(a.manifest,a.out,a.recipient_key,a.execute))
