# Course Module II Airflow

Disabled by default. This chart uses the existing `infra/module2/airflow/Dockerfile` image and mounts the existing six-task DAG from a pre-existing ConfigMap. A single Pod runs the scheduler with LocalExecutor workers, DAG processor and API server. Metadata lives in an external, private PostgreSQL service; logs use a 2 GiB `standard-rwo` PVC. The chart does not create a database, public ingress, API credentials, or a migration Job. Single-Pod scheduling is a course demonstration without HA.

Require a freshly security-qualified linux/amd64 image digest that includes psycopg 3, and a separately initialized PostgreSQL metadata database. The previous local image had no PostgreSQL driver; the course candidate installs psycopg 3.3.6. The existing metadata Secret must provide a protected `AIRFLOW__DATABASE__SQL_ALCHEMY_CONN` using `postgresql+psycopg://` with `sslmode=verify-full&sslrootcert=/run/postgres/ca.crt`, `AIRFLOW__API_AUTH__JWT_SECRET` and `AIRFLOW__CORE__FERNET_KEY`; the metadata CA Secret must provide `ca.crt`; the runtime Secret must provide `JOB_RUNNER_TOKEN`. Never put these values in Git or Helm values. The DAG ConfigMap key is `cogniflow_bronze_to_gold.py` from `dags/cogniflow_bronze_to_gold.py`. Existing Spark and dbt runners and Trino must be reachable only inside the namespace; label those Pods and PostgreSQL with `course.cogniflow/dependency` values `spark`, `dbt`, `trino`, and `postgres`. The DAG's existing HTTP runner calls are private but remain a security gate for production. Confirm `standard-rwo` and the GKE PD CSI driver before enabling.

After separate authorization and prerequisites, supply a private values file with `enabled: true`, `image.repository`, `image.digest`, `existing.metadataSecret`, `existing.metadataCaSecret`, `existing.runtimeSecret`, and `existing.dagConfigMap`. Initialize/migrate Airflow metadata using the same qualified image and protected Secret before Helm installation. Then verify:

```bash
kubectl get storageclass standard-rwo
kubectl -n module2 create configmap course-airflow-dag --from-file=cogniflow_bronze_to_gold.py=dags/cogniflow_bronze_to_gold.py --dry-run=client -o yaml > /private/path/airflow-dag-configmap.yaml
helm template course-airflow deploy/course-gke/airflow -n module2 -f /private/path/airflow-values.yaml > /private/path/airflow-rendered.yaml
helm upgrade --install course-airflow deploy/course-gke/airflow -n module2 -f /private/path/airflow-values.yaml --wait --timeout 10m
kubectl -n module2 rollout status deployment/course-airflow --timeout=10m
kubectl -n module2 exec deployment/course-airflow -c scheduler -- airflow dags list
kubectl -n module2 exec deployment/course-airflow -c scheduler -- airflow dags trigger cogniflow_bronze_to_gold
kubectl -n module2 get pods,pvc,networkpolicy -o wide
```

Capture DAG/run ID, all six task states and output references, scheduler/worker process evidence, metadata DB persistence after a Pod restart, log PVC identity and imageID. A listed DAG is not a completed run. Delete only course-owned workload objects after evidence; retain or delete metadata and logs by explicit owner decision.
