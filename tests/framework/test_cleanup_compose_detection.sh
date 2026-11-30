#!/usr/bin/env bash
# Unit test for scripts/cleanup.sh's compose_file_exists helper: verifies it
# detects any of the four conventional compose file names (not just when
# BOTH docker-compose.y*ml and compose.y*ml are present, which was the bug).
# Sources cleanup.sh directly; the file guards its main body so sourcing it
# here only defines compose_file_exists without needing RUN_DIR or Docker.
set -euo pipefail
cd "$(dirname "$0")/../.."

# shellcheck source=../scripts/cleanup.sh
source scripts/cleanup.sh

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

mkdir -p "$tmpdir/with_compose_yaml"
: > "$tmpdir/with_compose_yaml/compose.yaml"
if ! compose_file_exists "$tmpdir/with_compose_yaml"; then
  echo "FAIL: compose_file_exists did not detect compose.yaml alone" >&2
  exit 1
fi
echo "ok: detects compose.yaml alone"

mkdir -p "$tmpdir/with_docker_compose_yml"
: > "$tmpdir/with_docker_compose_yml/docker-compose.yml"
if ! compose_file_exists "$tmpdir/with_docker_compose_yml"; then
  echo "FAIL: compose_file_exists did not detect docker-compose.yml alone" >&2
  exit 1
fi
echo "ok: detects docker-compose.yml alone"

mkdir -p "$tmpdir/without_compose"
if compose_file_exists "$tmpdir/without_compose"; then
  echo "FAIL: compose_file_exists false positive on directory with no compose file" >&2
  exit 1
fi
echo "ok: no false positive on empty directory"

# Executing cleanup.sh without COMPOSE_PROJECT_NAME must abort before any docker
# call: without the project name it cannot tell the run's resources from a
# foreign stack. The dummy run dir has no before.json, so if the guard did not
# fire the script would reach Docker and then fail for a different reason.
mkdir -p "$tmpdir/dummy_run"
set +e
output="$(env -u COMPOSE_PROJECT_NAME bash scripts/cleanup.sh "$tmpdir/dummy_run" 2>&1)"
status=$?
set -e
if [ "$status" -eq 0 ]; then
  echo "FAIL: cleanup.sh exited 0 without COMPOSE_PROJECT_NAME" >&2
  exit 1
fi
case "$output" in
  *"cleanup requires COMPOSE_PROJECT_NAME"*) ;;
  *) echo "FAIL: missing guard message, got: $output" >&2; exit 1;;
esac
if [ -e "$tmpdir/dummy_run/cleanup.log" ]; then
  echo "FAIL: cleanup.sh started working before checking COMPOSE_PROJECT_NAME" >&2
  exit 1
fi
echo "ok: refuses to run without COMPOSE_PROJECT_NAME"

echo "compose detection test ok"
