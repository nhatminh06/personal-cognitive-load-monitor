"""Source-level Kafka transport policy tests; no broker is contacted."""

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from gateway.kafka_transport import producer_transport


class TransportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.cert, self.key = root / "cert.pem", root / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-keyout", str(self.key), "-out", str(self.cert), "-days", "1",
                        "-subj", "/CN=localhost"], check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        self.key.chmod(0o600)
        self.username, self.password = root / "username", root / "password"
        self.username.write_text("synthetic-user")
        self.password.write_text("SYNTHETIC_SECRET_12345")
        self.username.chmod(0o600)
        self.password.chmod(0o600)
        self.base = {"mode": "SSL", "broker": "broker.example:9093", "topics": ("approved.events",),
                     "approved_topics": ("approved.events",), "allow_remote": True,
                     "ca_file": str(self.cert), "cert_file": str(self.cert), "key_file": str(self.key)}

    def test_valid_ssl(self):
        config = producer_transport(**self.base)
        self.assertEqual(config["security.protocol"], "SSL")
        self.assertEqual(config["ssl.endpoint.identification.algorithm"], "https")

    def test_valid_sasl_ssl(self):
        config = producer_transport(**(self.base | {"mode": "SASL_SSL", "cert_file": None,
            "key_file": None, "username_file": str(self.username), "password_file": str(self.password),
            "mechanism": "SCRAM-SHA-512"}))
        self.assertEqual(config["sasl.mechanism"], "SCRAM-SHA-512")

    def test_missing_or_invalid_ca(self):
        for ca in (None, str(self.key)):
            with self.subTest(ca=ca), self.assertRaises(ValueError):
                producer_transport(**(self.base | {"ca_file": ca}))

    def test_invalid_client_certificate(self):
        for change in ({"key_file": None}, {"cert_file": str(self.username)},
                       {"key_file": str(self.username)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                producer_transport(**(self.base | change))

    def test_missing_sasl_credentials_and_mechanism(self):
        base = self.base | {"mode": "SASL_SSL", "cert_file": None, "key_file": None,
                            "username_file": str(self.username), "password_file": str(self.password),
                            "mechanism": "SCRAM-SHA-256"}
        for change in ({"username_file": None}, {"password_file": None},
                       {"mechanism": "PLAIN"}, {"mechanism": None}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                producer_transport(**(base | change))

    def test_plaintext_downgrade_and_remote_rejected(self):
        local = {"mode": "LOCAL_PLAINTEXT", "broker": "127.0.0.1:9092", "topics": ("g1b4-test",)}
        self.assertEqual(producer_transport(**local)["security.protocol"], "PLAINTEXT")
        for change in ({"ca_file": str(self.cert)}, {"broker": "broker.example:9092"},
                       {"mode": "SASL_PLAINTEXT"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                producer_transport(**(local | change))

    def test_remote_authorization_and_topics(self):
        for change in ({"allow_remote": False}, {"approved_topics": ("other",)},
                       {"topics": ("*",)}, {"broker": "broker.example:9093,other:9093"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                producer_transport(**(self.base | change))

    def test_protected_secret_and_safe_error(self):
        self.password.chmod(0o644)
        config = self.base | {"mode": "SASL_SSL", "cert_file": None, "key_file": None,
                              "username_file": str(self.username), "password_file": str(self.password),
                              "mechanism": "SCRAM-SHA-256"}
        output = io.StringIO()
        with contextlib.redirect_stderr(output), self.assertRaises(ValueError) as raised:
            producer_transport(**config)
        self.assertNotIn("SYNTHETIC_SECRET_12345", str(raised.exception) + output.getvalue())


if __name__ == "__main__":
    unittest.main()
