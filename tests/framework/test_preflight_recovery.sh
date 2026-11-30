#!/usr/bin/env bash
# tests/framework/test_preflight_recovery.sh: a failing preflight re-runs the latest run's cleanup (with its
# project, into a separate recovery log) and retries; a preflight that keeps failing gives up.
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/preflight_recovery.sh
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
run="$tmp/runs/20261005-010641_task_A_m_1"
mkdir -p "$run"
echo '{"compose_project": "aera-20261005-010641-1"}' > "$run/run_meta.json"
cat > "$tmp/cleanup" <<'EOF'
#!/usr/bin/env bash
echo "$COMPOSE_PROJECT_NAME $1 ${AERA_CLEANUP_LOG##*/}" >> "$(dirname "$0")/cleanup.calls"
EOF
cat > "$tmp/preflight_second" <<'EOF'
#!/usr/bin/env bash
f="$(dirname "$0")/preflight.count"; n=$(( $(cat "$f" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$f"
[ "$n" -ge 2 ] || { echo "PREFLIGHT FAIL: containers from a previous run still exist: aera-x" >&2; exit 1; }
EOF
printf '#!/usr/bin/env bash\nexit 1\n' > "$tmp/preflight_never"
chmod +x "$tmp/cleanup" "$tmp/preflight_second" "$tmp/preflight_never"
export AERA_REPO_ROOT="$tmp" AERA_CLEANUP="$tmp/cleanup" AERA_RECOVERY_WAIT=0

AERA_PREFLIGHT="$tmp/preflight_second" preflight_with_recovery fake task m "$tmp/log" >/dev/null
[ "$(wc -l < "$tmp/cleanup.calls")" -eq 1 ] || { echo "expected one cleanup"; exit 1; }
grep -q "^aera-20261005-010641-1 $run cleanup.recovery-" "$tmp/cleanup.calls" \
  || { echo "cleanup called with the wrong project, run or log:"; cat "$tmp/cleanup.calls"; exit 1; }
grep -q "^RECOVERED" "$tmp/log" || { echo "recovery not logged"; exit 1; }

rm "$tmp/cleanup.calls"
if AERA_PREFLIGHT="$tmp/preflight_never" AERA_RECOVERY_ATTEMPTS=2 preflight_with_recovery fake task m "$tmp/log" >/dev/null; then
  echo "expected a persistent preflight failure"; exit 1
fi
[ "$(wc -l < "$tmp/cleanup.calls")" -eq 2 ] || { echo "expected two cleanups before giving up"; exit 1; }
echo "preflight recovery test ok"
