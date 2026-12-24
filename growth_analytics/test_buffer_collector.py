import unittest, os, json, subprocess, sys, copy
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from buffer_collector import *
NOW=datetime(2026,12,24,12,tzinfo=timezone.utc)
def post(id="p1",channel="c1",updated="2026-12-24T10:00:00Z",metrics=None):
    return {"node":{"id":id,"channelId":channel,"sentAt":"2026-12-23T10:00:00Z","metricsUpdatedAt":updated,"metrics":metrics if metrics is not None else [{"type":"views","unit":"count","value":0},{"type":"reach","unit":"count","value":5}]}}
def graph_factory(pages=None,channels=None,deny=False):
    calls=[]; pages=pages or [(False,[post()])]
    channels=channels if channels is not None else [{"id":"c1","name":"informal.buff","displayName":"Informal Buff","service":"instagram"}]
    pages=list(pages)
    def graph(q,v):
        calls.append((q,v))
        if q==ORG:return {"account":{"organizations":[{"id":"org1"}]}}
        if q==CHANNELS:return {"channels":channels}
        if deny:raise CollectorError("graphql_error_or_insights_scope")
        if q!=POSTS:raise AssertionError("unexpected query")
        more,edges=pages.pop(0)
        return {"posts":{"edges":edges,"pageInfo":{"hasNextPage":more,"endCursor":str(len(pages)) if more else None}}}
    return graph,calls
class Tests(unittest.TestCase):
    def test_real_zero_and_missing_channel(self):
        g,calls=graph_factory();s,r=collect(g,NOW);self.assertEqual(s["sources"][0]["posts"][0]["metrics"]["views"],0);self.assertEqual(s["sources"][1]["status"],"unavailable");self.assertTrue(all(q in (ORG,CHANNELS,POSTS) for q,v in calls));self.assertEqual(calls[-1][1]["input"]["filter"]["status"],["sent"])
        report=private_report(s,r);self.assertEqual(report["private_baselines"][0]["metrics"]["views"]["median"],0)
    def test_wrong_channel_name_not_selected(self):
        g,calls=graph_factory(channels=[{"id":"wrong","name":"other","displayName":"other","service":"instagram"}]);s,r=collect(g,NOW);self.assertEqual(len(calls),2);self.assertEqual(s["sources"][0]["status"],"unavailable")
    def test_ambiguous_channel_refused(self):
        g,calls=graph_factory(channels=[{"id":i,"name":"informal.buff","displayName":"Informal Buff","service":"instagram"} for i in ["a","b"]]);s,r=collect(g,NOW);self.assertEqual(len(calls),2);self.assertEqual(s["sources"][0]["status"],"unavailable")
    def test_scope_denied(self):
        g,_=graph_factory(deny=True);s,r=collect(g,NOW);self.assertEqual(s["sources"][0]["status"],"unavailable");self.assertIn("metrics_unavailable_or_scope",r)
    def test_zero_matches(self):
        g,_=graph_factory(pages=[(False,[])]);s,r=collect(g,NOW);self.assertEqual(s["sources"][0]["status"],"zero_match")
    def test_pagination_and_budget(self):
        g,calls=graph_factory(pages=[(True,[post("p1")]),(False,[post("p2")])]);s,r=collect(g,NOW);self.assertEqual(len(s["sources"][0]["posts"]),2);self.assertIsNotNone(calls[-1][1]["after"])
        g,_=graph_factory(pages=[(True,[post()])]);s,r=collect(g,NOW,max_pages=1);self.assertEqual(s["sources"][0]["status"],"partial")
    def test_unexpected_channel_refused(self):
        g,_=graph_factory(pages=[(False,[post(channel="outside")])]);s,r=collect(g,NOW);self.assertEqual(s["sources"][0]["posts"],[]);self.assertEqual(s["sources"][0]["status"],"partial")
    def test_stale_metrics_excluded(self):
        g,_=graph_factory(pages=[(False,[post(updated="2026-12-20T12:00:00Z")])]);s,r=collect(g,NOW);self.assertEqual(s["sources"][0]["posts"][0]["metrics"],{});self.assertIsNone(s["sources"][0]["posts"][0]["metric_observed_at"])
    def test_unknown_metric_or_unit_not_mapped(self):
        g,_=graph_factory(pages=[(False,[post(metrics=[{"type":"views","unit":"percentage","value":7},{"type":"averageTimeWatched","unit":"count","value":11},{"type":"impressions","unit":"count","value":4}])])]);s,r=collect(g,NOW);self.assertEqual(s["sources"][0]["posts"][0]["metrics"],{"impressions":4})
    def test_official_queries_only(self):
        with self.assertRaises(CollectorError):http_graph("not-a-real-secret","mutation Evil {}",{})
    def test_disabled_cli(self):
        p=Path(__file__).parent/"buffer_collector.py"
        proc=subprocess.run([sys.executable,str(p)],capture_output=True,text=True,check=True,env={"PATH":os.getenv("PATH","")})
        self.assertEqual(proc.stdout.strip(),"growth collector: disabled")
    def test_no_live_key(self):
        p=Path(__file__).parent/"buffer_collector.py"
        proc=subprocess.run([sys.executable,str(p),"--live-read"],capture_output=True,text=True,env={"PATH":os.getenv("PATH","")})
        self.assertEqual(proc.returncode,2);self.assertIn("authorized key not configured",proc.stdout)
if __name__=="__main__":unittest.main()

