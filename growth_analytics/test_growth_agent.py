import unittest, copy, os, json, contextlib, io, sys, subprocess
from pathlib import Path
from growth_agent import analyze, main
BASE={"as_of":"2026-12-24T12:00:00Z","sources":[{"name":"Buffer connector","status":"zero_match","observed_at":"2026-12-24T11:00:00Z","window_start":"2026-12-17T11:00:00Z","window_end":"2026-12-24T11:00:00Z","posts":[]}],"competitor_observations":[]}
def post(i,hook,views):
 return {"platform":"youtube","post_id":str(i),"format":"short","hook_variant":hook,"published_at":"2026-12-22T00:00:00Z","metric_observed_at":"2026-12-23T00:00:00Z","measurement_window_hours":24,"metrics":{"views":views}}
class Tests(unittest.TestCase):
 def test_zero_match_not_zero_reach(self):
  x=analyze(BASE);self.assertEqual(x["comparisons"],[]);self.assertFalse(x["sources"][0]["fresh_metrics"]);self.assertIn("not zero reach",str(x["recommendations"]))
 def test_cohort(self):
  d=copy.deepcopy(BASE);s=d["sources"][0];s["status"]="complete";s["posts"]=[post(i,"A",v) for i,v in enumerate((20,30,40))]+[post(i,"B",v) for i,v in enumerate((0,10,10),3)]
  r=analyze(d);self.assertTrue(r["sources"][0]["fresh_metrics"]);self.assertEqual(r["comparisons"][0]["variants"][0]["median"],30);self.assertEqual(r["comparisons"][0]["variants"][1]["median"],10)
 def test_missing_metrics_not_zero(self):
  d=copy.deepcopy(BASE);s=d["sources"][0];s["status"]="partial";s["posts"]=[post(i,"A",None) for i in range(3)]
  r=analyze(d);self.assertFalse(r["sources"][0]["fresh_metrics"]);self.assertEqual(r["comparisons"],[])
 def test_small_samples(self):
  d=copy.deepcopy(BASE);s=d["sources"][0];s["status"]="partial";s["posts"]=[post(1,"A",10),post(2,"B",20)]
  self.assertEqual(analyze(d)["comparisons"],[])
 def test_invalid_metric(self):
  d=copy.deepcopy(BASE);s=d["sources"][0];s["status"]="complete";s["posts"]=[post(0,"A",-1)]
  with self.assertRaises(ValueError):analyze(d)
 def test_no_duplicates(self):
  d=copy.deepcopy(BASE);s=d["sources"][0];s["status"]="complete";s["posts"]=[post(0,"A",10),post(0,"A",10)]
  with self.assertRaises(ValueError):analyze(d)
 def test_stale(self):
  d=copy.deepcopy(BASE);d["as_of"]="2026-12-27T12:00:00Z";s=d["sources"][0];s["status"]="complete";s["posts"]=[post(i,"A",10) for i in range(3)]
  r=analyze(d);self.assertTrue(r["sources"][0]["stale"]);self.assertFalse(r["sources"][0]["fresh_metrics"])
 def test_no_scraping(self):
  d=copy.deepcopy(BASE);d["competitor_observations"]=[{"access":"unauthorized_scrape","source_url":"https://example.com","observed_at":d["as_of"],"account":"fixture","observation":"sample","experiment":"test"}]
  with self.assertRaises(ValueError):analyze(d)
 def test_cli_entry(self):
  fd=os.memfd_create("growth-test");os.write(fd,json.dumps(BASE).encode());os.lseek(fd,0,0)
  prior=sys.argv;sys.argv=["growth","--input",f"/proc/self/fd/{fd}"]
  try:
   out=io.StringIO()
   with contextlib.redirect_stdout(out):main()
   self.assertEqual(json.loads(out.getvalue())["sources"][0]["status"],"zero_match")
  finally:sys.argv=prior;os.close(fd)
 def test_cli_subprocess(self):
  path=Path(__file__).parent/"examples"/"synthetic_zero_match.json"
  result=subprocess.run([sys.executable,str(Path(__file__).parent/"growth_agent.py"),"--input",str(path)],check=True,capture_output=True,text=True)
  self.assertEqual(json.loads(result.stdout)["sources"][0]["status"],"zero_match")
if __name__=="__main__":unittest.main()

