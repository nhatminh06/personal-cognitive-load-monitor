"""Synthetic gateway startup and producer-failure tests; no Kafka broker required."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import server
from .kafka_gateway import KafkaGateway
from .local_tls_test import certificates
from .recovery_test import Ack, envelope, receipts, send


class Failure:
    def __init__(self, *, fatal=False, retriable=False):
        self.is_fatal, self.is_retriable = fatal, retriable

    def fatal(self):
        return self.is_fatal

    def retriable(self):
        return self.is_retriable

    def __str__(self):
        return "synthetic-sensitive-error"


class ProducerStub:
    def __init__(self, gateway):
        self.gateway = gateway
        self.mode = "success"
        self.records = []
        self.callback = None

    def produce(self, _topic, *, key, value, on_delivery):
        self.records.append((key, value))
        if self.mode == "success":
            on_delivery(None, Ack(len(self.records) - 1))
        elif self.mode == "retriable":
            on_delivery(Failure(retriable=True), None)
        elif self.mode == "nonretriable":
            on_delivery(Failure(), None)
        elif self.mode == "fatal_delivery":
            on_delivery(Failure(fatal=True), None)
        elif self.mode == "fatal_inflight":
            self.gateway._producer_error(Failure(fatal=True))
            on_delivery(None, Ack(len(self.records) - 1))
        elif self.mode in {"delayed", "missing"}:
            self.callback = on_delivery

    def poll(self, _timeout):
        if self.mode == "delayed" and self.callback:
            callback, self.callback = self.callback, None
            callback(None, Ack(len(self.records) - 1))
        return 0

    def flush(self, _timeout):
        return 0


class PrivateFileTest(unittest.TestCase):
    def test_regular_private_files_and_symlink_rejection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            secret = root / "secret"
            secret.write_text("synthetic-secret")
            secret.chmod(0o600)
            with server.private_file(secret) as fd:
                self.assertEqual(os.read(fd, 100), b"synthetic-secret")
            secret.chmod(0o400)
            with server.private_file(secret) as fd:
                self.assertEqual(os.read(fd, 100), b"synthetic-secret")
            for mode in (0o200, 0o640, 0o604, 0o620):
                secret.chmod(mode)
                with self.subTest(mode=oct(mode)), self.assertRaisesRegex(ValueError, "invalid private gateway file"):
                    with server.private_file(secret):
                        pass
            secret.chmod(0o600)
            (root / "link").symlink_to(secret)
            for path in (root / "link", root / "missing", root):
                with self.subTest(path=path.name), self.assertRaisesRegex(ValueError, "invalid private gateway file"):
                    with server.private_file(path):
                        pass
            secret.write_text("")
            with self.assertRaisesRegex(ValueError, "invalid private gateway file"):
                with server.private_file(secret):
                    pass

    def test_invalid_startup_files_fail_before_gateway_listener(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, cert, key = certificates(root)
            secrets = root / "secrets.json"
            secrets.write_text(json.dumps({"test": "synthetic-secret-32-characters-only"}))
            secrets.chmod(0o600)
            env = {"GATEWAY_TLS_CERT_FILE": str(cert), "GATEWAY_TLS_KEY_FILE": str(key),
                   "GATEWAY_SECRETS_FILE": str(secrets)}
            with patch.dict(os.environ, env, clear=True), patch.object(server, "KafkaGateway") as gateway:
                for path, mode in ((secrets, 0o640), (key, 0o604)):
                    with self.subTest(path=path.name):
                        path.chmod(mode)
                        with self.assertRaises(ValueError) as failure:
                            server.main()
                        self.assertNotIn("synthetic-secret", str(failure.exception))
                        gateway.assert_not_called()
                        path.chmod(0o600)
                for raw in ("", "{", '{"test":"short"}'):
                    secrets.write_text(raw)
                    with self.subTest(raw=raw), self.assertRaises(ValueError) as failure:
                        server.main()
                    if raw:
                        self.assertNotIn(raw, str(failure.exception))
                    gateway.assert_not_called()


class ProducerFailureTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "gateway.sqlite"
        self.gateway = KafkaGateway(secret="synthetic-recovery-secret", secrets={"test": "synthetic-recovery-secret"},
                                    broker="127.0.0.1:9092", topic="g1b4-hardening", database=self.database)
        self.gateway.producer.flush(0)
        self.producer = ProducerStub(self.gateway)
        self.gateway.producer = self.producer
        with self.gateway.producer_health_lock:
            self.gateway.producer_errors = {"fatal": 0, "retriable": 0, "other": 0}
        self.gateway.start()

    def tearDown(self):
        self.gateway.close()
        self.temp.cleanup()

    def test_success_and_verified_replay(self):
        item = envelope(101)
        self.assertEqual(send(self.gateway, item), 200)
        self.assertEqual(send(self.gateway, item), 200)
        self.assertEqual(len(receipts(self.database)), 1)
        self.assertEqual(len(self.producer.records), 1)
        self.assertEqual(self.producer.records[0][0], item["session_id"].encode())

    def test_message_errors_do_not_ack(self):
        for mode, status in (("retriable", 504), ("nonretriable", 503)):
            self.producer.mode = mode
            with self.subTest(mode=mode):
                self.assertEqual(send(self.gateway, envelope(len(self.producer.records) + 102)), status)
                self.assertEqual(receipts(self.database), [])
        self.assertFalse(self.gateway.producer_fatal)

    def test_fatal_global_and_inflight_fail_closed(self):
        self.producer.mode = "fatal_inflight"
        item = envelope(105)
        self.assertEqual(send(self.gateway, item), 503)
        self.assertTrue(self.gateway.producer_fatal)
        self.assertEqual(receipts(self.database), [])
        before = len(self.producer.records)
        self.assertEqual(send(self.gateway, item), 503)
        self.assertEqual(len(self.producer.records), before)
        self.assertEqual(self.gateway.producer_errors["fatal"], 1)

    def test_fatal_delivery_error_latches_producer(self):
        self.producer.mode = "fatal_delivery"
        item = envelope(112)
        self.assertEqual(send(self.gateway, item), 503)
        self.assertEqual(receipts(self.database), [])
        self.assertTrue(self.gateway.producer_fatal)
        count = len(self.producer.records)
        self.assertEqual(send(self.gateway, item), 503)
        self.assertEqual(len(self.producer.records), count)

    def test_global_fatal_preserves_previous_receipt_replay(self):
        item = envelope(106)
        self.assertEqual(send(self.gateway, item), 200)
        self.gateway._producer_error(Failure(fatal=True))
        self.assertEqual(send(self.gateway, item), 200)
        self.assertEqual(send(self.gateway, envelope(107)), 503)
        self.assertEqual(len(receipts(self.database)), 1)
        self.assertEqual(len(self.producer.records), 1)

    def test_delayed_and_missing_callback(self):
        self.producer.mode = "delayed"
        self.assertEqual(send(self.gateway, envelope(108)), 200)
        self.assertEqual(len(receipts(self.database)), 1)
        self.producer.mode = "missing"
        self.assertEqual(send(self.gateway, envelope(109)), 504)
        self.producer.callback(None, Ack(len(self.producer.records) - 1))
        self.assertEqual(len(receipts(self.database)), 1)

    def test_nonfatal_global_errors_are_classified_without_poisoning(self):
        self.gateway._producer_error(Failure(retriable=True))
        self.gateway._producer_error(Failure())
        self.assertEqual(self.gateway.producer_errors, {"fatal": 0, "retriable": 1, "other": 1})
        self.assertEqual(send(self.gateway, envelope(111)), 200)

    def test_ack_then_receipt_failure_remains_retryable(self):
        item = envelope(110)
        with sqlite3.connect(self.database) as db:
            db.execute("CREATE TRIGGER deny_receipt BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
        self.assertEqual(send(self.gateway, item), 503)
        self.assertEqual(receipts(self.database), [])
        with sqlite3.connect(self.database) as db:
            db.execute("DROP TRIGGER deny_receipt")
        self.assertEqual(send(self.gateway, item), 200)
        self.assertEqual(len(receipts(self.database)), 1)
        self.assertEqual(len(self.producer.records), 2)
        self.assertEqual(self.producer.records[0], self.producer.records[1])


if __name__ == "__main__":
    unittest.main()
