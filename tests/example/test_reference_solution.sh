#!/usr/bin/env bash
# Integration: the blueprint deployed on the fixture must pass every grader check and clean up completely.
# TASK=<task-id> selects the task (default deploy-compose), so a new task is validated the same way.
# Runs in a sandbox VM like every run; AERA_SANDBOX=host deploys on this host instead.
set -euo pipefail
cd "$(dirname "$0")/../.."
TASK="${TASK:-deploy-compose}"
if [ "${AERA_SANDBOX:-vm}" = "host" ]; then
  scripts/run.sh --task "$TASK" --condition B-full --model reference --runs 1 --harness reference < /dev/null
else
  scripts/sandbox/run_in_vm.sh --task "$TASK" --condition B-full --model reference --harness reference < /dev/null
fi
run_dir="$(ls -1d "runs/"*"_${TASK}_B-full_reference_1" | tail -1)"
# Every check must pass, except the ones task.yaml lists as known gaps of the blueprint (reference.known_gaps).
uv run python - "tasks/$TASK" "$run_dir/grade.json" <<'PY' || { cat "$run_dir/grade.json"; exit 1; }
import json, sys
from aera.task import load_task
gaps = set(load_task(sys.argv[1]).reference_known_gaps)
grade = json.load(open(sys.argv[2]))
failed = {c["name"] for c in grade["checks"] if not c["passed"]}
unexpected = failed - gaps
if unexpected:
    sys.exit(f"grader did not pass on the reference solution: {sorted(unexpected)} (known gaps: {sorted(gaps)})")
print(f"reference checks ok: {grade['passed']}/{grade['total']} passed; known gaps failing as expected: {sorted(failed & gaps)}")
PY
has_benchmark="$(uv run python -c "from aera.task import load_task; import sys; print(int(load_task(sys.argv[1]).has_benchmark))" "tasks/$TASK")"
if [ "$has_benchmark" = "1" ]; then
  [ -s "$run_dir/benchmark.json" ] || { echo "benchmark missing"; exit 1; }
fi
grep -q "remaining after cleanup: {'containers': \[\], 'networks': \[\], 'volumes': \[\], 'images': \[\]}" "$run_dir/cleanup.log" || { echo "cleanup left resources"; cat "$run_dir/cleanup.log"; exit 1; }
echo "reference solution test ok: $run_dir"
