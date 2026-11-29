"""Disposable single-writer SQLite backup/restore regression for the merged gateway.

The broker is a deterministic acknowledgment stub. This test qualifies gateway
state recovery, not Kafka transport or a production filesystem.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .kafka_gateway import KafkaGateway


class Ack:
    def __init__(self, offset: int):
        self.offset_value = offset

    def partition(self) -> int:
        return 0

    def offset(self) -> int:
        return self.offset_value


class BrokerStub:
    def __init__(self):
        self.available = True
        self.publications: list[bytes] = []

    def produce(self, _topic, *, key, value, on_delivery):
        if not self.available:
            raise BufferError("synthetic broker unavailable")
        self.publications.append(value)
        on_delivery(None, Ack(len(self.publications) - 1))

    def poll(self, _timeout):
        return 0

    def flush(self, _timeout):
        return 0


def envelope(number: int) -> dict:
    event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"gateway-recovery:{number}"))
    event = {
        "schema_version": "1.0", "event_id": event_id, "idempotency_key": f"recovery-{number}",
        "session_id": "synthetic-recovery", "subject_id": None, "source": "synthetic",
        "producer_version": "recovery-test", "event_type": "session.started",
        "sequence": 1, "session_kind": "study", "privacy_mode": "behavioral",
        "event_time": "2026-11-28T00:00:00+00:00", "ingested_at": "2026-11-28T00:00:00+00:00",
    }
    payload = json.dumps(event, separators=(",", ":"))
    return {"event_id": event_id, "session_id": event["session_id"], "sequence": 1,
            "digest": hashlib.sha256(payload.encode()).hexdigest(), "payload": payload}


def send(gateway: KafkaGateway, item: dict, *, nonce: str | None = None) -> int:
    body = json.dumps(item, separators=(",", ":")).encode()
    stamp = str(int(time.time()))
    nonce = nonce or str(uuid.uuid4())
    signature = hmac.new(b"synthetic-recovery-secret", stamp.encode() + b"\n" + nonce.encode() + b"\n" + body,
                         hashlib.sha256).hexdigest()
    request = urllib.request.Request(gateway.url, data=body, headers={
        "Content-Type": "application/json", "X-G1B2-Key": "test", "X-G1B2-Time": stamp,
        "X-G1B2-Nonce": nonce, "X-G1B2-Signature": signature,
    })
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def receipts(path: Path) -> list[tuple]:
    with sqlite3.connect(path) as db:
        return db.execute("SELECT event_id,digest,session_id,partition_id,offset_id FROM receipts ORDER BY event_id").fetchall()


def backup(source: Path, target: Path, *, interrupt: bool = False) -> None:
    with sqlite3.connect(source) as original, sqlite3.connect(target) as snapshot:
        def progress(_status, remaining, _total):
            if interrupt and remaining:
                raise InterruptedError("synthetic interruption")

        original.backup(snapshot, pages=1, progress=progress)
        if snapshot.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("backup integrity failure")


class SingleWriterRecoveryTest(unittest.TestCase):
    def test_backup_restore_replay_and_recovery_point(self):
        with tempfile.TemporaryDirectory(prefix="cogniflow-gateway-recovery-") as temporary:
            root = Path(temporary)
            original, snapshot, restored = (root / name for name in ("original.sqlite", "backup.sqlite", "restored.sqlite"))
            first, second = envelope(1), envelope(2)

            def gateway_at(path: Path) -> tuple[KafkaGateway, BrokerStub]:
                gateway = KafkaGateway(secret="synthetic-recovery-secret", secrets={"test": "synthetic-recovery-secret"},
                                       broker="127.0.0.1:9092", topic="g1b4-recovery", database=path)
                gateway.producer.flush(0)
                broker = BrokerStub()
                gateway.producer = broker
                return gateway.start(), broker

            gateway, broker = gateway_at(original)
            try:
                nonce = str(uuid.uuid4())
                self.assertEqual(send(gateway, first, nonce=nonce), 200)
                self.assertEqual(send(gateway, first, nonce=nonce), 409)
                self.assertEqual(len(broker.publications), 1)
                baseline = receipts(original)
                self.assertEqual([(first["event_id"], first["digest"])], [(row[0], row[1]) for row in baseline])
                backup(original, snapshot)
                self.assertEqual(receipts(snapshot), baseline)
                self.assertEqual(send(gateway, second), 200)  # acknowledged after the recovery point
                self.assertEqual(len(receipts(original)), 2)
            finally:
                gateway.close()

            with self.assertRaises(InterruptedError):
                backup(original, root / "interrupted.sqlite", interrupt=True)
            self.assertEqual(receipts(snapshot), baseline)  # published backup stays intact
            damaged = root / "damaged.sqlite"
            damaged.write_bytes(snapshot.read_bytes()[:100] + b"corrupt")
            with self.assertRaises(sqlite3.DatabaseError):
                with sqlite3.connect(damaged) as db:
                    db.execute("PRAGMA integrity_check").fetchone()

            started = time.monotonic()
            shutil.copyfile(snapshot, restored)
            with sqlite3.connect(restored) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            recovered, recovered_broker = gateway_at(restored)
            try:
                self.assertEqual(receipts(restored), baseline)
                self.assertEqual(send(recovered, first, nonce=nonce), 409)
                self.assertEqual(send(recovered, first), 200)
                recovery_seconds = round(time.monotonic() - started, 3)
                self.assertEqual(len(recovered_broker.publications), 0)  # durable receipt deduplicates
                recovered_broker.available = False
                self.assertEqual(send(recovered, second), 503)  # missing post-snapshot receipt cannot imply ack
                self.assertEqual(receipts(restored), baseline)
                recovered_broker.available = True
                self.assertEqual(send(recovered, second), 200)
                self.assertEqual(len(recovered_broker.publications), 1)
                self.assertEqual(len(receipts(restored)), 2)
                self.assertEqual(send(recovered, second), 200)
                self.assertEqual(len(recovered_broker.publications), 1)
                self.assertLess(recovery_seconds, 5)
                result = {"scope": "synthetic SQLite gateway with broker acknowledgment stub",
                          "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          "snapshot_receipts": len(baseline), "post_snapshot_receipts_missing": 1,
                          "restored_receipt_ids": [row[0] for row in baseline],
                          "restored_receipt_digests": [row[1] for row in baseline],
                          "recovery_seconds_to_replay": recovery_seconds,
                          "replayed_receipt_published_again": False,
                          "missing_receipt_failed_closed": True,
                          "backup_integrity": "ok", "interrupted_backup_rejected": True,
                          "corrupt_backup_rejected": True}
            finally:
                recovered.close()
        result["temporary_state_removed"] = not root.exists()
        self.assertTrue(result["temporary_state_removed"])
        print(json.dumps(result, sort_keys=True))
        if path := os.environ.get("COGNIFLOW_RECOVERY_EVIDENCE"):
            Path(path).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    unittest.main()
