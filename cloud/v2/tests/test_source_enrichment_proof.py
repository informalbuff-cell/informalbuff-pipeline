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
        def complete_constrained(self,system,payload,max_tokens,schema):
            if "atoms" in schema["required"]:
                return {"atoms":[{"claim":"Officials issued a flood warning for residents","evidence_id":"p"},{"claim":"Officials issued a flood warning for residents","evidence_id":"s"}]}
            return {"results":[{"pair":0,"supported":True},{"pair":1,"supported":False}]}
    counts={}
    result=e.extract_fact_atoms(Model(),item,counts)
    assert len(result["fact_atoms"])==1 and result["fact_atoms"][0]["evidence_ids"]==["p"]
    assert not e.is_enriched(result) and counts["duplicate_atoms_consolidated"]==1
    assert counts["citation_support_rejected"]==1

def candidate_groups():
    groups=[]
    for item in fixture():
        rank=item["rank"]
        primary=[{"id":f"p{rank}-{j}","excerpt":f"source{rank} detail{j} distinct reported factual evidence confirmed by local officials."} for j in range(1,6)]
        secondary=[{"evidence":[{"id":f"s{rank}-1","excerpt":f"source{rank} independent supporting context confirmed separately by another publisher."}]}] if rank<=3 else []
        g={"item":dict(item,evidence=primary),"importance":item["editorial_importance"],"secondary":secondary}
        groups.append(g)
    return groups

def test_potential_planner_holds_if_real_identity_enrichment_fails():
    groups=candidate_groups()
    assert len(e.plan_potential(groups,{}))==10
    actual=fixture(enriched=0)[0]
    # A processed non-enriched result is never counted as a potential enrichment.
    assert e.plan_potential(groups,{1:actual})==[]

def test_potential_planner_replaces_sparse_candidate_without_quota_consumption():
    groups=candidate_groups()
    replacement=dict(groups[0],item=dict(groups[0]["item"],rank=11,publisher="P11"),importance=86)
    groups.append(replacement)
    planned=e.plan_potential(groups,{1:None})
    assert len(planned)==10
    assert 11 in {p["group"]["item"]["rank"] for p in planned}
    assert 1 not in {p["group"]["item"]["rank"] for p in planned}

def test_balanced_intake_beats_top_score_overconcentration(monkeypatch):
    monkeypatch.setattr(e.news,"_score",lambda x:x["score"])
    groups=[]
    for i in range(12):
        groups.append([{"title":f"Central bank interest rate decision reported update {i}","publisher":"Repeated outlet","topic":"business","score":100-i}])
    diverse=[
        ("Hospital vaccine medical guidance announced","Health outlet","health"),
        ("Flood warning in Australia after rainfall","Weather outlet","environment"),
        ("Parliament approves election legislation","Politics outlet","politics"),
        ("NASA spacecraft launches satellite research","NASA","science"),
        ("Power grid electricity outage reported","Energy outlet","business"),
        ("Airport flight transport disruption reported","Transport outlet","world"),
        ("iPhone security update fixes vulnerability","Technology outlet","technology"),
        ("Film festival announces cultural programme","Culture outlet","culture"),
    ]
    for i,(title,publisher,topic) in enumerate(diverse):
        groups.append([{"title":title,"publisher":publisher,"topic":topic,"score":70-i}])
    remaining=set(range(len(groups)));items=[]
    for _ in range(10):
        gid=e.choose_intake_group(groups,remaining,items);remaining.remove(gid)
        g=groups[gid];p=e.group_profile(g)
        items.append({"category":p["category"],"visual_scene":p["scene"],"publisher":g[0]["publisher"],"feed_topic":g[0]["topic"],"secondary_opportunity":p["secondary"]})
    d=e.distribution_counts(items,"primary")
    assert d["primary_category_count"]>=6 and d["primary_unique_publishers"]>=8
    assert d["primary_category_slots"]>=10 and d["primary_scene_slots"]>=10
    naive=[{"category":"BUSINESS","visual_scene":"finance","publisher":"Repeated outlet"} for _ in range(10)]
    assert e.distribution_counts(naive,"primary")["primary_category_slots"]==2

