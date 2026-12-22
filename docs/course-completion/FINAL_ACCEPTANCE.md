# CogniFlow final acceptance ledger

Status vocabulary: `PASS_RUNTIME` target cloud execution; `PASS_LOCAL` bounded local execution; `PASS_SOURCE` source/static gate; `PARTIAL` subset only; `BLOCKED` prerequisite prevents acceptance; `NOT_STARTED` no qualifying run. Historical evidence keeps its original date and scope. The owner-maintained `docs/course-rubric-2026.md` is the rubric map; the original instructor PDF is unavailable for independent transcription review.

| Module | Criterion | Status at C0 | Exact evidence / remaining gate |
| --- | --- | --- | --- |
| M1 | Python/FastAPI | PASS_LOCAL | `docs/module1/rubric-matrix.md`; approved-model cloud request pending |
| M1 | Pytest >80% | PASS_LOCAL | C1 604 pass/2 skip/88.87%; C0 result in `evidence-index.md` |
| M1 | Test→build; manual protected deploy | PASS_SOURCE | Restored workflows on `release/cogniflow-v1`; no live CI/environment review |
| M1 | Helm/cloud Kubernetes | PASS_SOURCE | Chart/GKE Terraform; no cloud run |
| M1 | API HPA | PASS_SOURCE | autoscaling/v2; load-induced 2→N→2 pending |
| M1 | KServe custom runtime | PARTIAL | Local contract; approved exact model/image and GKE Ready pending |
| M1 | Knative scale-to-zero | PASS_LOCAL | `docs/module1/qualification-evidence-review.md` records 2→0→2 on disposable kind; independent reviewer/cloud compatibility pending |
| M1 | Gateway TLS/auth | PARTIAL | Local 401/200; cloud gateway pending |
| M1 | Prometheus/Grafana, Loki, Tempo | PASS_LOCAL | `docs/evidence.md` dated local observations; hosted correlation pending |
| M1 | Evidently, MLflow/DVC | PASS_LOCAL | Local provenance/drift; exact release/GCS pending |
| M1 | Four notebooks; README | PASS_LOCAL | `docs/module1/rubric-matrix.md`; final clean replay pending |
| M2 | MinIO | BLOCKED | Active SeaweedFS; `docs/module2/c81-minio-large-data-readiness.md`; instructor equivalence or qualified MinIO |
| M2 | Trino, Delta | PASS_LOCAL | PR #19 records real query/merge/dbt; cloud scale pending |
| M2 | Spark batch | PARTIAL | Historical local three-event fixture; `DEFER_SPARK_ENFORCED` forbids cloud image |
| M2 | Kafka, Flink | PASS_LOCAL | Historical broker/window/checkpoint evidence; DLQ/cloud pending |
| M2 | Airflow | PASS_LOCAL | `docs/security-audit/module2-independent-airflow-qualification-2026-11-21.md`: six tasks against mocks; full Spark/cloud pending |
| M2 | Four cloud deployments | NOT_STARTED | MinIO/accepted store, Flink, Spark, Airflow separately required |
| M2 | Strictly >100 GB persisted and processed | NOT_STARTED | Generator only; no qualifying run |
| M3 | Kubeflow training | PASS_LOCAL | Historical positive run `cee7540f-9c9e-4078-a9d7-c61c4c4bd9fc`; current `DEFER_KFP` gate remains |
| M3 | Standard-mode KServe | PARTIAL | Source/local contract; no approved GKE Ready |
| M3 | Knative Eventing | PASS_LOCAL | Historical Broker/Trigger delivery; durable production transport pending |
| M3 | Anomaly detection | PASS_LOCAL | C7 isolated app; 40/40 in-process trials are not Knative runtime |
| M3 | GKE | NOT_STARTED | No authorized apply/runtime |
| M3 | GCS-backed MLflow artifacts | NOT_STARTED | IaC only; GCS readback/digest pending |
| Delivery | Integrated demo/video/v1.0.0 | NOT_STARTED | No accepted full-flow recording or release |

Cloud acceptance requires reviewed exact commit, image and model identities, protected environments, current scans, bounded cost window, raw runtime transcripts and owner-approved teardown. Neither SEC-022 Spark nor frozen KFP may be deployed under this C0 branch.
