#!/usr/bin/env bash
# Launch OpenCode headless in the workspace and record transcript, result and timing.
#   launch.sh WORKSPACE PROMPT_FILE MODEL MAX_TURNS TIMEOUT_SECONDS
# MODEL is "<provider>/<model>" (anthropic/..., openai/..., local/<model>). OpenCode has no
# turn limit, so MAX_TURNS is enforced through agent.build.steps (set below); the wall-clock budget applies as for
# Claude Code. The raw event stream is kept as opencode.jsonl and converted into Claude Code's
# transcript format (transcript.jsonl, result.json) for the harness-independent extraction.
set -euo pipefail

WORKSPACE="$1"; PROMPT_FILE="$2"; MODEL="$3"; MAX_TURNS="$4"; TIMEOUT_SECONDS="$5"
RUN_DIR="$(cd "$WORKSPACE/.." && pwd)"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OPENCODE_BIN="${OPENCODE_BIN:-$HOME/.opencode/bin/opencode}"

# Every endpoint and key of every provider lives in one env file outside the repository (chmod 600);
# harness/opencode/opencode.env.example lists all variables. Nothing is defaulted here, so the file
# is the single place to look when a provider does not work. OpenAI-compatible servers that need no
# key still get a placeholder, because the SDK refuses an empty one.
ENV_FILE="${AERA_OPENCODE_ENV:-$HOME/.config/aera/opencode.env}"
# the env file is user-provided by design
# shellcheck disable=SC1090
if [ -f "$ENV_FILE" ]; then set -a; . "$ENV_FILE"; set +a; fi
export AERA_LOCAL_API_KEY="${AERA_LOCAL_API_KEY:-unused}"

# Same isolation as the Claude Code harness: pip only inside a venv, a fresh pip cache per run.
export PIP_REQUIRE_VIRTUALENV=1
# Inside the sandbox the agent runs as its own OS user (isolation contract I4); on the host
# AERA_AGENT_USER is unset and nothing changes. sudo resets PATH (secure_path), so the CLI is
# addressed by its absolute path in the agent's home; the provider variables above and the
# per-run XDG state cross the user switch via --preserve-env.
AS_AGENT=()
if [ -n "${AERA_AGENT_USER:-}" ]; then
  PIP_CACHE_DIR="$(sudo -u "$AERA_AGENT_USER" -H mktemp -d "/tmp/aera-pip-cache.XXXXXX")"
  trap 'sudo rm -rf "$PIP_CACHE_DIR"' EXIT
  # The default above filled OPENCODE_BIN with the harness user's path; inside the VM the binary
  # exists only in the agent's home.
  [ -x "$OPENCODE_BIN" ] || OPENCODE_BIN="/home/$AERA_AGENT_USER/.opencode/bin/opencode"
  # the commas separate sudo's --preserve-env list, not array elements
  # shellcheck disable=SC2054
  AS_AGENT=(sudo -u "$AERA_AGENT_USER" -H --preserve-env=PIP_REQUIRE_VIRTUALENV,PIP_CACHE_DIR,COMPOSE_PROJECT_NAME,XDG_DATA_HOME,XDG_CONFIG_HOME,OPENCODE_CONFIG,OPENCODE_MODELS_PATH,OPENCODE_DISABLE_MODELS_FETCH,ANTHROPIC_API_KEY,OPENAI_API_KEY,AERA_LOCAL_BASE_URL,AERA_LOCAL_API_KEY)
else
  PIP_CACHE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/aera-pip-cache.XXXXXX")"
  trap 'rm -rf "$PIP_CACHE_DIR"' EXIT
fi
export PIP_CACHE_DIR
# OpenCode keeps sessions and workspace snapshots in XDG_DATA_HOME and reads a global config from
# XDG_CONFIG_HOME: both are per run, so runs share no state and see no host configuration.
export XDG_DATA_HOME="$RUN_DIR/opencode-data" XDG_CONFIG_HOME="$RUN_DIR/opencode-config-home"
mkdir -p "$XDG_DATA_HOME" "$XDG_CONFIG_HOME"
[ -z "${AERA_AGENT_USER:-}" ] || sudo chown -R "$AERA_AGENT_USER:" "$XDG_DATA_HOME" "$XDG_CONFIG_HOME"
export OPENCODE_CONFIG="$RUN_DIR/opencode-config.json"
# The model catalog built into an OpenCode release can predate a model, and an unknown model ends
# the run before the first turn ("Unexpected server error"). Anthropic models therefore read a
# pinned catalog (harness/opencode/models-anthropic.json, the anthropic part of models.dev);
# refresh that file when a newer model is missing.
if [ "${MODEL%%/*}" = anthropic ]; then
  cp "$REPO_ROOT/harness/opencode/models-anthropic.json" "$RUN_DIR/opencode-models.json"
  chmod 0644 "$RUN_DIR/opencode-models.json"   # the agent user reads it; the source is closed in the sandbox
  export OPENCODE_MODELS_PATH="$RUN_DIR/opencode-models.json" OPENCODE_DISABLE_MODELS_FETCH=1
fi
# The turn budget, like Claude Code's --max-turns: OpenCode counts a step per model call (step_finish),
# the unit aera/harness/opencode_transcript.py reports as num_turns.
python3 - "$OPENCODE_CONFIG" "$MAX_TURNS" <<'PY'
import json, sys
path, steps = sys.argv[1], int(sys.argv[2])
config = json.load(open(path))
config.setdefault("agent", {}).setdefault("build", {})["steps"] = steps
json.dump(config, open(path, "w"), indent=2)
PY

started_at="$(date -Is)"; start_s="$(date +%s.%N)"
set +e
(
  cd "$WORKSPACE"
  # stdin from /dev/null: without a terminal, opencode run otherwise waits for input.
  "${AS_AGENT[@]}" timeout --signal=TERM --kill-after=90 "$TIMEOUT_SECONDS" \
    "$OPENCODE_BIN" run --pure --auto --format json -m "$MODEL" --dir "$WORKSPACE" "$(cat "$PROMPT_FILE")" \
    < /dev/null > "$RUN_DIR/opencode.jsonl" 2> "$RUN_DIR/stderr.log"
)
exit_code=$?
set -e
end_s="$(date +%s.%N)"; ended_at="$(date -Is)"
# Grading runs as the harness user: give the workspace back after the agent's turn (git refuses
# repositories owned by another user).
if [ -n "${AERA_AGENT_USER:-}" ]; then sudo chown -R "$(id -un):" "$WORKSPACE" "$XDG_DATA_HOME" "$XDG_CONFIG_HOME"; fi

python3 "$REPO_ROOT/aera/harness/opencode_transcript.py" "$RUN_DIR/opencode.jsonl" "$RUN_DIR" "$exit_code" \
  || echo '{}' > "$RUN_DIR/result.json"
python3 - "$RUN_DIR/launch.json" "$exit_code" "$started_at" "$ended_at" "$start_s" "$end_s" "$MAX_TURNS" <<'PY'
import json, sys
path, code, s_at, e_at, s, e, max_turns = sys.argv[1:]
json.dump({"exit_code": int(code), "started_at": s_at, "ended_at": e_at,
           "wall_clock_seconds": float(e) - float(s), "max_turns_enforced": False,
           "max_turns_requested": int(max_turns)}, open(path, "w"), indent=2)
PY
exit 0
