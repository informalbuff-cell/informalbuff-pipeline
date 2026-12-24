"""Strict source-grounded scene plans for two reusable editorial motifs.
Planning consumes only already reviewed atoms and linked excerpts; never fetches, writes,
generates a new fact, maps an invented place, or claims an original drawing is footage.
"""
from __future__ import annotations
import re
from functools import lru_cache
from PIL import ImageDraw

def norm(x):
    return " ".join(str(x or "").lower().replace("–","-").split())
def has_term(text,term):
    return bool(re.search(r"(?<![\w])"+re.escape(norm(term))+r"(?![\w])",norm(text)))
def contains_value(text,value):
    # Whole exact token sequence, so 6 does not match 16, and 4 million does not match 4 billion.
    return has_term(text,value)
RULES={
 "electric_ferry": ((r"\bferr(?:y|ies)\b",), (r"\belectric\b",)),
 "library_reading": ((r"\blibrar(?:y|ies)\b",), (r"\breading room\b",r"\bdesk(?:s)?\b")),
}
def matches(text,terms):
    return all(any(re.search(p,norm(text)) for p in group) for group in terms)
def supported_rows(item):
    evidence={}
    for e in item.get("evidence") or []:
        if isinstance(e,dict) and isinstance(e.get("id"),str) and e.get("excerpt") and e.get("url"):
            if e["id"] in evidence:return []
            evidence[e["id"]]=e
    seen=set();out=[]
    for atom in item.get("fact_atoms") or []:
        if not isinstance(atom,dict) or atom.get("support_verified") is not True:continue
        aid=atom.get("id");claim=atom.get("claim");ids=atom.get("evidence_ids")
        if not isinstance(aid,str) or not aid or aid in seen or not isinstance(claim,str) or not ids or not isinstance(ids,list) or any(i not in evidence for i in ids):continue
        seen.add(aid);out.append((aid,claim,[(eid,evidence[eid]) for eid in ids]))
    return out
def derive_plan(item):
    """Strict closed default: return None on missing provenance, ambiguous motif, or no title agreement."""
    if item.get("media"):return None
    rows=supported_rows(item);head=item.get("head","")
    hits=[]
    for motif,terms in RULES.items():
        if not matches(head,terms):continue
        for aid,claim,cites in rows:
            if not matches(claim,terms):continue
            eid=next((eid for eid,e in cites if matches(e["excerpt"],terms)),None)
            if eid:hits.append((motif,aid,eid));break
    if len(hits)!=1:return None
    motif,aid,eid=hits[0]
    figures=[]
    # Use only exact value, no inferred context or raw copied sentence. A unit-bearing value is mandatory.
    for f in item.get("facts") or []:
        if not isinstance(f,dict) or f.get("verified") is not True:continue
        val=str(f.get("value") or "").strip()
        if not 1<=len(val)<=28 or not re.search(r"\d",val) or not re.search(r"[A-Za-z%€$₹£]",val) or re.fullmatch(r"[\d.,]+\s*(?:million|billion|trillion|thousand)",val,re.I):continue
        if any(norm(v["value"])==norm(val) for v in figures):continue
        found=None
        for fa,claim,cites in rows:
            if not contains_value(claim,val):continue
            for fe,e in cites:
                if e["url"]==f.get("source_url") and contains_value(e["excerpt"],val):
                    found={"value":val,"atom_id":fa,"evidence_id":fe};break
            if found:break
        if found:figures.append(found)
        if len(figures)>=2:break
    return {"version":1,"motif":motif,"motif_atom_id":aid,"motif_evidence_id":eid,"figures":figures,"illustration_only":True}
def active_figure(plan,p,spoken=""):
    """Prefer matching spoken figure; otherwise show one exact verified figure at a time during evidence beat."""
    fs=plan.get("figures") or []
    if not fs:return None
    hit=next((f for f in fs if contains_value(spoken,f["value"])),None)
    if hit:return hit
    if .35<=p<.80:return fs[min(len(fs)-1,int((p-.35)/.45*len(fs)))]
    return None