def test_primary_candidate_prefers_underrepresented_publisher(monkeypatch):
    monkeypatch.setattr(e.news,"_score",lambda x:x["score"])
    group=[{"publisher":"Already used","score":99},{"publisher":"Fresh outlet","score":80}]
    assert e.primary_candidates(group,[{"publisher":"Already used"}])[0]["publisher"]=="Fresh outlet"

def test_rare_title_terms_and_official_domain_hints():
    from collections import Counter
    words=e.event_query_terms("City river flood warning after rare deluge",Counter({"city":100,"river":30,"flood":20,"warning":50,"rare":2,"deluge":1}))
    assert len(words)<=4 and "deluge" in words and "city" not in words
    assert e.official_url_hint("https://www.nasa.gov/article")
    assert not e.official_url_hint("https://nasa.gov.invalid.example/article")

def test_secondary_independence_uses_verified_canonical_source_hosts():
    primary={"publisher":"Publisher A","url":"https://example.org/story","verification":{"final_url":"https://www.example.org/story"}}
    same={"publisher":"Publisher alias","url":"https://alias.example.net/story","verification":{"final_url":"https://news.example.org/story"}}
    other={"publisher":"Publisher B","url":"https://different.example.net/story","verification":{"final_url":"https://different.example.net/story"}}
    assert not e.independent_secondary(primary,same)
    assert e.independent_secondary(primary,other)
    assert not e.independent_secondary(primary,dict(other,publisher="Publisher A"))

def test_context_scene_refinement_requires_two_agreeing_verified_sentences():
    item={"head":"City announces new plan for residents","visual_scene":"generic","category":"NEWS","map_countries":[],"context_sentences":[
        {"verified":True,"source_field":"publisher_page","text":"City hospital staff confirmed the plan will provide medical information for residents."},
        {"verified":True,"source_field":"publisher_page","text":"Residents can consult patient guidance from the city hospital as part of the plan."}]}
    refined=e.refine_scene_from_verified_context(item)
    assert refined["visual_scene"]=="health" and refined["category"]=="HEALTH" and refined["map_countries"]==[]
    item["context_sentences"][1]["verified"]=False
    assert e.refine_scene_from_verified_context(item)["visual_scene"]=="generic"
    item["context_sentences"][1]={"verified":True,"source_field":"publisher_page","text":"City power grid electricity plan information was released for residents."}
    assert e.refine_scene_from_verified_context(item)["visual_scene"]=="generic"

def test_counterfactual_diagnoses_category_cap_without_passing_actual_gate():
    groups=candidate_groups()
    for g in groups:g["item"]["category"]="Concentrated"
    diagnosis=e.diagnose_registry(groups)
    assert diagnosis["potential_category_slots"]==2
    assert diagnosis["diagnostic_actual_constraints"]==0
    assert diagnosis["diagnostic_without_category_cap"]==1
    assert e.plan_potential(groups,{})==[]

def test_counterfactual_diagnoses_missing_enrichment_and_capacity():
    groups=candidate_groups()
    for g in groups:g["secondary"]=[]
    d=e.diagnose_registry(groups)
    assert d["diagnostic_actual_constraints"]==0 and d["diagnostic_without_enrichment"]==1
    assert e.plan_potential(groups,{})==[]
    groups=candidate_groups()
    for g in groups:
        if g["item"]["rank"]!=1:g["item"]["evidence"]=g["item"]["evidence"][:3]
    d=e.diagnose_registry(groups)
    assert d["potential_top10_capacity"]<620
    assert d["diagnostic_actual_constraints"]==0 and d["diagnostic_without_capacity"]==1
    assert e.plan_potential(groups,{})==[]

def test_diagnostic_search_budget_unknown_is_not_a_possible_code():
    profiles=[e.potential_profile(g,{}) for g in candidate_groups()]
    assert e.diagnostic_possible(profiles,node_budget=0)==2

def test_secondary_picker_prioritizes_missing_domain_when_all_have_real_opportunities(monkeypatch):
    monkeypatch.setattr(e.news,"_score",lambda x:x["score"])
    groups=[
        [{"publisher":"A","score":100},{"publisher":"A2","score":90}],
        [{"publisher":"B","score":99},{"publisher":"B2","score":90}],
        [{"publisher":"C","score":70},{"publisher":"C2","score":60}],
    ]
    selected=[
        {"group_id":0,"item":{"publisher":"A","category":"HEALTH","visual_scene":"health","evidence":[1,2,3]},"secondary":[{"evidence":[1]}]},
        {"group_id":1,"item":{"publisher":"B","category":"HEALTH","visual_scene":"health","evidence":[1,2,3]},"secondary":[]},
        {"group_id":2,"item":{"publisher":"C","category":"POLITICS","visual_scene":"parliament","evidence":[1,2,3]},"secondary":[]},
    ]
    assert e.choose_secondary_group(selected[1:],groups,selected)["group_id"]==2

