#!/usr/bin/env bash
# Experiment runner end to end with the fake harness: two cells, aggregate, stats, dashboard, summary.
set -euo pipefail
cd "$(dirname "$0")/../.."
# Tests the pipeline logic itself, with a fake agent that starts nothing: no sandbox VM needed.
export AERA_SANDBOX=host
plan="$(scripts/experiment.sh experiments/smoke-fake.yaml --dry-run)"
grep -q "2 runs" <<< "$plan"
scripts/experiment.sh experiments/smoke-fake.yaml --skip-bench
for f in experiment.yaml experiment.log results.csv cells.csv tests.csv report.md dashboard.html summary.txt figures/cost_vs_success.png; do
  [ -e "results/smoke-fake/$f" ] || { echo "missing results/smoke-fake/$f" >&2; exit 1; }
done
grep -q "A-baseline" results/smoke-fake/summary.txt && grep -q "B-full" results/smoke-fake/summary.txt
echo "experiment fake test ok"
