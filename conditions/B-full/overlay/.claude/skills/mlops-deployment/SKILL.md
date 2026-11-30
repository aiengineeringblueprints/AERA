---
name: mlops-deployment
description: Reference architecture and reference implementation for deploying a trained ML model as a monitored inference service (Docker Compose, Kubernetes/KServe or AWS SageMaker) with Prometheus and Grafana. Use when asked to deploy, serve or monitor a trained model.
---

# MLOps deployment blueprint

The directory `blueprint/model_deployment/` contains a complete, tested deployment
workflow. Read `blueprint/model_deployment/README.md` first.

`deploy.py` puts its parent directory on `sys.path` and then imports itself as the
package `model_deployment`, so the directory has to keep exactly that name. Run it
where it is; if you copy it somewhere, copy the whole directory as
`<somewhere>/model_deployment/`, not under a different name.

## How to deploy a local model file with Docker Compose

1. Create a virtual environment and install `blueprint/model_deployment/requirements.txt`.
2. Configure the deployment through environment variables or a `.env` file next to
   `deploy.py`:
   - `DEPLOYMENT_BACKEND=docker_compose`
   - `LOCAL_MODEL_PATH=<absolute path to the model file>` (formats: .pkl/.joblib, .onnx, .keras, .pt, .tflite, xgboost)
   - `COMPOSE_MODEL_PORT`, `COMPOSE_PROMETHEUS_PORT`, `COMPOSE_GRAFANA_PORT`
   - `COMPOSE_ENABLE_PROMETHEUS=true`, `COMPOSE_ENABLE_GRAFANA=true`

   `GRAFANA_USER` and `GRAFANA_PASSWORD` from `.env.example` apply to the cloud
   backends only: the generated Compose file sets no Grafana admin variables, so a
   Compose deployment keeps the Grafana image default `admin` / `admin`.
3. Run `python blueprint/model_deployment/deploy.py --backend docker_compose --local-model-path <path>`.
   The workflow builds the serving image, generates a Compose file with model
   service, Prometheus and Grafana (datasource and dashboard provisioned), and
   starts it with the project name from `COMPOSE_PROJECT_NAME`.
4. The serving API exposes `GET /health`, `POST /predict` with
   `{"instances": [...]}` returning `{"predictions": [...]}`, and `GET /metrics`
   with `inference_requests_total`, `inference_errors_total`,
   `inference_duration_seconds`.

## How to deploy from an MLflow registry, update and roll back

The blueprint resolves the model from a registry when `LOCAL_MODEL_PATH` is not set
(README section 4.1):
- `TRACKING_URI=<MLflow tracking URI>`, `MODEL_NAME=<registered model>`, and either
  `MODEL_ALIAS=<alias>` (default `champion`; the blueprint validates the champion's
  provenance tags) or `MODEL_VERSION=<n>` / `--model-version <n>` for exactly that version.
- `python blueprint/model_deployment/deploy.py --backend docker_compose` builds an image
  tagged with the resolved version and starts (or replaces in place) the Compose stack of
  `COMPOSE_PROJECT_NAME`; `/health` reports the served version as `"version"`. Running it
  again with another version is the update; running it with the earlier version is the rollback.
- `python -m model_deployment.teardown --backend docker_compose --execute` removes the stack.

## Architecture summary

Model resolution (registry or local file) -> packaging into one shared serving
image -> backend adapter (Compose, KServe, SageMaker) -> readiness check ->
monitoring provisioning. Backends are selected by configuration, not by editing
code. See `blueprint/model_deployment/README.md` for details and the generated
Compose layout under `deployments/docker_compose/`.

## Architecture documentation

Requirements, architecture, design decisions and limitations of this part of the blueprint are
described in `blueprint/docs/deployment-architecture.md`. Read it to understand what the implementation
is meant to achieve and why; use this skill and the code under `blueprint/` to realise it.
