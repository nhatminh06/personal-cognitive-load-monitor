"""Read an exact local candidate and stage an unapproved owner-review packet.

The SQLite registry and registered artifact tree are read only. The staged
candidate package is deliberately rejected by production approval validators.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml

from cogniflow_data.training import GROUP_SPLIT, sha256_tree, split_identity
from preprocessing_api.features import FEATURE_NAMES
from scripts.verify_release_package import package_sha256


def prepare(root: Path, output: Path, *, model_name: str, version: str,
            run_id: str, artifact_sha256: str, release_commit: str) -> dict:
    if not re.fullmatch(r"[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?", model_name):
        raise ValueError("model name must be a lowercase DNS label")
    if not re.fullmatch(r"[1-9][0-9]*", version):
        raise ValueError("a positive numeric model version is required")
    for value, size in ((run_id, 32), (artifact_sha256, 64), (release_commit, 40)):
        if not re.fullmatch(rf"[a-f0-9]{{{size}}}", value):
            raise ValueError("an exact lowercase run/artifact/commit identity is required")
    if output.exists():
        raise FileExistsError(output)
    root = root.resolve()
    registry = root / "mlflow.db"
    original_hash = hashlib.sha256(registry.read_bytes()).hexdigest()
    with sqlite3.connect(f"{registry.as_uri()}?mode=ro", uri=True) as db:
        row = db.execute("SELECT run_id,source FROM model_versions WHERE name=? AND version=?",
                         (model_name, int(version))).fetchone()
        if row is None or row[0] != run_id or not re.fullmatch(r"models:/m-[a-f0-9]{32}", row[1]):
            raise ValueError("registered model identity mismatch")
        source = row[1]
        tags = dict(db.execute("SELECT key,value FROM model_version_tags WHERE name=? AND version=?",
                               (model_name, int(version))))
        params = dict(db.execute("SELECT key,value FROM params WHERE run_uuid=?", (run_id,)))
        logged = db.execute("SELECT artifact_location,source_run_id FROM logged_models WHERE model_id=?",
                            (source.removeprefix("models:/"),)).fetchone()
    if tags.get("approval_status") != "candidate" or tags.get("registered_artifact_sha256") != artifact_sha256:
        raise ValueError("the exact unapproved candidate digest is required")
    if not logged or logged[1] != run_id:
        raise ValueError("logged model run identity mismatch")
    parsed = urlsplit(logged[0])
    if parsed.scheme != "file" or parsed.netloc or parsed.query or parsed.fragment:
        raise ValueError("review requires an isolated local artifact URI")
    artifact = Path(unquote(parsed.path))
    if not artifact.resolve().is_relative_to(root) or any(p.is_symlink() for p in [artifact, *artifact.rglob("*")]):
        raise ValueError("artifact must stay within the local registry root without symlinks")
    if sha256_tree(artifact) != artifact_sha256:
        raise ValueError("registered artifact tree mismatch")
    metadata = yaml.safe_load((artifact / "MLmodel").read_text())
    sklearn = metadata.get("flavors", {}).get("sklearn", {})
    if sklearn.get("serialization_format") != "skops" or sklearn.get("pickled_model") != "model.skops":
        raise ValueError("only the exact registered skops layout can be reviewed")
    dataset_path = root / "dataset-manifest.json"
    dataset = json.loads(dataset_path.read_text())
    report_path = root / "report.json"
    report = json.loads(report_path.read_text())
    for key in ("dataset_sha256", "git_revision", "feature_schema_version", "label_provenance"):
        if not params.get(key) or params[key] != tags.get(key) or params[key] != dataset.get(key):
            raise ValueError(f"run/version/dataset provenance mismatch: {key}")
    if (dataset.get("feature_names") != list(FEATURE_NAMES)
            or report.get("dataset_manifest") != dataset
            or report.get("mlflow_run_id") != run_id
            or str(report.get("model_version")) != version
            or report.get("registered_artifact_sha256") != artifact_sha256):
        raise ValueError("evaluation identity mismatch")
    if hashlib.sha256((root / "dataset.jsonl").read_bytes()).hexdigest() != dataset["dataset_sha256"]:
        raise ValueError("dataset bytes mismatch")
    if (params["feature_schema_version"] != "1.0" or params["label_provenance"] != "synthetic_proxy"
            or not re.fullmatch(r"[a-f0-9]{40}", params["git_revision"])):
        raise ValueError("unsupported candidate provenance contract")
    blockers = []
    if params["git_revision"] != release_commit:
        blockers.append("training revision differs from the selected release commit")
    if (dataset.get("split_protocol") != GROUP_SPLIT
            or params.get("split_sha256") != split_identity(dataset)
            or tags.get("split_sha256") != params.get("split_sha256")):
        blockers.append("independent feature-group split provenance required by the approval gate is absent")
    for key, pattern in {"kfp_pipeline_name": r"cogniflow-kubeflow-training", "kfp_run_id": r".+",
                         "component_image": r"[a-z0-9./:_-]+@sha256:[a-f0-9]{64}"}.items():
        if not re.fullmatch(pattern, params.get(key, "")) or params[key] != tags.get(key):
            blockers.append(f"required KFP run/version provenance is absent: {key}")
    model = artifact / "model.skops"
    payload_digest = hashlib.sha256(model.read_bytes()).hexdigest()
    candidate = {
        "contract_version": "1.0", "approval_status": "candidate", "approved_by": None, "approved_at": None,
        "package_scope": "owner_review_only", "model_name": model_name, "model_version": version,
        "run_id": run_id, "registered_source": source, "registered_artifact_sha256": artifact_sha256,
        "packaged_model_sha256": payload_digest, "dataset_sha256": params["dataset_sha256"],
        "feature_schema_version": params["feature_schema_version"], "feature_names": list(FEATURE_NAMES),
        "label_provenance": params["label_provenance"], "git_revision": params["git_revision"],
    }
    output.mkdir(parents=True)
    package = output / "candidate-package"
    package.mkdir()
    shutil.copyfile(model, package / "cognitive_load_model.skops")
    (package / "model-package.json").write_text(json.dumps(candidate, indent=2) + "\n")
    packet = {
        "schema_version": 1, "decision": "PENDING_OWNER", "packet_ready_for_review": True,
        "eligible_under_current_approval_gate": not blockers, "approval_blockers": blockers,
        "selected_release_commit": release_commit, "candidate": candidate,
        "candidate_package_sha256": package_sha256(package),
        "evaluation": {k: report[k] for k in ("selected_model", "selection_policy", "validation", "test", "sample_counts")},
        "limits": ["synthetic proxy labels do not measure real cognitive load", "not an approved serving or release package",
                   "DEFER_KFP and model approval controls remain unchanged"],
        "source_evidence": [{"path": p.relative_to(root).as_posix(),
                             "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                            for p in (dataset_path, report_path, artifact / "MLmodel", model)],
        "registry_sha256_before": original_hash,
    }
    if hashlib.sha256(registry.read_bytes()).hexdigest() != original_hash:
        raise RuntimeError("registry changed during review; evidence is not stable")
    packet["registry_unchanged"] = True
    (output / "review.json").write_text(json.dumps(packet, indent=2) + "\n")
    return packet


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--artifact-sha256", required=True)
    parser.add_argument("--release-commit", required=True)
    args = parser.parse_args()
    packet = prepare(args.root, args.output, model_name=args.model_name, version=args.version,
                     run_id=args.run_id, artifact_sha256=args.artifact_sha256, release_commit=args.release_commit)
    print(json.dumps({"decision": packet["decision"], "approval_blockers": packet["approval_blockers"]}, indent=2))


if __name__ == "__main__":
    main()
