#!/usr/bin/env bash
# Pause or stop an experiment batch on the subscription's usage windows. Sourced by experiment.sh.
#
#   usage_guard <run_dir> <log_file>
#
# Reads the last rate_limit_event of <run_dir>/transcript.jsonl through aera-usage and
# - returns 0 at once when the account is below AERA_PAUSE_AT (default 0.8) or the event is absent,
# - sleeps until the five-hour window has reset (plus a margin) and returns 0,
# - returns 1 when the seven-day window is at the threshold (a reset may be days away).
# Sets USAGE_ACTION to the aera-usage decision (run | wait | stop). AERA_SLEEP (default sleep) is replaceable for tests.

usage_guard() {
  local run_dir="$1" log="$2" line until wait_s
  USAGE_ACTION="run"
  [ -n "$run_dir" ] && [ -d "$run_dir" ] || return 0
  line="$(uv run aera-usage "$run_dir" --pause-at "${AERA_PAUSE_AT:-0.8}" < /dev/null 2>/dev/null)" || return 0
  USAGE_ACTION="${line%% *}"
  case "$USAGE_ACTION" in
    stop)
      echo "STOP: ${line#stop } (usage window of the account); restart the experiment after its reset" | tee -a "$log"
      return 1;;
    wait)
      until="$(cut -d' ' -f2 <<< "$line")"
      wait_s=$(( until - $(date +%s) ))
      echo "PAUSE: ${line#wait "$until" }, waiting until $(date -d "@$until" '+%a %H:%M') (${wait_s}s)" | tee -a "$log"
      [ "$wait_s" -le 0 ] || "${AERA_SLEEP:-sleep}" "$wait_s"
      echo "RESUME: $(date '+%a %H:%M')" | tee -a "$log";;
  esac
  return 0
}
