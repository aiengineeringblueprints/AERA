#!/usr/bin/env bash
# Run a whole experiment from one YAML file: all cells, interleaved, then aggregate, stats and dashboard.
#
#   scripts/experiment.sh experiments/pilot-iris.yaml [--dry-run] [--skip-bench]
#
# Experiment file keys: name, task, harness, models (list), conditions (list), runs_per_cell,
# interleave (true/false), results_dir (default results/<name>), include_previous_runs (default false:
# only runs started by this invocation are analysed; true also counts older runs of the same task
# and harness, never runs of other tasks). One file names one task and one harness; the full
# reference is in docs/ADAPTING.md.
#
# Every run executes in a disposable sandbox VM (scripts/sandbox/run_in_vm.sh; build the image once
# with scripts/sandbox/build_image.sh). AERA_SANDBOX=host runs on this host instead, with the
# weaker isolation described in docs/ARCHITECTURE.md, section 8.
set -euo pipefail
# The body runs inside main(), called on the last line: bash then parses the whole file
# before executing it, so an edit or a git pull during a run cannot corrupt the running copy.
main() {
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

SPEC=""; DRY_RUN=0; SKIP_BENCH=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift;;
    --skip-bench) SKIP_BENCH="--skip-bench"; shift;;
    -*) echo "unknown argument: $1" >&2; exit 2;;
    *) SPEC="$1"; shift;;
  esac
done
[ -n "$SPEC" ] && [ -f "$SPEC" ] || { echo "usage: experiment.sh <experiment.yaml> [--dry-run] [--skip-bench]" >&2; exit 2; }

# Expand the spec into one "model<TAB>condition<TAB>index" line per run, in execution order.
PLAN="$(uv run python - "$SPEC" <<'PY'
import sys, yaml
spec = yaml.safe_load(open(sys.argv[1]))
required = ("name", "task", "models", "conditions", "runs_per_cell")
missing = [k for k in required if k not in spec]
if missing:
    sys.exit(f"experiment file: missing keys {missing}")
models, conds, n = list(spec["models"]), list(spec["conditions"]), int(spec["runs_per_cell"])
interleave = bool(spec.get("interleave", True))
order = ([(m, c, i) for i in range(1, n + 1) for m in models for c in conds] if interleave
         else [(m, c, i) for m in models for c in conds for i in range(1, n + 1)])
print(f"__META__\t{spec['name']}\t{spec['task']}\t{spec.get('harness', 'claude-code')}\t{spec.get('results_dir', 'results/' + str(spec['name']))}\t{int(bool(spec.get('include_previous_runs', False)))}")
for m, c, i in order:
    print(f"{m}\t{c}\t{i}")
PY
)"
META="$(printf '%s\n' "$PLAN" | head -1)"
NAME="$(printf '%s' "$META" | cut -f2)"; TASK="$(printf '%s' "$META" | cut -f3)"
HARNESS="$(printf '%s' "$META" | cut -f4)"; RESULTS_DIR="$(printf '%s' "$META" | cut -f5)"
INCLUDE_PREVIOUS="$(printf '%s' "$META" | cut -f6)"
RUNS="$(printf '%s\n' "$PLAN" | tail -n +2)"
TOTAL="$(printf '%s\n' "$RUNS" | grep -c . || true)"

echo "experiment $NAME: task $TASK, harness $HARNESS, $TOTAL runs, results in $RESULTS_DIR"
# What the file names must exist, also in a dry run: a typo is found before the first machine boots.
[ -f "tasks/$TASK/task.yaml" ] || { echo "experiment file: no task tasks/$TASK" >&2; exit 2; }
[ -x "harness/$HARNESS/launch.sh" ] || { echo "experiment file: no harness harness/$HARNESS" >&2; exit 2; }
while IFS=$'\t' read -r _ cond _; do
  [ -z "$cond" ] || [ -d "conditions/$cond" ] || { echo "experiment file: no condition conditions/$cond" >&2; exit 2; }
done <<< "$RUNS"
if [ "$DRY_RUN" -eq 0 ]; then
  mkdir -p "$RESULTS_DIR"
  cp "$SPEC" "$RESULTS_DIR/experiment.yaml"
fi
STARTED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
STARTED_COMPACT="$(date -u -d "$STARTED" +%Y%m%d-%H%M%S)"
SINCE_ARGS=(); [ "$INCLUDE_PREVIOUS" = "1" ] || SINCE_ARGS=(--since "$STARTED")

