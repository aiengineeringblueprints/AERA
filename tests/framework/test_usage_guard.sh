#!/usr/bin/env bash
# usage_guard: continue below the threshold, sleep through a full five-hour window, stop at a
# full seven-day window. Uses stub transcripts and a recording sleep; nothing waits for real.
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/usage_guard.sh
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
export AERA_SLEEP="record_sleep"
record_sleep() { echo "$1" > "$tmp/slept"; }
now="$(date +%s)"

run_with() {  # <dir> <five_hour> <seven_day> <five_reset_offset_s>
  mkdir -p "$1"
  printf '{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","unifiedWindows":{"five_hour":{"utilization":%s,"resetsAt":%s},"seven_day":{"utilization":%s,"resetsAt":%s}}}}\n' \
    "$2" "$((now + $4))" "$3" "$((now + 86400))" > "$1/transcript.jsonl"
}

run_with "$tmp/low" 0.5 0.2 3600
usage_guard "$tmp/low" "$tmp/log"
[ "$USAGE_ACTION" = run ] && [ ! -e "$tmp/slept" ] || { echo "low usage must not pause" >&2; exit 1; }

run_with "$tmp/full5h" 0.9 0.2 600
usage_guard "$tmp/full5h" "$tmp/log"
slept="$(cat "$tmp/slept")"
[ "$USAGE_ACTION" = wait ] && [ "$slept" -ge 700 ] && [ "$slept" -le 730 ] \
  || { echo "full five-hour window must sleep until reset + 120 s, slept ${slept}" >&2; exit 1; }
grep -q "^PAUSE: five_hour utilization 0.90 >= 0.80" "$tmp/log" && grep -q "^RESUME:" "$tmp/log"

run_with "$tmp/full7d" 0.1 0.95 600
if usage_guard "$tmp/full7d" "$tmp/log"; then echo "full seven-day window must stop" >&2; exit 1; fi
grep -q "^STOP: seven_day utilization 0.95" "$tmp/log"

usage_guard "$tmp/absent" "$tmp/log" && [ "$USAGE_ACTION" = run ]
AERA_PAUSE_AT=0.95 usage_guard "$tmp/full5h" "$tmp/log2" && [ "$USAGE_ACTION" = run ]
echo "usage guard test ok"
