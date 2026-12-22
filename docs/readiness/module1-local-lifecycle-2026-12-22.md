# Minimal local ML lifecycle and serving evidence — 2026-12-22

This is a separately labeled, local synthetic workflow independent of Spark,
Airflow, KFP, cloud storage and model approval. It is not full Module II
acceptance. Inputs came from the existing deterministic 180-row synthetic
fixture and carry `synthetic_proxy` lineage.

## Data, training and MLflow registration

The existing fixture, preparation and training scripts were run twice under
separate SQLite MLflow stores and explicit artifact roots under the ignored
`build/module1-local-lifecycle-isolated-20261222/` directory. Each child
process was restricted to two CPUs, 2 GiB address space, 60 CPU seconds and
512 MiB maximum file size. Both runs registered one numeric model version and
left it tagged `candidate`; no approval or promotion occurred.

| Measurement | Run 1 | Run 2 |
| --- | ---: | ---: |
| Fixture ingestion | 0.115 s | 0.108 s |
| Validation and feature preparation | 1.035 s | 1.003 s |
| Training, MLflow tracking, registration and artifact integrity | 3.692 s | 3.701 s |
| Total workflow | 4.872 s | 4.829 s |
| Samples train / validation / test | 108 / 36 / 36 | 108 / 36 / 36 |

Across the six child commands, the maximum RSS of any one process was
366,488 KiB and cumulative user-plus-system CPU time was 10.43 s. The two-run
evidence directory is 2,494,938 bytes. These measurements include Python/MLflow
startup and local SQLite/artifact work; they are not a cloud capacity estimate.

Both runs produced dataset SHA-256
`6679e9edb87451ee968e21c0aef5280226b2cf609554e048ec365378c3aca80f` and
exported joblib SHA-256
`fa56666abc99ff6f682fc833c9ed7ebd64268502bc39b81ff5f499c5ab9d950c`.
MLflow run-to-version identity, artifact URI isolation, registered tree
digest tags and candidate-only status were verified for each run.

The complete registered artifact trees and `.skops` payloads were not
byte-identical across runs: tree hashes were
`6ee14eee78cf901ae848c92c1cf2e8914c788c448e6e028313e4f7acb1f635ac` and
`45ea8427bf4715a565802233cdc4537dd92ff82cc2b1e5995f495179175822db`;
payload hashes were
`9c7c38643a2b992a7b6bfb9a174aabba6e7ee7e6d4e8a71637e1f64ad8aae3a1` and
`e9065c2fe92af6c938d489189c27c6a8efbaa0348231edfd9aa478e0b277931f`.
The exported joblib bytes are reproducible in this fixture; the MLflow
`.skops` container bytes and run-specific artifact metadata are not. This is
not evidence of reproducible registered-artifact bytes. In a read-only ZIP
comparison, the embedded `.npy` member byte multiset matched while the
`schema.json` hashes differed, consistent with serializer object identifiers
changing between runs; the original artifacts were left intact.

## Local serving measurement

The existing FastAPI → KServe loopback path used the explicitly synthetic
engineering fixture. Under two-CPU affinity, 2 GiB address-space and 30
CPU-second limits per process, 10 warmup and 100 measured sequential requests
all succeeded. Observed latency was p50 7.27 ms, p95 9.47 ms and p99 19.05 ms;
throughput was 129.96 requests/s. Sampled combined RSS of the two server PIDs
peaked at 594,198,528 bytes. Raw timings and environment details are in
[the serving benchmark record](module1-serving-benchmark-2026-12-22.md).

This is one local sequential sample, not production, concurrent-load,
Kubernetes or cloud performance.

## Dependency outage recovery

With the same synthetic fixture and two-CPU / 2 GiB / 30 CPU-second limits per
process, an initial FastAPI prediction returned HTTP 200. I stopped the local
KServe process, observed FastAPI return HTTP 503 after 0.52 s, restarted
KServe, and observed a successful HTTP 200 prediction after 1.50 s. This tests
service dependency-outage detection and recovery only; it is not a Kubernetes
deployment rollback measurement.

The raw HTTP timeline is
`build/module1-serving-recovery-20261222/timeline.csv` (SHA-256
`d46f07fa9b003138f6d2e49b8e6e41a6237766542eeff0ea20a37bc98ce32b30`); its
summary JSON SHA-256 is
`3b9b519fab9823f9ecd9dda29a70c0f16e26f5c87174b0e2df9898c3220c6eaa`.

## Local evidence preservation note

The first exploratory training pair used separate SQLite databases but MLflow
3 selected its default artifact directory under the repository’s ignored
`mlruns/` path. Those runs are **not** used as isolated lifecycle evidence.
Their run IDs are `10818c211ce648be99b51380de0f8038` and
`37f7c63c83fe4cd18675d646baa9c135`; artifact records were added under
`mlruns/1/` and model IDs `m-f729d451d1b0407192bdb23aa54ab99c` and
`m-522bd053b6bd4adbaa35ca92daaf6273`. I did not delete or alter any existing
`mlruns/` content. Later runs used explicit isolated artifact roots.

The raw isolated workflow summary is
`build/module1-local-lifecycle-isolated-20261222/summary.json` (SHA-256
`ffbb1cce51676efb6d1ce1bdf94c44307c925061823a7e5dfbea33f6b580ace7`). All
training and serving benchmark files remain local ignored evidence and were
not committed.
