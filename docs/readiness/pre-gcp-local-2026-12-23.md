# Bounded local integration before GCP — 2026-12-23

**PRE_GCP_READY = NO. Local runtime acceptance = PASS.** The remaining release
blockers are listed below; this sprint did not expand the qualification scope.
Applications were built locally from `749db18edd668543874b1e0b68f7feebd62f397e`
on `release/cogniflow-v1`. No model approval, registry publication, billing
activation, cloud provisioning, Spark/MinIO/Kubeflow remediation or PR merge occurred.

## Fresh runtime results

The separately owned `cogniflow-pre-gcp-20261223` kind cluster ran Kubernetes
1.35.8, Knative Eventing 1.23.0, the standalone KServe 0.21.0 controller and
cert-manager 1.21.2. Optional KServe node agents and LLM controllers were excluded.
Every Kubernetes command selected its private kubeconfig and exact context.
Neither retained cluster was a mutation target.

[The functional runner](../../scripts/local_integration_acceptance.py) passed
**44 runtime assertions**. [Checks](pre-gcp-local-2026-12-23/checks.json),
[summary](pre-gcp-local-2026-12-23/summary.json),
[image identities](pre-gcp-local-2026-12-23/images.json) and
[raw evidence checksums](pre-gcp-local-2026-12-23/raw-sha256.json) are retained.
Raw logs, rendered installation manifests and online SQLite backups remain under
the ignored `build/pre-gcp-20261223/` directory. Failed exploratory runs are also
preserved and are not counted as passes.

- FastAPI health/readiness returned 200; missing and incorrect keys returned
  401; invalid inference input returned 422. Authenticated engineering inference
  returned 200 through the actual KServe ModelServer. Its loaded package SHA-256
  matched the supplied manifest; its status remained `engineering_fixture`.
- Removing the model dependency produced 503 for readiness and inference while
  liveness stayed 200; restoring it recovered inference to 200. An earlier
  attempt produced a valid 504 timeout, also retained in the failed-run evidence.
  The runner accepts only 503/504 during an outage, never successful fallback.
- Production API configuration rejected the engineering fixture with 503 for
  readiness and inference. No candidate or fixture was approved.
- A real Standard-mode `InferenceService` reconciled to Ready. FastAPI then
  reached its controller-created ClusterIP Service: authenticated prediction
  returned 200 without fallback; an unauthenticated request returned 401.
  External ingress creation was disabled. KServe liveness `/` returned 200,
  matching the existing Helm probe; `/v1/health/live` is not this server's route.
- The Broker and both Triggers became Ready. Structured CloudEvents reached
  consumer and anomaly detector through the Broker, not direct HTTP substitutes.
  A replay left four stored events and one alert. Consumer, detector and sink
  restarts retained their PVC state.
- A sink outage left one durable pending outbox row. Restoring the sink drained
  it without new traffic; its row records six failed publication attempts.
- Forced consumer failure produced exactly four deliveries: the initial attempt
  and three retries. One event reached the durable dead-letter consumer while
  the main store stayed at eight events. Replaying after recovery increased the
  main store to nine; another replay did not increase it.
- Final online database backups contain nine activity events, nine detector
  delivery/log identities, two alerts, zero pending outbox rows and one
  dead-letter event.

This run proves persistent **application logging and outbox state**, not durable
Broker transport. The local Broker used InMemoryChannel. Kindnet does not enforce
NetworkPolicy, so network isolation and authenticated internal Eventing delivery
are not claimed. Positive inference used only the existing explicitly synthetic,
unapproved engineering fixture, not an approved release model.

## One exact MLflow lifecycle and approval boundary

The retained synthetic registry was copied using SQLite backup; the original
database hash stayed unchanged. The exact version and artifact bytes were freshly
verified without retraining:

- Model `cogniflow-isolated-lifecycle-benchmark`, version `1`;
  run `9dd7689f7e494fd4a3fb42e3b845fd58`.
- Registered artifact tree:
  `6ee14eee78cf901ae848c92c1cf2e8914c788c448e6e028313e4f7acb1f635ac`.
- Registered payload:
  `9c7c38643a2b992a7b6bfb9a174aabba6e7ee7e6d4e8a71637e1f64ad8aae3a1`.
