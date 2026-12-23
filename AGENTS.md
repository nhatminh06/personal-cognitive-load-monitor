# CogniFlow maintenance

Preserve unpublished commits, DVC data, unique qualification evidence and unrelated changes.
Never mutate the retained `cogniflow-local` or `cogniflow-module1-qualification` clusters.
Cloud, registry publication, remote Git writes and model approval require explicit authorization.

Canonical paths:

- Module II: `src/cogniflow_data`, `jobs`, `dags`, `analytics`, `infra/module2`.
- Training: `pipelines/cogniflow_training_pipeline.py`, `src/cogniflow_data/kfp_tasks.py`.
- Qualified training build: `deploy/c23/kfp-component`; headless KFP: `infra/kfp-local`.
- Serving/eventing: `src/cogniflow_kserve`, `src/preprocessing_api`, `src/cogniflow_eventing`, `src/cogniflow_anomaly`.
- GKE: `infra/terraform/gke`, `deploy/gke`, `helm/cognitive-load-monitor`.
- Tests: `src/tests`; evidence index: `docs/evidence.md`.

Run `make test`, `.venv/bin/ruff check src scripts jobs dags pipelines`, Helm lint,
Compose config validation and backend-free Terraform validation for relevant changes.
Keep source and compiled KFP YAML synchronized. Distinguish static, unit, container,
Kubernetes and cloud results; never promote historical evidence to a fresh pass.
SEC-022 permits only its recorded isolated local Spark scope, never GKE.

## Engineering skill invocation

- Use Ponytail for implementation and review tasks; keep changes scoped and avoid new dependencies unless required.
- Use Graphify only for architecture or relationship questions when a graph is already available, or when an explicit graph build is requested. Do not build or refresh repository-wide graphs during routine maintenance.
- Use Superpowers skills selectively: debugging for unclear failures, TDD when requested or when behavior needs a regression check, and verification before reporting completion. Do not use planning or delegation skills for routine bounded edits.
- Use Context7 only when current upstream library documentation is needed; do not send private source or secrets.
- Use Trail of Bits security skills for targeted threat modeling or security-sensitive changes, not as a default repository audit.
- Use Diagram Design only when a shareable, polished diagram is requested; use Mermaid for small engineering diagrams.
- Before adding external skills/plugins, verify the canonical upstream, license, version or commit, required permissions, and whether an equivalent installation already exists. Keep installation workspace-local where possible.

## Permanent Git workspace

- The only permanent project working directory is `/home/pnmynh/Documents/personal-cognitive-load-monitor`.
- Use `main` as the primary development branch after protected integration. Use normal Git branches for temporary development.
- Do not create additional worktrees, clones or duplicate project checkouts without explicit permission.
- Keep generated files in designated ignored directories; never add credentials, generated artifacts or large datasets to recovery commits.
- Remove recovery copies only after their commits, archives and checksums have been verified.
