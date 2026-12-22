# Module II S2.4 runtime candidate findings — 2026-12-22

## Spark replacement gate

No Spark candidate passed the configured HIGH/CRITICAL gate. Spark execution
remains deferred and SEC-022 was not changed.

| Candidate | Runtime and compatibility | Image size | Trivy HIGH / CRITICAL | Result |
| --- | --- | ---: | ---: | --- |
| `cogniflow-spark:3.5.10-java17` | Apache Spark 3.5.10, Scala 2.12.18, Java 17, Hadoop client 3.3.4; S3A and AWS SDK bundle absent | 1.86 GB | 931 / 55 | Blocked |
| `apache/spark:3.5.5-scala2.12-java17-python3-ubuntu` | Apache Spark 3.5.5, Scala 2.12, Java 17 | 1.87 GB | 934 / 55 | Blocked |
| `cogniflow-spark:3.5.5-delta-3.3.2` | Spark 3.5.5, Scala 2.12, Java 11, Ubuntu 20.04 | 1.62 GB | 154 / 5 | Blocked: Java 11 and the base OS are unsuitable for a supported runtime |

The Spark 3.5.10 scan and SBOM from S2.2 remain indexed by the S2.2
qualification record. Fresh S2.4 scans of the two local 3.5.5 candidates are
under `build/module2-s24-20261222/`. No Spark job or cluster was started.

## Genuine MinIO source candidates

The source repository is `github.com/minio/minio`. It was archived on
2026-04-25. The selected source-only release is
[`RELEASE.2025-10-15T17-29-55Z`](https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z), whose upstream tag resolves to
[`9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a`](https://github.com/minio/minio/commit/9e49d5e7a648f00e26f2246f4dc28e6b07f8c84a). The tagged `go.mod` selects Go
1.24.8. The tagged [license](https://github.com/minio/minio/blob/RELEASE.2025-10-15T17-29-55Z/LICENSE)
is AGPL-3.0. The local build follows the upstream module install instructions
and relies on Go module checksum verification; no third-party MinIO image was
used.

Both images were built from the same source revision with a pinned linux/amd64
Go builder and a 6 GiB / 6 CPU Docker build cap. The first uses a pinned Alpine
runtime; the smaller second image uses `scratch`:

| Local candidate | Image digest | Runtime image size | Trivy HIGH / CRITICAL | SBOM SHA-256 | Scan JSON SHA-256 |
| --- | --- | ---: | ---: | --- | --- |
| `cogniflow-minio:s24-source-20261222` | `sha256:f5f538fbfbe546d68db1c2bc96e9dd331c4b325ed395b3ef964d50b448efad29` | 234,524,603 bytes | 88 / 7 | `44629c6144b6c4599fd02ad05612e47a0de2145cc645468797beacb52bbf4a86` | `4833b048c24be8dd136aeb527affae4e15a4f0779c07d528093cf4b5a3724c71` |
| `cogniflow-minio:s24-source-scratch-20261222` | `sha256:7368c8a6c119cd37af91e581de5513fe2cfecf9c4d871a959813e999c88b8a9e` | 219,143,561 bytes | 75 / 7 | `d6b5fa103da0c34b77fff3226233f782cb23a7ec3dad0c87044bc08bedbdf225` | `f41b6f3c2429f19faf134d729991a994d97053d8e7b4d29955a328d4bc4e992f` |

The scratch runtime removed all OS package findings; the remaining findings
are in `/usr/local/bin/minio`. Neither candidate qualifies. Their full Trivy
JSON and CycloneDX SBOM files are preserved in the ignored local
`build/module2-s24-20261222/minio/` and `minio-scratch/` directories. Genuine
MinIO API, persistence, restart, checksum and Trino/Delta tests were not run
because both images failed the security gate. Module II MinIO acceptance
remains open. Qualified SeaweedFS images and historical evidence were not
modified.

## Independent S3–S5 checks

The following local tests passed with the locked `dev` and `kserve` extras:

```text
92 passed in 4.87s
```

Coverage included immutable GCS artifact behavior, feature parity and online
feature consistency, local authenticated-serving loopback behavior, MLflow
manifest and image identity checks, Airflow cold-start retry configuration,
event retry/idempotency, anomaly outbox recovery, and bronze persistence.
The serving fixture is explicitly synthetic engineering scope; this is not
model approval or production serving evidence. These checks do not qualify
cloud, Kubernetes, MinIO, or Spark runtime behavior.

MLflow candidate binding now verifies that the exact GCS generation identity
persisted to both the model version and its source run. A regression test first
reproduced the missing run-tag check, and the 92-test rerun passed after the
fix.

## Execution environment

The source build used a 6 GiB memory and 6 CPU cap. At the final host check,
77 GiB disk remained available and the retained Module I qualification
control-plane container used approximately 2.6 GiB of the 15.3 GiB Docker
memory display. The retained container was not modified or stopped.
