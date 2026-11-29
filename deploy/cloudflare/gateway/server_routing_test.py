"""Exercise routing through the real gateway.server entrypoint with synthetic state."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import types
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from . import server
from .kafka_gateway import KafkaGateway
from .local_tls_test import certificates, request
from .recovery_test import Ack, envelope


SECRET = "synthetic-routing-secret-32-characters-only"
BEHAVIORAL = "cogniflow.behavioral-activity.v1"
CANONICAL = "g1b4-routing-canonical"
STAMP = "2026-11-28T00:05:00+00:00"


class RecordingBroker:
    def __init__(self):
        self.records = []
        self.available = True

    def produce(self, topic, *, key, value, on_delivery):
        if not self.available:
            raise BufferError("synthetic broker unavailable")
        self.records.append((topic, key, value))
        on_delivery(None, Ack(len(self.records) - 1))

    def poll(self, _timeout):
        return 0

    def flush(self, _timeout):
        return 0


def fixture(kind: str, number: int) -> dict:
    if kind == "session.started":
        return envelope(number)
    event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"entrypoint-routing:{kind}:{number}"))
    window_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"entrypoint-window:{number}"))
    event = {
        "schema_version": "1.0", "event_id": event_id, "idempotency_key": f"routing-{kind}-{number}",
        "session_id": "synthetic-routing", "subject_id": None, "source": "synthetic",
        "producer_version": "routing-test", "event_type": kind,
        "window_id": window_id, "window_start": "2026-11-28T00:00:00+00:00",
        "window_end": STAMP, "feature_cutoff": STAMP, "event_time": STAMP, "ingested_at": STAMP,
    }
    if kind == "behavioral.window":
        event.update(active_seconds=240, idle_seconds=60, keyboard_event_count=12,
                     pointer_event_count=9, application_switch_count=1)
    else:
        event.update(label_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"routing-label:{number}")),
                     effort_rating=4, reported_at=STAMP, label_source="user_self_report")
    payload = json.dumps(event, separators=(",", ":"))
    return {"event_id": event_id, "session_id": event["session_id"], "sequence": 0,
            "digest": hashlib.sha256(payload.encode()).hexdigest(), "payload": payload}


class ServerRoutingTest(unittest.TestCase):
    def run_entrypoint(self, behavioral: str | None, *, mode="LOCAL_PLAINTEXT", approved="", exercise=None):
        with tempfile.TemporaryDirectory(prefix="cogniflow-entrypoint-routing-") as temporary:
            root = Path(temporary)
            ca, cert, key = certificates(root)
            secret_file = root / "secrets.json"
            secret_file.write_text(json.dumps({"test": SECRET}))
            secret_file.chmod(0o600)
            database = root / "gateway.sqlite"
            env = {
                "GATEWAY_TLS_CERT_FILE": str(cert), "GATEWAY_TLS_KEY_FILE": str(key),
                "GATEWAY_SECRETS_FILE": str(secret_file), "GATEWAY_DATABASE_FILE": str(database),
                "GATEWAY_KAFKA_MODE": mode, "GATEWAY_KAFKA_BROKER": "127.0.0.1:9092",
                "GATEWAY_KAFKA_TOPIC": CANONICAL,
            }
            if behavioral is not None:
                env["GATEWAY_BEHAVIORAL_TOPIC"] = behavioral
            if mode in {"SSL", "SASL_SSL"}:
                env.update(GATEWAY_KAFKA_CA_FILE=str(ca), GATEWAY_KAFKA_APPROVED_TOPICS=approved)
            if mode == "SSL":
                env.update(GATEWAY_KAFKA_CLIENT_CERT_FILE=str(cert), GATEWAY_KAFKA_CLIENT_KEY_FILE=str(key))
            if mode == "SASL_SSL":
                username, password = root / "username", root / "password"
                username.write_text("synthetic-user")
                password.write_text("synthetic-password-32-characters-only")
                username.chmod(0o600)
                password.chmod(0o600)
                env.update(GATEWAY_KAFKA_USERNAME_FILE=str(username), GATEWAY_KAFKA_PASSWORD_FILE=str(password),
                           GATEWAY_KAFKA_SASL_MECHANISM="SCRAM-SHA-256")
            broker = RecordingBroker()
            seen = []
            real_gateway = KafkaGateway

            def factory(**kwargs):
                gateway = real_gateway(**kwargs)
                gateway.producer.flush(0)
                gateway.producer = broker
                seen.append(gateway)
                return gateway

            class ImmediateEvent:
                def wait(self):
                    if exercise:
                        exercise(seen[0], broker, database, ca)

            with patch.dict(os.environ, env, clear=True), patch.object(server, "KafkaGateway", factory), \
                    patch.object(server, "threading", types.SimpleNamespace(Event=ImmediateEvent)), \
                    patch.object(server.signal, "signal"):
                server.main()
            return broker.records

    def test_unset_and_empty_preserve_canonical_route(self):
        for value in (None, ""):
            with self.subTest(value=value):
                def check(gateway, broker, _db, ca):
                    self.assertEqual(request(gateway.url, ca, "test", SECRET, fixture("behavioral.window", 1)), 200)
                    self.assertEqual(broker.records[0][0], CANONICAL)
                self.run_entrypoint(value, exercise=check)

    def test_behavioral_routes_raw_payload_and_other_types_stay_canonical(self):
        items = [fixture("behavioral.window", 2), fixture("session.started", 3),
                 fixture("effort.reported", 4)]
        def check(gateway, broker, _db, ca):
            for item in items:
                self.assertEqual(request(gateway.url, ca, "test", SECRET, item), 200)
            self.assertEqual([r[0] for r in broker.records], [BEHAVIORAL, CANONICAL, CANONICAL])
            self.assertEqual(broker.records[0][1], items[0]["session_id"].encode())
            self.assertEqual(broker.records[0][2], items[0]["payload"].encode())
            self.assertEqual(json.loads(broker.records[0][2])["event_id"], items[0]["event_id"])
        self.run_entrypoint(BEHAVIORAL, exercise=check)

    def test_invalid_and_unapproved_topic_fail_before_start(self):
        for topic, mode, approved in (("wrong.topic", "LOCAL_PLAINTEXT", ""),
                                      (BEHAVIORAL, "SSL", CANONICAL),
                                      (BEHAVIORAL, "SASL_SSL", CANONICAL)):
            with self.subTest(topic=topic, mode=mode), self.assertRaisesRegex(ValueError, "topic"):
                self.run_entrypoint(topic, mode=mode, approved=approved)

    def test_authenticated_transport_accepts_both_approved_topics(self):
        for mode in ("SSL", "SASL_SSL"):
            with self.subTest(mode=mode):
                self.run_entrypoint(BEHAVIORAL, mode=mode, approved=f"{CANONICAL},{BEHAVIORAL}")

    def test_failed_publication_has_no_receipt_or_sensitive_log(self):
        item = fixture("behavioral.window", 5)
        def check(gateway, broker, database, ca):
            broker.available = False
            with patch("builtins.print") as output:
                self.assertEqual(request(gateway.url, ca, "test", SECRET, item), 503)
            self.assertFalse(output.called)
            with sqlite3.connect(database) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM receipts").fetchone()[0], 0)
        self.run_entrypoint(BEHAVIORAL, exercise=check)


if __name__ == "__main__":
    unittest.main()
