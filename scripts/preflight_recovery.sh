# Preflight with one deterministic recovery path; sourced by scripts/experiment.sh.
#
# A run whose preflight fails because the previous run left something behind (a container the agent
# started outside Compose, for example) would fail, and so would every later run of the batch.
# preflight_with_recovery re-runs the cleanup of
# the most recent run, which removes only what is attributable to that run (scripts/cleanup.sh),
# waits, and retries. No other action is taken; every attempt is logged.
#
#   preflight_with_recovery <harness> <task_dir> <model> <log>   # 0 ready, 1 still failing
#
# AERA_RECOVERY_ATTEMPTS (default 2) and AERA_RECOVERY_WAIT (seconds, default 60) set the number of
# recoveries and the pause; AERA_REPO_ROOT, AERA_PREFLIGHT and AERA_CLEANUP override paths for tests.

latest_run_dir() {  # most recently modified run directory under $1/runs
  ls -1td "$1"/runs/*/ 2>/dev/null | head -1 | sed 's:/$::'
}

recover_previous_run() {  # re-run the cleanup of the latest run into its own recovery log
  local root="$1" cleanup="$2" log="$3" attempt="$4" attempts="$5" prev project
  prev="$(latest_run_dir "$root")"
  if [ -z "$prev" ] || [ ! -f "$prev/run_meta.json" ]; then
    echo "RECOVER: preflight failed, no previous run to clean up (attempt $attempt/$attempts)" | tee -a "$log"
    return 0
  fi
  project="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('compose_project', ''))" "$prev/run_meta.json")"
  if [ -z "$project" ]; then
    echo "RECOVER: preflight failed, $(basename "$prev") has no compose_project (attempt $attempt/$attempts)" | tee -a "$log"
    return 0
  fi
  echo "RECOVER: preflight failed, re-running the cleanup of $(basename "$prev") (attempt $attempt/$attempts)" | tee -a "$log"
  COMPOSE_PROJECT_NAME="$project" AERA_CLEANUP_LOG="$prev/cleanup.recovery-$(date +%Y%m%d-%H%M%S).log" \
    "$cleanup" "$prev" >> "$log" 2>&1 || echo "RECOVER: cleanup exited non-zero" | tee -a "$log"
}

preflight_with_recovery() {
  local harness="$1" task_dir="$2" model="$3" log="$4"
  local root="${AERA_REPO_ROOT:-$REPO_ROOT}"
  local preflight="${AERA_PREFLIGHT:-$root/scripts/preflight.sh}" cleanup="${AERA_CLEANUP:-$root/scripts/cleanup.sh}"
  local attempts="${AERA_RECOVERY_ATTEMPTS:-2}" wait_s="${AERA_RECOVERY_WAIT:-60}" attempt=0
  while :; do
    if "$preflight" "$harness" "$task_dir" "$model" 2>&1 | tee -a "$log"; then
      [ "$attempt" -eq 0 ] || echo "RECOVERED: preflight ok after $attempt recovery attempt(s)" | tee -a "$log"
      return 0
    fi
    [ "$attempt" -lt "$attempts" ] || return 1
    attempt=$((attempt + 1))
    recover_previous_run "$root" "$cleanup" "$log" "$attempt" "$attempts"
    sleep "$wait_s"
  done
}
