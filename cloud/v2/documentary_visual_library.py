"""Source-bound three-shot documentary art for InformalBuff (no fetching/audio).
Caller must supply an independently accepted atom-ID set from the frozen review.
All art is original conceptual illustration, not event reconstruction or data plot.
Optional stills are admitted only with a pinned rights + subject provenance record.
"""
from __future__ import annotations
import math,re,hashlib,random
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageFilter,ImageOps

W,H=720,440
WHITE=(244,247,244);MUTED=(181,204,213);TEAL=(90,214,210);GOLD=(255,198,103)
RULES={
 "winter_storm": ((r"\b(?:snowstorm|snow storm|winter storm|blizzard|snow)\b",),(r"\b(?:twin cities|minnesota)\b",)),
 "supermoon": ((r"\b(?:supermoon|full moon)\b",),(r"\b(?:largest|biggest|brightest|closest|supermoon)\b",)),
 "iss_cooling": ((r"\b(?:space station|station|iss)\b",),(r"\b(?:cooling loop|thermal issue|pump module|spacewalk)\b",)),
}
def norm(v):return " ".join(str(v or "").casefold().replace("–","-").split())
def match(v,groups):return all(any(re.search(p,norm(v)) for p in g) for g in groups)
def rx(v,p):return bool(re.search(p,norm(v)))
def source_rows(item,accepted_ids):
    """No mutation: accepted IDs are separate from immutable source ledger flags.
    Local v4 atoms cite source IDs. Expand only exact-substring verified excerpts;
    public renderer canonical evidence rows cite excerpt IDs directly.
    """
    if not isinstance(accepted_ids,(set,frozenset,list,tuple)) or not accepted_ids:return []
    approved=set(accepted_ids);evidence={};duplicates=set()
    def safe_url(url):
        if not isinstance(url,str):return False
        p=urlparse(url)
        return p.scheme=="https" and bool(p.hostname) and not p.username and not p.password
    for e in item.get("evidence") or []:
        if not isinstance(e,dict):continue
        eid=e.get("id");url=e.get("url");txt=e.get("excerpt")
        if not isinstance(eid,str) or not safe_url(url) or not isinstance(txt,str) or not txt.strip():continue
        if eid in evidence:duplicates.add(eid)
        evidence[eid]=[(eid,txt,url,e.get("source_id") or eid)]
    # Source-id contract used by the independently reviewed local v4 ledger.
    for s in item.get("sources") or []:
        if not isinstance(s,dict):continue
        sid=s.get("id");url=s.get("url");sha=s.get("raw_html_sha256")
        if not isinstance(sid,str) or not safe_url(url) or not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha):continue
        if sid in evidence:duplicates.add(sid)
        rows=[];ids=set()
        for e in s.get("excerpts") or []:
            eid=e.get("excerpt_id") if isinstance(e,dict) else None
            txt=e.get("text") if isinstance(e,dict) else None
            if not isinstance(eid,str) or eid in ids or not isinstance(txt,str) or not txt.strip() or e.get("exact_substring_verified") is not True:continue
            ids.add(eid);rows.append((eid,txt,url,sid))
        if rows:evidence[sid]=rows
    seen=set();rows=[]
    for a in item.get("fact_atoms") or []:
        if not isinstance(a,dict):continue
        aid=a.get("id");claim=a.get("claim");ids=a.get("evidence_ids")
        if not isinstance(aid,str) or aid not in approved or aid in seen or not isinstance(claim,str) or not isinstance(ids,list) or not ids or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):continue
        if any(eid not in evidence or eid in duplicates for eid in ids):continue
        seen.add(aid)
        for eid in ids:
            for xid,txt,url,sid in evidence[eid]:rows.append((aid,xid,claim,txt,url,sid))
    return rows

def ground(rows,predicate):
    for aid,eid,cite,excerpt,url,sid in rows:
        if predicate(cite) and predicate(excerpt):return {"atom_id":aid,"evidence_id":eid,"source_id":sid,"source_url":url}
    return None
def phrase_ground(rows,patterns):return ground(rows,lambda t:match(t,patterns))
def quantity_ground(rows,pattern):
    for aid,eid,cite,excerpt,url,sid in rows:
        a=re.search(pattern,norm(cite));b=re.search(pattern,norm(excerpt))
        if a and b and a.group("n")==b.group("n"):
            return {"atom_id":aid,"evidence_id":eid,"source_url":url,"source_id":sid,"value":a.group("n")}
    return None
