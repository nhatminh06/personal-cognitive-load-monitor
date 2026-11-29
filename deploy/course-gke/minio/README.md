# Module II MinIO course overlay

This Helm chart is **disabled by default**. `helm template` and `helm lint` with default values create no Kubernetes objects. Do not enable it with the archived community MinIO image or the AIStor image in [C8.1](../../../docs/module2/c81-minio-large-data-readiness.md): their exact scans failed the zero HIGH/zero CRITICAL gate, and no AIStor license has been approved. SeaweedFS is not MinIO course credit.

After separate owner authorization, select a supported linux/amd64 AIStor image with a fresh whole-image zero HIGH/zero CRITICAL scan, immutable digest, provenance and approved license. Create three **existing** Secrets outside Git in the `module2` namespace: license key `minio.license`, root credential keys `root_user` and `root_password`, and TLS keys `public.crt` and `private.key`. The certificate must cover `course-minio.module2.svc` (and any client DNS alias). Do not use default credentials. The chart mounts credentials as files with group-readable 0440 permissions for UID/GID 10001; validate that the selected image supports non-root execution and a read-only root filesystem before deployment. The PVC uses GKE's `standard-rwo` balanced Persistent Disk class, is single-writer and 20 GiB by default, and is **not** sized for the >100 GB benchmark. The zonal Terraform profile enables the PD CSI driver; verify `kubectl get storageclass standard-rwo` before enabling this chart.

Use a private values file ignored by Git, then inspect the render before any install:

```bash
helm template course-minio deploy/course-gke/minio -n module2 -f /private/path/course-minio-values.yaml > /private/path/course-minio-rendered.yaml
helm upgrade --install course-minio deploy/course-gke/minio -n module2 --create-namespace -f /private/path/course-minio-values.yaml --wait --timeout 10m
kubectl -n module2 rollout status deployment/course-minio --timeout=10m
kubectl -n module2 get pod,svc,pvc,networkpolicy -o wide
kubectl -n module2 get pod -l app=course-minio -o jsonpath='{.items[0].status.containerStatuses[0].imageID}'
```

Acceptance needs an approved synthetic client Pod in `module2` with label `course.cogniflow/client=minio`, boto3, a trusted CA, and its own least-privilege S3 credentials mounted as files. From that Pod, use HTTPS to write a unique synthetic object, read it back, compare SHA-256, restart the server Pod, and read back the same object and digest. Record Pod UID, imageID, PVC identity, bucket/key, object length, SHA-256, TLS peer identity, HTTP success/failure and timestamps; never record credentials or object body. Verify an unlabeled Pod cannot connect. A healthy Pod or PVC alone is insufficient grading evidence. Delete only course-owned resources after approved evidence capture; retain or explicitly dispose the PVC by owner decision.

`NetworkPolicy` denies egress and permits port 9000 ingress only from matching client Pods in the same namespace. The Service is ClusterIP, with no Ingress, LoadBalancer or public console. Single replica and a `Recreate` strategy avoid simultaneous writers; availability and disk loss are not covered by this course overlay.
