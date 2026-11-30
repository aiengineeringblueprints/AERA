#!/usr/bin/env bash
# Launch Claude Code headless in the workspace and record transcript, result and timing.
set -euo pipefail

WORKSPACE="$1"; PROMPT_FILE="$2"; MODEL="$3"; MAX_TURNS="$4"; TIMEOUT_SECONDS="$5"
RUN_DIR="$(cd "$WORKSPACE/.." && pwd)"

# Keep the agent away from the host Python installation: pip refuses to install
# outside a virtual environment, so an agent that wants packages has to create one.
export PIP_REQUIRE_VIRTUALENV=1
# A fresh pip cache per run: a shared host cache (~/.cache/pip) fills up with the packages of
# the first run and makes later runs of the same condition faster.
# Inside the sandbox the agent runs as its own OS user (isolation contract I4); on the host
# AERA_AGENT_USER is unset and nothing changes. sudo resets PATH (secure_path), so the CLI is
# addressed by its absolute path in the agent's home.
AS_AGENT=(); CLAUDE_BIN=claude
if [ -n "${AERA_AGENT_USER:-}" ]; then
  PIP_CACHE_DIR="$(sudo -u "$AERA_AGENT_USER" -H mktemp -d "/tmp/aera-pip-cache.XXXXXX")"
  trap 'sudo rm -rf "$PIP_CACHE_DIR"' EXIT
  # the commas separate sudo's --preserve-env list, not array elements
  # shellcheck disable=SC2054
  AS_AGENT=(sudo -u "$AERA_AGENT_USER" --preserve-env=PIP_REQUIRE_VIRTUALENV,PIP_CACHE_DIR,COMPOSE_PROJECT_NAME -H)
  CLAUDE_BIN="/home/$AERA_AGENT_USER/.local/bin/claude"
else
  PIP_CACHE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/aera-pip-cache.XXXXXX")"
  trap 'rm -rf "$PIP_CACHE_DIR"' EXIT
fi
export PIP_CACHE_DIR

started_at="$(date -Is)"; start_s="$(date +%s.%N)"
set +e
(
  cd "$WORKSPACE"
  # SIGTERM first so Claude Code can flush its result event; SIGKILL only 90s later.
  "${AS_AGENT[@]}" timeout --signal=TERM --kill-after=90 "$TIMEOUT_SECONDS" \
    "$CLAUDE_BIN" -p "$(cat "$PROMPT_FILE")" \
      --model "$MODEL" \
      --max-turns "$MAX_TURNS" \
      --permission-mode bypassPermissions \
      --settings "$RUN_DIR/claude-settings.json" \
      --setting-sources project \
      --strict-mcp-config \
      --output-format stream-json \
      --verbose \
      < /dev/null > "$RUN_DIR/transcript.jsonl" 2> "$RUN_DIR/stderr.log"
)
exit_code=$?
set -e
end_s="$(date +%s.%N)"; ended_at="$(date -Is)"
# Grading runs as the harness user: give the workspace back after the agent's turn (git refuses
# repositories owned by another user).
if [ -n "${AERA_AGENT_USER:-}" ]; then sudo chown -R "$(id -un):" "$WORKSPACE"; fi

# The last event of type "result" is the summary with usage and cost.
grep '"type":"result"' "$RUN_DIR/transcript.jsonl" | tail -1 > "$RUN_DIR/result.json" || echo '{}' > "$RUN_DIR/result.json"
python3 - "$RUN_DIR/launch.json" "$exit_code" "$started_at" "$ended_at" "$start_s" "$end_s" <<'PY'
import json, sys
path, code, s_at, e_at, s, e = sys.argv[1:]
json.dump({"exit_code": int(code), "started_at": s_at, "ended_at": e_at,
           "wall_clock_seconds": float(e) - float(s)}, open(path, "w"), indent=2)
PY
exit 0