def test_corroboration_first_phase_budget_reserves_discovery_pair_and_singleton():
    budget=e.quota_stage_budget()
    assert budget=={"initial_listing":21,"targeted_discovery":12,"paired_event_details":22,"reserved_singleton_details":10,"total":65}
    assert sum(v for k,v in budget.items() if k!="total")==65
    counts={"api_requests":21,"secondary_detail_attempts":0}
    for _ in range(12):
        assert e.can_target_discovery(counts);counts["api_requests"]+=1
    assert counts["api_requests"]==33 and not e.can_target_discovery(counts)
    assert e.secondary_api_allowance(counts)==32
    counts["api_requests"]=65
    assert e.secondary_api_allowance(counts)==0

def test_discovery_phase_covers_twelve_distinct_diverse_titles_before_details():
    groups=[]
    for i in range(1,16):
        groups.append({"item":{"rank":i,"category":f"C{i%6}","visual_scene":f"S{i%5}","evidence":[1,2,3,4],"registry_score":100-i},"secondary":[]})
    plan={g["item"]["rank"]:[] for g in groups}
    ordered=e.discovery_order(groups,plan)
    assert len(ordered)==len({g["item"]["rank"] for g in ordered})==12
    assert len({g["item"]["category"] for g in ordered})>=5
    assert len({g["item"]["visual_scene"] for g in ordered})>=4

def test_event_anchor_prefilter_rejects_same_topic_different_country_year_or_date():
    primary={"head":"Australia flood warning city river rainfall 2026","published_at":"2026-12-24T08:00:00Z"}
    same={"title":"Australia river flood warning after rainfall 2026","published_at":"2026-12-24T09:00:00Z"}
    assert e.same_event_prefilter(primary,same)
    assert not e.same_event_prefilter(primary,dict(same,title="Canada river flood warning after rainfall 2026"))
    assert not e.same_event_prefilter(primary,dict(same,title="Australia river flood warning after rainfall 2025"))
    assert not e.same_event_prefilter(primary,dict(same,published_at="2026-12-20T09:00:00Z"))
    assert not e.same_event_prefilter(primary,dict(same,title="Australia library announces routine opening hours"))
    assert not e.same_event_prefilter(primary,dict(same,published_at=""))

def test_official_rss_parser_discards_media_external_domains_stale_and_entities():
    from datetime import datetime,timezone
    now=datetime(2026,12,24,10,0,tzinfo=timezone.utc)
    raw=b"""<rss><channel>
      <item><title>NASA spacecraft mission update released</title><link>https://www.jpl.nasa.gov/news/facts</link><pubDate>Thu, 24 Dec 2026 09:00:00 GMT</pubDate><description>RAW_DESCRIPTION_DO_NOT_KEEP</description><enclosure url="https://www.jpl.nasa.gov/video.mp4" type="video/mp4"/></item>
      <item><title>NASA spacecraft mission external update</title><link>https://unrelated.example/story</link><pubDate>Thu, 24 Dec 2026 09:00:00 GMT</pubDate></item>
      <item><title>NASA spacecraft mission stale update</title><link>https://www.jpl.nasa.gov/news/stale</link><pubDate>Sat, 19 Dec 2026 09:00:00 GMT</pubDate></item>
      <item><title>NASA spacecraft mission media update</title><link>https://www.jpl.nasa.gov/film.mp4</link><pubDate>Thu, 24 Dec 2026 09:00:00 GMT</pubDate></item>
    </channel></rss>"""
    rows=e.parse_official_feed(raw,"NASA JPL","jpl.nasa.gov","science",now)
    assert len(rows)==1 and rows[0]["url"]=="https://www.jpl.nasa.gov/news/facts"
    assert "RAW_DESCRIPTION" not in str(rows) and "video.mp4" not in str(rows)
    assert set(rows[0])=={"title","url","publisher","published_at","topic","source_kind","official_domain"}
    assert e.parse_official_feed(b'<!DOCTYPE rss [<!ENTITY x "unsafe">]><rss/>',"NASA JPL","jpl.nasa.gov","science",now)==[]

