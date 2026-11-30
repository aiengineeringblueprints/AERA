#!/usr/bin/env bash
# tests/framework/test_experiment_auth_pause.sh: a run that fails to authenticate (expired subscription session)
# pauses the batch instead of stopping it. The run moves out of runs/ (exclusion rule 3), the batch
# waits for the login flag, then repeats the same run; no STOP, and only the repeated run is analysed.
set -euo pipefail
cd "$(dirname "$0")/../.."
# Tests the pipeline logic itself, with a fake agent that starts nothing: no sandbox VM needed.
export AERA_SANDBOX=host
# AERA_TEST_TASK selects the task the pipeline is exercised with (default: the example).
TASK="${AERA_TEST_TASK:-deploy-compose}"
tmp="$(mktemp -d)"
spec="experiments/auth-pause-test.yaml"
cleanup() { rm -rf "$tmp" "$spec" results/auth-pause-test; }
trap cleanup EXIT
cat > "$spec" <<YAML
name: auth-pause-test
task: $TASK
harness: fake
models: [fake]
conditions: [A-baseline]
runs_per_cell: 1
results_dir: results/auth-pause-test
YAML
touch "$tmp/fail-once"
export AERA_FAKE_AUTH_FAIL="$tmp/fail-once" AERA_LOGIN_FLAG="$tmp/login-done" AERA_ABORTED_DIR="$tmp/aborted"
export AERA_LOGIN_POLL=1 AERA_LOGIN_CHECK=true
# The operator's /login_done: set the flag once the batch has paused.
( until grep -qs "^PAUSE:" results/auth-pause-test/experiment.log; do sleep 0.2; done; touch "$AERA_LOGIN_FLAG" ) &
log="$(timeout 600 scripts/experiment.sh "$spec" --skip-bench 2>&1)" || { echo "$log" | tail -20; echo "experiment failed"; exit 1; }
grep -q "^PAUSE: run 1 failed to authenticate" <<< "$log" || { echo "expected a PAUSE"; exit 1; }
grep -q "^RESUME: login works again" <<< "$log" || { echo "expected a RESUME"; exit 1; }
if grep -q "^STOP:" <<< "$log"; then echo "an auth failure must not stop the batch"; exit 1; fi
[ "$(find "$tmp/aborted" -mindepth 1 -maxdepth 1 -type d | wc -l)" -eq 1 ] || { echo "expected one aborted run"; exit 1; }
grep -q "Failed to authenticate" "$tmp"/aborted/*/result.json || { echo "aborted run is not the failed one"; exit 1; }
rows="$(($(wc -l < results/auth-pause-test/results.csv) - 1))"
[ "$rows" -eq 1 ] || { echo "expected exactly the repeated run in results.csv, got $rows"; exit 1; }
echo "experiment auth-pause test ok"
