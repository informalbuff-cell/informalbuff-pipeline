import contextlib,io,os,unittest
from unittest.mock import patch,Mock,MagicMock
try:
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization
    import encrypted_report_runner as runner
    from report_envelope import fingerprint,open_report
    HAS_CRYPTO=True
except ImportError:
    HAS_CRYPTO=False

@unittest.skipUnless(HAS_CRYPTO,"cryptography dependency not installed")
class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        pub=cls.key.public_key()
        cls.env={"GROWTH_ENCRYPTED_REPORT_ENABLED":"true","GITHUB_REPOSITORY":"informalbuff-cell/informalbuff-pipeline","BUFFER_API_KEY":"synthetic-key","GROWTH_RECIPIENT_PUBLIC_KEY":pub.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode(),"GROWTH_RECIPIENT_SHA256":fingerprint(pub),"GITHUB_RUN_ID":"567","GROWTH_REPORT_KIND":"weekly"}
    def test_disabled_and_bad_pin_never_read_data(self):
        for env in ({},{**self.env,"GROWTH_RECIPIENT_SHA256":"0"*64}):
            with patch.dict(os.environ,env,clear=True),patch.object(runner,"collect") as collector,contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(runner.main(),1)
                collector.assert_not_called()
                self.assertEqual(output.getvalue(),'{"encrypted_report_created":false}\n')
    def test_only_encrypted_private_sink(self):
        fake_report={"private":"SYNTHETIC-SECRET","views":123}
        output_file=Mock()
        output_file.__enter__=Mock(return_value=output_file)
        output_file.__exit__=Mock(return_value=False)
        with patch.dict(os.environ,self.env,clear=True),patch.object(runner,"collect",return_value=({"sources":[{"status":"complete"}]},[])) as collector,patch.object(runner,"private_report",return_value=fake_report),patch.object(runner,"Path",return_value=MagicMock()),patch.object(runner.os,"open",return_value=17),patch.object(runner.os,"fdopen",return_value=output_file),contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(runner.main(),0)
            self.assertEqual(collector.call_args.kwargs,{"days":30,"max_pages":2})
            envelope=output_file.write.call_args.args[0]
            self.assertEqual(open_report(envelope,self.key,self.env["GROWTH_RECIPIENT_SHA256"],"567","weekly"),fake_report)
            self.assertNotIn(b"SYNTHETIC-SECRET",envelope)
            self.assertEqual(log.getvalue(),'{"encrypted_report_created":true}\n')
