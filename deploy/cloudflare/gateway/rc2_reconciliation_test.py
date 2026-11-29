"""Bounded real-Kafka reconciliation of a restored single-writer gateway.

Requires a separately security-qualified task-owned Kafka broker on loopback.
The test uses the existing Miniflare D1 outbox driver and durable consumer.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from confluent_kafka.admin import AdminClient, NewTopic

from .kafka_gateway import KafkaGateway
from .recovery_test import backup, receipts, send


ROOT = Path(__file__).resolve().parents[3]
DRIVER = ROOT / "deploy/cloudflare/prototypes/g1b4-kafka/d1-runner.mjs"
sys.path.insert(0, str(DRIVER.parent))
from consumer import DurableConsumer, reconcile  # noqa: E402


def event(number: int) -> dict:
    event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"rc2-real-kafka:{number}"))
    stamp = "2026-11-28T00:00:00+00:00"
    return {"schema_version": "1.0", "event_id": event_id, "idempotency_key": f"rc2-{number}",
            "session_id": f"synthetic-rc2-{number}", "subject_id": None, "source": "synthetic",
            "producer_version": "rc2", "event_type": "session.started", "sequence": 1,
            "session_kind": "study", "privacy_mode": "behavioral", "event_time": stamp,
            "ingested_at": stamp}


def envelope(item: dict) -> dict:
    payload = json.dumps(item, separators=(",", ":"))
    return {"event_id": item["event_id"], "session_id": item["session_id"], "sequence": 1,
            "digest": hashlib.sha256(payload.encode()).hexdigest(), "payload": payload}


def d1_run(path: Path, gateway: KafkaGateway, actions: list[dict]) -> list:
    env = {**os.environ, "G1B4_URL": gateway.url, "G1B4_SECRET": "synthetic-recovery-secret",
           "G1B4_D1_PATH": str(path)}
    process = subprocess.run(["node", str(DRIVER)], input=json.dumps({"actions": actions}),
                             text=True, capture_output=True, timeout=30, env=env,
                             cwd=ROOT / "deploy/cloudflare")
    if process.returncode:
        raise AssertionError(process.stderr[-1000:])
    return json.loads(process.stdout)


def run() -> dict:
    broker = os.environ.get("COGNIFLOW_RC2_BROKER", "127.0.0.1:39097")
    if broker != "127.0.0.1:39097":
        raise ValueError("test broker must be the task-owned loopback endpoint")
    topic = f"g1b4-rc2-recovery-{os.getpid()}"
    admin = AdminClient({"bootstrap.servers": broker, "socket.timeout.ms": 3000})
    admin.create_topics([NewTopic(topic, num_partitions=1, replication_factor=1)])[topic].result(10)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cogniflow-rc2-kafka-") as temporary:
        root = Path(temporary)
        original, snapshot, restored = (root / name for name in ("gateway.sqlite", "backup.sqlite", "restored.sqlite"))
        d1 = root / "d1"
        events = [event(n) for n in (1, 2, 3)]

        def gateway_at(path: Path) -> KafkaGateway:
            return KafkaGateway(secret="synthetic-recovery-secret", secrets={"test": "synthetic-recovery-secret",
                                                                     "synthetic": "synthetic-recovery-secret"},
                                broker=broker, topic=topic, database=path).start()

        gateway = gateway_at(original)
        try:
            result = d1_run(d1, gateway, [{"type": "init"}, {"type": "append", "event": events[0]},
                                          {"type": "dispatch"}, {"type": "state"}])
            assert result[2]["body"]["delivered"] == 1 and result[3][0]["state"] == "acknowledged", result
            before = receipts(original)
            assert len(before) == 1 and before[0][:2] == (events[0]["event_id"], envelope(events[0])["digest"])
            backup(original, snapshot)
            assert receipts(snapshot) == before
            result = d1_run(d1, gateway, [{"type": "append", "event": events[1]}, {"type": "dispatch"},
                                          {"type": "append", "event": events[2]}, {"type": "state"}])
            assert result[1]["body"]["delivered"] == 1
            assert [row["state"] for row in result[3]] == ["acknowledged", "acknowledged", "pending"]
            assert len(receipts(original)) == 2
        finally:
            gateway.close()

        recovery_started = time.monotonic()
        shutil.copyfile(snapshot, restored)
        with sqlite3.connect(restored) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        gateway = gateway_at(restored)
        try:
            assert receipts(restored) == before
            assert send(gateway, envelope(events[0])) == 200  # snapshot receipt, no new Kafka record
            assert send(gateway, envelope(events[1])) == 200  # missing receipt, duplicate physical publication
            result = d1_run(d1, gateway, [{"type": "dispatch"}, {"type": "state"}])
            assert result[0]["body"]["delivered"] == 1
            assert all(row["state"] == "acknowledged" for row in result[1])
            after = receipts(restored)
            assert {row[0] for row in after} == {item["event_id"] for item in events}
            assert {row[0]: row[1] for row in after} == {item["event_id"]: envelope(item)["digest"] for item in events}
            recovery_seconds = round(time.monotonic() - recovery_started, 3)
        finally:
            gateway.close()

        consumer = DurableConsumer(broker=broker, topic=topic, database=root / "consumer.sqlite",
                                   group=f"g1b4-rc2-recovery-{os.getpid()}")
        try:
            assert consumer.consume(max_records=4, timeout=10) == 4
            counts = consumer.counts()
        finally:
            consumer.close()
        assert counts["records"] == 4 and counts["logical"] == 3 and counts["duplicates"] == 1, counts
        with sqlite3.connect(root / "consumer.sqlite") as db:
            processed = [row[0] for row in db.execute("SELECT event_id FROM processed")]
            attempted = [row[0] for row in db.execute("SELECT event_id FROM processing_attempts")]
        expected = [item["event_id"] for item in events]
        reconciled = reconcile(expected, [row[0] for row in after], processed, attempted)
        assert not any(reconciled[key] for key in ("missing_receipts", "missing_processed", "unexpected_receipts", "unexpected_processed"))
        assert reconciled["duplicate_attempt_ids"] == [events[1]["event_id"]]
        result = {"scope": "local Miniflare D1 outbox, merged gateway SQLite restore, real loopback Kafka, durable consumer",
                  "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  "broker_image_id": "sha256:158594103c0e9a9986fd599043af25ed2a4a9a50f5925d4234a5b8dba6eb06a0",
                  "accepted_events": 3, "snapshot_receipts": 1, "post_snapshot_receipts_lost": 1,
                  "pending_events_recovered": 1, "restored_receipts": 3,
                  "kafka_physical": counts["records"], "kafka_logical": counts["logical"],
                  "kafka_duplicates": counts["duplicates"], "reconciliation": reconciled,
                  "recovery_seconds": recovery_seconds,
                  "wall_seconds": round(time.monotonic() - start, 3)}
    result["temporary_state_removed"] = not root.exists()
    assert result["temporary_state_removed"]
    if path := os.environ.get("COGNIFLOW_RC2_EVIDENCE"):
        Path(path).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
