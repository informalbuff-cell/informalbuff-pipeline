"""Opt-in report runner; no scheduler, publishing or plaintext storage."""
import json,os,re,sys
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from report_envelope import seal_report, fingerprint
from buffer_collector import collect, http_graph, private_report

def main():
    success=False
    try:
        if os.environ.get("GROWTH_ENCRYPTED_REPORT_ENABLED")!="true":return 1
        if os.environ.get("GITHUB_REPOSITORY")!="informalbuff-cell/informalbuff-pipeline":return 1
        key=os.environ.get("BUFFER_API_KEY")
        pem=os.environ.get("GROWTH_RECIPIENT_PUBLIC_KEY")
        expected=os.environ.get("GROWTH_RECIPIENT_SHA256")
        run=os.environ.get("GITHUB_RUN_ID","")
        kind=os.environ.get("GROWTH_REPORT_KIND","daily")
        if not (key and pem and expected and re.fullmatch(r"[1-9][0-9]{0,19}",run) and kind in ("daily","weekly")):return 1
        public=serialization.load_pem_public_key(pem.encode("ascii"))
        import hmac
        if not hmac.compare_digest(fingerprint(public),expected):return 1
        snapshot,reasons=collect(lambda q,v:http_graph(key,q,v),days=30 if kind=="weekly" else 7,max_pages=2)
        if not any(s["status"]!="unavailable" for s in snapshot["sources"]):return 1
        report=private_report(snapshot,reasons)
        envelope=seal_report(report,public,expected,run,kind)
        directory=Path("growth-private-encrypted-out")
        directory.mkdir(mode=0o700,exist_ok=False)
        filename=directory/"report.ibg"
        fd=os.open(filename,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,"O_NOFOLLOW",0),0o600)
        with os.fdopen(fd,"wb") as out:out.write(envelope)
        success=True
        return 0
    except Exception:
        return 1
    finally:
        print(json.dumps({"encrypted_report_created":success},separators=(",",":")))

if __name__=="__main__":raise SystemExit(main())
