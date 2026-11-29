"""Read-only V0.2 staging evidence gate. Never deploys or mutates resources."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


GATES = (
    "ST-01-scope-and-cost", "ST-02-private-ingress", "ST-03-identities-and-acls",
    "ST-04-image-security", "ST-05-representative-d1-restore",
    "ST-06-migration-and-disabled-flag", "ST-07-worker-cpu-and-d1-quota",
    "ST-08-historical-event-policy", "ST-09-gateway-backup-recovery",
    "ST-10-kafka-failure-reconciliation", "ST-11-flink-redis-recovery",
    "ST-12-privacy-and-alerting", "ST-13-rollback-and-teardown",
)


def evaluate(evidence: object) -> dict:
    """Require independent evidence for each staging gate; local AC results cannot pass."""
    if not isinstance(evidence, dict):
        raise ValueError("evidence must be a JSON object")
    unknown = set(evidence) - set(GATES)
    if unknown:
        raise ValueError(f"unknown gates: {', '.join(sorted(unknown))}")
    results = {}
    for gate in GATES:
        item = evidence.get(gate)
        if item is None:
            results[gate] = {"status": "UNVERIFIED", "reason": "staging evidence absent"}
            continue
        if not isinstance(item, dict):
            raise ValueError(f"{gate}: expected object")
        status = item.get("status")
        reason = item.get("reason")
        references = item.get("references")
        if status not in {"PASS", "FAIL", "BLOCKED", "UNVERIFIED"}:
            raise ValueError(f"{gate}: invalid status")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{gate}: reason required")
        if not isinstance(references, list) or any(not isinstance(ref, str) or not ref.strip() for ref in references):
            raise ValueError(f"{gate}: references must be nonempty strings")
        if status == "PASS" and (not references or any(ref.startswith("AC-") for ref in references)):
            raise ValueError(f"{gate}: PASS requires staging evidence, not local AC evidence")
        results[gate] = {"status": status, "reason": reason, "references": references}
    counts = {status: sum(item["status"] == status for item in results.values())
              for status in ("PASS", "FAIL", "UNVERIFIED", "BLOCKED")}
    return {"decision": "GO" if counts["PASS"] == len(GATES) else "NO-GO",
            "counts": counts, "gates": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, help="JSON staging evidence ledger; absent means no evidence")
    args = parser.parse_args()
    try:
        source = json.loads(args.evidence.read_text()) if args.evidence else {}
        result = evaluate(source)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["decision"] == "GO" else 1


if __name__ == "__main__":
    raise SystemExit(main())
