"""Ephemeral test RSA keys only; never reads persistent credentials or actual reports."""
import unittest
try:
    from cryptography.hazmat.primitives.asymmetric import rsa
    from report_envelope import seal_report, open_report, fingerprint, MAGIC
    HAS_CRYPTO=True
except ImportError:
    HAS_CRYPTO=False

@unittest.skipUnless(HAS_CRYPTO,"cryptography dependency not installed")
class EnvelopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        cls.public=cls.key.public_key()
        cls.fp=fingerprint(cls.public)
        cls.report={"synthetic":True,"private_metrics":"SYNTHETIC-PRIVATE-MARKER","metrics":[1,2,3]}
    def sealed(self):return seal_report(self.report,self.public,self.fp,"123","daily")
    def test_roundtrip(self):
        e=self.sealed()
        self.assertTrue(e.startswith(MAGIC));self.assertNotIn(b"SYNTHETIC-PRIVATE-MARKER",e)
        self.assertEqual(open_report(e,self.key,self.fp,"123","daily"),self.report)
    def test_nonce_and_key_randomness(self):self.assertNotEqual(self.sealed(),self.sealed())
    def test_context_and_fingerprint(self):
        with self.assertRaises(ValueError):seal_report(self.report,self.public,"0"*64,"123","daily")
        with self.assertRaises(ValueError):open_report(self.sealed(),self.key,self.fp,"124","daily")
        with self.assertRaises(ValueError):open_report(self.sealed(),self.key,self.fp,"123","weekly")
    def test_tamper(self):
        sealed=self.sealed()
        for e in (sealed[:-1],sealed[:-1]+bytes([sealed[-1]^1]),b"BAD!"+sealed[4:]):
            with self.assertRaises(Exception):open_report(e,self.key,self.fp,"123","daily")
    def test_bad_key_and_nonfinite(self):
        short=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        with self.assertRaises(ValueError):fingerprint(short.public_key())
        with self.assertRaises(ValueError):seal_report({"n":float("nan")},self.public,self.fp,"123","daily")
