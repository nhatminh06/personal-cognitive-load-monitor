# S2.1 streaming image qualification — 2026-12-22

Source baseline `62c604d09d35af586546f3112188eb2568114d53`. Local synthetic rehearsal scope. The existing preflight allowlist is the executable admission inventory. Candidate builds retain their historical parents and use distinct tags. The exact parent IDs below were checked with Docker inspect before each build. The upstream Redis 7.4 and Kafka 4.4 manifests still resolved to the prior bases. The Flink Java 17 upstream variant was inspected; the patch layer retains the existing Java 17 runtime and application JAR.

| Component | Exact parent ID | Candidate and approved local image ID | Previous HIGH/CRITICAL | New HIGH/CRITICAL |
|---|---|---|---:|---:|
| Flink 1.20.5 | `898f7feec66449a52e2a37fd83c5d845a64acb91d9f92f1bb5e197e5039a5d68` | `cogniflow-flink:s21-20261222` / `bc8d0cd393751084d439a74c7c271e38fbde13114e6c5dc1b9b8009c1f0595c7` | 3/0 | 0/0 |
| Redis 7.4.12 | `4c65d98a9a99945f15148c205f807eb74eabc3ac31822d37c6edea623c1245d8` | `cogniflow-redis:s21-20261222` / `301f882cecf327067e27bcb0057198772b91c9cdcb6d37d6971deebee5bea097` | 11/0 | 0/0 |
| Kafka 4.4.0 | `158594103c0e9a9986fd599043af25ed2a4a9a50f5925d4234a5b8dba6eb06a0` | `cogniflow-kafka:s21-20261222` / `aca2f35d81fce1c73284b398e25e277743a20d01f43448330ecae3ed7c99fceb` | 15/0 | 0/0 |

All IDs are SHA-256. The original scan identified CVE-2026-136270 in Jammy libc6, libc-bin and locales (2.35-0ubuntu3.18 to 2.35-0ubuntu3.19). Redis and Kafka shared CVE-2026-124747, CVE-2026-140044 and CVE-2026-38754 in BusyBox, busybox-binsh and ssl_client. Redis moved from 1.37.0-r20 to r24 and Kafka from r31 to r35. OpenSSL CVE-2026-107494 and Kafka CVE-2026-124709 were addressed with libcrypto3/libssl3 3.5.10-r0 (Redis previously 3.5.9-r2, Kafka 3.5.9-r0); Kafka also upgraded openssl itself. These are inherited OS dependencies, not application library changes. Layer identities and individual fixed versions remain in the prior raw scans. Explicit package versions preserve the existing OS release and application versions.

Trivy 0.77.0 vulnerability DB updated 2026-12-22T19:13:42Z, Java DB updated 2026-12-22T00:59:44Z. Exact scan IDs agree with Docker inspect. Raw Trivy JSON, CycloneDX SBOMs, image metadata, build logs and runtime captures are retained in `build/module2-s21-20261222/`. No signed build attestation was established. Version CLI checks succeeded in temporary network-disabled containers, with expected hostname resolution warnings. The targeted regression suite passed 20 tests, including rejection of candidate ID drift.

## Runtime evidence

Unique Compose project `cogniflow-rehearsal-s21-20261222`, loopback-only published ports, no Spark. The initial submission rejected zero allowed lateness. The retry used 10-second windows and slide, 2-second out-of-order budget, 1-second allowed lateness, 12 bounded restart attempts. The job ran seven tasks. Rolling fixture: 22 input records including three duplicates, one malformed and one late input, 10 unique events in the oracle window, 800 focus and 410 distraction minutes, stale Redis write rejected, HTTP 200. Fixture wall time 11.314 seconds (1.94 input records per elapsed second including fixture waits, not a load benchmark). Behavioral fixture passed in 7.262 seconds, including exact feature oracle, duplicate Redis preservation and older-event DLQ. The offset for the rolling consumer advanced to 22/22. Behavioral offsets progressed with one outstanding record at final sample. TaskManager restart recovery took four seconds to observe seven running tasks and two restored checkpoints; final counters were 11 completed, 1 failed, 3 restored. Redis restart preserved the exact rolling feature. Fresh behavioral fixture after recovery passed in 8.776 seconds. Individual event latency was not instrumented, and the fixture durations include intentional waits. Exactly-once delivery is unproven.

| Service | Sampled max CPU | Sampled max RAM (MiB) | Observed cgroup peak bytes |
|---|---:|---:|---:|
| Kafka | 102.76% | 503.8 | 714424320 |
| Flink JobManager | 4.71% | 510.9 | 702144512 |
| Flink TaskManager | 11.61% | 596.2 | 725184512 |
| Redis | 3.69% | 17.3 | 21127168 |