def test_fetch_phase_covers_first_secondary_before_extra_alternatives():
    selected=[
        {"item":{"rank":1,"category":"HEALTH","visual_scene":"health","head":"Health agency issues medical advisory","evidence":[1,2,3],"registry_score":99},"secondary":[{"evidence":[1]}]},
        {"item":{"rank":2,"category":"POLITICS","visual_scene":"parliament","head":"Parliament approves budget legislation","evidence":[1,2,3],"registry_score":70},"secondary":[]}
    ]
    plans={1:[{"title":"Health agency issues medical advisory","publisher":"A"}],2:[{"title":"Parliament approves budget legislation","publisher":"B"}]}
    group,row=e.choose_secondary_fetch_group(selected,plans,True,False)
    assert group["item"]["rank"]==2 and row["publisher"]=="B"
    assert e.choose_secondary_fetch_group(selected,plans,False,False)==(None,None)

def test_secondary_evidence_round_robin_preserves_multiple_approved_sources():
    primary=[{"id":f"p{i}","url":"https://p.example/story"} for i in range(8)]
    a=[{"id":f"a{i}","url":"https://a.example/story"} for i in range(4)]
    b=[{"id":f"b{i}","url":"https://b.example/story"} for i in range(4)]
    selected=e.balanced_evidence(primary,a+b)
    assert len(selected)==12
    assert sum(x["id"].startswith("p") for x in selected)==6
    assert sum(x["id"].startswith("a") for x in selected)==3
    assert sum(x["id"].startswith("b") for x in selected)==3

def test_independent_identity_rejection_never_creates_enriched_atom():
    item={"rank":1,"head":"Australia flood warning city river rainfall","published_at":"2026-12-24T08:00:00Z","evidence":[{"id":"p","origin":"primary","excerpt":"Primary verified event evidence about the Australian river flood warning for residents."}],"publisher":"Primary"}
    group={"item":item,"importance":85,"secondary":[{"headline":"Australia river flood warning after rainfall","published_at":"2026-12-24T09:00:00Z","evidence":[{"id":"s","origin":"enrichment","same_event_verified":False,"excerpt":"Separate reported flood event in another city despite a superficially similar headline."}]}]}
    class Model:
        def complete_constrained(self,system,payload,max_tokens,schema):return {"same_event":False}
    counts={}
    result=e.approve_secondary(Model(),group,counts)
    assert len(result["evidence"])==1 and counts["secondary_identity_rejected"]==1
    result["fact_atoms"]=[]
    assert not e.is_enriched(result)

def test_corroboration_group_filters_conflicting_country_and_date(monkeypatch):
    monkeypatch.setattr(e.news,"_score",lambda x:x.get("score",10))
    a={"uuid":"a","title":"Australia flood warning city river rainfall 2026","publisher":"Outlet A","published_at":"2026-12-24T08:00:00Z","topic":"environment"}
    b=dict(a,uuid="b",title="Australia river flood warning after rainfall 2026",publisher="Outlet B")
    c=dict(b,uuid="c",title="Canada river flood warning after rainfall 2026",publisher="Outlet C")
    d=dict(b,uuid="d",published_at="2026-12-20T09:00:00Z",publisher="Outlet D")
    groups=e.corroboration_groups([a,b,c,d])
    paired=[pair for g in groups for pair in e.metadata_pairs(g)]
    assert len(paired)==1 and {x["uuid"] for x in paired[0]}=={"a","b"}

def test_official_reverse_anchor_reserve(monkeypatch):
    monkeypatch.setattr(e.news,"_score",lambda x:x.get("score",10))
    groups=[]
    for i in range(15):
        x={"uuid":str(i),"title":f"Hospital vaccine guidance candidate {i}","publisher":f"Publisher {i}","topic":"health","published_at":"2026-12-24T08:00:00Z"}
        if i>=11:x.update(source_kind="official_text_rss",url=f"https://agency{i}.gov/news")
        groups.append([x])
    ordered=e.choose_anchor_groups(groups)
    assert len(ordered)==12
    assert set(ordered[:4])=={11,12,13,14}

