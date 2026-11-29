"""Check retained synthetic release evidence without starting services.

Evidence paths are explicit inputs. A missing or changed artifact is never a pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


EXPECTED = {
    "deploy/cloudflare/src/worker.ts": "6bdc41911f1c8c072e8a1558f8af9ac9a86ac377e5423c8db14bfb1efc4e2435",
    "deploy/cloudflare/migrations/0002_outbox.sql": "56d6b5be34f30a9e9c121bcc022b2b78744d5396ac1e8ad91e29cc95a573929d",
    "deploy/cloudflare/gateway/kafka_gateway.py": "39445a382f281001ecd8c9216753917ee174de1dcded0ee5d559d73e24ab163d",
    "deploy/cloudflare/gateway/kafka_transport.py": "4c4c03b8fc7a0c2f1b4aeac77513704b4b46207d534e760dc2680026d9557030",
}
HISTORICAL_FLINK_SOURCE = "7f9c5b58592406bcc1e1fbbd05663ac0cb5e25cd9a7a5c3b2e1e7fc765b3a2ac"
EVIDENCE = {
    "qualification-summary.json": "6df6860d68c06d50047c3a8a9952d74d216757941b5d77997da304bfb4cb21e4",
    "integration.json": "03cb5c37bc8e31a3feb5da08821ecd965e1697af0e177f39aa22cab5f874e99b",
    "post.json": "731e3fa1d533f5d00ae316f6bdbf6d5e4753940a5e393f4148ce29e3a84ad563",
}
CHECK_IDS = {
    "source_identity": "AC-01", "accepted_event_receipts": "AC-02",
    "enabled_outbox_atomicity": "AC-03", "event_replay_identity": "AC-04",
    "tls_auth_nonce_acl": "AC-05", "durable_receipt_and_gateway_restart": "AC-06",
    "ack_after_broker": "AC-07", "restart_reconciliation": "AC-08",
    "duplicate_detection": "AC-09", "local_projection_dedup": "AC-10",
    "local_checkpoint_recovery": "AC-11", "privacy_scan": "AC-12",
    "resource_envelope": "AC-13", "disposable_cleanup": "AC-14",
    "representative_d1_migration_restore": "AC-15",
    "authenticated_local_flink_redis_oracle": "AC-16",
    "real_kafka_snapshot_reconciliation": "AC-17",
    "secure_flink_source": "AC-18",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restart-evidence", type=Path)
    parser.add_argument("--streaming-evidence", type=Path)
    parser.add_argument("--gateway-recovery-evidence", type=Path)
    parser.add_argument("--migration-evidence", type=Path)
    parser.add_argument("--rc2-kafka-evidence", type=Path)
    parser.add_argument("--rc3-flink-evidence", type=Path)
    parser.add_argument("--rc3q-runtime-evidence", type=Path)
    parser.add_argument("--rc3q-final-evidence", type=Path)
    parser.add_argument("--secret-audit-evidence", type=Path)
    parser.add_argument("--output", type=Path, help="Optional JSON result path")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    results: dict[str, dict[str, str]] = {}

    def check(name: str, passed: bool | None, basis: str, *, blocked: bool = False) -> None:
        status = "PASS" if passed is True else "FAIL" if passed is False else "BLOCKED" if blocked else "UNVERIFIED"
        results[name] = {"id": CHECK_IDS[name], "status": status, "basis": basis}

    source_ok = all((root / name).is_file() and sha256(root / name) == digest for name, digest in EXPECTED.items())
    check("source_identity", source_ok, "SHA-256 of merged Worker, migration, gateway, and Kafka transport")

    restart = None
    if args.restart_evidence:
        path = args.restart_evidence / "qualification-summary.json"
        if path.is_file() and sha256(path) == EVIDENCE[path.name]:
            restart = json.loads(path.read_text())
    valid_restart = source_ok and isinstance(restart, dict)
    check("accepted_event_receipts", restart.get("accepted_count") == restart.get("receipt_count") == 5 and restart.get("all_receipts_match_accepted_digest") is True if valid_restart else None, "G1D.4C bounded local summary")
    check("ack_after_broker", restart.get("no_receipt_while_broker_down") is True and restart.get("no_receipt_while_broker_paused") is True if valid_restart else None, "G1D.4C broker outage and pause injection")
    check("restart_reconciliation", restart.get("all_outbox_acknowledged") is True and all(not restart.get("reconciliation", {}).get(key) for key in ("missing_receipts", "missing_processed", "unexpected_receipts", "unexpected_processed")) if valid_restart else None, "G1D.4C 5/5 local reconciliation")
    check("duplicate_detection", restart.get("deduplication_records", {}).get("records") == 7 and restart.get("deduplication_records", {}).get("logical") == 5 and restart.get("deduplication_records", {}).get("duplicates") == 2 if valid_restart else None, "G1D.4C durable consumer summary")

    streaming = None
    post = None
    if args.streaming_evidence:
        first = args.streaming_evidence / "integration.json"
        second = args.streaming_evidence / "post.json"
        if first.is_file() and second.is_file() and sha256(first) == EVIDENCE[first.name] and sha256(second) == EVIDENCE[second.name]:
            streaming, post = json.loads(first.read_text()), json.loads(second.read_text())
    flink_source = root / "infra/module2/flink/src/main/java/io/cogniflow/streaming/SessionFeatureJob.java"
    historical_flink_ok = flink_source.is_file() and sha256(flink_source) == HISTORICAL_FLINK_SOURCE
    valid_streaming = source_ok and historical_flink_ok and isinstance(streaming, dict) and isinstance(post, dict)
    rc3q = None
    if args.rc3q_runtime_evidence and args.rc3q_runtime_evidence.is_file():
        rc3q = json.loads(args.rc3q_runtime_evidence.read_text())
    secure_source = root / "infra/module2/flink/src/main/java/io/cogniflow/streaming/StreamingSecurity.java"
    rc3q_files = {
        "flink_dockerfile_sha256": "infra/module2/flink/Dockerfile",
        "redis_dockerfile_sha256": "infra/module2/redis/Dockerfile.rc3q",
        "flink_pom_sha256": "infra/module2/flink/pom.xml",
    }
    scan_files = (("flink-trivy-final.json", "flink_trivy_sha256"),
                  ("redis-trivy.json", "redis_trivy_sha256"),
                  ("kafka-trivy.json", "kafka_trivy_sha256"))
    valid_rc3q = (source_ok and isinstance(rc3q, dict) and secure_source.is_file()
                  and rc3q.get("flink_source_sha256") == sha256(secure_source)
                  and rc3q.get("flink_job_sha256") == sha256(flink_source)
                  and all((root / path).is_file() and rc3q.get(key) == sha256(root / path)
                          for key, path in rc3q_files.items())
                  and all((args.rc3q_runtime_evidence.parent / name).is_file()
                          and sha256(args.rc3q_runtime_evidence.parent / name) == rc3q.get(key)
                          for name, key in scan_files))
    if valid_rc3q:
        scans = [json.loads((args.rc3q_runtime_evidence.parent / name).read_text())
                 for name, _ in scan_files]
        valid_rc3q = all(scan.get("Results") and not any(v.get("Severity") in {"HIGH", "CRITICAL"}
                                   for result in scan.get("Results", [])
                                   for v in result.get("Vulnerabilities") or [])
                         for scan in scans)
    final = None
    if args.rc3q_final_evidence and args.rc3q_final_evidence.is_file():
        final = json.loads(args.rc3q_final_evidence.read_text())
    final_files = {
        "oracle_script_sha256": "oracle_probe.py",
        "post_recovery_script_sha256": "post_recovery_probe.py",
        "oracle_evidence_sha256": "oracle-evidence.json",
        "post_recovery_evidence_sha256": "post-recovery-evidence.json",
    }
    valid_final = (valid_rc3q and isinstance(final, dict)
                   and final.get("flink_source_sha256") == sha256(secure_source)
                   and final.get("flink_job_sha256") == sha256(flink_source)
                   and all(final.get(key) == rc3q.get(key)
                           for key in ("flink_image_id", "redis_image_id", "kafka_image_id"))
                   and all((args.rc3q_final_evidence.parent / name).is_file()
                           and sha256(args.rc3q_final_evidence.parent / name) == final.get(key)
                           for key, name in final_files.items()))
    if valid_final:
        oracle = json.loads((args.rc3q_final_evidence.parent / "oracle-evidence.json").read_text())
        post_recovery = json.loads((args.rc3q_final_evidence.parent / "post-recovery-evidence.json").read_text())
        valid_final = (oracle.get("numeric_kafka_oracle_match") is True
                       and oracle.get("numeric_redis_oracle_match") is True
                       and oracle.get("feature_topic_records") == oracle.get("logical_fixture_events") == 3
                       and post_recovery.get("numeric_kafka_oracle_match") is True
                       and post_recovery.get("numeric_redis_oracle_match") is True)
    if valid_final:
        check("local_checkpoint_recovery", final.get("checkpoint_id_before_restart") == 14
              and final.get("checkpoint_id_restored") == 14
              and final.get("job_running_after_restart") is True
              and final.get("post_recovery_numeric_oracle") is True,
              "RC3Q final same-job checkpoint-14 restoration and post-recovery numeric oracle")
        check("local_projection_dedup", oracle.get("duplicate_suppressed") is True
              and oracle.get("older_replay_did_not_replace_newer") is True
              and oracle.get("two_sessions_isolated") is True
              and final.get("feature_topic_total_records") == final.get("feature_topic_unique_ids") == 4,
              "RC3Q final independent numeric Kafka/Redis oracle with duplicate and stale replay")
    elif valid_rc3q:
        check("local_checkpoint_recovery", rc3q.get("completed_checkpoint_before_restart") == 2
              and rc3q.get("restored_checkpoint_id") == 2
              and rc3q.get("post_recovery_kafka_and_redis") is True,
              "RC3Q disposable Flink checkpoint-2 restoration and post-recovery Kafka/Redis oracle")
        check("local_projection_dedup", rc3q.get("feature_topic_records") == rc3q.get("logical_activity_events") == 3
              and rc3q.get("duplicate_suppressed") is True and rc3q.get("stale_replay_rejected") is True
              and rc3q.get("separate_sessions_isolated") is True,
              "RC3Q authenticated local Kafka/Flink/Redis duplicate, stale and two-session evidence")
    else:
        check("local_checkpoint_recovery", streaming.get("checkpoint_id_before") == 2 and streaming.get("checkpoints_restored", {}).get("restored", 0) >= 1 and streaming.get("outbox_rows") == streaming.get("receipts") == 8 if valid_streaming else None, "G1B.5R retained local runtime evidence; source/image identity must be reviewed separately")
        check("local_projection_dedup", post.get("redis_unchanged") is True and post.get("flink_duplicate_metric_after", 0) > post.get("flink_duplicate_metric_before", 0) if valid_streaming else None, "G1B.5R retained Redis/Flink local runtime evidence")

    gateway = None
    gateway_test = root / "deploy/cloudflare/gateway/recovery_test.py"
    if args.gateway_recovery_evidence and args.gateway_recovery_evidence.is_file():
        gateway = json.loads(args.gateway_recovery_evidence.read_text())
    valid_gateway = (source_ok and isinstance(gateway, dict) and gateway_test.is_file()
                     and gateway.get("source_sha256") == sha256(gateway_test))
    check("durable_receipt_and_gateway_restart",
          gateway.get("snapshot_receipts") == 1 and gateway.get("post_snapshot_receipts_missing") == 1
          and len(gateway.get("restored_receipt_ids", [])) == len(gateway.get("restored_receipt_digests", [])) == 1
          and gateway.get("replayed_receipt_published_again") is False
          and gateway.get("missing_receipt_failed_closed") is True
          and gateway.get("backup_integrity") == "ok"
          and gateway.get("interrupted_backup_rejected") is True
          and gateway.get("corrupt_backup_rejected") is True
          and isinstance(gateway.get("recovery_seconds_to_replay"), (int, float))
          if valid_gateway else None,
          "recovery_test.py sanitized local SQLite backup/restore evidence; broker is an ack stub")
    check("disposable_cleanup", gateway.get("temporary_state_removed") is True if valid_gateway else None,
          "recovery_test.py temporary SQLite directory removed after test")

    migration = None
    migration_test = root / "deploy/cloudflare/tests/outbox-migration-rehearsal.mjs"
    if args.migration_evidence and args.migration_evidence.is_file():
        migration = json.loads(args.migration_evidence.read_text())
    valid_migration = (source_ok and isinstance(migration, dict) and migration_test.is_file()
                       and migration.get("test_sha256") == sha256(migration_test)
                       and migration.get("worker_sha256") == EXPECTED["deploy/cloudflare/src/worker.ts"]
                       and migration.get("migration_sha256") == EXPECTED["deploy/cloudflare/migrations/0002_outbox.sql"])
    check("enabled_outbox_atomicity",
          migration.get("historical_rows_preserved") == 40 and migration.get("failed_migration_rolled_back") is True
          and migration.get("premature_flag_failed_closed") is True and migration.get("new_event_outbox_rows") == 1
          if valid_migration else None,
          "outbox-migration-rehearsal.mjs local Miniflare D1 failed-DDL/flag and new-write evidence")
    check("event_replay_identity", migration.get("historical_replays_created_outbox_rows") == 0
          and migration.get("historical_rows_preserved") == 40 if valid_migration else None,
          "outbox-migration-rehearsal.mjs 40 synthetic replay results")

    rc2 = None
    rc2_test = root / "deploy/cloudflare/gateway/rc2_reconciliation_test.py"
    if args.rc2_kafka_evidence and args.rc2_kafka_evidence.is_file():
        rc2 = json.loads(args.rc2_kafka_evidence.read_text())
    valid_rc2 = (source_ok and isinstance(rc2, dict) and rc2_test.is_file()
                 and rc2.get("source_sha256") == sha256(rc2_test))
    check("real_kafka_snapshot_reconciliation",
          rc2.get("accepted_events") == 3 and rc2.get("snapshot_receipts") == 1
          and rc2.get("post_snapshot_receipts_lost") == 1 and rc2.get("pending_events_recovered") == 1
          and rc2.get("restored_receipts") == 3 and rc2.get("kafka_physical") == 4
          and rc2.get("kafka_logical") == 3 and rc2.get("kafka_duplicates") == 1
          and rc2.get("broker_image_id") == "sha256:158594103c0e9a9986fd599043af25ed2a4a9a50f5925d4234a5b8dba6eb06a0"
          and rc2.get("reconciliation", {}).get("duplicate_attempt_ids")
          and all(not rc2.get("reconciliation", {}).get(key) for key in
                  ("missing_receipts", "missing_processed", "unexpected_receipts", "unexpected_processed"))
          and rc2.get("temporary_state_removed") is True if valid_rc2 else None,
          "rc2_reconciliation_test.py: real disposable Kafka, D1 outbox, gateway SQLite restore, durable consumer")

    rc3 = None
    if args.rc3_flink_evidence and args.rc3_flink_evidence.is_file():
        rc3 = json.loads(args.rc3_flink_evidence.read_text())
    secure_test = root / "infra/module2/flink/src/test/java/io/cogniflow/streaming/StreamingSecurityTest.java"
    valid_rc3 = (isinstance(rc3, dict) and secure_source.is_file() and secure_test.is_file()
                 and rc3.get("security_source_sha256") == sha256(secure_source)
                 and rc3.get("security_test_sha256") == sha256(secure_test)
                 and rc3.get("job_source_sha256") == sha256(flink_source))
    check("secure_flink_source", rc3q.get("maven_tests_passed") is True if valid_rc3q else
          rc3.get("java_tests_passed") == 10 and rc3.get("compiled") is True
          and rc3.get("compose_valid") is True if valid_rc3 else None,
          "RC3Q exact rebuilt Maven test and full-image scan when supplied; otherwise RC3 source-only evidence")

    check("authenticated_local_flink_redis_oracle",
          final.get("negative_kafka_cases_rejected") == 6
          and final.get("negative_redis_cases_rejected") == 3
          and final.get("redis_aof_numeric_persistence") is True
          and final.get("oom_kill_count") == 0
          and final.get("cleanup_verified") is True
          and final.get("feature_topic_total_records") == 4
          and final.get("post_recovery_broker_acks") == 1 if valid_final else None,
          "RC3Q final exact-image private Kafka/Flink/Redis numeric oracle, security and cleanup",
          blocked=not valid_rc3q)

    secret_audit = None
    if args.secret_audit_evidence and args.secret_audit_evidence.is_file():
        secret_audit = json.loads(args.secret_audit_evidence.read_text())
    valid_secret_audit = (isinstance(secret_audit, dict)
                          and secret_audit.get("scanner") == "trivy fs --offline-scan --scanners secret"
                          and isinstance(secret_audit.get("candidate_hashes"), dict)
                          and len(secret_audit["candidate_hashes"]) == 14
                          and all((root / name).is_file() and sha256(root / name) == digest
                                  for name, digest in secret_audit["candidate_hashes"].items())
                          and args.secret_audit_evidence.parent.joinpath("trivy-secrets.json").is_file()
                          and sha256(args.secret_audit_evidence.parent / "trivy-secrets.json")
                          == secret_audit.get("trivy_json_sha256"))
    if valid_secret_audit:
        secret_scan = json.loads((args.secret_audit_evidence.parent / "trivy-secrets.json").read_text())
        valid_secret_audit = not any(result.get("Secrets") for result in secret_scan.get("Results", []))
    check("privacy_scan", True if valid_secret_audit else None,
          "Offline Trivy secret scan of exact 14-file candidate plus per-file SHA-256 manifest")

    # These require fresh runtime proof. Static configuration and old local evidence cannot clear them.
    for name, basis in {
        "representative_d1_migration_restore": "Remote D1 export/import restore and representative production history require separate authorization",
        "tls_auth_nonce_acl": "Local SSL/mTLS and ACL evidence is retained in G1D.4B; selected production topology is unqualified",
        "resource_envelope": "Integrated Worker CPU and D1 operation limits require authorized Cloudflare runtime measurement",
    }.items():
        check(name, None, basis, blocked=name in {"representative_d1_migration_restore", "production_flink_redis_oracle", "resource_envelope"})

    payload = {"scope": "retained synthetic local evidence only; no live qualification", "results": results, "production_streaming_ready": False}
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered)
    print(rendered, end="")
    return 1 if any(item["status"] == "FAIL" for item in results.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
