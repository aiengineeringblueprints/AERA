#!/usr/bin/env bash
# tests/framework/test_experiment_launch_fail.sh: a run whose agent never starts (the CLI ends
# before its first turn) is excluded and repeated instead of counting as a failed run. Both runs
# stay in runs/; only the repeated one enters the statistics, the other is counted as excluded.
set -euo pipefail
cd "$(dirname "$0")/../.."
# Tests the pipeline logic itself, with a fake agent that starts nothing: no sandbox VM needed.
export AERA_SANDBOX=host
# AERA_TEST_TASK selects the task the pipeline is exercised with (default: the example).
TASK="${AERA_TEST_TASK:-deploy-compose}"
tmp="$(mktemp -d)"
spec="$tmp/launch-fail-test.yaml"
cleanup() { rm -rf "$tmp" results/launch-fail-test; }
trap cleanup EXIT
cat > "$spec" <<YAML
name: launch-fail-test
task: $TASK
harness: fake
models: [fake]
conditions: [A-baseline]
runs_per_cell: 1
results_dir: results/launch-fail-test
YAML
touch "$tmp/fail-once"
export AERA_FAKE_LAUNCH_FAIL="$tmp/fail-once"
log="$(timeout 900 scripts/experiment.sh "$spec" --skip-bench < /dev/null 2>&1)" || { echo "$log" | tail -20; echo "experiment failed"; exit 1; }
grep -q "^EXCLUDED: run 1, the agent did not start" <<< "$log" || { echo "expected an EXCLUDED line"; exit 1; }
grep -q "^RETRY: run 1 after a failed launch" <<< "$log" || { echo "expected a RETRY"; exit 1; }
if grep -q "^STOP:" <<< "$log"; then echo "one failed launch must not stop the batch"; exit 1; fi
uv run python - results/launch-fail-test <<'PY'
import sys
import pandas as pd
d = sys.argv[1]
runs = pd.read_csv(f"{d}/results.csv")
assert sorted(runs["subtype"]) == ["launch_failed", "success"], list(runs["subtype"])
cell = pd.read_csv(f"{d}/cells.csv").iloc[0]
assert int(cell["n"]) == 1 and int(cell["n_excluded"]) == 1, (cell["n"], cell["n_excluded"])
PY
echo "experiment launch-fail test ok"
