"""Synthetic registry and quota safety contracts; no external traffic."""
import sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import source_enrichment_proof as e

def test_daily_quota_requires_unambiguous_daily_header():
    assert e.daily_remaining({"X-RateLimit-Daily-Remaining":"4200"})==4200
    assert e.daily_remaining({"X-RateLimit-Remaining":"1","X-RateLimit-Limit":"2"}) is None
    assert e.daily_remaining({"RateLimit-Remaining":"4000","RateLimit-Limit":"5000"})==4000
    assert e.daily_remaining({}) is None

def test_missing_quota_stops_after_one_synthetic_request(monkeypatch):
    monkeypatch.setenv("FREENEWSAPI_KEY","synthetic-credential")
    monkeypatch.setattr(e.time,"sleep",lambda _:None)
    counts={}
    f=e.QuotaSafeFeed(counts)
    class Response:
        status=200;headers={}
        def __enter__(self):return self
        def __exit__(self,*args):pass
    class Opener:
        def open(self,req,timeout):
            assert req.full_url.startswith("https://api.freenewsapi.io/v1/news?")
            return Response()
    f.opener=Opener()
    with pytest.raises(e.QuotaHold,match="daily_quota_header_missing"):f.get("news",{"language":"en"})
    assert counts["api_requests"]==1
    with pytest.raises(e.QuotaHold,match="quota_unconfirmed_or_insufficient"):f.get("news",{"language":"en"})
    assert counts["api_requests"]==1

def test_public_source_denies_private_and_media_without_body_fetch(monkeypatch):
    monkeypatch.setattr(e.socket,"getaddrinfo",lambda *a,**k:[(None,None,None,None,("127.0.0.1",443))])
    assert not e.public_publisher_url("https://localhost/")
    assert not e.public_publisher_url("https://example.org/file.mp4")
    assert not e.public_publisher_url("https://youtube.com/watch?v=example")

def test_title_overlap_not_merely_common_city():
    assert e.similar_event("City river flood warning after rainfall","City river flood warning issued tonight")
    assert not e.similar_event("City river flood warning after rainfall","City library extends opening hours")

def fixture(enriched=3):
    out=[]
    for i in range(1,11):
        ev=[{"id":f"e{i}p","origin":"primary","same_event_verified":True}]
        if i<=enriched:ev.append({"id":f"e{i}s","origin":"enrichment","same_event_verified":True})
        facts=[{"id":f"a{i}-{j}","claim":f"source{i} fact{j} distinct reported evidence","evidence_ids":[f"e{i}s" if i<=enriched and j==1 else f"e{i}p"]} for j in range(1,6 if i==1 else 5)]
        out.append({"rank":i,"publisher":f"P{i}","category":f"C{(i-1)//2}","visual_scene":f"S{(i-1)%5}","editorial_importance":85 if i==1 else 60,"evidence":ev,"fact_atoms":facts})
    return out

def test_feasible_exact_ten_requires_three_actual_enriched_stories():
    selected=e.select_feasible(fixture())
    assert len(selected)==10 and sum(e.is_enriched(x) for x in selected)>=3
    assert sum(e.capacity(x) for x in selected)>=620
    assert e.select_feasible(fixture(enriched=2))==[]

def test_duplicate_atom_consolidated_and_unsupported_citation_removed():
    item={"rank":1,"evidence":[
        {"id":"p","origin":"primary","excerpt":"The agency confirmed a city flood warning for residents."},
        {"id":"s","origin":"enrichment","same_event_verified":True,"excerpt":"Officials reported the same city flood warning for residents."}]}
    class Model:
        def complete(self,system,payload,max_tokens,schema):
            if "atoms" in schema["required"]:
                return {"atoms":[{"claim":"Officials issued a flood warning for residents","evidence_id":"p"},{"claim":"Officials issued a flood warning for residents","evidence_id":"s"}]}
            return {"results":[{"pair":0,"supported":True},{"pair":1,"supported":False}]}
    counts={}
    result=e.extract_fact_atoms(Model(),item,counts)
    assert len(result["fact_atoms"])==1 and result["fact_atoms"][0]["evidence_ids"]==["p"]
    assert not e.is_enriched(result) and counts["duplicate_atoms_consolidated"]==1
    assert counts["citation_support_rejected"]==1
