"""Local negative ingress checks; broker acknowledgment is synthetic.

These checks do not qualify a remote private network, public listener, or TLS proxy.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .kafka_gateway import KafkaGateway
from .recovery_test import BrokerStub, envelope


def request(gateway: KafkaGateway, item: dict, secret: str, key: str, *,
            nonce: str | None = None, stamp: str | None = None, signature: str | None = None) -> int:
    body = json.dumps(item, separators=(",", ":")).encode()
    nonce = nonce or str(uuid.uuid4())
    stamp = stamp or str(int(time.time()))
    signature = signature or hmac.new(secret.encode(), stamp.encode() + b"\n" + nonce.encode() + b"\n" + body,
                                      hashlib.sha256).hexdigest()
    req = urllib.request.Request(gateway.url, data=body, headers={
        "Content-Type": "application/json", "X-G1B2-Key": key,
        "X-G1B2-Time": stamp, "X-G1B2-Nonce": nonce, "X-G1B2-Signature": signature,
    })
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


class PrivateIngressTest(unittest.TestCase):
    def test_loopback_hmac_nonce_window_and_rotation(self):
        with tempfile.TemporaryDirectory(prefix="cogniflow-private-ingress-") as temporary:
            database = Path(temporary) / "gateway.sqlite"
            old, new = "synthetic-old-key-32-characters-only", "synthetic-new-key-32-characters-only"

            def start(keys: dict[str, str]) -> tuple[KafkaGateway, BrokerStub]:
                gateway = KafkaGateway(secret=next(iter(keys.values())), secrets=keys,
                                       broker="127.0.0.1:9092", topic="g1b4-private-test", database=database)
                gateway.producer.flush(0)
                broker = BrokerStub()
                gateway.producer = broker
                return gateway.start(), broker

            item = envelope(77)
            gateway, broker = start({"old": old, "new": new})
            try:
                self.assertEqual(gateway.server.server_address[0], "127.0.0.1")
                self.assertEqual(request(gateway, item, old, "unknown"), 401)
                self.assertEqual(request(gateway, item, old, "old", signature="0" * 64), 401)
                self.assertEqual(request(gateway, item, old, "old", stamp=str(int(time.time()) - 31)), 401)
                nonce = str(uuid.uuid4())
                self.assertEqual(request(gateway, item, old, "old", nonce=nonce), 200)
                self.assertEqual(request(gateway, item, old, "old", nonce=nonce), 409)
                self.assertEqual(request(gateway, item, new, "new"), 200)
                self.assertEqual(len(broker.publications), 1)
            finally:
                gateway.close()

            rotated, broker = start({"new": new})
            try:
                self.assertEqual(request(rotated, item, old, "old"), 401)
                self.assertEqual(request(rotated, item, new, "new", nonce=nonce), 409)
                self.assertEqual(request(rotated, item, new, "new"), 200)
                self.assertEqual(len(broker.publications), 0)
                with sqlite3.connect(database) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM receipts").fetchone()[0], 1)
            finally:
                rotated.close()


if __name__ == "__main__":
    unittest.main()