def test_preselect_pairs_before_any_detail_and_fill_distinct_groups(monkeypatch,tmp_path):
    titles=[
        ("Australia flood warning river rainfall","environment"),("Parliament approves election legislation budget","politics"),
        ("NASA spacecraft satellite research launches","science"),("Hospital vaccine medical guidance announced","health"),
        ("Power grid electricity outage reported","business"),("Airport flight transport disruption reported","world"),
        ("iPhone security update fixes vulnerability","technology"),("Film festival announces cultural programme","culture"),
        ("Central bank interest rate decision","business"),("Parliament court referendum decision announced","politics"),
        ("Scientists study optical tweezer molecules","science"),("Railway train transit extension announced","world"),
        ("Smart TV webOS redesigned interface","technology"),("Weather cyclone rainfall forecast warning","environment"),
        ("Hospital patient medical policy announced","health"),("Wind energy renewable power supply","business"),
        ("Public protest demonstration reported downtown","world"),("Gaming console video game release","technology"),
        ("Oil tanker port shipping service","world"),("Rare earth semiconductor export ban","technology")]
    pool=[]
    for i,(title,topic) in enumerate(titles):
        for j in range(2 if i<8 else 1):
            pool.append({"uuid":f"{i}-{j}","title":title+(" update" if j else ""),"publisher":f"Outlet {i}-{j}","published_at":"2026-12-24T08:00:00Z","topic":topic,"score":100-i})
    events=[]
    class FakeAPI:
        def __init__(self,counts):self.counts=counts
        def get(self,path,params):
            assert path=="news" and "in_title" in params
            e.bump(self.counts,"api_requests");events.append("query");return []
    def fake_pool(api):
        api.counts.update(api_requests=21,initial_listing_requests=21,daily_quota_confirmed=1)
        return pool
    def fake_detail(candidate,counts,api,phase,seen_urls=None):
        events.append(phase)
        e.bump(counts,"api_requests");e.bump(counts,"detail_attempts");e.bump(counts,"primary_detail_attempts" if phase=="primary" else "secondary_detail_attempts")
        e.bump(counts,"verified_source_pages")
        url="https://publisher-"+candidate["uuid"]+".example/article"
        context=[{"text":f"Confirmed factual context {candidate['uuid']} statement {k} about the relevant topic.","verified":True,"source_field":"publisher_page"} for k in range(4)]
        return dict(candidate,incipit="",body="",url=url,verification={"verified":True,"verified_context":context,"verified_at":"2026-12-24T10:00:00Z","final_url":url,"title_match":1})
    monkeypatch.setattr(e,"QuotaSafeFeed",FakeAPI)
    monkeypatch.setattr(e,"fetch_pool",fake_pool)
    monkeypatch.setattr(e,"fetch_official_metadata",lambda counts,*args:[])
    monkeypatch.setattr(e,"_fetch_record",fake_detail)
    monkeypatch.setattr(e.news,"_score",lambda x:x.get("score",0))
    counts=e.collect_registry(tmp_path/"registry.json")
    assert counts["detail_attempts_before_discovery"]==0
    assert counts["targeted_title_queries"]==12
    assert events[:12]==["query"]*12
    assert counts["verified_paired_groups_before_singletons"]>=6
    assert counts["secondary_candidate_groups"]>=6
    assert counts["pair_api_detail_attempts"]<=22
    assert counts["detail_attempts"]<=32 and counts["api_requests"]<=65
    assert counts["primary_source_groups"]>=10
    assert counts["primary_category_slots"]>=10 and counts["primary_scene_slots"]>=10

def test_adaptive_quota_cap_and_explicit_reserve(monkeypatch):
    monkeypatch.setenv("FREENEWSAPI_KEY","synthetic-credential")
    monkeypatch.setattr(e.time,"sleep",lambda _:None)
    assert e.BASE_API_REQUESTS==65 and e.MAX_API_REQUESTS==120 and e.QUOTA_RESERVE==1000
    counts={"api_requests":65}
    f=e.QuotaSafeFeed(counts);f.remaining=5000;f.last_explicit=True
    with pytest.raises(e.QuotaHold,match="request_budget_exhausted"):f.get("news",{})
    assert counts["api_requests"]==65
    f.begin_expansion()
    assert f.expansion and counts["expansion_quota_confirmed"]==1
    counts["api_requests"]=120
    with pytest.raises(e.QuotaHold,match="request_budget_exhausted"):f.get("news",{})
    assert counts["api_requests"]==120

