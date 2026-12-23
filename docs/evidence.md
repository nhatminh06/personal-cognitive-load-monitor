# Evidence index

Evidence is scoped by date, revision and environment. Historical local Kubernetes
results are never relabeled as cloud results. Machine-readable assessments remain
under `docs/course-completion/*-evidence/`; schemas, checksums and candidate JSON
packets remain tracked.

| Area | Evidence | Status / limit |
|---|---|---|
| Python regression | 2026-11-19: 696 passed, 2 skipped; 87.00% coverage against an 81% gate; six Flink Java tests passed | Local host |
| Module I | Isolated qualification and final-acceptance records; compatibility and upstream-source JSON; qualification checksum | Preserved course evidence; no new cloud claim |
| Module II batch | 2026-11-19 isolated rehearsal: Kafka/Bronze, two Spark/Delta runs, two dbt builds, six Airflow tasks; 3 Gold rows / 52,363 bytes under the entire Gold storage prefix | PASS locally; prefix bytes are not current-table bytes |
| Module II streaming | Two fresh isolated rehearsals after Kafka topic-init fix: 800 focus, 410 distraction, 10 unique events; three duplicates did not inflate totals; stale Redis writes rejected; authenticated API 200; invalid/late quarantine; five checkpoints observed earlier and checkpoint 3 restored with processing continuing | PASS locally; earlier zero-consumption attempts are historical and zero-valued REST counters remain unexplained |
| KFP | 2026-10-26 positive `cee7540f-9c9e-4078-a9d7-c61c4c4bd9fc`; negative `5143c5ae-9c98-4c4d-9f21-f5647ec63cf9` | Historical isolated kind runtime |
| Knative Eventing | 2026-10-26 event `33fb0ed9-4b13-41f3-9da5-cdc30b444a31`; replay, restart, retry and DLQ recorded | Historical isolated runtime |
| Anomaly detection | 2026-10-26/27 runtime plus current recovery/concurrency regression tests | Exact hardened image not freshly redeployed |
| MLflow GCS image | Local index `sha256:a9741a4d3248444027c0f605114024e2294e25504cde7b5def31c18694f445f5`; runtime `sha256:9d92089f477271463d0753122c58d3cd2a8a7426f18a6e4c58b8d69e0aba8f05`; 0 HIGH/CRITICAL | Local-only; unpublished |
| Deployment runner | Local index `sha256:fea8be5e98ba4defff5f8d23059c9d31103f7014b4e33b42c1aa1dcb0498d44a`; runtime `sha256:3aab5b8fe68d83df3608c6cb1f7b3c1b02798643c068345344a56b8816b2b182`; 0 HIGH/CRITICAL | Local-only; unpublished |
| GKE/GCS | Terraform/Helm/static validation only | NOT RUN; authorization required |
| Module I serving performance/recovery | 2026-12-22 bounded FastAPI → local KServe synthetic loopback: 100/100 succeeded; p50 7.27 ms, p95 9.47 ms, p99 19.05 ms; KServe restart recovered HTTP 200 in 1.50 s after outage surfaced as 503 in 0.52 s | Local engineering fixture only; not approved-model, Kubernetes rollback or cloud evidence |
| Minimal ML lifecycle | Two isolated local synthetic data→training→MLflow candidate registrations; identical dataset/joblib digests, candidate-only versions and verified run/artifact identity | Local workflow only; registered `.skops` bytes differ and full Module II remains blocked |
| Model release reliability | 2026-12-22: 62 candidate approval, packaging, predictor, release identity and rollback tests passed | Local unit tests; no candidate was approved, deployed or promoted |
| API and model-client contracts | 2026-12-22: 94 API and serving-client tests passed | Unit-level auth, validation and backend-failure behavior; no approved-model deployment |

The original weighted rubric is [course-rubric-2026.md](course-rubric-2026.md),
the original engineering checklist is [requirement-matrix.md](requirement-matrix.md),
and required handoff items remain in [submission_checklist.md](submission_checklist.md).
Candidate review packets `synthetic-candidate-20261117.json` and
`c22-candidate.json`, the predeclared C22 evaluation protocol and the model
candidate owner-review record are deliberately retained.

- [S2.1 exact streaming image and local runtime qualification](readiness/module2-s21-streaming-2026-12-22.md).
- [S2.2 Spark scan and dbt remediation qualification](readiness/module2-s22-spark-dbt-qualification-2026-12-22.md).
- [Bounded local synthetic serving benchmark](readiness/module1-serving-benchmark-2026-12-22.md).
- [Minimal local ML lifecycle evidence](readiness/module1-local-lifecycle-2026-12-22.md).
- [Bounded pre-GCP local integration: 44 Kubernetes runtime assertions, exact MLflow candidate boundary and deployment checks](readiness/pre-gcp-local-2026-12-23.md).
- [Exact MLflow candidate owner-review decision packet](readiness/model-review-pending-2026-12-23.json): exact run/model/artifact/dataset bytes; pending owner decision; ineligible until the recorded training revision, independent split evidence and KFP provenance satisfy the existing gate.
- [Committed local API image scan, SBOM, provenance and runtime smoke](readiness/api-image-local-2026-12-23.json): exact local OCI digest; 0 HIGH/CRITICAL under the strict Trivy gate; unpublished and owner authorization pending.
