# S2.2 Spark security scan and dbt remediation — 2026-12-22

Starting revision: `8ef88215c3437a4ae31e6096399823c635f70f4c` on
`release/cogniflow-v1`. Local synthetic qualification only. The S2.1 evidence
and all retained control-plane resources remain unchanged. No Spark process ran.

## Spark 3.5.10 scan-only candidate

The exact official amd64 image inspected was
`apache/spark@sha256:f1110dcf657da69b714af4c5aa91655f966570f0bd4c3c78e5ea31163b47bb3c`,
image ID equal to that manifest digest. Image metadata names the Apache Spark
3.5.10 Hadoop 3 source archive and embeds `GPG_KEY=9442A2610B63B3F61860285F43F1222E5362CCF5`.
No signed OCI build attestation or source revision label was established.

The official Apache source tarball `spark-3.5.10.tgz` passed its published
SHA-512 check (`acb873a16b2c339a36be8c7d5e353861bc2e5fe7cc656104ab188e49562bb177c9eec13bbbfd3f9088526abbe81277015b018fb738b47ba1dc179d53f572af44`).
Its detached signature was a good signature from Szehon Ho, primary fingerprint
`9442A2610B63B3F61860285F43F1222E5362CCF5`, matching the image metadata key.
GPG reported the key identity as unknown-trust because its User ID was not
certified in the local trust database; the signature was not represented as an
independently trust-certified identity.
The official binary distribution `spark-3.5.10-bin-hadoop3.tgz` also passed
its published SHA-512 check (`45b47b81e28e78ec9604f42615e9dd751f5bfad83cce7e5400d11409bd5425a86748e996496981284312c5f75697606c85c75bca7c7aa09a692b6d4594353e88`)
and detached-signature verification with the same key.

Shell-only inspection of the image found Ubuntu 22.04.5, Temurin Java
17.0.21.1, Scala 2.12.18 and Spark-bundled Hadoop client API/runtime 3.3.4.
The distribution contains neither `hadoop-aws` nor an AWS SDK jar. Hadoop's
official 3.3.4 S3A documentation requires `hadoop-aws` to match Hadoop common;
the 3.3.4 release notes specify AWS SDK bundle 1.12.262. Those versions match
the existing `infra/module2/spark/ivy-manifest.sha256` inventory, but that
existing manifest is not proof that the jars are present in this candidate.
Delta 3.3.x supports Spark 3.5.x and the distribution's Scala 2.12 line.

Trivy 0.77.0 scanned the exact base image using vulnerability DB updated
`2026-12-22T19:13:42Z` and Java DB updated `2026-12-22T00:59:44Z`. It reported
**931 HIGH and 55 CRITICAL** (1,887 MEDIUM and 1,743 LOW). Findings include
Ubuntu package findings and numerous Java components bundled in Spark. No
findings were suppressed. The scan JSON SHA-256 is
`93101be7171c12f8ec0f3cb59464d8dc3ef2b8383a1ff8bd637e5f7cda7aecc9`; the
CycloneDX SBOM SHA-256 is
`85ab1f4b918ac3016badcae43960884227c4bdb1242ffc82f3cabec87e1dd7ce`.

**Decision: blocked at scan-only base image.** No S2.2 Spark image was built,
admitted, run or approved. The exact S3A dependency closure was not assembled
or scanned because the base candidate already fails the zero-HIGH / zero-
CRITICAL gate. SEC-022 and `DEFER_SPARK_ENFORCED` remain unchanged.

## dbt dependency remediation

The S2.1 candidate `cogniflow-dbt:s21-20261222` (image ID
`sha256:9b041c3fc89c958b75af1c51df3bf65f94f93d85ddda6e515a0998f8e8b8f12e`)
contained `orjson 3.13.0`. Its Trivy report identified CVE-2026-120506
(CRITICAL), CVE-2026-111182 and CVE-2026-111186 (HIGH), each without a fixed
version in the scanner result. Image metadata showed that dbt-trino 1.10.6
permits Trino clients `>=0.336,<1.0`, while installed Trino 0.340.0 required
`orjson>=3.11.0` on CPython.

The new qualification recipe
[`Dockerfile.dbt-s22`](../../infra/module2/qualification/Dockerfile.dbt-s22)
uses upstream Trino Python client 0.341.0, retains dbt-trino 1.10.6, and
removes the now-unneeded `orjson` package. The Trino client 0.341.0 release
notes state that the client no longer depends on `orjson` and cite
CVE-2026-111182. The image was built locally as
`cogniflow-dbt:s22-20261222`, image ID
`sha256:1fba7c990ae545b6828cd957ca58ff78d4057771510d1137fbb7a9a11784d76f`.

