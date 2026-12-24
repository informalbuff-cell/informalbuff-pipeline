import json,sys
from pathlib import Path
from datetime import datetime,timezone
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from schedule import slot_for,pregen_plan
from publish import run,make_plan
from publishing.buffer_live import match_channels,BufferClient

def test_ist_pregen_and_late_slot():
    # 23:30 UTC = 05:00 IST next calendar date; no silent rollover.
    m=pregen_plan("30 23 * * *",datetime(2026,12,23,23,30,tzinfo=timezone.utc))
    assert m["ready"] and m["slot_key"]=="2026-12-24:morning" and m["due_utc"]=="2026-12-24T01:30:00+00:00"
    e=pregen_plan("30 11 * * *",datetime(2026,12,24,11,30,tzinfo=timezone.utc))
    assert e["ready"] and e["due_utc"]=="2026-12-24T13:30:00+00:00"
    late=pregen_plan("30 23 * * *",datetime(2026,12,24,1,30,tzinfo=timezone.utc))
    assert not late["ready"] and late["slot_key"]=="2026-12-24:morning"
    assert make_plan("morning","x",None,{},slot_date="2026-12-23")[0]["slot_key"]=="2026-12-23:morning"
    with pytest.raises(ValueError): slot_for("morning",local_date="20261224")
    with pytest.raises(ValueError): slot_for("morning",datetime(2026,12,24))

def test_matching_exact_ids_names_and_ambiguity():
    valid={"id":"ig-a","service":"instagram","name":"informal.buff","displayName":"informal.buff"}
    unrelated={"id":"ig-b","service":"instagram","name":"other","displayName":"other"}
    assert match_channels([unrelated])["instagram"] is None
    assert match_channels([valid,dict(valid,id="ig-c")])["instagram"] is None
    assert match_channels([valid,dict(valid,id="ig-c")],{"instagram":"ig-a"})["instagram"]==valid

def test_live_destination_checks_require_exact_ids_and_enabled_capability():
    def graph(q,variables=None):
        if "AccountOrgs" in q:return {"account":{"organizations":[{"id":"o1","name":"Owner"}]}}
        return {"channels":[{"id":"ig1","service":"instagram","name":"informal.buff","isLocked":False,"isQueuePaused":False,"isDisconnected":False,"allowedActions":["scheduleUpdates"]}]}
    c=BufferClient(api_key="test",graph=graph,live=True)
    assert not c.check()["ok"]
    assert c.check(approved_org="o1",approved_ids={"instagram":"ig1"},required={"instagram"})["live_eligible"]
    assert not c.check(approved_org="o2",approved_ids={"instagram":"ig1"},required={"instagram"})["ok"]
    assert not c.check(approved_org="o1",approved_ids={"instagram":"wrong"},required={"instagram"})["ok"]

def test_active_publish_never_uses_ephemeral_ledger(tmp_path,monkeypatch):
    config=tmp_path/"cfg.json";config.write_text(json.dumps({"enabled":True,"dry_run":False}))
    monkeypatch.setenv("INFORMALBUFF_PUBLISHING_ENABLED","true")
    monkeypatch.setenv("INFORMALBUFF_DURABLE_RECEIPTS_CONFIRMED","true")
    blocked=run("morning","unused.mp4",None,str(config),str(tmp_path/"r.json"),live=True,slot_date="2026-12-24")
    assert blocked["live"] is False and "transactional ledger" in blocked["error"]
    assert not (tmp_path/"r.json").exists()

def test_internal_live_entrypoint_also_held(tmp_path,monkeypatch):
    from publish import _run
    cfg=tmp_path/"cfg.json";cfg.write_text(json.dumps({"enabled":True,"dry_run":False}))
    monkeypatch.setenv("INFORMALBUFF_PUBLISHING_ENABLED","true")
    result=_run("morning","unused.mp4",None,str(cfg),str(tmp_path/"r.json"),live=True,slot_date="2026-12-24")
    assert not result["live"] and "transactional ledger" in result["error"]
