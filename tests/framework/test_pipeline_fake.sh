#!/usr/bin/env bash
# Pipeline smoke test with the fake harness: no agent, no containers, checks the run directory.
set -euo pipefail
cd "$(dirname "$0")/../.."
# Tests the pipeline logic itself, with a fake agent that starts nothing: no sandbox VM needed.
export AERA_SANDBOX=host
# AERA_TEST_TASK selects the task the pipeline is exercised with (default: the example).
TASK="${AERA_TEST_TASK:-deploy-compose}"
scripts/run.sh --task "$TASK" --condition A-baseline --model fake --runs 1 --harness fake --skip-bench
run_dir="$(ls -1d runs/*_"${TASK}"_A-baseline_fake_1 | tail -1)"
for f in run_meta.json prompt.txt before.json after.json transcript.jsonl result.json launch.json grade.json metrics.json cleanup.log workspace/fixture; do
  [ -e "$run_dir/$f" ] || { echo "missing $f" >&2; exit 1; }
done
grep -q '"success": false' "$run_dir/grade.json"
grep -q '"bash_calls_failed": 1' "$run_dir/metrics.json"
grep -q '"bash_repeats": 1' "$run_dir/metrics.json"
echo "pipeline fake test ok: $run_dir"