# In VM mode the host-side preflight shrinks to: KVM usable and the golden image unchanged since
# its build. The isolation contract itself is checked inside each VM (scripts/sandbox/check_invariants.sh).
SANDBOX_MODE="${AERA_SANDBOX:-vm}"
case "$SANDBOX_MODE" in vm|host) ;; *) echo "AERA_SANDBOX must be vm or host, not '$SANDBOX_MODE'" >&2; exit 2;; esac
if [ "$SANDBOX_MODE" = "vm" ] && [ "$DRY_RUN" -eq 0 ]; then
  [ -r /dev/kvm ] && [ -w /dev/kvm ] || { echo "PREFLIGHT FAIL: /dev/kvm is not accessible (AERA_SANDBOX=host runs without a VM)" >&2; exit 1; }
  sandbox_root="${AERA_SANDBOX_ROOT:-$HOME/aera-sandbox}"
  golden="${AERA_SANDBOX_IMAGE:-$sandbox_root/golden.qcow2}"
  [ -f "$golden" ] && [ -f "$sandbox_root/golden.sha256" ] \
    || { echo "PREFLIGHT FAIL: no golden image in $sandbox_root; build it with scripts/sandbox/build_image.sh" >&2; exit 1; }
  echo "verifying the golden image ..."
  actual="$(sha256sum "$golden" | cut -d' ' -f1)"
  [ "$actual" = "$(cat "$sandbox_root/golden.sha256")" ] \
    || { echo "PREFLIGHT FAIL: golden image sha $actual differs from the one recorded at its build" >&2; exit 1; }
fi

# Usage windows: after every run the batch pauses while the account's five-hour window is at
# AERA_PAUSE_AT (default 0.8) and stops at a full seven-day window (scripts/usage_guard.sh).
# shellcheck source=scripts/usage_guard.sh
source "$REPO_ROOT/scripts/usage_guard.sh"
# A failing preflight re-runs the previous run's cleanup before the run is skipped (scripts/preflight_recovery.sh).
# shellcheck source=scripts/preflight_recovery.sh
source "$REPO_ROOT/scripts/preflight_recovery.sh"
LOG="$RESULTS_DIR/experiment.log"
SKIPPED="$RESULTS_DIR/skipped.tsv"
[ "$DRY_RUN" -eq 1 ] || rm -f "$SKIPPED"

has_subtype() {
  [ -n "$1" ] && uv run python -c "import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get('subtype') == sys.argv[2] else 1)" "$1/metrics.json" "$2" 2>/dev/null
}
is_rate_limited() { has_subtype "$1" rate_limited; }
# The agent CLI ended before its first turn (unreadable settings, missing binary, a crash at
# start-up): the run measures the setup, not the agent. It stays in runs/ with subtype
# launch_failed, which the analysis excludes and counts per cell.
is_launch_failed() { has_subtype "$1" launch_failed; }

# An expired subscription session fails every subsequent run in one second. The batch pauses
# instead of burning the plan: the failed run moves out of runs/ into AERA_ABORTED_DIR (default
# <results dir>/aborted; it was interrupted by the setup and is excluded), and once the host
# login works again the same run is repeated. The operator re-logs in on the host and touches
# AERA_LOGIN_FLAG (default <results dir>/login-done); without it the login is re-checked every
# 30 polls of AERA_LOGIN_POLL seconds. AERA_LOGIN_CHECK replaces the built-in login probe.
is_auth_failed() {
  [ -n "$1" ] && grep -q "Failed to authenticate" "$1/result.json" 2>/dev/null
}
LOGIN_FLAG="${AERA_LOGIN_FLAG:-$RESULTS_DIR/login-done}"
ABORTED_DIR="${AERA_ABORTED_DIR:-$RESULTS_DIR/aborted}"
LOGIN_POLL="${AERA_LOGIN_POLL:-60}"
login_ok() {
  if [ -n "${AERA_LOGIN_CHECK:-}" ]; then bash -c "$AERA_LOGIN_CHECK"; return; fi
  timeout 60 claude -p "Reply with exactly: OK" --model claude-haiku-4-5-20251001 --max-turns 1 \
    < /dev/null 2>/dev/null | grep -q OK
}
wait_for_login() {
  local run_dir="$1" k="$2" polls=0
  mkdir -p "$ABORTED_DIR" && mv "$run_dir" "$ABORTED_DIR/"
  echo "PAUSE: run $k failed to authenticate (subscription session expired); $(basename "$run_dir") moved to $ABORTED_DIR and excluded; log in on the host, then: touch $LOGIN_FLAG" | tee -a "$LOG"
  rm -f "$LOGIN_FLAG"
  while :; do
    sleep "$LOGIN_POLL"; polls=$((polls + 1))
    if [ -f "$LOGIN_FLAG" ] || [ $((polls % 30)) -eq 0 ]; then
      rm -f "$LOGIN_FLAG"
      login_ok && break
      echo "login check failed, still waiting $(date -Is)" | tee -a "$LOG"
    fi
  done
  echo "RESUME: login works again $(date -Is), repeating run $k" | tee -a "$LOG"
}