- Dataset:
  `6679e9edb87451ee968e21c0aef5280226b2cf609554e048ec365378c3aca80f`.

The real approved-model packaging function rejected this version with
`model version is not explicitly approved`; no output package was created.
[Lifecycle evidence](pre-gcp-local-2026-12-23/lifecycle.json) binds the registry
version, run, source URI, artifact tree, payload and candidate status. This model
is separate from the synthetic serving fixture; their identities are not conflated.

## Deployment checks and limits

Fresh validation: `make test` **739 passed, 1 skipped, 87.00% coverage** against
81%; Ruff over `src scripts jobs dags pipelines`; Helm lint and local rendering;
both MVP and Module II Compose config validation; Terraform format and
backend-free GKE validation. Initial sandbox socket failures are preserved; the
successful regression and Terraform runs used permitted local socket access.
No Terraform plan/apply or cloud API operation ran.

All application containers have CPU and memory requests and limits, recorded in
the summary. The local Helm overlay renders API requests `50m/128Mi` and limits
`250m/256Mi`; production defaults remain API `100m/256Mi` to `500m/512Mi` and
predictor `250m/512Mi` to `1 CPU/1Gi`. GKE Terraform remains bounded to the reviewed
`e2-standard-4` profile. The unchanged GKE overlay correctly fails template
rendering on placeholder image/model identities; lint alone is not release readiness.

The four local OCI index digests, linux/amd64 manifest digests and actual Pod
image identities are recorded separately. Consumer/anomaly source, Dockerfiles
and lockfiles match the prior C7 qualification revision
`1eb7ff174ae3873f8bb2a87f3b96331d07b29e4c`. Its scans are reused only as historical
evidence, not asserted to be fresh scans of the rebuilt digests. Existing C59 and
Module I qualification records remain unchanged.

The reproducible runner requires the recorded controllers, digest-addressed
images loaded into the disposable cluster, and the engineering package manifest:

```bash
PYTHONPATH=src:. .venv/bin/python scripts/local_integration_acceptance.py \
  --execute --cluster cogniflow-pre-gcp-20261223 \
  --kubeconfig build/pre-gcp-20261223/kubeconfig \
  --evidence-dir NEW_EVIDENCE_DIRECTORY \
  --package-manifest build/pre-gcp-20261223/engineering-package.json \
  --api-image API_REFERENCE_FROM_IMAGES_JSON \
  --kserve-image KSERVE_REFERENCE_FROM_IMAGES_JSON \
  --consumer-image CONSUMER_REFERENCE_FROM_IMAGES_JSON \
  --anomaly-image ANOMALY_REFERENCE_FROM_IMAGES_JSON
```

It refuses an existing application namespace, retained cluster names, a different
server/CA behind a context alias, mutable image references and reused evidence
directories. Teardown targets only its separately named cluster:

```bash
kind delete cluster --name cogniflow-pre-gcp-20261223 \
  --kubeconfig build/pre-gcp-20261223/kubeconfig
```

This teardown was executed successfully after evidence capture. The only remaining
kind cluster was `cogniflow-module1-qualification`; its container ID, start time,
restart count and running status were identical immediately before and after
teardown. All four application database backups and the local images were retained.

## Exact remaining blockers

1. The exact MLflow candidate has no explicit owner approval or approved release
   package. Approved-model inference was therefore not run.
2. The four production release images have no published and verified Artifact
   Registry identities or exact release qualification bundle. Local runtime
   identities and historical scans do not satisfy that release boundary.
3. Production Helm/Terraform inputs remain placeholders: project/identity,
   budget and notification/operator-network values, plus the production durable
   Eventing channel configuration. They require owner-supplied values and
   separately authorized publication/cloud actions.

`SEC-022`, `DEFER_SPARK_ENFORCED`, `DEFER_KFP` and model approval requirements
remain intact. Deferred work was not reintroduced as a new qualification phase.

Actual skills/tools: Ponytail for scoped implementation/review; Superpowers
systematic debugging and verification before completion; Context7 for Knative
and KServe installation documentation; the installed Trail of Bits `gh-cli`
skill for hosted GitHub inspection. Graphify and Diagram Design were not needed;
no repository graph build, broad security audit or additional plugin installation ran.
