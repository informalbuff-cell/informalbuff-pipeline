import sys
from pathlib import Path
from io import BytesIO
import zipfile
import pytest
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from encrypt_proof import encrypt_bundle, ALLOWLIST, AAD, PUBLIC_KEY

def test_encrypted_proof_roundtrip_allowlist(tmp_path):
    private=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    pem=private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    p=tmp_path/ALLOWLIST[0];p.parent.mkdir(parents=True);p.write_bytes(b"synthetic final media")
    (p.parent/"raw-secret.txt").write_bytes(b"synthetic raw value")
    dest=tmp_path/"proof.enc"
    assert encrypt_bundle(tmp_path,dest,pem)==1
    blob=dest.read_bytes()
    assert blob[:4]==b"IBP1" and b"synthetic final media" not in blob
    aes=private.decrypt(blob[4:388],padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    data=AESGCM(aes).decrypt(blob[388:400],blob[400:],AAD)
    with zipfile.ZipFile(BytesIO(data)) as z:
        assert z.namelist()==[ALLOWLIST[0]]
        assert z.read(ALLOWLIST[0])==b"synthetic final media"
    altered=bytearray(blob[400:]);altered[-1]^=1
    with pytest.raises(Exception):AESGCM(aes).decrypt(blob[388:400],bytes(altered),AAD)
    assert serialization.load_pem_public_key(PUBLIC_KEY).key_size==3072

def test_short_artifact_never_includes_long_file(tmp_path):
    key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    pem=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    for name in (ALLOWLIST[0],ALLOWLIST[2]):
        p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"synthetic")
    dest=tmp_path/"short.enc"
    assert encrypt_bundle(tmp_path,dest,pem,kind="short")==1
    blob=dest.read_bytes()
    aes=key.decrypt(blob[4:388],padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    with zipfile.ZipFile(BytesIO(AESGCM(aes).decrypt(blob[388:400],blob[400:],AAD))) as z:
        assert z.namelist()==[ALLOWLIST[0]]
