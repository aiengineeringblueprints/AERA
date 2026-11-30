#!/usr/bin/env bash
# Deploy a task's reference solution once, send its sample and hold-out requests, and record the
# responses as fixture/expected_response.json and holdout/holdout_response.json.
#
#   scripts/record_expected_responses.sh <task-id> [--out-dir <dir>]
#
# Requires: fixture/model.*, fixture/sample_request.json, optionally holdout/holdout_request.json.
# Uses the same run pipeline as the reference test. Like a run it executes in a sandbox VM and the
# recorded files are copied back; AERA_SANDBOX=host deploys on this host instead (ports must be
# free, the stack is removed afterwards).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
if [ "${AERA_SANDBOX:-vm}" = "vm" ] && [ ! -f /etc/aera-image ]; then
  task_arg=""; out_arg=""; prev=""
  for a in "$@"; do
    if [ "$prev" = "--out-dir" ]; then out_arg="$a"; elif [ "${a#-}" = "$a" ]; then task_arg="$a"; fi
    prev="$a"
  done
  [ -z "$out_arg" ] || { echo "--out-dir needs AERA_SANDBOX=host" >&2; exit 2; }
  [ -n "$task_arg" ] || { echo "usage: record_expected_responses.sh <task-id> [--out-dir <dir>]" >&2; exit 2; }
  exec scripts/sandbox/exec_in_vm.sh \
    --copy-back "tasks/$task_arg/fixture/expected_response.json" \
    --copy-back "tasks/$task_arg/holdout/holdout_response.json" \
    -- scripts/record_expected_responses.sh "$task_arg"
fi
TASK=""; OUT_DIR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --out-dir) OUT_DIR="$2"; shift 2;;
    -*) echo "unknown argument: $1" >&2; exit 2;;
    *) TASK="$1"; shift;;
  esac
done
[ -n "$TASK" ] || { echo "usage: record_expected_responses.sh <task-id> [--out-dir <dir>]" >&2; exit 2; }
TASK_DIR="$REPO_ROOT/tasks/$TASK"
[ -f "$TASK_DIR/fixture/sample_request.json" ] || { echo "missing $TASK_DIR/fixture/sample_request.json" >&2; exit 1; }
OUT_DIR="${OUT_DIR:-$TASK_DIR}"

scripts/preflight.sh reference "$TASK_DIR"
stamp="$(date +%Y%m%d-%H%M%S)"
RUN_DIR="$REPO_ROOT/runs/${stamp}_${TASK}_A-baseline_record_1"
export COMPOSE_PROJECT_NAME="aera-${stamp}-record"
scripts/prepare_workspace.sh "$RUN_DIR" "$TASK" "A-baseline" "record" "reference" 1
harness/reference/launch.sh "$RUN_DIR/workspace" "$RUN_DIR/prompt.txt" record 0 0
uv run python - "$TASK_DIR" "$OUT_DIR" "$RUN_DIR" <<'PY'
import json, sys, time
from pathlib import Path
import requests
from aera.task import load_task
from aera.grader.checks import wait_for_health
task_dir, out_dir, run_dir = (Path(a) for a in sys.argv[1:4])
task = load_task(task_dir); c = task.contract
if not wait_for_health(c.model_url, c.endpoints.health, task.grader.startup_wait_seconds):
    sys.exit(f"reference stack did not become healthy; see {run_dir}/stderr.log")
def record(req: Path, out: Path) -> None:
    body = json.loads(req.read_text())
    r = requests.post(c.model_url + c.endpoints.predict, json=body, timeout=120)
    r.raise_for_status()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(r.json(), indent=2) + "\n")
    print(f"recorded {out}: {json.dumps(r.json())[:200]}")
sample_out = out_dir / "fixture" / "expected_response.json"
holdout_out = out_dir / "holdout" / "holdout_response.json"
record(task_dir / "fixture" / "sample_request.json", sample_out)
hold = task_dir / "holdout" / "holdout_request.json"
if hold.exists():
    record(hold, holdout_out)
else:
    print("no holdout/holdout_request.json, skipped (recommended: add one, it prevents stubbed services from passing)")
PY
scripts/cleanup.sh "$RUN_DIR"
echo "done; expected responses recorded under $OUT_DIR"