def draw_illustration(im,d,item,p,accent,r,plan):
    """Original layered editorial drawings, not reconstruction of real vehicles/buildings.
    All graphical counts are decorative, no unverified quantitative charts/routes.
    """
    p=max(0.,min(1.,float(p)));motif=plan["motif"]
    x0,y0,x1,y1=40,300,680,710
    d.rounded_rectangle((x0,y0,x1,y1),18,fill=(6,22,32),outline=(56,102,119),width=2)
    # Deliberately atmospheric texture, moving shallow parallax, no geographic implication.
    for i in range(7):
        offset=int(13*p*(1+i%3))
        xx=55+i*92+offset
        d.line((min(662,xx),343,min(662,xx),655),fill=(14,39,49),width=1)
    if motif=="electric_ferry":
        # Silhouette of a generic electric ferry on stylized water; no real route, speed, scale, maker.
        d.rectangle((42,542,678,675),fill=(9,43,57))
        for i in range(5):
            yy=560+i*22
            for j in range(4):
                xx=58+j*172+int((p*90+i*17)%38)
                d.line((xx,yy,min(667,xx+72),yy),fill=(28+i*4,87+i*4,100+i*4),width=2)
        drift=int(30*(p-.5));cx=360+drift;cy=504+int(3*__import__("math").sin(p*6.283))
        d.ellipse((cx-216,cy+70,cx+216,cy+108),fill=(6,26,35))
        d.polygon([(cx-224,cy+30),(cx+220,cy+30),(cx+175,cy+88),(cx-154,cy+88)],fill=(57,107,121),outline=(183,224,224),width=3)
        d.polygon([(cx-165,cy-10),(cx+154,cy-10),(cx+179,cy+29),(cx-190,cy+29)],fill=(198,219,215),outline=(234,247,244),width=2)
        d.rounded_rectangle((cx-133,cy-91,cx+124,cy-12),8,fill=(105,160,167),outline=(211,232,231),width=2)
        for j in range(5):
            xx=cx-116+j*47;d.rounded_rectangle((xx,cy-70,xx+35,cy-31),4,fill=(9,40,53),outline=(134,199,208),width=1)
        d.polygon([(cx-52,cy-102),(cx+96,cy-102),(cx+116,cy-90),(cx-68,cy-90)],fill=(30,72,86),outline=accent,width=2)
        # Battery symbol marks the verified electric motif only, not spec or capacity.
        d.rounded_rectangle((cx+136,cy-74,cx+176,cy-48),3,outline=accent,width=2)
        d.rectangle((cx+177,cy-66,cx+181,cy-56),fill=accent)
        d.polygon([(cx+157,cy-70),(cx+146,cy-60),(cx+155,cy-60),(cx+151,cy-51),(cx+164,cy-63),(cx+156,cy-63)],fill=accent)
        label="ELECTRIC FERRY / CONCEPT ILLUSTRATION"
    else:
        # Stylized reading room, depth through layered shelves and foreground silhouette.
        # Decorative books and desks are not a depiction of actual floor plan or counts.
        dx=int(8*(p-.5))
        d.polygon([(56,648),(180,402),(545,402),(665,648)],fill=(13,36,45),outline=(45,85,97))
        for i in range(3):
            xx=85+i*190+dx
            d.rounded_rectangle((xx,393,xx+150,557),5,fill=(31,66,77),outline=(84,134,143),width=2)
            for sy in (436,483,530):
                d.line((xx+8,sy,xx+142,sy),fill=(157,172,166),width=3)
                for j in range(7):
                    bx=xx+11+j*18;bh=22+((i*7+j*13)%16)
                    d.rectangle((bx,sy-bh,bx+10,sy-3),fill=r.mix(accent,(79,101,105),(j%4)*.16))
        for i,xx in enumerate((150-dx,385+dx)):
            d.polygon([(xx,570),(xx+150,570),(xx+180,605),(xx-30,605)],fill=(117,167,170),outline=(215,233,229),width=2)
            for xx2 in (xx-8,xx+158):
                d.line((xx2,606,xx2,654),fill=(65,107,118),width=7)
            d.polygon([(xx+47,579),(xx+88,579),(xx+103,593),(xx+56,593)],fill=(235,227,199),outline=(95,113,112))
        label="READING ROOM / CONCEPT ILLUSTRATION"
    fig=active_figure(plan,p,item.get("spoken",""))
    if fig:
        # More than an icon: source-linked figure is prominent, no invented denominator.
        d.rounded_rectangle((54,315,666,390),8,fill=(4,15,22),outline=accent,width=2)
        r.text(d,72,330,fig["value"].upper(),46,"display",r.GOLD,390,minsize=30)
        r.text(d,648,347,"SOURCE FIGURE",17,"mono",accent,220,"ra")
    else:
        r.text(d,60,320,"SOURCE-GROUNDED CONCEPT",19,"mono",accent,600)
    r.text(d,60,681,label+"  •  NOT FOOTAGE",17,"mono",r.MUTED,612,minsize=15)
