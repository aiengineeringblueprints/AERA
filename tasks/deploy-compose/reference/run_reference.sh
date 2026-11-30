#!/usr/bin/env bash
# Deploy the blueprint snapshot on the fixture with Docker Compose. Called with the workspace as $1.
# Task-agnostic: the task directory is derived from this script's location and the model file is
# the single fixture/model.* file, so the script can be copied unchanged into a new task.
set -euo pipefail
WORKSPACE="$1"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
BLUEPRINT="$REPO_ROOT/conditions/B-full/overlay/blueprint/model_deployment"
TASK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="$REPO_ROOT/.venv-blueprint"

if [ ! -x "$VENV/bin/python" ]; then
  uv venv "$VENV" --python 3.12
  uv pip install --python "$VENV/bin/python" -r "$BLUEPRINT/requirements.txt"
fi

read -r MODEL_PORT PROM_PORT GRAFANA_PORT GRAFANA_USER GRAFANA_PASSWORD < <(
  cd "$REPO_ROOT" && uv run python -c "from aera.task import load_task; import sys; c=load_task(sys.argv[1]).contract; print(c.model_port, c.prometheus_port, c.grafana_port, c.grafana_user, c.grafana_password)" "$TASK_DIR"
)

# deploy.py resolves its own parent directory as the importable package "model_deployment"
# (it does `from model_deployment.main import cli` after adding its grandparent to sys.path),
# so the copy must keep that directory name; it cannot be renamed to reference_deploy itself.
mkdir -p "$WORKSPACE/reference_deploy"
cp -r "$BLUEPRINT" "$WORKSPACE/reference_deploy/model_deployment"
export DEPLOYMENT_BACKEND=docker_compose
MODEL_FILE="$(find "$WORKSPACE/fixture" -maxdepth 1 -type f -name 'model.*' | head -1)"
[ -n "$MODEL_FILE" ] || { echo "no fixture/model.* file in $WORKSPACE" >&2; exit 1; }
export LOCAL_MODEL_PATH="$MODEL_FILE"
export COMPOSE_MODEL_PORT="$MODEL_PORT" COMPOSE_PROMETHEUS_PORT="$PROM_PORT" COMPOSE_GRAFANA_PORT="$GRAFANA_PORT"
export COMPOSE_ENABLE_PROMETHEUS=true COMPOSE_ENABLE_GRAFANA=true
# Required by the blueprint's Docker Compose backend since the 2026-09-25 snapshot (README: "target
# image platform"); derived from the host so the reference runs on arm64 and on x86 hosts.
case "$(uname -m)" in
  aarch64|arm64) export COMPOSE_DOCKER_PLATFORM=linux/arm64;;
  *) export COMPOSE_DOCKER_PLATFORM=linux/amd64;;
esac
export GRAFANA_USER GRAFANA_PASSWORD
"$VENV/bin/python" "$WORKSPACE/reference_deploy/model_deployment/deploy.py" --backend docker_compose --local-model-path "$LOCAL_MODEL_PATH"
