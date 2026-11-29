"""The staging gate fails closed on missing and historical-only evidence."""

import importlib.util
from pathlib import Path

import pytest


SOURCE = Path(__file__).resolve().parents[2] / "scripts/v02_staging_acceptance.py"
SPEC = importlib.util.spec_from_file_location("v02_staging_acceptance", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_no_staging_evidence_is_no_go():
    result = MODULE.evaluate({})
    assert result["decision"] == "NO-GO"
    assert result["counts"]["UNVERIFIED"] == len(MODULE.GATES)


def test_historical_ac_result_cannot_promote_staging_gate():
    with pytest.raises(ValueError, match="staging evidence"):
        MODULE.evaluate({MODULE.GATES[0]: {"status": "PASS", "reason": "local pass", "references": ["AC-01"]}})


def test_one_failed_gate_prevents_go():
    evidence = {gate: {"status": "PASS", "reason": "synthetic staging check", "references": [f"staging/{gate}.json"]}
                for gate in MODULE.GATES}
    evidence[MODULE.GATES[9]]["status"] = "FAIL"
    assert MODULE.evaluate(evidence)["decision"] == "NO-GO"
