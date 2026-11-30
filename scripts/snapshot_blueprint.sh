#!/usr/bin/env bash
# Snapshot model_deployment/, model_training/, model_training_small/ and docs/ (the architecture documentation)
# of the blueprint repository at a fixed commit into the B-full overlay.
set -euo pipefail
SRC="${1:?path to mlops_blueprint clone}"; COMMIT="${2:?commit}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$REPO_ROOT/conditions/B-full/overlay/blueprint"
rm -rf "$DEST"; mkdir -p "$DEST"
git -C "$SRC" archive "$COMMIT" model_deployment model_training model_training_small | tar -x -C "$DEST"
# Agent input only: no tests, no local env files, no dataset (the task fixture provides the data).
rm -rf "$DEST/model_deployment/test" "$DEST/model_deployment/.env" \
       "$DEST/model_training/test" "$DEST/model_training/.env" "$DEST/model_training/data" \
       "$DEST/model_training/model" "$DEST/model_training/metrics" "$DEST/model_training/output" \
       "$DEST/model_training/infra/.env" \
       "$DEST/model_training_small/data" "$DEST/model_training_small/.venv"
mkdir -p "$DEST/docs"
git -C "$SRC" archive "$COMMIT" docs | tar -x --strip-components=1 -C "$DEST/docs"
echo "$COMMIT" > "$DEST/BLUEPRINT_COMMIT"
echo "snapshot of $COMMIT (code and docs) written to $DEST"
