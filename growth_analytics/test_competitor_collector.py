import unittest, sys, subprocess, os, json, copy
from datetime import datetime, timezone
from pathlib import Path
from competitor_collector import *
from growth_agent import analyze
NOW=datetime(2026,12,24,12,tzinfo=timezone.utc)
CID=CHANNELS["vox"][1]
def entry(video="AbCdEfGhIjK",published="2026-12-23T12:00:00Z",channel=CID,title="Why a synthetic issue matters"):
    return f'<entry><yt:videoId>{video}</yt:videoId><yt:channelId>{channel}</yt:channelId><title>{title}</title><published>{published}</published><link href="https://malicious.invalid/secret"/><media:group><media:community><media:statistics views="999999"/></media:community></media:group></entry>'
def feed(*entries,channel=CID):
    return ('<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/"><yt:channelId>'+channel+'</yt:channelId>'+''.join(entries)+'</feed>').encode()
class Tests(unittest.TestCase):
    def test_valid_feed(self):
        r=parse_feed(feed(entry()),"vox",NOW);self.assertEqual(r["status"],"complete")
        item=r["items"][0];self.assertEqual(item["url"],"https://www.youtube.com/watch?v=AbCdEfGhIjK");self.assertEqual(item["title_style"],"why-explainer-title")
        self.assertIsNone(item["views"]);self.assertIsNone(item["retention_pct"]);self.assertNotIn("malicious",json.dumps(item))
    def test_stale_and_updated_not_publication(self):
        r=parse_feed(feed(entry(published="2026-12-01T12:00:00Z")),"vox",NOW)
        self.assertEqual(r["status"],"no_recent_in_feed")
    def test_missing_or_future_publication(self):
        r=parse_feed(feed(entry(published="2026-12-25T12:00:00Z"),entry(video="AbCdEfGhIjL",published="")),"vox",NOW)
        self.assertEqual(r["status"],"partial");self.assertFalse(r["items"])
    def test_wrong_root(self):
        with self.assertRaises(FeedError):parse_feed(feed(entry(),channel="UCother"),"vox",NOW)
    def test_wrong_entry(self):
        r=parse_feed(feed(entry(channel="UCother")),"vox",NOW);self.assertEqual(r["status"],"partial");self.assertFalse(r["items"])
    def test_no_xml_placeholder(self):
        with self.assertRaises(FeedError):parse_feed(b'<?xml version="1.0"?><static>Placeholder</static>',"vox",NOW)
    def test_xxe(self):
        with self.assertRaises(FeedError):parse_feed(b'<!DOCTYPE x [ <!ENTITY leak SYSTEM "file:///etc/passwd"> ]><x>&leak;</x>',"vox",NOW)
    def test_oversize(self):
        with self.assertRaises(FeedError):parse_feed(b"x"*(MAX_BYTES+1),"vox",NOW)
    def test_bad_id_duplicate(self):
        r=parse_feed(feed(entry(),entry(),entry(video="../invalid")),"vox",NOW)
        self.assertEqual(r["status"],"partial");self.assertEqual(len(r["items"]),1)
    def test_unknown_source(self):
        with self.assertRaises(FeedError):collect(["http://localhost"],lambda _:None,NOW)
    def test_disabled(self):
        calls=[];r=collect([],lambda u:calls.append(u),NOW);self.assertEqual(calls,[]);self.assertEqual(r["competitor_observations"],[])
    def test_approved_only(self):
        calls=[];r=collect(["vox"],lambda u:(calls.append(u) or feed(entry())),NOW)
        self.assertEqual(calls,[source_url("vox")]);self.assertEqual(len(r["competitor_observations"]),1)
        snapshot={"as_of":NOW.isoformat(),"sources":[],"competitor_observations":[]}
        merged=attach_to_snapshot(snapshot,r);self.assertEqual(len(analyze(merged)["competitor_observations"]),1)
        self.assertEqual(len(attach_to_snapshot(merged,r)["competitor_observations"]),1)
    def test_unavailable(self):
        def fail(_):raise FeedError("network")
        r=collect(["vox"],fail,NOW);self.assertEqual(r["feed_sources"][0]["status"],"unavailable_or_unverified");self.assertFalse(r["competitor_observations"])
    def test_ssrf(self):
        for url in ("http://127.0.0.1/","https://www.youtube.com/redirect?x=internal","https://www.youtube.com/xml/feeds/videos.xml?channel_id=notallowed"):
            with self.assertRaises(FeedError):safe_fetch(url)
    def test_cli_disabled(self):
        p=Path(__file__).parent/"competitor_collector.py";r=subprocess.run([sys.executable,str(p)],capture_output=True,text=True,check=True);self.assertIn("disabled",r.stdout)
if __name__=="__main__":unittest.main()