def derive_plan(item,accepted_ids):
    """Return None rather than unsupported scene; no source text or arbitrary model labels rendered."""
    rows=source_rows(item,accepted_ids);head=item.get("head","")
    motifs=[]
    for motif,groups in RULES.items():
        if match(head,groups):
            rec=phrase_ground(rows,groups)
            if rec:motifs.append((motif,rec))
    if len(motifs)!=1:return None
    motif,proof=motifs[0];details={}
    def add(key,pred):
        a=ground(rows,pred)
        if a:details[key]=a
    if motif=="winter_storm":
        add("emergency",lambda t:rx(t,r"\bsnow emergenc(?:y|ies)\b"))
        add("travel",lambda t:rx(t,r"\b(?:avoid|stay off|stay away from|discourag\w*|travel advis\w*)\b") and rx(t,r"\b(?:roads?|travel|driv\w*)\b"))
        details.update({k:v for k,v in {
            "semis":quantity_ground(rows,r"\b(?P<n>[\d,]+)\s+jackknifed\s+(?:semis|trucks|semi-trucks)\b"),
            "offroad":quantity_ground(rows,r"\b(?P<n>[\d,]+)\s+vehicles?\s+(?:(?:went|veered|slid|were)\s+)?off\s+(?:the\s+)?road(?:s)?\b")
        }.items() if v})
    elif motif=="supermoon":
        add("largest",lambda t:rx(t,r"\b(?:largest|biggest|brightest)\b") and rx(t,r"\b(?:full moon|supermoon)\b"))
        add("closest",lambda t:rx(t,r"\b(?:closest|nearest)\b") and rx(t,r"\b(?:moon|supermoon)\b"))
        add("cloud_breaks",lambda t:rx(t,r"\b(?:forecast|expect\w*|possib\w*|likely|may|could)\b") and rx(t,r"\b(?:clear(?:er)? (?:spells?|skies|breaks?)|cloud breaks?)\b"))
    else:
        add("two_loops",lambda t:rx(t,r"\b(?:one|1)\s+of\s+(?:the\s+)?(?:station(?:'s)?\s+)?(?:two|2)\b") and rx(t,r"\bcooling loops?\b"))
        add("planned_pump",lambda t:rx(t,r"\b(?:prepar\w*|plan\w*|will|scheduled|begin)\b") and rx(t,r"\bpump(?: module)?\b") and rx(t,r"\breplac\w*\b"))
        add("second_outing",lambda t:rx(t,r"\b(?:second|follow-on|follow up)\b") and rx(t,r"\b(?:spacewalk|outing|excursion)\b") and rx(t,r"\b(?:plan\w*|will|scheduled|prepar\w*)\b"))
    return {"version":1,"motif":motif,"motif_proof":proof,"details":details,"beats":["establish","evidence","meaning"],"illustration_only":True}

# Exact reviewed archival candidates only. Retrieval/rights audit happens outside this module.
ASSETS={
 "nasa_svs_supermoon_2020":{"motif":"supermoon","host":"science.nasa.gov","path_has":"supermoon.png","label":"NASA SVS / OCT 1 2020 ARCHIVE","credit":"NASA Scientific Visualization Studio","license_host":"science.nasa.gov"},
 "iss066e080440":{"motif":"iss_cooling","host":"images-assets.nasa.gov","path_has":"iss066e080440","label":"NASA / NOV 8 2021 ARCHIVE","credit":"NASA","license_host":"www.nasa.gov"},
}
@lru_cache(maxsize=4)
def _read_still(path,sha):
    p=Path(path)
    if p.stat().st_size>25_000_000:raise ValueError("asset cap")
    if hashlib.sha256(p.read_bytes()).hexdigest()!=sha:raise ValueError("asset digest")
    with Image.open(p) as im:
        if im.format not in ("PNG","JPEG","TIFF") or im.width<320 or im.height<320 or im.width*im.height>35_000_000:raise ValueError("invalid still")
        im.load();return im.convert("RGB")
