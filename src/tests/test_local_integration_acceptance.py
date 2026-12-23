"""The disposable runner rejects protected clusters and context aliases."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from scripts.local_integration_acceptance import (
    Acceptance, digest_image, disposable_manifests, validate_target,
)


def _config():
    name = "kind-cogniflow-pre-gcp-test"
    return {"current-context": name,
            "contexts": [{"name": name, "context": {"cluster": name}}],
            "clusters": [{"name": name, "cluster": {"server": "https://127.0.0.1:12345", "certificate-authority-data": "test-ca"}}]}


@pytest.mark.parametrize("cluster", ["cogniflow-local", "cogniflow-module1-qualification", "other"])
def test_retained_cluster_is_rejected(cluster):
    with pytest.raises(ValueError, match="separately named"):
        validate_target(cluster, _config(), _config())


def test_disposable_cluster_identity():
    validate_target("cogniflow-pre-gcp-test", _config(), _config())


@pytest.mark.parametrize("field,value", [("server", "https://retained:6443"), ("certificate-authority-data", "other-ca")])
def test_alias_to_other_cluster_rejected(field, value):
    supplied = deepcopy(_config())
    supplied["clusters"][0]["cluster"][field] = value
    with pytest.raises(ValueError, match="server/CA"):
        validate_target("cogniflow-pre-gcp-test", supplied, _config())


def test_digest_image_rejects_tag():
    import argparse

    with pytest.raises(argparse.ArgumentTypeError):
        digest_image("image:latest")
    assert digest_image("docker.io/library/image@sha256:" + "a" * 64)


def test_disposable_eventing_uses_inmemory_while_production_uses_durable_kafka():
    broker = next(
        item for item in disposable_manifests(
            Path("deploy/knative"), "consumer@sha256:" + "a" * 64,
            "anomaly@sha256:" + "b" * 64,
        ) if item["kind"] == "Broker"
    )
    production = yaml.safe_load(Path("deploy/knative/broker.yaml").read_text())
    assert broker["spec"]["config"]["name"] == "config-br-default-channel"
    assert production["spec"]["config"]["name"] == "cogniflow-kafka-channel"


@pytest.mark.parametrize("status", [200, 503, 504])
def test_dependency_failure_accepts_unavailable_or_timeout_but_never_success(tmp_path, status):
    runner = Acceptance(SimpleNamespace(evidence_dir=tmp_path / "evidence", kubeconfig=Path("unused"), cluster="unused"))
    if status == 200:
        with pytest.raises(AssertionError):
            runner.record("dependency failure", status, (503, 504))
    else:
        runner.record("dependency failure", status, (503, 504))
    assert runner.results[-1]["actual"] == status
    assert runner.results[-1]["passed"] is (status != 200)