k=0; stop=0; skipped_in_row=0; started=0; vm_failures=0
while IFS=$'\t' read -r model cond idx; do
  [ -n "$model" ] || continue
  k=$((k + 1))
  echo "=== [$k/$TOTAL] $model / $cond / run $idx"
  if [ "$DRY_RUN" -eq 1 ]; then continue; fi
  attempt=1
  while [ "$attempt" -le 2 ]; do
    # In VM mode every run starts from the immutable image: nothing to check or recover on the host.
    if [ "$SANDBOX_MODE" != "vm" ] && ! preflight_with_recovery "$HARNESS" "$REPO_ROOT/tasks/$TASK" "$model" "$LOG"; then
      echo "SKIP: run $k ($model / $cond / run $idx), preflight still failing after recovery" | tee -a "$LOG"
      printf '%s\t%s\t%s\t%s\n' "$k" "$model" "$cond" "$idx" >> "$SKIPPED"
      skipped_in_row=$((skipped_in_row + 1))
      # Two skips in a row mean the host needs attention; stop instead of skipping through the plan.
      if [ "$skipped_in_row" -ge 2 ]; then
        echo "STOP: two runs in a row failed preflight after recovery" | tee -a "$LOG"
        stop=1
      fi
      break
    fi
    skipped_in_row=0
    started=$((started + 1))
    # Each run is one run.sh invocation so a failing run never stops the batch.
    # stdin is redirected from /dev/null: the loop reads the plan from stdin, and a harness that
    # reads stdin itself (claude -p does) would otherwise swallow the remaining plan lines.
    if [ "$SANDBOX_MODE" = "vm" ]; then
      if scripts/sandbox/run_in_vm.sh --task "$TASK" --condition "$cond" --model "$model" --harness "$HARNESS" $SKIP_BENCH \
          < /dev/null 2>&1 | tee -a "$LOG"; then
        vm_failures=0
      else
        echo "run $k failed, continuing" | tee -a "$LOG"
        vm_failures=$((vm_failures + 1))
        # Two failed VM runs in a row mean the sandbox or the image needs attention; stop
        # instead of booting one doomed VM per plan line.
        if [ "$vm_failures" -ge 2 ]; then
          echo "STOP: two VM runs in a row failed" | tee -a "$LOG"
          stop=1; break
        fi
      fi
    else
      scripts/run.sh --task "$TASK" --condition "$cond" --model "$model" --runs 1 --harness "$HARNESS" $SKIP_BENCH \
        < /dev/null 2>&1 | tee -a "$LOG" || echo "run $k failed, continuing" | tee -a "$LOG"
    fi
    last_run="$(ls -1td runs/*_"${TASK}"_"${cond}"_"${model//\//-}"_1 2>/dev/null | head -1 || true)"
    # A run that left no directory (lost VM, failed copy-out) must not be judged by an older
    # run's files: only directories of this invocation count.
    if [ -n "$last_run" ] && ! [[ "$(basename "$last_run")" > "$STARTED_COMPACT" ]]; then last_run=""; fi
    # The first run pins the image build for the rest of the experiment (I1): every later VM's
    # /etc/aera-image must hash to the same value.
    if [ "$SANDBOX_MODE" = "vm" ] && [ -z "${AERA_SANDBOX_EXPECT_IMAGE:-}" ] && [ -f "$last_run/sandbox.json" ]; then
      AERA_SANDBOX_EXPECT_IMAGE="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("etc_image_sha256") or "")' "$last_run/sandbox.json")"
      export AERA_SANDBOX_EXPECT_IMAGE
    fi
    if is_auth_failed "$last_run"; then
      wait_for_login "$last_run" "$k"
      continue
    fi
    if is_launch_failed "$last_run"; then
      echo "EXCLUDED: run $k, the agent did not start: $(head -c 300 "$last_run/stderr.log" 2>/dev/null | tr '\n' ' ')" | tee -a "$LOG"
      # Once can be a glitch; twice in a row is the setup, and every further run would fail alike.
      if [ "$attempt" -eq 2 ]; then
        echo "STOP: the agent did not start twice in a row; see $last_run/stderr.log" | tee -a "$LOG"
        stop=1; break
      fi
      echo "RETRY: run $k after a failed launch" | tee -a "$LOG"
      attempt=$((attempt + 1))
      continue
    fi
    usage_guard "$last_run" "$LOG" || { stop=1; break; }
    is_rate_limited "$last_run" || break
    # The run was cut off by the usage limit: it measures the account and is excluded from the
    # statistics. Repeat the cell once after the reset; without a reported reset time (the guard
    # did not wait), or on a second cut-off, stop instead of burning runs that fail in seconds.
    if [ "$attempt" -eq 2 ] || [ "$USAGE_ACTION" != "wait" ]; then
      echo "STOP: run $k hit the subscription usage limit; restart the experiment after the reset" | tee -a "$LOG"
      stop=1; break
    fi
    echo "RETRY: run $k after the usage-limit reset" | tee -a "$LOG"
    attempt=$((attempt + 1))
  done
  [ "$stop" -eq 0 ] || break
done <<< "$RUNS"

if [ "$DRY_RUN" -eq 1 ]; then echo "dry run, nothing executed"; exit 0; fi
# Every run skipped at preflight: there is nothing of this invocation to analyse.
if [ "$started" -eq 0 ]; then echo "no run started (all skipped at preflight), analysis skipped" | tee -a "$LOG"; exit 1; fi

# Keep the latest reference run of this task (grader validation) next to the results.
ref_run="$(ls -1d "runs/"*"_${TASK}_B-full_reference_1" 2>/dev/null | tail -1 || true)"
if [ -n "$ref_run" ] && [ -f "$ref_run/grade.json" ]; then
  mkdir -p "$RESULTS_DIR/reference"
  cp "$ref_run/grade.json" "$ref_run/run_meta.json" "$RESULTS_DIR/reference/"
  [ -f "$ref_run/benchmark.json" ] && cp "$ref_run/benchmark.json" "$RESULTS_DIR/reference/"
  [ -f "$ref_run/cleanup.log" ] && cp "$ref_run/cleanup.log" "$RESULTS_DIR/reference/"
  echo "reference run recorded: $ref_run"
fi

echo "=== analysis"
uv run aera-aggregate --runs-dir runs --task "$TASK" --harness "$HARNESS" "${SINCE_ARGS[@]}" --out "$RESULTS_DIR/results.csv"
uv run aera-stats --results "$RESULTS_DIR/results.csv" --out-dir "$RESULTS_DIR" --task-dir "tasks/$TASK"
uv run aera-html --runs-dir runs --task "$TASK" --harness "$HARNESS" "${SINCE_ARGS[@]}" --out "$RESULTS_DIR/dashboard.html" --title "$NAME" --task-dir "tasks/$TASK"
uv run python - "$RESULTS_DIR" "$STARTED" <<'PY'
import sys, pandas as pd
from datetime import datetime, timezone
d, started = sys.argv[1], sys.argv[2]
cells = pd.read_csv(f"{d}/cells.csv")
lines = [f"experiment finished {datetime.now(timezone.utc).isoformat()} (started {started})", ""]
for _, c in cells.iterrows():
    lines.append(f"{c['model']:>28}  {c['condition']:<12} n={int(c['n'])}  success {c['success_rate']:.0%}"
                 f"  turns {c['median_turns']:.0f}  cost ${c['mean_cost_usd']:.3f}  wall {c['median_wall_clock_seconds']:.0f}s")
open(f"{d}/summary.txt", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
PY
if [ -s "$SKIPPED" ]; then
  echo "skipped at preflight: $(wc -l < "$SKIPPED") run(s), see skipped.tsv" | tee -a "$RESULTS_DIR/summary.txt"
fi
echo "done: $RESULTS_DIR/dashboard.html"
}
main "$@"