def approved_still(plan,record,root):
    """No arbitrary paths or network. Verify rights/subject review and exact local bytes."""
    if not isinstance(record,dict) or root is None:return None
    spec=ASSETS.get(record.get("asset_id"));sha=record.get("sha256");rel=record.get("path")
    if not spec or spec["motif"]!=plan["motif"]:return None
    if any(record.get(k) is not True for k in ("rights_verified","subject_match_verified","third_party_clear")):return None
    if record.get("contains_identifiable_person") is not False or record.get("current_event_photo") is not False:return None
    if record.get("credit")!=spec["credit"] or record.get("archive_label")!=spec["label"]:return None
    asset=urlparse(str(record.get("asset_url","")));lic=urlparse(str(record.get("license_url","")));page=urlparse(str(record.get("source_page","")))
    if asset.scheme!="https" or asset.hostname!=spec["host"] or spec["path_has"] not in asset.path:return None
    if lic.scheme!="https" or lic.hostname!=spec["license_host"] or page.scheme!="https" or not page.hostname or not page.hostname.endswith(".nasa.gov"):return None
    if not isinstance(sha,str) or not re.fullmatch(r"[a-f0-9]{64}",sha) or not isinstance(rel,str):return None
    p=Path(rel)
    if p.is_absolute() or ".." in p.parts:return None
    root=Path(root).resolve()
    try:
        if (root/p).is_symlink():return None
        f=(root/p).resolve();f.relative_to(root)
        image=_read_still(str(f),sha)
    except (OSError,ValueError,Image.DecompressionBombError):return None
    return image,spec["label"]

def smooth(t):return max(0,min(1,t))**2*(3-2*max(0,min(1,t)))
def beat_at(p):
    p=max(0.,min(1.,float(p)))
    if p<.32:return 0,p/.32
    if p<.67:return 1,(p-.32)/.35
    return 2,(p-.67)/.33
def color(a,b,t):return tuple(round(x*(1-t)+y*t) for x,y in zip(a,b))
@lru_cache(maxsize=9)
def base(motif):
    y,x=np.mgrid[0:H,0:W];rad=np.sqrt(((x-W*.52)/(W*.75))**2+((y-H*.43)/(H*.83))**2)
    k=np.clip(1-rad,0,1)**1.5
    rng=np.random.default_rng({"winter_storm":101,"supermoon":202,"iss_cooling":303}[motif])
    noise=rng.normal(0,1.3,(H,W));arr=np.zeros((H,W,3),np.uint8)
    tint={"winter_storm":(34,62,80),"supermoon":(26,39,65),"iss_cooling":(23,49,72)}[motif]
    for i,n in enumerate((4,10,20)):arr[:,:,i]=np.clip(n+k*tint[i]+noise,0,255)
    return Image.fromarray(arr)
def txt(d,r,x,y,s,size=22,kind="body",fill=WHITE,maxw=640,anchor=None):
    # Existing renderer font family. Keep all captions/credits above safe lower margin.
    return r.text(d,x,y,s,size,kind,fill,maxw,anchor,minsize=17)
def safe_label(d,r,s,credit="ORIGINAL CONCEPT / NOT FOOTAGE"):
    d.rectangle((0,H-44,W,H),fill=(3,13,21))
    txt(d,r,24,H-36,s,19,"bold",WHITE,maxw=310)
    txt(d,r,W-20,H-34,credit,17,"mono",MUTED,maxw=365,anchor="ra")
def stars(d,p,seed=9):
    rng=random.Random(seed)
    for i in range(100):
        x=(rng.randrange(W)+int((i%3-1)*p*12))%W;y=rng.randrange(H-48)
        b=rng.randrange(65,185)
        d.ellipse((x,y,x+(1 if i%5 else 2),y+(1 if i%5 else 2)),fill=(b,b,min(255,b+17)))
