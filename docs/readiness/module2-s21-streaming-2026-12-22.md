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
