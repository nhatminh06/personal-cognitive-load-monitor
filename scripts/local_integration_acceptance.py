"""Exercise serving and Eventing only in a separately owned disposable kind cluster.

Install Eventing and the Standard KServe controller, then load digest-addressed
application images first. This runner
never approves a model, installs cloud resources, or touches retained clusters.
"""

from __future__ import annotations

import argparse
import json
import re
import secrets
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import yaml

NAMESPACE = "cogniflow-eventing"


def validate_target(cluster: str, supplied: dict, owned: dict) -> None:
    if not re.fullmatch(r"cogniflow-pre-gcp-[a-z0-9-]+", cluster):
        raise ValueError("only separately named cogniflow-pre-gcp-* clusters are allowed")
    context = f"kind-{cluster}"
    if supplied.get("current-context") != context:
        raise ValueError("the private kubeconfig must select the disposable context")
    for config in (supplied, owned):
        contexts = [c for c in config["contexts"] if c["name"] == context]
        if len(contexts) != 1 or contexts[0]["context"]["cluster"] != context:
            raise ValueError("context does not identify the disposable kind cluster")
    def identity(config):
        return next(c["cluster"] for c in config["clusters"] if c["name"] == context)
    if identity(supplied) != identity(owned):
        raise ValueError("kubeconfig server/CA differs from the disposable kind cluster")


def digest_image(value: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9./:_-]+@sha256:[a-f0-9]{64}", value):
        raise argparse.ArgumentTypeError("an immutable repository@sha256 image is required")
    return value


def disposable_manifests(source: Path, consumer_image: str, anomaly_image: str) -> list[dict]:
    images = {
        "cogniflow-event-consumer:dev": consumer_image,
        "cogniflow-anomaly-detector:dev": anomaly_image,
    }
    documents = []
    for filename in ("consumer", "anomaly", "dead-letter", "broker", "trigger", "anomaly-trigger"):
        for doc in yaml.safe_load_all((source / f"{filename}.yaml").read_text()):
            if not doc:
                continue
            if doc["kind"] == "PersistentVolumeClaim":
                doc["spec"]["storageClassName"] = "standard"
            if doc["kind"] == "Broker":
                doc["spec"]["config"]["name"] = "config-br-default-channel"
            if doc["kind"] == "Deployment":
                for container in doc["spec"]["template"]["spec"]["containers"]:
                    container["image"] = images[container["image"]]
            documents.append(doc)
    return documents


