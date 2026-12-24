"""One-off recipient-encrypted QA sample. Never upload plaintext."""
from __future__ import annotations
from pathlib import Path
from io import BytesIO
import os
import zipfile
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AAD=b"informalbuff-proof-v1"
PUBLIC_KEY=b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAsMlpOYuvCigjrh7/RFur
ogq1E2uOLlR1quQ6Yljww+JomavRHynq1H9NTZcVzDE3T5pMZxUw+eIzF+7Qwnu8
KJHeKQE+KsiNf64uX229Do08AoGQ0lYWK19ERaH8IfskqY2cHnxoNJwkOFGtxEvE
eOfbzkzRYQECtQ9XdRkncdKp1UOmviXjjlL0vJe7oRACE0UF7XpzS6gI3FzbTDiE
umLJKYq7T7SBW8Kbsc3nNmp4P62NnxsXyexA8Sm85aPzZC3WKv/ekOlK4Unsv8e9
S5xO7oHKadvdjz9Z/PC8wO2OxfPXWNYr4x75D/h8zOrSTgUGzyoHFn6SPnR2pVau
T75AqjXpKO/+LOvTkHp1+YwImxxn9rWsofFtQj2iW2K4H1rNjHqN7W6aYsIEE7MF
LcgVMqTW4uX3Uii/29VnnIEWsvVCqi3uUCkiTJpb4N04GVGOmw2TsilxSXbE3Mqa
+6106tg5idAk3BRH7ZDiFCPCjd1qb7RdHO1au/lG2ffbAgMBAAE=
-----END PUBLIC KEY-----
"""
ALLOWLIST=(
    "evening/InformalBuff-Top10-v2-live-test.mp4",
    "evening/InformalBuff-Top10-v2-live-cover.jpg",
    "evening-long/InformalBuff-Longform-v2-evening-qa.mp4",
    "evening-long/InformalBuff-Longform-v2-cover.jpg",
)

def encrypt_bundle(root: Path, dest: Path, public_pem: bytes=PUBLIC_KEY, *, kind: str="both") -> int:
    root=root.resolve()
    public=serialization.load_pem_public_key(public_pem)
    if not isinstance(public,rsa.RSAPublicKey) or public.key_size!=3072:
        raise ValueError("recipient key must be RSA-3072")
    allowed={"both":ALLOWLIST,"short":ALLOWLIST[:2],"long":ALLOWLIST[2:]}[kind]
    selected=[]
    total=0
    for name in allowed:
        path=root/name
        if path.is_symlink() or not path.is_file(): continue
        path.resolve().relative_to(root)
        total+=path.stat().st_size
        if total>200_000_000: raise ValueError("proof exceeds bounded size")
        selected.append((path,name))
    if not selected: return 0
    buffer=BytesIO()
    with zipfile.ZipFile(buffer,"w",compression=zipfile.ZIP_STORED) as z:
        for path,name in selected: z.write(path,name)
    aes=os.urandom(32)
    nonce=os.urandom(12)
    wrapped=public.encrypt(aes,padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    if len(wrapped)!=384: raise ValueError("unexpected wrapped key size")
    encrypted=AESGCM(aes).encrypt(nonce,buffer.getvalue(),AAD)
    if dest.exists(): raise ValueError("proof already exists")
    dest.write_bytes(b"IBP1"+wrapped+nonce+encrypted)
    return len(selected)

if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument("--kind",choices=["short","long","both"],default="both");args=ap.parse_args()
    dest=Path("out/proof.enc" if args.kind=="both" else f"out/proof-{args.kind}.enc")
    count=encrypt_bundle(Path("out"),dest,kind=args.kind)
    print("encrypted final sample count:",count)