@pytest.mark.parametrize("explicit,remaining",[(False,5000),(True,1054),(False,None)])
def test_expansion_stops_before_request_if_quota_ambiguous_or_low(monkeypatch,explicit,remaining):
    monkeypatch.setenv("FREENEWSAPI_KEY","synthetic-credential")
    counts={"api_requests":65}
    f=e.QuotaSafeFeed(counts);f.last_explicit=explicit;f.remaining=remaining
    with pytest.raises(e.QuotaHold,match="expansion_quota_unconfirmed_or_insufficient"):f.begin_expansion()
    assert counts["api_requests"]==65 and f.blocked and not f.expansion

def test_expansion_missing_header_and_429_latch_no_retry(monkeypatch):
    monkeypatch.setenv("FREENEWSAPI_KEY","synthetic-credential")
    monkeypatch.setattr(e.time,"sleep",lambda _:None)
    class Response:
        status=200;headers={}
        def __enter__(self):return self
        def __exit__(self,*args):pass
    class Missing:
        def open(self,req,timeout):return Response()
    class Denied:
        def open(self,req,timeout):raise e.urllib.error.HTTPError(req.full_url,429,"rate limited",{},None)
    for opener,reason in [(Missing(),"daily_quota_header_missing"),(Denied(),"feed_access_or_quota_denied")]:
        counts={"api_requests":65};f=e.QuotaSafeFeed(counts);f.last_explicit=True;f.remaining=4000
        f.opener=opener;f.begin_expansion()
        with pytest.raises(e.QuotaHold,match=reason):f.get("news",{})
        assert counts["api_requests"]==66 and f.blocked
        with pytest.raises(e.QuotaHold,match="quota_unconfirmed_or_insufficient"):f.get("news",{})
        with pytest.raises(e.QuotaHold,match="expansion_quota_unconfirmed_or_insufficient"):f.begin_expansion()
        assert counts["api_requests"]==66

def test_publisher_canonical_url_dedup_before_html_network(monkeypatch):
    url="https://www.example.org/article?b=2&a=1&utm_source=test"
    key=e.canonical_url_key(url)
    assert key==e.canonical_url_key("https://example.org/article?a=1&b=2")
    monkeypatch.setattr(e,"public_publisher_url",lambda u:True)
    class DenyNetwork:
        def open(self,*a,**k):pytest.fail("duplicate publisher source must not be fetched")
    monkeypatch.setattr(e.urllib.request,"build_opener",lambda *a:DenyNetwork())
    value=e.verify_source_page({"url":url},seen_urls={key})
    assert value=={"verified":False,"duplicate_url":True}