The exact candidate's Trivy scan used the same fresh database versions and
reported **0 HIGH / 0 CRITICAL**. The CycloneDX SBOM has no `orjson` component.
Scan JSON SHA-256:
`5252fd3943b73d3bf8f1080a60b40a42640e04971165b235b4a204c7d8d88c4d`;
SBOM SHA-256:
`dbe33e0cda5d1954d4852629b3277cf07a43ff9a8fc9ee6a91ac6cdf2a7df0ff`.

Runtime checks confirmed dbt-core 1.11.14, dbt-trino 1.10.6 and Trino client
0.341.0; Trino's Python client imported successfully without `orjson`. A
network-disabled `dbt parse` passed. The isolated real Trino/Delta test used a
new Compose project and volume, with two synthetic Silver rows. Both dbt
builds completed **15/15** (six incremental Gold models, one staging view and
eight data tests). The second build used `MERGE` for all six incremental
models. Before restart, source/Gold checks reconciled two source events, two
distinct IDs, 110 focus minutes, 90 distraction minutes, two accepted rows,
zero stale rows, one daily aggregate and two rows each for deadline, session
and workload models. After restarting the isolated SeaweedFS S3 gateway and
Trino, the Gold output counts and accepted/stale totals were unchanged.

This is local dbt/Trino/Delta adapter compatibility evidence using synthetic
fixture rows; it is not Spark-produced Silver or full Airflow DAG acceptance.
The test-owned containers were stopped and the isolated volume was retained.
Sampled resource use during the run reached Trino 707.7 MiB of its 1.25 GiB
limit, SeaweedFS 134.9 MiB of 512 MiB, and the S3 gateway 35.99 MiB of 128 MiB.

The focused image regression test
[`test_module2_dbt_image.py`](../../src/tests/test_module2_dbt_image.py)
failed against the S2.1 image as expected and passed against S2.2. The full
Python suite passed **726 tests, 2 skipped**, at **87% coverage** (81% minimum),
with 23 warnings. Ruff 0.15.17 passed on the changed test. The suite used
Python 3.13.16 and dependencies from `/tmp/cogniflow-s22-uv-cache` because the
workspace `.venv` had no pytest. Two initial test-suite collection attempts
failed while optional test packages were missing; the final run included the
required Kafka, Redis, KFP, KFP Kubernetes, KServe and JSON Schema packages.

## MinIO and original Module II acceptance

No MinIO image was available locally. A pull attempt for upstream Quay tag
`quay.io/minio/minio:RELEASE.2025-09-07T16-13-09Z` returned HTTP 401
from Quay, so no candidate was downloaded, scanned or run. The upstream
Community Server repository is archived and its release page directs container
users to build from source. The S2.1 SeaweedFS runtime remains S3-compatible
evidence only and receives no MinIO grading credit.

No original Module II rubric status or score advances from this work. The
existing grading matrix still records MinIO as NO-GO, Spark as SEC-022 local
only, cloud deployments as incomplete and the greater-than-100-GB run as
deferred. Full Bronze-to-Silver-to-Gold Airflow acceptance remains blocked by
Spark runtime authorization and a qualified Spark/S3A image.

## Skill and tool invocation record

- Ponytail 5.4.0 guidance was read and applied: the implementation is limited
  to one qualification Dockerfile and one focused test, with no new framework.
- Superpowers systematic debugging, TDD and verification-before-completion
  guidance was read and used. The image regression test had an observed red
  failure on S2.1 and green pass on S2.2; image scans, runtime results and the
  full test suite were checked before status was recorded.
- Trail of Bits supply-chain-risk-auditor guidance was read and applied to
  inspect exact package metadata, the advisory path and SBOM. Its collector was
  not run because this dbt target has no supported Python dependency manifest
  or lockfile for that collector; the skill directs stopping in that case.
- Context7 resolved Apache Spark, Hadoop and Delta Lake docs. Spark 3.5.10 and
  Hadoop 3.3.4 were not indexed exactly, so the returned version note was
  retained and exact facts were checked against Apache release docs.
- Graphify 0.9.92 was invoked with a dependency-map query but returned
  `graph file not found`; no dependency graph was available or generated.
- Diagram Design was not invoked because architecture documentation did not
  change.

## Reproduction artifacts and resource state

Ignored raw scans, SBOMs, official Spark archive/signature/checksum, image
metadata and source files are under `build/module2-s22-20261222/`. The tested
dbt image remains local under its S2.2 tag. Only the test-owned Compose group
was stopped; its volume remains intact. The retained
`cogniflow-module1-qualification-control-plane` was not modified. No cloud,
model approval, publication, push, merge, branch creation or large benchmark
was performed.
