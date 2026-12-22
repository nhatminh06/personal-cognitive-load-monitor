from __future__ import annotations

import hashlib
import json
import stat
import subprocess
from datetime import date
from pathlib import Path

import pytest

from scripts.module2_e2e_rehearsal import (
    Evidence,
    Ports,
    QUALIFIED_IMAGE_IDS,
    SPARK_IMAGE,
    SPARK_IMAGE_ID,
    UNQUALIFIED_IMAGES,
    create_secret_file,
    profiles_for_groups,
    validate_isolation,
    validate_image_security,
    validate_group_services,
    validate_project,
    validate_resolved_config,
    validate_resources,
    validate_sec022,
)


PORTS = Ports(31001, 31002, 31003, 31004, 31005)


def test_streaming_submission_waits_for_topics() -> None:
    import yaml

    config = yaml.safe_load(Path("infra/module2/docker-compose.yml").read_text())
    assert config["services"]["flink-submit"]["depends_on"]["kafka-init"] == {
        "condition": "service_completed_successfully"
    }


def test_stream_fixture_is_recent_and_window_aligned() -> None:
    from datetime import UTC, datetime

    from scripts.module2_rehearsal_stream import fixture_start

    now = datetime(2026, 11, 20, 4, 59, 59, 999999, tzinfo=UTC)
    start = fixture_start(now)
    assert start == datetime(2026, 11, 20, 4, 59, 50, tzinfo=UTC)
    assert 0 <= (now - start).total_seconds() < 10


def test_kafka_candidate_and_persistent_log_path_are_pinned() -> None:
    compose = Path("infra/module2/docker-compose.yml").read_text()
    assert compose.count("image: cogniflow-kafka:c43-patched") == 2
    assert "KAFKA_LOG_DIRS: /var/lib/kafka/data" in compose
    assert "image: apache/kafka:3.9.2" not in compose


def test_trino_candidate_and_cli_healthcheck_are_pinned() -> None:
    compose = Path("infra/module2/docker-compose.yml").read_text()
    assert "image: cogniflow-trino:c44-patched" in compose
    assert "context: ./trino" in compose
    assert "test: [CMD, /usr/bin/trino" in compose
    assert "image: trinodb/trino:478" not in compose


def test_airflow_candidate_keeps_persistent_home_off_the_virtualenv() -> None:
    compose = Path("infra/module2/docker-compose.yml").read_text()
    assert "image: cogniflow-airflow:c45-patched" in compose
    assert "AIRFLOW_HOME: /opt/airflow-home" in compose
    assert "airflow3-data:/opt/airflow-home" in compose
    assert "entrypoint: [sh, -c]" in compose
    assert "command: ['airflow db migrate && sleep infinity']" in compose


def resolved_config(project: str = "cogniflow-rehearsal-test") -> dict:
    services = {}
    for service, port in zip(("kafka", "minio", "trino", "redis", "flink-jobmanager"), PORTS.__dict__.values()):
        services[service] = {"ports": [{"host_ip": "127.0.0.1", "published": str(port)}]}
    services["spark"] = {"image": SPARK_IMAGE, "read_only": True, "user": "185:185"}
    services["flink-taskmanager"] = {"environment": {"REDIS_PASSWORD": "fixture-secret"}}
    return {
        "name": project,
        "services": services,
        "networks": {
            "default": {"name": f"{project}-default"},
            "spark-storage": {"name": f"{project}_spark-storage", "internal": True},
            "spark-control": {"name": f"{project}_spark-control", "internal": True},
        },
        "volumes": {"data": {"name": f"{project}_data"}},
    }


def test_isolation_rejects_project_network_and_port_collisions() -> None:
    project = "cogniflow-rehearsal-test"
    with pytest.raises(RuntimeError, match="project already exists"):
        validate_isolation(project, PORTS, [{"Labels": {"com.docker.compose.project": project}}], [])
    with pytest.raises(RuntimeError, match="network already exists"):
        validate_isolation(project, PORTS, [], [{"Name": f"{project}-default"}])
    container = {"Labels": {}, "NetworkSettings": {"Ports": {"1/tcp": [{"HostIp": "127.0.0.1", "HostPort": "31003"}]}}}
    with pytest.raises(RuntimeError, match="occupied"):
        validate_isolation(project, PORTS, [container], [])


