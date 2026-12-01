"""Source-only Spark configuration checks; never start a Spark process."""

import ast
import os
from pathlib import Path
from types import SimpleNamespace

import pytest


SOURCE = Path(__file__).parents[2] / "jobs/bronze_to_silver.py"


class Builder:
    def __init__(self):
        self.settings = {}

    def appName(self, name):
        self.settings["appName"] = name
        return self

    def master(self, master):
        self.settings["master"] = master
        return self

    def config(self, key, value):
        self.settings[key] = value
        return self

    def getOrCreate(self):
        return self.settings


def functions():
    names = {"cloud_spark_inputs", "s3_client", "spark_session"}
    tree = ast.parse(SOURCE.read_text(), filename=str(SOURCE))
    body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in body} == names
    builder = Builder()
    calls = []
    namespace = {
        "os": os, "Path": Path, "SparkSession": SimpleNamespace(builder=builder),
        "boto3": SimpleNamespace(client=lambda *args, **kwargs: calls.append((args, kwargs))),
        "Config": lambda **kwargs: kwargs,
    }
    exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace, builder, calls


def test_local_settings_are_preserved(monkeypatch):
    monkeypatch.delenv("COGNIFLOW_SPARK_K8S", raising=False)
    monkeypatch.setenv("MINIO_ROOT_USER", "synthetic-user")
    monkeypatch.setenv("MINIO_ROOT_PASSWORD", "synthetic-password")
    namespace, builder, calls = functions()
    namespace["spark_session"]()
    namespace["s3_client"]()
    assert builder.settings["master"] == "local[1]"
    assert builder.settings["spark.hadoop.fs.s3a.connection.ssl.enabled"] == "false"
    assert builder.settings["spark.hadoop.fs.s3a.access.key"] == "synthetic-user"
    assert calls[0][1]["endpoint_url"] == "http://minio:9000"


def test_kubernetes_requires_tls_and_keeps_secrets_out_of_spark_config(monkeypatch, tmp_path):
    ca = tmp_path / "ca.pem"
    ca.write_text("synthetic certificate fixture")
    for key, value in {
        "COGNIFLOW_SPARK_K8S": "true", "MINIO_ENDPOINT": "https://minio.module2.svc:9000",
        "SPARK_MASTER": "k8s://https://kubernetes.default.svc:443", "AWS_CA_BUNDLE": str(ca),
        "AWS_ACCESS_KEY_ID": "synthetic-user", "AWS_SECRET_ACCESS_KEY": "synthetic-password",
    }.items():
        monkeypatch.setenv(key, value)
    namespace, builder, calls = functions()
    namespace["spark_session"]()
    namespace["s3_client"]()
    assert builder.settings["master"].startswith("k8s://")
    assert builder.settings["spark.hadoop.fs.s3a.connection.ssl.enabled"] == "true"
    assert builder.settings["spark.executor.instances"] == "1"
    assert builder.settings["spark.kubernetes.executor.limit.cores"] == "1"
    assert "spark.hadoop.fs.s3a.access.key" not in builder.settings
    assert "spark.hadoop.fs.s3a.secret.key" not in builder.settings
    assert "aws_access_key_id" not in calls[0][1]
    assert "aws_secret_access_key" not in calls[0][1]


@pytest.mark.parametrize("key,value", [
    ("COGNIFLOW_SPARK_K8S", "maybe"), ("MINIO_ENDPOINT", "http://minio:9000"),
    ("SPARK_MASTER", "local[1]"), ("AWS_CA_BUNDLE", ""),
    ("AWS_ACCESS_KEY_ID", ""), ("AWS_SECRET_ACCESS_KEY", ""),
])
def test_kubernetes_missing_or_insecure_input_fails_closed(monkeypatch, tmp_path, key, value):
    ca = tmp_path / "ca.pem"
    ca.write_text("synthetic certificate fixture")
    for name, setting in {
        "COGNIFLOW_SPARK_K8S": "true", "MINIO_ENDPOINT": "https://minio.module2.svc:9000",
        "SPARK_MASTER": "k8s://https://kubernetes.default.svc:443", "AWS_CA_BUNDLE": str(ca),
        "AWS_ACCESS_KEY_ID": "synthetic-user", "AWS_SECRET_ACCESS_KEY": "synthetic-password",
    }.items():
        monkeypatch.setenv(name, setting)
    monkeypatch.setenv(key, value)
    namespace, _, _ = functions()
    with pytest.raises(ValueError):
        namespace["cloud_spark_inputs"]()
