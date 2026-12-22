"""Fail-closed preflight and evidence bootstrap for an isolated Module II rehearsal."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "infra/module2/docker-compose.yml"
OVERRIDE = ROOT / "infra/module2/docker-compose.rehearsal.yml"
SEC022 = ROOT / "docs/security-audit/sec-022-development-exception-proposal.md"
IVY_MANIFEST = ROOT / "infra/module2/spark/ivy-manifest.sha256"
SPARK_IMAGE = "cogniflow-spark:3.5.5-delta-3.3.2"
SPARK_IMAGE_ID = "sha256:d55eac37429cb0d94208d79fcae0f1002662b1d9700eb1b4a522bbe6cf2bb0e8"
# Exact local rehearsal admission identities; evidence: docs/readiness/module2-s21-streaming-2026-12-22.md.
QUALIFIED_IMAGE_IDS = {
    "cogniflow-seaweedfs:s21-20261222": "sha256:6b131a5c6c7634c3dc0e0e92ed8412d54c5c84975209afdbb4ecb36003df46ec",
    "cogniflow-minio-init:s21-20261222": "sha256:7c089cb4b8be37f9d0bb8711eac7bb872215864feea7f2d6814a66fc0286eea2",
    "cogniflow-trino:s21-20261222": "sha256:a2a3151903663b9ac0a8e4079984562a52e87a2dd7df3ec4085126a5946d9b49",
    "cogniflow-airflow:s21-20261222": "sha256:eb67e9a9658614c409415e4e5aec42c9af586357870a1aac7ca80faa81cda624",
    "cogniflow-flink:s21-20261222": "sha256:bc8d0cd393751084d439a74c7c271e38fbde13114e6c5dc1b9b8009c1f0595c7",
    "cogniflow-redis:s21-20261222": "sha256:301f882cecf327067e27bcb0057198772b91c9cdcb6d37d6971deebee5bea097",
    "cogniflow-kafka:s21-20261222": "sha256:aca2f35d81fce1c73284b398e25e277743a20d01f43448330ecae3ed7c99fceb",
    "cogniflow-kafka:c43-patched": "sha256:a90beec03332d23649e3728e53ee13049fcf76564cabdc11ac940baaa0fc0d53",
    "cogniflow-trino:c44-patched": "sha256:7e24d2c127be225318e5bd7e01e861893e37589829452f97a5d0b467beae34cf",
    "cogniflow-airflow:c45-patched": "sha256:ae2ef43a79bd744ec3956e5aff2412d7a3af51f4559b0e374376b28c48f986c3",
    "cogniflow-minio-init:c42-alpine-upgrade": "sha256:9d98869261933b5e730e91ec83817c0f1a4c3d2243ce161ee2bd56ed2d01bfee",
    "cogniflow-seaweedfs:c42-go-patched": "sha256:7499507f4f3bcc532fffadc3aaca5f2f5146d998409b9ad5af25d5393813591a",
    "cogniflow-flink:c42-patched": "sha256:a6dc8622eefc195995f9a03d594200fc7317f374412c842f6d74bae7d5774baa",
    "cogniflow-dbt-trino:c42-alpine": "sha256:9633d2fadfb95ff558461a40d92bbce8b73ffca8745a5c8b7a81e5bef522ed95",
    "redis:7.4.12-alpine3.22": "sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe",
}
UNQUALIFIED_IMAGES = (SPARK_IMAGE,)
PROFILE_GROUPS = {
    "streaming": ("ingestion", "streaming"),
    "lake": ("lake",),
    "batch": ("lake", "batch"),
    "analytics": ("lake", "analytics"),
    "query": ("lake", "query"),
    "airflow": ("orchestration-dev",),
    "orchestration": ("ingestion", "lake", "analytics", "streaming", "orchestration", "orchestration-dev"),
    "all": ("ingestion", "lake", "batch", "analytics", "streaming", "orchestration", "orchestration-dev"),
}
LAKE_SERVICES = {"seaweedfs", "minio", "minio-init"}
STREAMING_SERVICES = {"kafka", "kafka-init", "redis", "flink-jobmanager", "flink-taskmanager", "flink-submit"}
ANALYTICS_SERVICES = LAKE_SERVICES | {"trino", "dbt"}
GROUP_SERVICES = {
    "streaming": STREAMING_SERVICES,
    "lake": LAKE_SERVICES,
    "batch": LAKE_SERVICES | {"spark"},
    "analytics": ANALYTICS_SERVICES,
    "query": LAKE_SERVICES | {"trino"},
    "airflow": {"airflow"},
    "orchestration": LAKE_SERVICES | STREAMING_SERVICES | ANALYTICS_SERVICES | {"dbt-runner", "airflow"},
}
GROUP_SERVICES["all"] = set().union(*GROUP_SERVICES.values())
MIN_AVAILABLE_BYTES = 6 * 1024**3
MIN_DISK_BYTES = 10 * 1024**3
PROJECT_PATTERN = re.compile(r"^cogniflow-rehearsal-[a-z0-9-]+$")


@dataclass(frozen=True)
class Ports:
    kafka: int
    s3: int
    trino: int
    redis: int
    flink: int


def available_memory() -> int:
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        values[key] = int(value.split()[0]) * 1024
    return values["MemAvailable"]


def choose_ports(count: int = 5) -> list[int]:
    sockets = []
    try:
        for _ in range(count):
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            sockets.append(listener)
        return [listener.getsockname()[1] for listener in sockets]
    finally:
        for listener in sockets:
            listener.close()


def validate_project(project: str) -> None:
    if not PROJECT_PATTERN.fullmatch(project) or project == "cogniflow-module2":
        raise ValueError("project must be a unique cogniflow-rehearsal-* name")


def validate_resources(memory: int, disk: int) -> None:
    if memory < MIN_AVAILABLE_BYTES:
        raise RuntimeError("at least 6 GiB available RAM is required")
    if disk < MIN_DISK_BYTES:
        raise RuntimeError("at least 10 GiB free disk is required")


def validate_isolation(
    project: str,
    ports: Ports,
    containers: list[dict[str, Any]],
    networks: list[dict[str, Any]],
) -> None:
    validate_project(project)
    if any(container.get("Labels", {}).get("com.docker.compose.project") == project for container in containers):
        raise RuntimeError(f"Compose project already exists: {project}")
    names = {network["Name"] for network in networks}
    if f"{project}-default" in names or any(name.startswith(f"{project}_") for name in names):
        raise RuntimeError(f"Docker network already exists for {project}")
    requested = {ports.kafka, ports.s3, ports.trino, ports.redis, ports.flink}
    if len(requested) != 5:
        raise RuntimeError("rehearsal host ports must be unique")
    occupied = {
        int(binding["HostPort"])
        for container in containers
        for bindings in (container.get("NetworkSettings", {}).get("Ports") or {}).values()
        for binding in bindings or []
        if binding.get("HostIp") in {"0.0.0.0", "127.0.0.1", "::"}
    }
    collisions = sorted(requested & occupied)
    if collisions:
        raise RuntimeError(f"rehearsal host ports are occupied: {collisions}")


def validate_sec022(today: date, image_id: str, exception_text: str) -> None:
    if today > date(2027, 1, 23):
        raise RuntimeError("SEC-022 development exception is expired")
    if "ACCEPTED RISK — LOCAL DEVELOPMENT ONLY" not in exception_text:
        raise RuntimeError("SEC-022 acceptance record is missing")
    if image_id != SPARK_IMAGE_ID:
        raise RuntimeError("Spark image ID does not match the SEC-022 approval")


def profiles_for_groups(groups: list[str]) -> tuple[str, ...]:
    unknown = set(groups) - set(PROFILE_GROUPS)
    if unknown:
        raise ValueError(f"unknown runtime group: {', '.join(sorted(unknown))}")
    if not groups or ("all" in groups and len(groups) > 1):
        raise ValueError("runtime group 'all' must be selected alone")
    return tuple(dict.fromkeys(profile for group in groups for profile in PROFILE_GROUPS[group]))


def validate_group_services(config: dict[str, Any], groups: list[str]) -> None:
    services = config.get("services", {})
    required = set().union(*(GROUP_SERVICES[group] for group in groups))
    missing = required - set(services)
    if missing:
        raise RuntimeError(f"runtime group services are missing: {sorted(missing)}")
    selected_for_spark = "all" in groups or "batch" in groups
    if "spark" in services and not selected_for_spark:
        raise RuntimeError("Spark appeared in a runtime group that does not select batch")
    if "spark" in services and services["spark"].get("image") != SPARK_IMAGE:
        raise RuntimeError("selected Spark image name differs from the SEC-022 image")


def validate_image_security(
    observed: dict[str, str],
    blockers: tuple[str, ...],
    configured: set[str],
    *,
    today: date | None = None,
    exception_text: str | None = None,
) -> None:
    configured = set(configured)
    if SPARK_IMAGE in configured:
        if SPARK_IMAGE in blockers:
            raise RuntimeError(f"image security gate failed: {SPARK_IMAGE}")
        if today is None or exception_text is None:
            raise RuntimeError("Spark selection requires SEC-022 evidence")
        validate_sec022(today, observed.get(SPARK_IMAGE, ""), exception_text)
    allowed = set(QUALIFIED_IMAGE_IDS) | set(blockers)
    if SPARK_IMAGE in configured:
        allowed.add(SPARK_IMAGE)
    if not configured <= allowed:
        unknown = sorted(configured - allowed)
        raise RuntimeError(f"resolved Compose image inventory changed; unqualified images: {unknown}")
    if blockers and configured.intersection(blockers):
        raise RuntimeError(f"image security gate failed: {', '.join(sorted(configured.intersection(blockers)))}")
    for image in configured.intersection(QUALIFIED_IMAGE_IDS):
        expected = QUALIFIED_IMAGE_IDS[image]
        if observed.get(image) != expected:
            raise RuntimeError(f"qualified image ID changed: {image}")


def redact(text: str, secret_values: list[str]) -> str:
    for value in sorted((value for value in secret_values if value), key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    return text


def create_secret_file(path: Path, content: str) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            descriptor = -1
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        if descriptor >= 0:
            os.close(descriptor)


class Evidence:
    def __init__(self, directory: Path, secrets_to_redact: list[str]) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=False)
        self.secrets = secrets_to_redact
        self.records: list[dict[str, Any]] = []

    def record(self, name: str, command: list[str], result: subprocess.CompletedProcess[str]) -> None:
        path = self.directory / f"{len(self.records) + 1:02d}-{name}.txt"
        output = redact(result.stdout + result.stderr, self.secrets)
        path.write_text(output)
        self.records.append(
            {
                "name": name,
                "command": command,
                "exit_code": result.returncode,
                "timestamp": datetime.now(UTC).isoformat(),
                "file": path.name,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )

    def finish(self, summary: dict[str, Any]) -> None:
        payload = {**summary, "commands": self.records}
        (self.directory / "summary.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        lines = ["# Module II isolated rehearsal", ""]
        lines.extend(f"- {key.replace('_', ' ').title()}: {value}" for key, value in summary.items())
        lines.extend(["", "## Captured commands", ""])
        lines.extend(f"- `{item['name']}`: exit {item['exit_code']}, `{item['file']}`" for item in self.records)
        (self.directory / "report.md").write_text("\n".join(lines) + "\n")


def run(command: list[str], *, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True, check=False)


def docker_json(command: list[str]) -> list[dict[str, Any]]:
    result = run(command)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Docker inspection failed")
    return json.loads(result.stdout)


def docker_json_lines(command: list[str]) -> list[dict[str, Any]]:
    result = run(command)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Docker inspection failed")
    return [json.loads(line) for line in result.stdout.splitlines() if line]


def validate_resolved_config(config: dict[str, Any], project: str, ports: Ports) -> None:
    if config.get("name") != project:
        raise RuntimeError("resolved Compose project name is not isolated")
    if config["networks"]["default"].get("name") != f"{project}-default":
        raise RuntimeError("resolved default network name is not isolated")
    expected = {
        "kafka": ports.kafka,
        "minio": ports.s3,
        "trino": ports.trino,
        "redis": ports.redis,
        "flink-jobmanager": ports.flink,
    }
    for service, published in expected.items():
        if service not in config["services"]:
            continue
        mappings = config["services"][service].get("ports", [])
        if len(mappings) != 1 or mappings[0].get("host_ip") != "127.0.0.1" or int(mappings[0]["published"]) != published:
            raise RuntimeError(f"resolved host-port isolation failed for {service}")
    if SPARK_IMAGE in {service.get("image") for service in config["services"].values()}:
        spark = config["services"].get("spark", {})
        if spark.get("ports") or spark.get("read_only") is not True or spark.get("user") != "185:185":
            raise RuntimeError("resolved Spark isolation controls are incomplete")
    taskmanager = config["services"].get("flink-taskmanager", {})
    if taskmanager and not taskmanager.get("environment", {}).get("REDIS_PASSWORD"):
        raise RuntimeError("resolved Flink TaskManager credential is missing")
    if any(not config["networks"][name].get("internal") for name in ("spark-storage", "spark-control") if name in config["networks"]):
        raise RuntimeError("resolved Spark networks must be internal")
    if any(not details.get("name", "").startswith(f"{project}_") for details in config["volumes"].values()):
        raise RuntimeError("resolved volumes are not owned by the rehearsal project")


def compose_command(profiles: list[str], *args: str) -> list[str]:
    command = ["docker", "compose", "-f", str(COMPOSE), "-f", str(OVERRIDE)]
    for profile in profiles:
        command.extend(["--profile", profile])
    return [*command, *args]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate isolation and create an evidence directory; runtime phases remain explicit."
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--group", action="append", choices=tuple(PROFILE_GROUPS))
    parser.add_argument("--project")
    parser.add_argument("--run-dir", type=Path)
    args = parser.parse_args()

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    project = args.project or f"cogniflow-rehearsal-{stamp.lower()}"
    validate_project(project)
    selected = choose_ports()
    ports = Ports(*selected)
    container_ids = run(["docker", "ps", "-aq"]).stdout.split()
    containers = docker_json(["docker", "inspect", *container_ids]) if container_ids else []
    networks = docker_json_lines(["docker", "network", "ls", "--format", "{{json .}}"])
    validate_resources(available_memory(), shutil.disk_usage(ROOT).free)
    validate_isolation(project, ports, containers, networks)

    groups = args.group or ["all"]
    profiles = profiles_for_groups(groups)
    env = os.environ.copy()
    env.update(
        {
            "REHEARSAL_PROJECT": project,
            "REHEARSAL_KAFKA_PORT": str(ports.kafka),
            "REHEARSAL_S3_PORT": str(ports.s3),
            "REHEARSAL_TRINO_PORT": str(ports.trino),
            "REHEARSAL_REDIS_PORT": str(ports.redis),
            "REHEARSAL_FLINK_PORT": str(ports.flink),
            "MINIO_ROOT_USER": f"rehearsal-{secrets.token_hex(8)}",
            "MINIO_ROOT_PASSWORD": secrets.token_urlsafe(32),
            "REDIS_PASSWORD": secrets.token_urlsafe(32),
            "JOB_RUNNER_TOKEN": secrets.token_urlsafe(32),
            "COGNIFLOW_API_KEY": secrets.token_urlsafe(32),
            "MINIO_BRONZE_BUCKET": "cogniflow-bronze",
            "MINIO_LAKEHOUSE_BUCKET": "cogniflow-lakehouse",
        }
    )
    secret_values = [
        env[key]
        for key in ("MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "REDIS_PASSWORD", "JOB_RUNNER_TOKEN", "COGNIFLOW_API_KEY")
    ]
    resolved_command = compose_command(list(profiles), "config", "--format", "json")
    resolved = run(resolved_command, env=env)
    if resolved.returncode:
        raise RuntimeError(redact(resolved.stderr.strip(), secret_values))
    config = json.loads(resolved.stdout)
    validate_group_services(config, groups)
    validate_resolved_config(config, project, ports)
    configured = {service["image"] for service in config["services"].values()}
    observed = {
        name: docker_json(["docker", "image", "inspect", name])[0]["Id"]
        for name in configured.intersection(QUALIFIED_IMAGE_IDS)
    }
    if SPARK_IMAGE in configured:
        observed[SPARK_IMAGE] = docker_json(["docker", "image", "inspect", SPARK_IMAGE])[0]["Id"]
    validate_image_security(
        observed,
        tuple(image for image in UNQUALIFIED_IMAGES if image in configured and image != SPARK_IMAGE),
        configured,
        today=date.today(),
        exception_text=SEC022.read_text() if SPARK_IMAGE in configured else None,
    )
    if not args.execute:
        print(json.dumps({"status": "dry-run", "project": project, "groups": groups, "profiles": profiles, "ports": asdict(ports), "sec022": "passed" if SPARK_IMAGE in configured else "not-applicable"}, sort_keys=True))
        return

    run_dir = (args.run_dir or ROOT / "build/module2-rehearsal" / project).resolve()
    secret_file = run_dir / ".env.secrets"
    run_dir.parent.mkdir(parents=True, exist_ok=True)
    secret_keys = (
        "REHEARSAL_PROJECT", "REHEARSAL_KAFKA_PORT", "REHEARSAL_S3_PORT",
        "REHEARSAL_TRINO_PORT", "REHEARSAL_REDIS_PORT", "REHEARSAL_FLINK_PORT",
        "MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "MINIO_BRONZE_BUCKET",
        "MINIO_LAKEHOUSE_BUCKET", "REDIS_PASSWORD", "JOB_RUNNER_TOKEN",
        "COGNIFLOW_API_KEY",
    )
    evidence = Evidence(run_dir, secret_values)
    create_secret_file(secret_file, "\n".join(f"{key}={env[key]}" for key in secret_keys) + "\n")
    config_result = subprocess.CompletedProcess(resolved.args, resolved.returncode, redact(resolved.stdout, evidence.secrets), redact(resolved.stderr, evidence.secrets))
    evidence.record("compose-config", resolved_command, config_result)
    evidence.finish(
        {
            "status": "preflight-passed",
            "git_commit": run(["git", "rev-parse", "HEAD"]).stdout.strip(),
            "project": project,
            "groups": groups,
            "profiles": profiles,
            "ports": asdict(ports),
            "sec022": "passed" if SPARK_IMAGE in configured else "not-applicable",
            "spark_image_id": observed.get(SPARK_IMAGE),
            "ivy_manifest_sha256": hashlib.sha256(IVY_MANIFEST.read_bytes()).hexdigest() if SPARK_IMAGE in configured else None,
            "runtime_executed": False,
            "cleanup_status": "not-started",
        }
    )
    print(json.dumps({"status": "preflight-passed", "project": project, "run_dir": str(run_dir)}, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as error:
        raise SystemExit(str(error)) from error
