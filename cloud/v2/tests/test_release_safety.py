import hashlib
import json
import sys
from pathlib import Path
from datetime import datetime,timezone,timedelta

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from schedule import ReceiptStore
from publish import release_ready, run
from publishing.buffer_live import build_post_input

def test_uncertain_and_private_receipts_block_duplicate(tmp_path):
    file=tmp_path/"receipts.json"
    s=ReceiptStore(file)
    for k, state in enumerate(("IN_FLIGHT","UNCERTAIN","UPLOADED_PRIVATE","SCHEDULED","POSTED")):
        s.mark(str(k),state,{"provider_id":"known"})
        assert ReceiptStore(file).should_skip(str(k))
    s.hold("0","timeout")
    assert ReceiptStore(file).get("0")["receipt"]["provider_id"]=="known"

def test_model_and_technical_gate_bound_to_video(tmp_path):
    media=tmp_path/"short.mp4";media.write_bytes(b"verified sample")
    (tmp_path/"render-qa.json").write_text(json.dumps({"release_ready":True,"media_sha256":hashlib.sha256(media.read_bytes()).hexdigest()}))
    f=tmp_path/"qa-summary-public.json"
    f.write_text(json.dumps({"gates":{"technical":True,"editorial":True,"visual":True}}))
    assert release_ready(media,"short")
    media.write_bytes(b"changed")
    assert not release_ready(media,"short")

def test_explicit_buffer_schedule():
    at=(datetime.now(timezone.utc)+timedelta(hours=3)).isoformat()
    p=build_post_input({"id":"1","service":"instagram"},"text","asset",due_at=at)
    assert p["mode"]=="customScheduled" and p["dueAt"]==at

def test_dry_run_config_never_activates_network(tmp_path,monkeypatch):
    cfg=tmp_path/"config.json";cfg.write_text(json.dumps({"enabled":True,"dry_run":True}))
    monkeypatch.setenv("INFORMALBUFF_PUBLISHING_ENABLED","true")
    assert run("morning",str(tmp_path/"never.mp4"),None,str(cfg),None,live=True)["dry_run"]
    cfg.write_text(json.dumps({"enabled":True,"dry_run":False}))
    monkeypatch.delenv("INFORMALBUFF_DURABLE_RECEIPTS_CONFIRMED",raising=False)
    assert "error" in run("morning",str(tmp_path/"never.mp4"),None,str(cfg),None,live=True)
