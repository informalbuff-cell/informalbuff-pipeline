"""Synthetic frame proof only, exact existing review recipient, no source/media acquisition."""
from pathlib import Path
import os,hashlib,io,zipfile
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
root=Path(os.environ["DOC_FRAME_PROOF_DIR"])
pem=b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAkelFv8eGYHTgZjB7OIzM
xAC2zRuJzQPEO2mmzSs68XkILQCuXOrkHTGg6+dOiK6jJt72x04kGtlfo+XnS+Sc
VMElSr0U+Q2ZS/xtxS4IonTaSoOLCimkMPbyp020UXN5Z2gel9VmICFjLfDAKiz/
JeJA6wHU8iDfzw5T4Ridqwcvqpx8Sq2KmDk8wBXCgeldvZkxpDzrQsCJjp9cLDkI
781uFqo550xrX6+mJVoSV0QxKw0O6KgWb0S1/exd7e4yw5otfT3BqmAIRAc5g1q3
YUWbOo5tenw5uXtKrHpslSUF7TnagKw6NXO1s7nU54St257VmR3R01EzxjD+sRQw
lu5K6wTIS8+rKet50WPWHzBsn47V+weBEO2rDeKb98BpelWtM3AjKGySA7Vj3u8P
451AG383ja+bKHjYtPNoAKgXOjEG2+Cn+3QCeekNV/zNQ/zyoHWHTek7g2JuxUfQ
b746YEsC8KnRH6+2WBRIbjNkuAS0bPVujPKfY5fqFX7nAgMBAAE=
-----END PUBLIC KEY-----
"""
key=serialization.load_pem_public_key(pem)
assert isinstance(key,rsa.RSAPublicKey) and key.key_size==3072
assert hashlib.sha256(key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()=="632c23b7189c374d22245dbfab2158923803017a58c9c81c7280c3cc522cb73e"
f=root/"documentary-frame-samples.jpg";assert f.is_file() and f.stat().st_size<5_000_000
buf=io.BytesIO()
with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_STORED) as z:z.write(f,f.name)
aes=os.urandom(32);nonce=os.urandom(12)
wrapped=key.encrypt(aes,padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
(root/"frame-proof.enc").write_bytes(b"IBP1"+wrapped+nonce+AESGCM(aes).encrypt(nonce,buf.getvalue(),b"informalbuff-proof-v1"))
print("Synthetic frame sheet encrypted SHA256",hashlib.sha256(f.read_bytes()).hexdigest())
