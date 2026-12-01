# Module II Spark/Delta GCP gate — 2026-11-30

**NO-GO: `DEFER_SPARK_ENFORCED` remains active.** This is a bounded source and exact-artifact security result. No Spark process, GCP resource, image build or image publication occurred. The isolated branch starts from remote `main` `848ebd33c7606fd95b5ad58ac888bdc6c60837fa`; draft PR #67 had not merged and was left unchanged. The dirty primary checkout, retained Docker control plane and frozen KFP work were preserved.

## Exact current security evidence

Trivy 0.76.2 used vulnerability DB updated `2026-12-01 01:08 UTC` and Java DB updated `2026-12-01 01:00 UTC`. No suppressions or exceptions were applied. The 20-file retained G1C evidence manifest, including the Apache-signed 3.5.10 archive and six Ivy JARs, passed `sha256sum -c` before re-scanning.

| Artifact | Fresh HIGH / CRITICAL | Scan coverage and limit |
| --- | --- | --- |
| Local configured `cogniflow-spark:3.5.5-delta-3.3.2`, ID `sha256:9f18d58fc659e838087f928517761d01c1129378353627bbef7d6e4199298d8e` | **153 / 5** | Full exact image: Ubuntu OS, Java archives and Python packages; JSON SHA-256 `ecea1e6b6c7f59dec929fb5370cc5935eb51bc2ef94b077cfd3cd361ca62771f`. |
| Apache-signed Spark 3.5.10 Scala 2.12/Hadoop 3 extracted distribution | **106 / 6** | Java and Python distribution files only; not a final image or OS scan. JSON SHA-256 `597f9bb4eeb2750d2b564bdc1dbfcb49df47ce482c057257d1d963aabef082ab`. |
| Six locked Delta 3.3.2/Hadoop AWS 3.3.4/S3A Ivy JARs | **21 / 1** | Separate Java closure, overlapping with distribution inventory; do not add counts as a final-image total. JSON SHA-256 `9c0f42057ff7e71f799bb9166b3ba4742fab4dc266d376aa5379101d25ccd36b`. |

The first `trivy fs` scan of the extracted distribution found **zero packages**, so it was rejected as invalid coverage; the recorded 106/6 result is the corrected `trivy rootfs` scan of its 257-JAR distribution. The exact 3.5.10 archive and Ivy identities are in the retained G1C report in the unpublished primary checkout. [Apache Spark 3.5.10](https://spark.apache.org/releases/spark-release-3-5-10.html) is official, and [Delta's matrix](https://docs.delta.io/releases/) lists Delta 3.3.x with Spark 3.5.x, but that version pairing does not close the vulnerabilities or prove a final image.

## Minimum source correction and verification

`jobs/bronze_to_silver.py` now accepts an explicit Kubernetes mode. It rejects a non-`k8s://` master, non-HTTPS object endpoint, missing CA file or missing environment credentials before creating Spark. It uses the AWS environment credential provider for S3A instead of placing object keys in SparkConf, and fixes one executor, one core and 1 GiB executor memory in that mode. Boto3 uses the configured CA and environment credentials. The existing local mode retains `local[1]`, HTTP MinIO and its prior key configuration; transformation schema, Delta merge, feature calculations and deterministic accounting are unchanged. No Spark/Delta image, Dockerfile, Ivy manifest or Helm enablement changed.

Eight focused source-only configuration tests passed, including local behavior, cloud settings, secret non-disclosure in SparkConf and six invalid-input cases. Together with existing runner/deferral checks, **18 focused tests passed**. Ruff, Python compilation, strict Spark Helm lint and `git diff --check` passed. Enabling the Spark chart still fails with `DEFER_SPARK_ENFORCED`. These tests use AST-extracted functions and a fake builder; they are **not Spark runtime evidence**.

## Remaining deployment blockers

1. Obtain an upstream/vendor-supported, converged Spark/Delta/Hadoop AWS/S3A dependency graph with zero HIGH/CRITICAL findings, then build and freshly scan the complete final linux/amd64 image plus external runtime artifacts. Do not patch arbitrary JARs or reuse the failing 3.5.5 image.
2. Qualify the Java S3A truststore and HTTPS hostname validation, and inject least-privilege AWS environment credentials and CA material into **both** driver and executor through protected Kubernetes Secrets/pod templates. The source gate alone does not configure JVM trust.
3. Provide bounded driver/executor Pod resources and storage, then independently run the existing transformation and compare Bronze, Silver, Delta history and byte accounting against the deterministic oracle. The driver-resident behavioral-event list and >100 GB capacity are unverified.
4. Only after security and runtime evidence pass may the owner separately review lifting `DEFER_SPARK_ENFORCED` and enabling the Helm workload. No GKE deployment is authorized here.
