#!/usr/bin/env bash
# Run N runs of one cell: preflight, prepare, launch, grade, bench, extract, cleanup.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
TASK=""; CONDITION=""; MODEL=""; RUNS=1; HARNESS="claude-code"; SKIP_BENCH=0
while [ $# -gt 0 ]; do
  case "$1" in
    --task) TASK="$2"; shift 2;;
    --condition) CONDITION="$2"; shift 2;;
    --model) MODEL="$2"; shift 2;;
    --runs) RUNS="$2"; shift 2;;
    --harness) HARNESS="$2"; shift 2;;
    --skip-bench) SKIP_BENCH=1; shift;;
    *) echo "unknown argument: $1" >&2; exit 2;;
  esac
done
if [ -z "$TASK" ] || [ -z "$CONDITION" ] || [ -z "$MODEL" ]; then
  echo "usage: run.sh --task ID --condition NAME --model ID [--runs N] [--harness NAME] [--skip-bench]" >&2
  exit 2
fi

TASK_DIR="$REPO_ROOT/tasks/$TASK"
read -r MAX_TURNS TIMEOUT_SECONDS HAS_BENCHMARK < <(uv run python -c "from aera.task import load_task; import sys; t=load_task(sys.argv[1]); print(t.budgets.max_turns, t.budgets.timeout_seconds, int(t.has_benchmark))" "$TASK_DIR")

predict_passed() {
  uv run python -c "import json,sys; g=json.load(open(sys.argv[1])); sys.exit(0 if any(c['name']=='predict' and c['passed'] for c in g['checks']) else 1)" "$1"
}

for i in $(seq 1 "$RUNS"); do
  "$REPO_ROOT/scripts/preflight.sh" "$HARNESS" "$TASK_DIR" "$MODEL"
  stamp="$(date +%Y%m%d-%H%M%S)"
  RUN_DIR="$REPO_ROOT/runs/${stamp}_${TASK}_${CONDITION}_${MODEL//\//-}_${i}"
  export COMPOSE_PROJECT_NAME="aera-${stamp}-${i}"
  "$REPO_ROOT/scripts/prepare_workspace.sh" "$RUN_DIR" "$TASK" "$CONDITION" "$MODEL" "$HARNESS" "$i"
  echo "=== run $i/$RUNS: $RUN_DIR (project $COMPOSE_PROJECT_NAME)"
  "$REPO_ROOT/harness/$HARNESS/launch.sh" "$RUN_DIR/workspace" "$RUN_DIR/prompt.txt" "$MODEL" "$MAX_TURNS" "$TIMEOUT_SECONDS" || true
  uv run aera-grade --task-dir "$TASK_DIR" --run-dir "$RUN_DIR" || true
  # The benchmark belongs to kinds that produce a service (has_benchmark) and needs correct answers.
  if [ "$SKIP_BENCH" -eq 0 ] && [ "$HAS_BENCHMARK" = "1" ] && predict_passed "$RUN_DIR/grade.json"; then
    uv run aera-bench --task-dir "$TASK_DIR" --run-dir "$RUN_DIR" || true
  fi
  ( cd "$RUN_DIR/workspace" && git add -A >/dev/null 2>&1 && git diff --cached --stat > "$RUN_DIR/diff_stat.txt" ) || true
  uv run aera-extract --run-dir "$RUN_DIR" || true
  "$REPO_ROOT/scripts/cleanup.sh" "$RUN_DIR"
  unset COMPOSE_PROJECT_NAME
done
echo "batch done"