class Acceptance:
    def __init__(self, args):
        self.args = args
        self.output = args.evidence_dir
        self.output.mkdir(parents=True, exist_ok=False)
        self.base = ["kubectl", "--kubeconfig", str(args.kubeconfig), "--context", f"kind-{args.cluster}"]
        self.results = []
        self.forwards = []
        self.key = secrets.token_urlsafe(32)

    def kubectl(self, *args, namespace=NAMESPACE, input=None):
        result = subprocess.run(
            [*self.base, "-n", namespace, *args], input=input, text=True,
            capture_output=True, timeout=180, check=True,
        )
        return result.stdout

    def record(self, name, actual, expected):
        passed = actual in expected if isinstance(expected, tuple) else actual == expected
        self.results.append({"check": name, "actual": actual, "expected": expected,
                             "passed": passed, "time": datetime.now(UTC).isoformat()})
        (self.output / "checks.json").write_text(json.dumps(self.results, indent=2) + "\n")
        if not passed:
            raise AssertionError(f"{name}: {actual!r} != {expected!r}")
        print(f"PASS {name}: {actual}", flush=True)

    def apply(self, documents):
        self.kubectl("apply", "-f", "-", input=yaml.safe_dump_all(documents))

    def wait_deployment(self, name):
        self.kubectl("rollout", "status", f"deployment/{name}", "--timeout=150s")

    def until(self, predicate, timeout=90):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(1)
        raise TimeoutError("runtime condition did not become true")

    def forward(self, resource, remote_port, namespace=NAMESPACE):
        log = (self.output / f"forward-{len(self.forwards)}.log").open("w+")
        process = subprocess.Popen(
            [*self.base, "-n", namespace, "port-forward", "--address", "127.0.0.1", resource, f":{remote_port}"],
            stdout=log, stderr=subprocess.STDOUT, text=True,
        )
        self.forwards.append((process, log))
        def port():
            log.flush()
            return re.search(r"Forwarding from 127.0.0.1:(\d+)", Path(log.name).read_text())
        self.until(lambda: process.poll() is not None or port(), timeout=20)
        match = port()
        if process.poll() is not None or not match:
            raise RuntimeError(f"port-forward failed: {Path(log.name).read_text()}")
        return f"http://127.0.0.1:{match[1]}"

    def count(self, deployment, path, table, where=""):
        # All SQL identifiers/clauses below are runner constants, never event input.
        code = f"import sqlite3; print(sqlite3.connect({path!r}).execute('SELECT COUNT(*) FROM {table} {where}').fetchone()[0])"
        return int(self.kubectl("exec", f"deployment/{deployment}", "--", "python", "-c", code).strip())

    def consumer_metrics(self):
        return self.kubectl("exec", "deployment/activity-consumer", "--", "python", "-c",
                            "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/metrics').read().decode())")

    def duplicate_deliveries(self):
        match = re.search(r'cogniflow_event_consumer_deliveries_total\{result="duplicate"\} ([0-9.]+)', self.consumer_metrics())
        return int(float(match[1])) if match else 0

    def events(self, backend):
        return [
            {"specversion": "1.0", "id": str(uuid4()), "source": "urn:cogniflow:preprocessing-api",
             "type": "org.cogniflow.inference.activity.v1", "time": datetime.now(UTC).isoformat(),
             "datacontenttype": "application/json", "data": {
                 "schema_version": "1.0", "correlation_id": str(uuid4()),
                 "outcome": "success" if i < 2 else "failure", "http_status": 200 if i < 2 else 503,
                 "inference_backend": backend, "latency_ms": 10,
                 "failure_category": "none" if i < 2 else "backend_unavailable"}}
            for i in range(4)
        ]

    def deploy(self):
        args = self.args
        supplied = yaml.safe_load(args.kubeconfig.read_text())
        owned = yaml.safe_load(subprocess.check_output(["kind", "get", "kubeconfig", "--name", args.cluster], text=True))
        validate_target(args.cluster, supplied, owned)
        existing = self.kubectl("get", "namespace", NAMESPACE, "--ignore-not-found", "-o", "name")
        if existing.strip():
            raise ValueError("test namespace already exists; use a fresh disposable cluster")
        self.apply([{"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": NAMESPACE}}])
        self.apply(disposable_manifests(Path("deploy/knative"), args.consumer_image, args.anomaly_image))
        manifest = json.loads(args.package_manifest.read_text())
        if manifest.get("approval_status") != "engineering_fixture":
            raise ValueError("this local runner accepts only the existing unapproved engineering fixture")
        env = {"APP_ENV": "development", "ENABLE_TRACING": "false", "MODEL_FEATURE_SCHEMA_VERSION": "1.0"}
        for target, source in {"MODEL_NAME": "model_name", "MODEL_VERSION": "model_version",
                               "MODEL_SHA256": "packaged_model_sha256", "MODEL_ARTIFACT_SHA256": "registered_artifact_sha256",
                               "MODEL_DATASET_SHA256": "dataset_sha256"}.items():
            env[target] = manifest[source]
        model = manifest["model_name"]
        api_env = {**env, "INFERENCE_MODE": "kserve", "ALLOW_SYNTHETIC_ENGINEERING_MODEL": "true",
                   "KSERVE_ALLOWED_ORIGIN": f"http://kserve.{NAMESPACE}.svc.cluster.local",
                   "KSERVE_PREDICT_URL": f"http://kserve.{NAMESPACE}.svc.cluster.local/v1/models/{model}:predict",
                   "KSERVE_METADATA_URL": f"http://kserve.{NAMESPACE}.svc.cluster.local/v1/models/{model}/metadata",
                   "KSERVE_TIMEOUT_SECONDS": "2"}
        secret = {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "integration-api-key"},
                  "stringData": {"api-key": self.key}}
        documents = [secret]
        for name, image, port, variables, command, ready in (
            ("api", args.api_image, 8000, api_env, None, "/ready"),
            ("kserve", args.kserve_image, 8080, env,
             ["python", "scripts/serve_engineering_model.py", "--allow-synthetic-engineering", "--model_name", model,
              "--http_port", "8080", "--grpc_port", "8081"], f"/v1/models/{model}"),
        ):
            container = {"name": name, "image": image, "imagePullPolicy": "Never",
                         "env": [{"name": k, "value": v} for k, v in variables.items()],
                         "ports": [{"containerPort": port, "name": "http"}],
                         "resources": {"requests": {"cpu": "100m", "memory": "192Mi"},
                                       "limits": {"cpu": "1000m", "memory": "768Mi"}},
                         "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                             "capabilities": {"drop": ["ALL"]}},
                         "volumeMounts": [{"name": "tmp", "mountPath": "/tmp"}],
                         "readinessProbe": {"httpGet": {"path": ready, "port": "http"}, "periodSeconds": 2},
                         "livenessProbe": {"httpGet": {"path": "/health" if name == "api" else "/", "port": "http"},
                                           "initialDelaySeconds": 30}}
            if command:
                container["command"] = command
            if name == "api":
                container["env"].append({"name": "COGNIFLOW_API_KEY", "valueFrom": {
                    "secretKeyRef": {"name": "integration-api-key", "key": "api-key"}}})
            documents.extend([
                {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": name}, "spec": {
                    "replicas": 1, "strategy": {"type": "Recreate"}, "selector": {"matchLabels": {"app": name}},
                    "template": {"metadata": {"labels": {"app": name}}, "spec": {
                        "automountServiceAccountToken": False,
                        "securityContext": {"runAsNonRoot": True, "runAsUser": 65532,
                                            "seccompProfile": {"type": "RuntimeDefault"}},
                        "containers": [container], "volumes": [{"name": "tmp", "emptyDir": {"sizeLimit": "64Mi"}}]}}}},
                {"apiVersion": "v1", "kind": "Service", "metadata": {"name": name},
                 "spec": {"selector": {"app": name}, "ports": [{"port": 80, "targetPort": "http"}]}}
            ])
        self.apply(documents)
        for name in ("activity-consumer", "activity-dead-letter", "anomaly-detector", "anomaly-alert-sink", "kserve", "api"):
            self.wait_deployment(name)
        for kind in ("broker", "trigger"):
            self.kubectl("wait", "--for=condition=Ready", kind, "--all", "--timeout=120s")

    def serving(self):
        model_url = self.forward("deployment/kserve", 8080)
        manifest = json.loads(self.args.package_manifest.read_text())
        with httpx.Client(base_url=model_url, timeout=8, trust_env=False) as model_client:
            self.record("KServe liveness", model_client.get("/").status_code, 200)
            self.record("KServe model readiness", model_client.get(f"/v1/models/{manifest['model_name']}").status_code, 200)
            metadata = model_client.get(f"/v1/models/{manifest['model_name']}/metadata").json()
            self.record("KServe loaded exact package bytes", metadata["packaged_model_sha256"], manifest["packaged_model_sha256"])
            self.record("KServe fixture remains unapproved", metadata["approval_status"], "engineering_fixture")
        url = self.forward("deployment/api", 8000)
        body = {"focus_minutes": 120, "distraction_minutes": 30, "tasks_due": 3, "hours_to_deadline": 24}
        with httpx.Client(base_url=url, timeout=8, trust_env=False) as client:
            for path in ("/health", "/ready"):
                self.record(f"api {path}", client.get(path).status_code, 200)
            self.record("missing authentication", client.post("/predict", json=body).status_code, 401)
            self.record("wrong authentication", client.post("/predict", json=body, headers={"X-API-Key": "invalid"}).status_code, 401)
            headers = {"X-API-Key": self.key}
            prediction = client.post("/predict", json=body, headers=headers)
            self.record("authenticated engineering inference", prediction.status_code, 200)
            self.record("actual inference backend", prediction.json()["inference_source"], "kserve")
            self.record("invalid input", client.post("/predict", json={**body, "extra": 1}, headers=headers).status_code, 422)
            self.kubectl("scale", "deployment/kserve", "--replicas=0")
            self.kubectl("wait", "--for=delete", "pod", "-l", "app=kserve", "--timeout=90s")
            self.record("dependency outage readiness", client.get("/ready").status_code, (503, 504))
            self.record("dependency outage inference", client.post("/predict", json=body, headers=headers).status_code, (503, 504))
            self.record("dependency outage liveness", client.get("/health").status_code, 200)
            self.kubectl("scale", "deployment/kserve", "--replicas=1")
            self.wait_deployment("kserve")
            self.until(lambda: client.get("/ready").status_code == 200)
            self.record("dependency recovery inference", client.post("/predict", json=body, headers=headers).status_code, 200)
        # A production-configured API must reject the same engineering provenance.
        old_uids = {p["metadata"]["uid"] for p in json.loads(self.kubectl("get", "pods", "-l", "app=api", "-o", "json"))["items"]}
        self.kubectl("set", "env", "deployment/api", "APP_ENV=production", "ALLOW_SYNTHETIC_ENGINEERING_MODEL=false")
        def replacement_running():
            pods = json.loads(self.kubectl("get", "pods", "-l", "app=api", "-o", "json"))["items"]
            return len(pods) == 1 and pods[0]["metadata"]["uid"] not in old_uids and pods[0]["status"]["phase"] == "Running"
        self.until(replacement_running)
        def replacement_listening():
            try:
                self.kubectl("exec", "deployment/api", "--", "python", "-c",
                             "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)")
                return True
            except subprocess.CalledProcessError:
                return False
        self.until(replacement_listening)
        url = self.forward("deployment/api", 8000)
        with httpx.Client(base_url=url, timeout=8, trust_env=False) as client:
            self.until(lambda: self._http_available(client))
            self.record("production rejects engineering readiness", client.get("/ready").status_code, 503)
            self.record("production rejects engineering inference", client.post("/predict", json=body, headers={"X-API-Key": self.key}).status_code, 503)
        self.kubectl("set", "env", "deployment/api", "APP_ENV=development", "ALLOW_SYNTHETIC_ENGINEERING_MODEL=true")
        self.wait_deployment("api")

    @staticmethod
    def _http_available(client):
        try:
            return client.get("/health").status_code == 200
        except httpx.HTTPError:
            return False

    def controller_serving(self):
        pod = json.loads(self.kubectl("get", "deployment/kserve", "-o", "json"))["spec"]["template"]["spec"]
        pod["containers"][0]["name"] = "kserve-container"
        self.apply([{"apiVersion": "serving.kserve.io/v1beta1", "kind": "InferenceService",
                     "metadata": {"name": "integration-engineering",
                                  "annotations": {"serving.kserve.io/deploymentMode": "Standard"},
                                  "labels": {"networking.kserve.io/visibility": "cluster-local"}},
                     "spec": {"predictor": {"minReplicas": 1, "maxReplicas": 1,
                                            "automountServiceAccountToken": False,
                                            "securityContext": pod["securityContext"],
                                            "containers": pod["containers"], "volumes": pod["volumes"]}}}])
        self.kubectl("wait", "--for=condition=Ready", "inferenceservice/integration-engineering", "--timeout=120s")
        isvc = json.loads(self.kubectl("get", "inferenceservice/integration-engineering", "-o", "json"))
        ready = next(c["status"] for c in isvc["status"]["conditions"] if c["type"] == "Ready")
        self.record("controller-reconciled InferenceService Ready", ready, "True")
        manifest = json.loads(self.args.package_manifest.read_text())
        origin = f"http://integration-engineering-predictor.{NAMESPACE}.svc.cluster.local"
        model = manifest["model_name"]
        self.kubectl("set", "env", "deployment/api", f"KSERVE_ALLOWED_ORIGIN={origin}",
                     f"KSERVE_PREDICT_URL={origin}/v1/models/{model}:predict",
                     f"KSERVE_METADATA_URL={origin}/v1/models/{model}/metadata")
        self.wait_deployment("api")
        url = self.forward("deployment/api", 8000)
        body = {"focus_minutes": 120, "distraction_minutes": 30, "tasks_due": 3, "hours_to_deadline": 24}
        with httpx.Client(base_url=url, timeout=8, trust_env=False) as client:
            self.record("InferenceService API readiness", client.get("/ready").status_code, 200)
            self.record("InferenceService missing authentication", client.post("/predict", json=body).status_code, 401)
            result = client.post("/predict", json=body, headers={"X-API-Key": self.key})
            self.record("authenticated API to InferenceService", result.status_code, 200)
            self.record("InferenceService response has no fallback", result.json()["is_fallback"], False)

    def eventing(self):
        address = json.loads(self.kubectl("get", "broker", "cogniflow-v1", "-o", "json"))["status"]["address"]["url"]
        ingress_service = urlsplit(address).hostname.split(".")[0]
        origin = self.forward(f"service/{ingress_service}", 80, namespace="knative-eventing")
        def publish(event):
            response = httpx.post(origin + urlsplit(address).path, json=event,
                                  headers={"Content-Type": "application/cloudevents+json", "Host": urlsplit(address).netloc},
                                  timeout=10, trust_env=False)
            self.record(f"broker accepts {event['id']}", response.status_code, 202)
        def consumer_count():
            return self.count("activity-consumer", "/data/events.sqlite3", "events")
        def sink_count():
            return self.count("anomaly-alert-sink", "/data/alerts.sqlite3", "alerts")
        events = self.events("kserve")
        for event in events:
            publish(event)
        self.until(lambda: consumer_count() == 4 and sink_count() == 1)
        publish(events[0])
        self.until(lambda: self.duplicate_deliveries() >= 1)
        self.record("duplicate durable consumer count", consumer_count(), 4)
        self.record("duplicate alert count", sink_count(), 1)
        self.kubectl("rollout", "restart", "deployment/activity-consumer", "deployment/anomaly-detector", "deployment/anomaly-alert-sink")
        for name in ("activity-consumer", "anomaly-detector", "anomaly-alert-sink"):
            self.wait_deployment(name)
        self.record("consumer PVC restart persistence", consumer_count(), 4)
        self.record("alert PVC restart persistence", sink_count(), 1)
        self.kubectl("scale", "deployment/anomaly-alert-sink", "--replicas=0")
        self.kubectl("wait", "--for=delete", "pod", "-l", "app=anomaly-alert-sink", "--timeout=90s")
        for event in self.events("local_model"):
            publish(event)
        self.until(lambda: self.count("anomaly-detector", "/data/anomalies.sqlite3", "outbox", "WHERE published_at IS NULL") == 1)
        self.record("sink outage retains outbox", self.count("anomaly-detector", "/data/anomalies.sqlite3", "outbox", "WHERE published_at IS NULL"), 1)
        self.kubectl("scale", "deployment/anomaly-alert-sink", "--replicas=1")
        self.wait_deployment("anomaly-alert-sink")
        self.until(lambda: sink_count() == 2)
        self.until(lambda: self.count("anomaly-detector", "/data/anomalies.sqlite3", "outbox", "WHERE published_at IS NULL") == 0)
        self.record("outbox recovers without new traffic", sink_count(), 2)
        self.kubectl("set", "env", "deployment/activity-consumer", "CONSUMER_FORCE_FAILURE=true")
        self.wait_deployment("activity-consumer")
        failed = self.events("demo_rule")[0]
        publish(failed)
        self.until(lambda: self.count("activity-dead-letter", "/data/dead-letters.sqlite3", "events") == 1)
        metrics = self.consumer_metrics()
        (self.output / "failed-consumer-metrics.txt").write_text(metrics)
        match = re.search(r'cogniflow_event_consumer_deliveries_total\{result="failed"\} ([0-9.]+)', metrics)
        self.record("initial delivery plus three retries", int(float(match[1])) if match else 0, 4)
        self.record("failed event not acknowledged to store", consumer_count(), 8)
        self.kubectl("set", "env", "deployment/activity-consumer", "CONSUMER_FORCE_FAILURE=false")
        self.wait_deployment("activity-consumer")
        publish(failed)
        self.until(lambda: consumer_count() == 9)
        self.record("dead-letter event replay after recovery", consumer_count(), 9)
        duplicates = self.duplicate_deliveries()
        publish(failed)
        self.until(lambda: self.duplicate_deliveries() > duplicates)
        self.record("replayed event is deduplicated", consumer_count(), 9)

    def capture(self):
        for resource in ("deployments", "pods", "pvc", "broker", "trigger", "inferenceservice"):
            try:
                (self.output / f"{resource}.json").write_text(self.kubectl("get", resource, "-o", "json"))
            except subprocess.SubprocessError:
                pass
        for name, database in (("activity-consumer", "events"), ("activity-dead-letter", "dead-letters"),
                               ("anomaly-detector", "anomalies"), ("anomaly-alert-sink", "alerts")):
            try:
                code = (f"import sqlite3,sys; source=sqlite3.connect('file:/data/{database}.sqlite3?mode=ro',uri=True); "
                        "snapshot=sqlite3.connect(':memory:'); source.backup(snapshot); sys.stdout.buffer.write(snapshot.serialize())")
                result = subprocess.run([*self.base, "-n", NAMESPACE, "exec", f"deployment/{name}", "--", "python", "-c", code],
                                        check=True, capture_output=True, timeout=20)
                (self.output / f"{database}.sqlite3").write_bytes(result.stdout)
            except subprocess.SubprocessError:
                pass
        for process, log in self.forwards:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            log.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("--cluster", required=True)
    parser.add_argument("--kubeconfig", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--package-manifest", type=Path, required=True)
    for component in ("api", "kserve", "consumer", "anomaly"):
        parser.add_argument(f"--{component}-image", type=digest_image, required=True)
    acceptance = Acceptance(parser.parse_args())
    try:
        acceptance.deploy()
        acceptance.serving()
        acceptance.controller_serving()
        acceptance.eventing()
    finally:
        acceptance.capture()


if __name__ == "__main__":
    main()