def snow(d,p,layer=0,n=100):
    rng=random.Random(41+layer)
    for i in range(n):
        x=(rng.randrange(W)+int((.2+layer*.25)*p*180))%W;y=(rng.randrange(H)+int(p*(20+layer*50)))%H
        if y>H-44:continue
        b=105+layer*30;d.line((x,y,x+2+layer*3,y+1+layer),fill=(b,b,min(255,b+20)),width=1+layer//2)

def road(d,t,close=False):
    # Generic snow visibility concept, no crash footage or mapped route.
    vx=360+int(85*(smooth(t)-.5));vy=110 if not close else 90
    d.polygon([(0,170),(100,125),(190,170),(280,104),(360,172),(550,115),(720,165),(720,H),(0,H)],fill=(33,58,70))
    d.polygon([(0,245),(vx-48,vy),(vx+48,vy),(720,245),(720,H),(0,H)],fill=(77,101,111))
    d.polygon([(vx-39,vy),(vx+39,vy),(620,H),(80,H)],fill=(27,38,45),outline=(157,193,200),width=2)
    for i in range(7):
        u=(i/7+t*.30)%1;yy=vy+int((H-vy)*u*u)
        wd=2+int(u*10);d.polygon([(vx-wd,yy),(vx+wd,yy),(vx+wd+1,yy+8+int(u*22)),(vx-wd-1,yy+8+int(u*22))],fill=(230,220,160))
    # One generic vehicle silhouette, not a claim of a particular vehicle or collision.
    s=.35+.7*smooth(t) if close else .45
    cx=vx+int(75*s);cy=vy+int(170*s);ww=int(100*s);hh=int(62*s)
    d.rounded_rectangle((cx-ww,cy-hh,cx+ww,cy+hh),8,fill=(37,63,78),outline=(154,184,190),width=2)
    d.polygon([(cx-ww+6,cy-hh+2),(cx-ww+int(ww*.3),cy-hh-int(hh*.45)),(cx+ww-int(ww*.3),cy-hh-int(hh*.45)),(cx+ww-6,cy-hh+2)],fill=(68,101,116))
    for dx in (-1,1):
        d.ellipse((cx+dx*int(ww*.72)-5,cy+int(hh*.4)-4,cx+dx*int(ww*.72)+5,cy+int(hh*.4)+4),fill=GOLD)
def evidence_number(d,r,detail,x,y,label,accent):
    if not detail:return
    txt(d,r,x,y,detail["value"],88,"display",GOLD,maxw=300)
    txt(d,r,x,y+94,label,19,"bold",WHITE,maxw=315)
def storm(im,d,r,beat,t,plan):
    details=plan["details"]
    if beat==0:
        road(d,t);snow(d,t,0,120);snow(d,t,2,35)
        txt(d,r,26,24,"WINTER STORM",38,"display",WHITE,maxw=600)
        safe_label(d,r,"MINNESOTA / TWIN CITIES")
    elif beat==1 and (details.get("semis") or details.get("offroad")):
        # Two verified source snapshots as editorial typography, no bogus comparison bars.
        snow(d,t,0,100);d.rounded_rectangle((28,72,692,369),14,fill=(7,23,34),outline=(82,130,149),width=2)
        txt(d,r,48,95,"REPORTED ROAD IMPACT",23,"bold",TEAL)
        shift=int(14*(1-smooth(t)))
        if details.get("semis") and details.get("offroad"):
            evidence_number(d,r,details["semis"],48,147+shift,"JACKKNIFED SEMIS",TEAL)
            evidence_number(d,r,details["offroad"],384,147+shift,"VEHICLES OFF ROAD",TEAL)
        elif details.get("semis"):evidence_number(d,r,details["semis"],190,147+shift,"JACKKNIFED SEMIS",TEAL)
        else:evidence_number(d,r,details["offroad"],190,147+shift,"VEHICLES OFF ROAD",TEAL)
        txt(d,r,48,327,"SOURCE SNAPSHOT / NOT A FINAL TOTAL",18,"mono",MUTED)
        safe_label(d,r,"REPORTED FIGURES","SOURCE-LINKED FIGURES")
    else:
        road(d,t,True);snow(d,t,1,95);snow(d,t,2,45)
        if details.get("travel"):
            d.rounded_rectangle((28,25,692,92),10,fill=(9,31,41),outline=GOLD,width=2)
            txt(d,r,48,39,"ROAD TRAVEL ADVISORY",30,"display",GOLD,maxw=600)
        elif details.get("emergency"):
            txt(d,r,28,29,"SNOW EMERGENCIES",30,"bold",WHITE)
        else:txt(d,r,28,29,"WINTER CONDITIONS",30,"bold",WHITE)
        safe_label(d,r,"CONCEPT / LOW VISIBILITY")

@lru_cache(maxsize=3)
def moon_disk(size):
    # Original shaded conceptual sphere; random surface pattern is not lunar terrain data.
    y,x=np.mgrid[-1:1:complex(size),-1:1:complex(size)]
    rho=x*x+y*y;z=np.sqrt(np.clip(1-rho,0,1));rng=np.random.default_rng(2026)
    # Multi-scale low-amplitude texture, intentionally not lunar geography.
    broad=np.sin(13*x+2*np.sin(11*y))*np.cos(10*y-2*np.sin(9*x))
    fine=rng.normal(0,.05,(size,size))
    lum=np.clip((.64+.12*broad+fine)*(.57+.43*z)*(.93+.07*x),0,1)
    arr=np.zeros((size,size,4),np.uint8)
    for i,c in enumerate((243,239,227)):arr[:,:,i]=np.clip(lum*c,0,255)
    arr[:,:,3]=(rho<=1)*255
    return Image.fromarray(arr,"RGBA")
def paste_moon(im,cx,cy,size):
    size=max(90,min(365,int(size)))
    # Resize one cached texture, no full procedural regeneration per frame.
    m=moon_disk(360).resize((size,size),Image.Resampling.BICUBIC);im.paste(m,(int(cx-size/2),int(cy-size/2)),m)
def archival(im,still,t):
    art,label=still
    # Fit entire image, no claim of altered archival event; modest camera movement within safe crop.
    fit=ImageOps.contain(art,(W-36,H-62),Image.Resampling.LANCZOS)
    im.paste(fit,((W-fit.width)//2+int(4*(smooth(t)-.5)),(H-48-fit.height)//2))
    return label
def moon(im,d,r,beat,t,plan,still):
    stars(d,t);details=plan["details"]
    if beat==0:
        if still:label=archival(im,still,t);d=ImageDraw.Draw(im);safe_label(d,r,"SUPERMOON",label)
        else:
            paste_moon(im,360-20*smooth(t),200,260+36*smooth(t));d=ImageDraw.Draw(im)
            if details.get("largest"):txt(d,r,30,20,"YEAR'S LARGEST FULL MOON",28,"display",WHITE)
            safe_label(d,r,"FULL MOON","CONCEPT / NOT TERRAIN DATA")
    elif beat==1 and details.get("closest"):
        # Conceptual Earth/Moon arrangement. No real orbital position, speed or size ratio implied.
        ec=(220,220);mc=(500-int(32*smooth(t)),180)
        d.ellipse((ec[0]-145,ec[1]-125,ec[0]+340,ec[1]+140),outline=(66,115,140),width=2)
        d.ellipse((ec[0]-58,ec[1]-58,ec[0]+58,ec[1]+58),fill=(34,100,151),outline=(166,218,236),width=3)
        for i in range(5):d.arc((163+i*11,170+i*8,277-i*8,275-i*8),205,340,fill=(89,159,165),width=3)
        paste_moon(im,mc[0],mc[1],106);d=ImageDraw.Draw(im)
        d.line((285,222,mc[0]-58,mc[1]+7),fill=TEAL,width=3)
        txt(d,r,29,24,"CLOSEST FULL-MOON APPROACH",30,"display",WHITE)
        safe_label(d,r,"EARTH / MOON","CONCEPT DIAGRAM / NOT TO SCALE")
    else:
        paste_moon(im,508-32*smooth(t),140,170);d=ImageDraw.Draw(im)
        d.polygon([(0,321),(130,266),(245,299),(335,263),(440,310),(550,278),(720,324),(720,H),(0,H)],fill=(7,23,37))
        # Decorative clouds, not an actual weather map.
        for q in range(4):
            x=(q*187+int(t*50))%W;d.rounded_rectangle((x-50,208+q*19,x+160,249+q*19),16,fill=(26,47,64))
        if details.get("cloud_breaks"):txt(d,r,25,30,"FORECAST / POSSIBLE CLEAR SPELLS",28,"display",WHITE)
        else:txt(d,r,25,30,"WATCHING THE NIGHT SKY",28,"display",WHITE)
        safe_label(d,r,"SKY CONCEPT","CONCEPT / NOT CLOUD MAP")

def station(d,t,close=False):
    # Generic non-detailed orbital station visual, not exact ISS geometry.
    scale=1.05 if close else .83;cx=360+int(30*(smooth(t)-.5));cy=200
    def box(a,b,c,e):return (int(cx+a*scale),int(cy+b*scale),int(cx+c*scale),int(cy+e*scale))
    d.rectangle(box(-270,-9,270,9),fill=(171,196,203),outline=(231,241,239),width=2)
    for side in (-1,1):
        for n in range(2):
            ax=side*(150+n*90)
            d.rectangle(box(ax-37,-110,ax+37,110),fill=(19,72,132),outline=(94,167,214),width=2)
            for yy in range(-99,100,20):d.line((box(ax-34,yy,ax+34,yy)[0],box(ax-34,yy,ax+34,yy)[1],box(ax-34,yy,ax+34,yy)[2],box(ax-34,yy,ax+34,yy)[3]),fill=(60,111,158),width=1)
            d.line(box(ax,-108,ax,108),fill=(93,145,173),width=2)
    d.rounded_rectangle(box(-84,-38,75,38),20,fill=(170,187,192),outline=(244,248,242),width=3)
    d.rounded_rectangle(box(-22,-83,23,78),18,fill=(130,154,164),outline=(225,238,238),width=2)
    d.ellipse(box(-21,-10,21,31),fill=(31,54,60),outline=WHITE,width=2)

def iss(im,d,r,beat,t,plan,still):
    stars(d,t,303);details=plan["details"]
    if beat==0:
        if still:
            label=archival(im,still,t);d=ImageDraw.Draw(im);safe_label(d,r,"ISS / ORBITAL STATION",label)
        else:
            d.ellipse((-240,285,960,800),fill=(20,64,99),outline=(99,182,221),width=4)
            station(d,t);safe_label(d,r,"ORBITAL STATION")
    elif beat==1 and details.get("two_loops"):
        # Simple functional schematic, not operational engineering instructions, location or pressure claims.
        txt(d,r,28,24,"1 OF 2 EXTERNAL COOLING LOOPS",34,"display",WHITE)
        for i,c in enumerate((TEAL,GOLD)):
            y=100+i*142;d.rounded_rectangle((74,y,650,y+98),20,outline=c,width=6)
            for j in range(4):
                x=116+j*124+int(22*smooth(t));d.line((x,y+49,x+32,y+49),fill=c,width=4)
            txt(d,r,95,y+15,"OTHER LOOP" if i==0 else "AFFECTED LOOP",23,"bold",c)
        safe_label(d,r,"THERMAL SYSTEM","CONCEPT / NOT HARDWARE MAP")
    else:
        station(d,t,True)
        if details.get("planned_pump"):
            d.rounded_rectangle((28,24,692,85),8,fill=(7,26,39),outline=TEAL,width=2)
            txt(d,r,48,34,"PLANNED PUMP MODULE WORK",29,"display",WHITE)
            if details.get("second_outing"):txt(d,r,32,333,"FOLLOW-ON SPACEWALK PLANNED",21,"bold",GOLD)
        else:txt(d,r,28,25,"SPACEWALK PREPARATION",29,"display",WHITE)
        safe_label(d,r,"PLANNED MAINTENANCE","ORIGINAL CONCEPT / NOT EVENT FOOTAGE")

def render_panel(plan,p,renderer,asset_record=None,asset_root=None):
    """Actual pixel panel at 720x440. No network, no inference, no audio."""
    if not isinstance(plan,dict) or plan.get("version")!=1 or plan.get("motif") not in RULES or plan.get("illustration_only") is not True:return None
    motif=plan["motif"];im=base(motif).copy();d=ImageDraw.Draw(im);beat,t=beat_at(p)
    still=approved_still(plan,asset_record,asset_root)
    if motif=="winter_storm":storm(im,d,renderer,beat,t,plan)
    elif motif=="supermoon":moon(im,d,renderer,beat,t,plan,still)
    else:iss(im,d,renderer,beat,t,plan,still)
    return im
def draw_documentary(im,d,item,p,accent,renderer,accepted_atom_ids,asset_record=None,asset_root=None):
    """Drop-in draw_scene adapter. Return False for original renderer fallback."""
    plan=derive_plan(item,accepted_atom_ids)
    if not plan:return False
    panel=render_panel(plan,p,renderer,asset_record,asset_root)
    if panel is None:return False
    if (renderer.W,renderer.ART_TOP,renderer.ART_BOTTOM)!=(W,285,725):return False
    im.paste(panel,(0,renderer.ART_TOP));return True