@pytest.mark.parametrize('expand_pairs',[True,False])
def test_adaptive_expansion_adds_new_pairs_not_repeated_calls(monkeypatch,tmp_path,expand_pairs):
    titles=[
        ("Australia flood warning river rainfall","environment"),("Parliament approves election legislation budget","politics"),
        ("NASA spacecraft satellite research launches","science"),("Hospital vaccine medical guidance announced","health"),
        ("Power grid electricity outage reported","business"),("Airport flight transport disruption reported","world"),
        ("iPhone security update fixes vulnerability","technology"),("Film festival announces cultural programme","culture"),
        ("Central bank interest rate decision","business"),("Court referendum constitutional ruling announced","politics"),
        ("Scientists study optical tweezer molecules","science"),("Railway train transit extension announced","world"),
        ("Smart TV webOS redesigned interface","technology"),("Weather cyclone rainfall forecast warning","environment"),
        ("Hospital patient medical policy announced","health"),("Wind energy renewable power supply","business"),
        ("Public protest demonstration reported downtown","world"),("Gaming console video game release","technology"),
        ("Oil tanker port shipping service","world"),("Rare earth semiconductor export ban","technology"),
        ("Space telescope planet observations confirmed","science"),("Railway terminal transport service reopened","world"),
        ("Regional vaccine hospital medical approval","health"),("New electricity power station unveiled","business"),
        ("New phone software patch Android","technology"),("Flood wildfire warning northern provinces","environment"),
        ("Supreme court judicial referendum reviewed","politics"),("Financial market tariff inflation report","business")]
    pool=[]
    for i,(title,topic) in enumerate(titles):
        for j in range(2 if i<5 else 1):
            pool.append({"uuid":f"{i}-{j}","title":title+(" update" if j else ""),"publisher":f"Outlet {i}-{j}","published_at":"2026-12-24T08:00:00Z","topic":topic,"score":100-i})
    calls=[];attempts=set()
    class FakeAPI:
        def __init__(self,counts):self.counts=counts;self.expansion=False
        def begin_expansion(self):
            self.expansion=True
            e.bump(self.counts,"expansion_quota_confirmed")
        def get(self,path,params):
            assert path=="news" and "in_title" in params
            e.bump(self.counts,"api_requests");calls.append(tuple(sorted(params["in_title"].split())))
            if not self.expansion or not expand_pairs:return []
            keys=set(params["in_title"].split())
            candidates=[]
            for i,(title,topic) in enumerate(titles):
                if i<5 or not keys<=e.title_tokens(title):continue
                candidates.append({"uuid":f"{i}-new","title":title+" update","publisher":f"Independent {i}","published_at":"2026-12-24T09:00:00Z","topic":topic,"score":90-i})
            return candidates
    def fake_pool(api):
        api.counts.update(api_requests=21,initial_listing_requests=21,daily_quota_confirmed=1)
        return pool
    def fake_detail(candidate,counts,api,phase,seen_urls=None):
        ident=candidate["uuid"]
        assert ident not in attempts
        attempts.add(ident)
        e.bump(counts,"api_requests");e.bump(counts,"detail_attempts");e.bump(counts,"primary_detail_attempts" if phase=="primary" else "secondary_detail_attempts")
        e.bump(counts,"verified_source_pages")
        url="https://publisher-"+ident+".example/article"
        context=[{"text":f"Confirmed factual context {ident} statement {k} about the relevant topic.","verified":True,"source_field":"publisher_page"} for k in range(4)]
        return dict(candidate,incipit="",body="",url=url,verification={"verified":True,"verified_context":context,"verified_at":"2026-12-24T10:00:00Z","final_url":url,"title_match":1})
    monkeypatch.setattr(e,"QuotaSafeFeed",FakeAPI)
    monkeypatch.setattr(e,"fetch_pool",fake_pool)
    monkeypatch.setattr(e,"fetch_official_metadata",lambda counts,*args:[])
    monkeypatch.setattr(e,"listing_items",lambda rows,topic:rows)
    monkeypatch.setattr(e,"_fetch_record",fake_detail)
    monkeypatch.setattr(e.news,"_score",lambda x:x.get("score",0))
    counts={}
    if expand_pairs:
        e.collect_registry(tmp_path/"registry.json",counts)
        assert counts["expanded_verified_pair_groups"]>=8 and counts["secondary_candidate_groups"]>=8
        assert (tmp_path/"registry.json").exists()
    else:
        with pytest.raises(e.QuotaHold,match="source_registry_insufficient_for_enrichment"):
            e.collect_registry(tmp_path/"registry.json",counts)
        assert counts["expanded_verified_pair_groups"]==5 and counts["secondary_candidate_groups"]==5
        assert not (tmp_path/"registry.json").exists()
    assert counts["base_verified_pair_groups"]==5 and counts["base_api_requests"]<=65
    assert counts["expansion_started"]==1
    assert counts["expansion_title_queries"]<=20 and len(calls)==len(set(calls))
    assert counts["api_requests"]<=120 and counts["api_requests"]>counts["base_api_requests"]
    assert len(attempts)==counts["detail_attempts"]
    assert counts["primary_category_slots"]>=10

def test_no_expansion_if_base_target_and_diversity_ready():
    selected=[]
    for i in range(10):
        selected.append({"item":{"category":f"C{i//2}","visual_scene":f"S{i//2}","publisher":f"Publisher {i}","secondary_opportunity":i<8},"secondary":[{}] if i<8 else []})
    class NoAPI:
        def begin_expansion(self):pytest.fail("ready base must not expand")
    counts={"api_requests":65}
    e.expand_registry([],selected,set(),set(),set(),set(),set(),counts,NoAPI(),lambda phase:None)
    assert counts.get("expansion_started",0)==0 and counts["secondary_candidate_groups"]==8