Post-restart cgroup counters reported zero max/OOM/kill events. Kafka allocated disk 704 KiB and Redis 16 KiB. The test services were stopped, retaining their isolated volumes and logs. This is bounded local runtime acceptance; production and Kubernetes remain outstanding. SEC-022, DEFER_SPARK_ENFORCED, DEFER_KFP and the genuine MinIO grading requirement remain in force.

## Spark replacement investigation

The retained Spark 3.5.5/Java 11/Scala 2.12/Delta 3.3.2 image still fails (154 HIGH, 5 CRITICAL) and its ID differs from SEC-022. Official registry manifest inspection identified Spark 3.5.10 with Java 17, Scala 2.12 and Python 3 at `apache/spark@sha256:f1110dcf657da69b714af4c5aa91655f966570f0bd4c3c78e5ea31163b47bb3c`. This is the lowest-risk new candidate for the existing Delta 3.3.x contract, subject to a new full-image and S3A closure scan, exact Hadoop version verification, and runner/TLS qualification. Spark 4.1.3 Java 17/Scala 2.13 manifest `sha256:9b0a6c2c860f5e7d18dd5270286fef32a09c7f5a7e2b0dbe5642de8a3a02ab3e` requires a Delta 4.x compatibility migration. The earlier Spark 4.2.1/Delta 4.4/Hadoop 3.5 candidate failed both OS and Java security scans; registry manifest `sha256:c0e6770a7c500d3f1090c9b9f4e26cb5914aec987a94cd44cae1eb1f65b0fa51` was inspected again without running it. A registry manifest establishes identity, not security. The public Delta [compatibility matrix](https://docs.delta.io/releases/) supports the 3.5/3.3 and 4.1/4.3 lines; the [Hadoop S3A documentation](https://hadoop.apache.org/docs/stable/hadoop-aws/tools/hadoop-aws/) requires matching Hadoop common and AWS module versions. No Spark replacement has been admitted or executed.

## Reproduction and evidence integrity

Before building a patch layer, compare `docker image inspect <parent-tag> --format '{{.Id}}'` with its full SHA-256 above. Build with `docker build --pull=false -f infra/module2/qualification/Dockerfile.<component>-s21 -t <new-candidate-tag> infra/module2/qualification`. A new build requires its own exact-image scan and approval inventory entry. The existing qualification tags must be retained.

| Component | Scan JSON SHA-256 | CycloneDX SHA-256 |
|---|---|---|
| flink | `6fe1c4f9f622eadff8291ce1192188a3f73603847577c90ef9992550750f6d32` | `55ac952df92a8b2df1c4e7b19ea0dc606d690d2b8c18c4700b594f071e44849d` |
| kafka | `ff1552685252a715d6740d70e76230c6ca76ef278700537d93b4b3b65f6917cb` | `743b18a828c6616f0fa50fc36682f19a1d12d4a413dc860ca19f12c9d7a54a03` |
| redis | `49eb448432465cb38a38437bfb6fd298f506cdb9ac241e1cca9d3c9603eea89e` | `debf7553360bd722df3166f4f6ec661f4505414d27da063bb5648d6562bdda86` |

The Makefile-equivalent full Python command ran in the preexisting cached Python 3.11 validation environment with loopback access: 723 passed, 2 skipped, 5 warnings, 87.00% coverage (81% required). The subsequent query-group regression red/green cycle passed; the combined rehearsal and independent analytics suite then passed 24 tests. Ruff and Compose config validation passed.

## Independent storage, analytics and orchestration candidate inventory

The same Trivy databases and zero-HIGH/CRITICAL gate were applied. The new query group selects `lake` plus `query`, which includes Trino and excludes dbt and Spark. Airflow has a separate `orchestration-dev` group for cold-start acceptance. All candidate recipes are retained in `infra/module2/qualification/`. The original historical image tags and build recipes were preserved.

| Component/version | New source/dependency | Exact candidate image ID | Before → after HIGH/CRITICAL | Local status |
|---|---|---|---|---|
| trino | Trino 484, launcher 321, Go 1.27.5 | `sha256:a2a3151903663b9ac0a8e4079984562a52e87a2dd7df3ec4085126a5946d9b49` | 5/0 → 0/0 | Security + version check passed; local rehearsal admission |
| seaweedfs | SeaweedFS 4.50, Go 1.26.12, x/net 0.64.0, Alpine 3.24 packages | `sha256:6b131a5c6c7634c3dc0e0e92ed8412d54c5c84975209afdbb4ecb36003df46ec` | 18/0 → 0/0 | Security + version check passed; local rehearsal admission |
| minio-init | boto3 1.43.0, BusyBox/OpenSSL/Kerberos/SQLite | `sha256:7c089cb4b8be37f9d0bb8711eac7bb872215864feea7f2d6814a66fc0286eea2` | 19/0 → 0/0 | Security + version check passed; local rehearsal admission |
| dbt | dbt-core 1.11.14, dbt-trino 1.10.6, BusyBox/OpenSSL/Kerberos/SQLite | `sha256:9b041c3fc89c958b75af1c51df3bf65f94f93d85ddda6e515a0998f8e8b8f12e` | 21/1 → 2/1 | BLOCKED |
| airflow | Airflow 3.4.0, BusyBox/OpenSSL/Kerberos/SQLite | `sha256:eb67e9a9658614c409415e4e5aec42c9af586357870a1aac7ca80faa81cda624` | 19/0 → 0/0 | Security + version check passed; local rehearsal admission |

All Alpine patch layers upgraded BusyBox, busybox-binsh and ssl_client to 1.37.0-r35; OpenSSL libraries to 3.5.10-r0; Kerberos to 1.22.5-r0; SQLite to 3.54.1-r1. The initial 1.22.4-r0 pin failed dependency selection because the repository offers 1.22.5-r0. dbt still has CVE-2026-120506 (CRITICAL), CVE-2026-111182 and CVE-2026-111186 (HIGH) in orjson 3.13.0, with no scanner-reported fixed version. The candidate is excluded from the allowlist. SeaweedFS provides S3-compatible storage only; MinIO course credit remains unresolved.

| Component | Scan JSON SHA-256 | CycloneDX SHA-256 |
|---|---|---|
| trino | `9614c6d2186cc0d16d510942c95184c6bbf3b886ed511797e81c37c10d0ee36b` | `95e48bf12294c533d33ced112d1d426468d6ff86ae09d82b9561a1d39c730860` |
| seaweedfs | `e2b5b23a4d66f06502b491c3e217bf5b00a7dc9000d1ced0456fceab78596f64` | `23b96c23a326cae7532767adc74a4d3b1d697df684fed05727916297d632ed7a` |
| minio-init | `34769ebbf85972007e1eceea625e959cfba23885968a4df7dcfa2669d38ae76b` | `406614d025340489f368e57321443c5965d8ea177125c75d5cf729fb3a60d314` |
| dbt | `775406067ec562fac9f66926768eed57159671a1c4df74b18485d914f6c3e193` | `925765d6f3eb20e0e496fbdeaf71326bc60e87fb6e4f896bcd7d7a9080a1caf5` |
| airflow | `3deac5e6e18ee57f1912b7e9093194943ab501ac2fe61d6efc72861dd2ce5b39` | `3d901ab20610babd95caa593e04163fe53507b478560cb9f5e426bf4e898b76c` |

Exact local parents checked before Alpine patch builds:
- minio-init: `sha256:7054ff6d153b37d23d62501c408d8c360cf9223fb3809a1533f8c492f3955b0e`
- dbt: `sha256:b6694cc0936e388906a20073a15224e29ea47f28c44526181c0d5e21d1adf019`
- airflow: `sha256:57126c3aa4cd0c62eafe4b65fc73d708346f8c06f2e0468ddc83fbc8c635178d`

SeaweedFS and Trino candidates were rebuilt from the tracked source recipes copied into the qualification directory, using pinned upstream Go image digests and the existing SeaweedFS revision / launcher checksum.

## Storage and Delta runtime

The query group used a separate task-owned Compose project and fresh credentials. SeaweedFS S3 accepted and returned the synthetic object before and after a service restart with identical SHA-256. Trino 484 started and answered SELECT 1. The first CREATE TABLE failed because the file metastore required its table directory under the configured metastore prefix. With schema `s21verified` at that prefix, CREATE TABLE, INSERT (3 rows), and MERGE (3 rows) passed. SQL reconciliation returned `3,3,135` for row count, distinct IDs, and summed focus minutes before and after restarting the store, gateway and Trino. This directly exercises Delta transaction writes and reads through Trino. Spark-generated Silver and dbt-generated Gold are still blocked. The query services were stopped and the test volumes retained.

## Airflow runtime

Airflow 3.4.0 migrated its database and locally parsed all six existing DAG tasks. The first task listing used the removed `--tree` option. The corrected CLI run executed `verify_silver` against actual Trino Delta data and completed in success state. A separate SQL check returned three rows and 135 focus minutes. The full DAG test made three attempts at `check_source` and ended failed after 39.571 seconds because the deferred Spark hostname did not resolve. Downstream tasks remained unrunnable. The Airflow database check passed after restart. The history command rejected `--dag-id`, so a read-only SQLite query against a temporary copy from the stopped test container confirmed that the failed manual run persisted. Full Bronze-to-Gold execution remains gated by Spark and dbt.

## Timed streaming replay

A separate qualified project passed the behavioral smoke test with 3 initial records published in 0.630 seconds (4.76 records per second). The matching Kafka and Redis feature was observed 4.269 seconds after publication began, including consumer subscription and polling. This is a tiny fixture timing. The project was stopped.
