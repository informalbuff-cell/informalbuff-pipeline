import unittest
from buffer_scope_probe import scope_probe
from buffer_collector import ORG,CHANNELS,POSTS

class ScopeProbeTests(unittest.TestCase):
    def graph(self,q,v):
        if q==ORG: return {"account":{"organizations":[{"id":"fake-org"}]}}
        if q==CHANNELS: return {"channels":[{"id":p,"service":p,"name":"Informal Buff"} for p in ("instagram","facebook","youtube")]}
        if q==POSTS:
            c=v["input"]["filter"]["channelIds"][0]
            return {"posts":{"edges":[] if c=="youtube" else [{"node":{"channelId":c,"metricsUpdatedAt":"fictional","metrics":[{"value":42}]}}]}}
        raise AssertionError()
    def test_read_only_coverage_boolean(self):
        self.assertEqual(scope_probe(self.graph),{"identity_verified":True,"analytics_scope_verified":True,"metric_coverage_verified":True})
    def test_graphql_error_is_not_printed(self):
        def bad(q,v):
            if q==POSTS: raise ValueError("private mock")
            return self.graph(q,v)
        self.assertEqual(scope_probe(bad),{"identity_verified":True,"analytics_scope_verified":False,"metric_coverage_verified":False})
    def test_empty_metrics_do_not_prove_coverage(self):
        def empty(q,v):
            return {"posts":{"edges":[]}} if q==POSTS else self.graph(q,v)
        self.assertEqual(scope_probe(empty),{"identity_verified":True,"analytics_scope_verified":True,"metric_coverage_verified":False})