def test_resolved_compose_owns_volumes_and_preserves_spark_isolation() -> None:
    validate_resolved_config(resolved_config(), "cogniflow-rehearsal-test", PORTS)
    invalid = resolved_config()
    invalid["volumes"]["data"]["name"] = "cogniflow-module2_data"
    with pytest.raises(RuntimeError, match="volumes"):
        validate_resolved_config(invalid, "cogniflow-rehearsal-test", PORTS)


def test_preflight_requires_unique_project_and_resource_budget() -> None:
    with pytest.raises(ValueError, match="unique"):
        validate_project("cogniflow-module2")
    with pytest.raises(RuntimeError, match="6 GiB"):
        validate_resources(1, 20 * 1024**3)
    with pytest.raises(RuntimeError, match="10 GiB"):
        validate_resources(20 * 1024**3, 1)


def test_sec022_gate_fails_closed_for_expiry_or_image_drift() -> None:
    acceptance = "ACCEPTED RISK — LOCAL DEVELOPMENT ONLY"
    validate_sec022(date(2026, 10, 27), SPARK_IMAGE_ID, acceptance)
    with pytest.raises(RuntimeError, match="expired"):
        validate_sec022(date(2027, 1, 24), SPARK_IMAGE_ID, acceptance)
    with pytest.raises(RuntimeError, match="image ID"):
        validate_sec022(date(2026, 10, 27), "sha256:wrong", acceptance)


def test_rehearsal_image_gate_rejects_drift_and_unqualified_images() -> None:
    assert QUALIFIED_IMAGE_IDS["cogniflow-airflow:c45-patched"] == (
        "sha256:ae2ef43a79bd744ec3956e5aff2412d7a3af51f4559b0e374376b28c48f986c3"
    )
    assert "cogniflow-airflow:3.3.2" not in UNQUALIFIED_IMAGES
    observed = QUALIFIED_IMAGE_IDS.copy()
    configured = set(QUALIFIED_IMAGE_IDS) | set(UNQUALIFIED_IMAGES)
    validate_image_security(observed, (), set(QUALIFIED_IMAGE_IDS))
    with pytest.raises(RuntimeError, match="image security gate failed"):
        validate_image_security(observed, UNQUALIFIED_IMAGES, configured)
    validate_image_security(observed, (), configured - {SPARK_IMAGE})
    with pytest.raises(RuntimeError, match="Compose image inventory changed"):
        validate_image_security(observed, (), {"unscanned:image"})
    observed["redis:7.4.12-alpine3.22"] = "sha256:wrong"
    with pytest.raises(RuntimeError, match="qualified image ID changed"):
        validate_image_security(observed, (), set(QUALIFIED_IMAGE_IDS))


def test_streaming_image_qualification_does_not_require_spark_identity() -> None:
    configured = {"cogniflow-kafka:c43-patched"}
    observed = {**QUALIFIED_IMAGE_IDS, SPARK_IMAGE: "sha256:unapproved-local-image"}
    validate_image_security(observed, (), configured)


def test_selected_spark_still_requires_sec022_image_identity() -> None:
    configured = {SPARK_IMAGE}
    observed = {SPARK_IMAGE: "sha256:unapproved-local-image"}
    with pytest.raises(RuntimeError, match="Spark image ID"):
        validate_image_security(
            observed,
            (),
            configured,
            today=date(2026, 12, 22),
            exception_text="ACCEPTED RISK — LOCAL DEVELOPMENT ONLY",
        )


def test_runtime_groups_resolve_required_profiles_and_reject_unknown_groups() -> None:
    profiles = profiles_for_groups(["streaming"])
    assert profiles == ("ingestion", "streaming")
    assert "batch" not in profiles
    assert "orchestration-dev" not in profiles
    with pytest.raises(ValueError, match="unknown runtime group"):
        profiles_for_groups(["streaming", "mystery"])


def test_streaming_group_requires_its_runtime_services_and_excludes_spark() -> None:
    services = {name: {} for name in (
        "kafka", "kafka-init", "redis", "flink-jobmanager", "flink-taskmanager", "flink-submit"
    )}
    validate_group_services({"services": services}, ["streaming"])
    services["spark"] = {"image": SPARK_IMAGE}
    with pytest.raises(RuntimeError, match="does not select batch"):
        validate_group_services({"services": services}, ["streaming"])
    with pytest.raises(RuntimeError, match="services are missing"):
        validate_group_services({"services": {}}, ["streaming"])


