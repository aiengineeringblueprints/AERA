#!/usr/bin/env bash
# Re-evaluate recorded runs with the current grader and analysis code.
#
#   scripts/reevaluate.sh extract <run_dir>...   # metrics.json from transcript and workspace; runs no agent code (seconds per run)
#   scripts/reevaluate.sh analyse <results_dir>  # results.csv, cells/requirements and dashboard of an experiment again,
#                                                # from experiment.yaml and the time window in summary.txt
#
# Grading itself cannot be repeated for the deploy kind: its checks need the run's services, which the
# cleanup removed. Every replaced metrics.json or result file is kept as <name>.before-<stamp>.
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"
STAMP="$(date +%Y%m%d-%H%M%S)"
ACTION="${1:?usage: reevaluate.sh extract <run_dir>... | analyse <results_dir>}"; shift

keep() { [ -f "$1" ] && cp "$1" "$1.before-$STAMP"; return 0; }

extract_run() {
  keep "$1/metrics.json"
  uv run aera-extract --run-dir "$1"
}

analyse() {
  local dir="$1" meta started finished
  meta="$(uv run python - "$dir/experiment.yaml" <<'PY'
import sys, yaml
s = yaml.safe_load(open(sys.argv[1]))
print(s["name"], s["task"], s.get("harness", "claude-code"), int(bool(s.get("include_previous_runs", False))))
PY
)"
  read -r name task harness previous <<< "$meta"
  started="$(sed -n 's/.*(started \([^)]*\)).*/\1/p' "$dir/summary.txt" | head -1)"
  finished="$(sed -n 's/^experiment finished \([^ ]*\) .*/\1/p' "$dir/summary.txt" | head -1)"
  local window=()
  [ "$previous" = "1" ] || window=(--since "$started")
  [ -z "$finished" ] || window+=(--until "$finished")
  for f in results.csv cells.csv requirements.csv dashboard.html; do keep "$dir/$f"; done
  uv run aera-aggregate --runs-dir runs --task "$task" --harness "$harness" "${window[@]}" --out "$dir/results.csv"
  uv run aera-stats --results "$dir/results.csv" --out-dir "$dir" --task-dir "tasks/$task"
  uv run aera-html --runs-dir runs --task "$task" --harness "$harness" "${window[@]}" --out "$dir/dashboard.html" \
    --title "$name (re-evaluated $STAMP)" --task-dir "tasks/$task"
}

case "$ACTION" in
  extract) for run in "$@"; do extract_run "$run"; done ;;
  analyse) analyse "${1:?results dir}" ;;
  *) echo "unknown action: $ACTION" >&2; exit 2 ;;
esac
