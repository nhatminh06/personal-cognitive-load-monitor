# Course Module II Flink

Disabled by default. This chart runs the existing `SessionFeatureJob` image as one JobManager and one TaskManager in a single Pod, each with a 768 MiB Flink process-memory setting under a 1 GiB container limit, with a 20 GiB `standard-rwo` checkpoint PVC. It creates a private ClusterIP REST service and a suspended submit CronJob. This is a single-node course demonstration, not Flink HA. A Pod loss may require manual job resubmission from the latest completed checkpoint; do not claim recovery until runtime evidence shows it. Check the PD CSI driver and `standard-rwo` StorageClass before enabling.

Require a freshly security-qualified linux/amd64 image built from `infra/module2/flink/Dockerfile`, pinned by digest, a private Kafka SSL endpoint, a private Redis TLS endpoint, and pre-existing Secrets. The Kafka Secret must contain `truststore.p12`, `truststore_password`, `keystore.p12`, `keystore_password`; the Redis Secret must contain `ca.crt`, `username`, `password`. Secret volumes use mode 0440 for the image's non-root group. The Kafka and Redis Pods must have labels `course.cogniflow/dependency: kafka` and `course.cogniflow/dependency: redis`; verify that NetworkPolicy and broker/Redis ACLs actually work. The Kafka topics and Redis instance are external prerequisites, not installed by this chart. No public ingress or cloud resources are created by Helm rendering.

After separate cloud and image authorization, supply a private values file with `enabled: true`, `image.repository`, `image.digest`, `kafka.bootstrapServers`, `kafka.tlsSecret`, `redis.host`, `redis.port`, and `redis.tlsSecret`. Do not store secret values in Helm values. Verify prerequisites and evidence:

```bash
kubectl get storageclass standard-rwo
helm template course-flink deploy/course-gke/flink -n module2 -f /private/path/flink-values.yaml > /private/path/flink-rendered.yaml
helm upgrade --install course-flink deploy/course-gke/flink -n module2 -f /private/path/flink-values.yaml --wait --timeout 10m
kubectl -n module2 rollout status deployment/course-flink --timeout=10m
kubectl -n module2 create job course-flink-submit-once --from=cronjob/course-flink-submit
kubectl -n module2 wait --for=condition=complete job/course-flink-submit-once --timeout=5m
kubectl -n module2 exec deployment/course-flink -c jobmanager -- /opt/flink/bin/flink list -r
kubectl -n module2 get pods,pvc,networkpolicy -o wide
```

Capture the Job ID, imageID, a completed checkpoint ID and PVC identity. Publish a deterministic behavioral fixture to the approved Kafka topic and independently compare the Kafka feature output and Redis projection with the fixture oracle. Record event IDs, offsets, watermark, checkpoint completion, duplicate/stale handling and resource peaks. A submit Job completion alone is insufficient. Delete only course-owned Jobs/Deployment after evidence; retain or delete the PVC by an explicit owner decision.