def test_composite_groups_require_their_dependency_services() -> None:
    with pytest.raises(RuntimeError, match="services are missing"):
        validate_group_services({"services": {"spark": {"image": SPARK_IMAGE}}}, ["batch"])
    with pytest.raises(RuntimeError, match="services are missing"):
        validate_group_services({"services": {"airflow": {}}}, ["orchestration"])


def test_evidence_redacts_secrets_and_hashes_captured_output(tmp_path: Path) -> None:
    evidence = Evidence(tmp_path / "run", ["secret-token"])
    result = subprocess.CompletedProcess(["demo"], 0, "token=secret-token\n", "")
    evidence.record("demo", ["demo"], result)
    evidence.finish({"status": "passed"})
    captured = tmp_path / "run/01-demo.txt"
    summary = json.loads((tmp_path / "run/summary.json").read_text())
    assert captured.read_text() == "token=[REDACTED]\n"
    assert summary["commands"][0]["sha256"] == hashlib.sha256(captured.read_bytes()).hexdigest()


def test_secret_file_is_created_exclusively_with_private_permissions(tmp_path: Path) -> None:
    path = tmp_path / ".env.secrets"
    create_secret_file(path, "TOKEN=secret\n")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text() == "TOKEN=secret\n"


def test_secret_file_rejects_existing_path_without_changing_it(tmp_path: Path) -> None:
    path = tmp_path / ".env.secrets"
    path.write_text("preserve-me\n")
    with pytest.raises(FileExistsError):
        create_secret_file(path, "TOKEN=must-not-appear\n")
    assert path.read_text() == "preserve-me\n"


def test_isolated_demo_cannot_target_shared_module2_project() -> None:
    guide = (Path(__file__).parents[2] / "docs/module2.md").read_text()
    assert "make module2-" not in guide
    assert "cogniflow-module2" not in guide
    assert "unique Compose project" in guide
    assert "private secret file" in guide


def test_s21_streaming_candidates_require_exact_approved_ids() -> None:
    candidates = {
        "cogniflow-flink:s21-20261222": "sha256:bc8d0cd393751084d439a74c7c271e38fbde13114e6c5dc1b9b8009c1f0595c7",
        "cogniflow-redis:s21-20261222": "sha256:301f882cecf327067e27bcb0057198772b91c9cdcb6d37d6971deebee5bea097",
        "cogniflow-kafka:s21-20261222": "sha256:aca2f35d81fce1c73284b398e25e277743a20d01f43448330ecae3ed7c99fceb",
    }
    validate_image_security(candidates, (), set(candidates))
    with pytest.raises(RuntimeError, match="qualified image ID changed"):
        validate_image_security({**candidates, "cogniflow-flink:s21-20261222": "sha256:wrong"}, (), set(candidates))


def test_query_group_uses_lake_and_trino_without_dbt_or_spark() -> None:
    assert profiles_for_groups(["query"]) == ("lake", "query")
    services = {name: {} for name in ("seaweedfs", "minio", "minio-init", "trino")}
    validate_group_services({"services": services}, ["query"])
    with pytest.raises(RuntimeError, match="services are missing"):
        validate_group_services({"services": {"trino": {}}}, ["query"])


def test_storage_and_airflow_candidates_exclude_blocked_dbt() -> None:
    selected = {
        "cogniflow-seaweedfs:s21-20261222",
        "cogniflow-minio-init:s21-20261222",
        "cogniflow-trino:s21-20261222",
        "cogniflow-airflow:s21-20261222",
    }
    validate_image_security(QUALIFIED_IMAGE_IDS, (), selected)
    assert profiles_for_groups(["airflow"]) == ("orchestration-dev",)
    validate_group_services({"services": {"airflow": {}}}, ["airflow"])
    with pytest.raises(RuntimeError, match="unqualified images"):
        validate_image_security(QUALIFIED_IMAGE_IDS, (), selected | {"cogniflow-dbt:s21-20261222"})
