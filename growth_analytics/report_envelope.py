"""Private growth-report envelope. Public metadata is limited to delivery context."""
import hashlib, hmac, json, re, struct, os
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC=b"IBG1"
MAX_REPORT=8*1024*1024
MAX_HEADER=1024
MAX_WRAPPED=1024

def _public(key):
    if not isinstance(key,rsa.RSAPublicKey) or key.key_size not in (3072,4096):
        raise ValueError("invalid_recipient")
    return key

def fingerprint(key):
    public=_public(key)
    return hashlib.sha256(public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()

def _validate(header):
    if set(header)!={"schema","recipient_sha256","repository","workflow_run","report_kind"}: raise ValueError("invalid_header")
    if header["schema"]!="informalbuff-growth-v1" or header["report_kind"] not in ("daily","weekly"):raise ValueError("invalid_header")
    if header["repository"]!="informalbuff-cell/informalbuff-pipeline":raise ValueError("invalid_repository")
    if not re.fullmatch(r"[1-9][0-9]{0,19}",header["workflow_run"]):raise ValueError("invalid_run")
    if not re.fullmatch(r"[0-9a-f]{64}",header["recipient_sha256"]):raise ValueError("invalid_fingerprint")
    return header

def _json(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False,ensure_ascii=False).encode("utf-8")

def _oaep():
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=b"informalbuff-growth-envelope-v1")

def seal_report(report, public_key, expected_fingerprint, workflow_run, report_kind):
    if not isinstance(report,dict):raise ValueError("invalid_report")
    key=_public(public_key); actual=fingerprint(key)
    if not hmac.compare_digest(actual,expected_fingerprint):raise ValueError("recipient_mismatch")
    header=_validate({"schema":"informalbuff-growth-v1","recipient_sha256":actual,"repository":"informalbuff-cell/informalbuff-pipeline","workflow_run":str(workflow_run),"report_kind":report_kind})
    raw=_json(report)
    if not 1<=len(raw)<=MAX_REPORT:raise ValueError("report_size")
    hb=_json(header)
    prefix=MAGIC+struct.pack(">H",len(hb))+hb
    aes=os.urandom(32);nonce=os.urandom(12)
    wrapped=key.encrypt(aes,_oaep())
    return prefix+struct.pack(">H",len(wrapped))+wrapped+nonce+AESGCM(aes).encrypt(nonce,raw,prefix)

def open_report(envelope, private_key, expected_fingerprint, workflow_run, report_kind):
    if not isinstance(private_key,rsa.RSAPrivateKey):raise ValueError("invalid_private_key")
    if not isinstance(envelope,bytes) or not 40<=len(envelope)<=MAX_REPORT+MAX_HEADER+MAX_WRAPPED+64 or envelope[:4]!=MAGIC:raise ValueError("invalid_envelope")
    n=struct.unpack(">H",envelope[4:6])[0]
    if not 1<=n<=MAX_HEADER or len(envelope)<6+n+2+12+16:raise ValueError("invalid_header_size")
    prefix=envelope[:6+n];header=_validate(json.loads(prefix[6:]))
    actual=fingerprint(private_key.public_key())
    if not hmac.compare_digest(actual,expected_fingerprint) or not hmac.compare_digest(actual,header["recipient_sha256"]):raise ValueError("recipient_mismatch")
    if header["workflow_run"]!=str(workflow_run) or header["report_kind"]!=report_kind:raise ValueError("delivery_context_mismatch")
    offset=6+n
    m=struct.unpack(">H",envelope[offset:offset+2])[0];offset+=2
    if m!=private_key.key_size//8 or len(envelope)<offset+m+12+16:raise ValueError("invalid_wrap")
    aes=private_key.decrypt(envelope[offset:offset+m],_oaep());offset+=m
    plaintext=AESGCM(aes).decrypt(envelope[offset:offset+12],envelope[offset+12:],prefix)
    if not 1<=len(plaintext)<=MAX_REPORT:raise ValueError("report_size")
    report=json.loads(plaintext)
    if not isinstance(report,dict):raise ValueError("invalid_report")
    return report
