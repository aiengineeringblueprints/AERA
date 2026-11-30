#!/usr/bin/env bash
# Fake harness: writes a canned transcript and result, starts nothing.
set -euo pipefail
WORKSPACE="$1"; RUN_DIR="$(cd "$WORKSPACE/.." && pwd)"
# Consume stdin like a real headless agent does, so callers that feed a plan through stdin are tested.
if [ ! -t 0 ]; then cat > /dev/null; fi
started_at="$(date -Is)"
# AERA_FAKE_AUTH_FAIL names a marker file: if it exists, this run fails like an expired subscription
# session and removes the marker, so the next run succeeds (tests/framework/test_experiment_auth_pause.sh).
if [ -n "${AERA_FAKE_AUTH_FAIL:-}" ] && [ -f "$AERA_FAKE_AUTH_FAIL" ]; then
  rm -f "$AERA_FAKE_AUTH_FAIL"
  echo '{"type":"result","subtype":"success","is_error":true,"num_turns":0,"result":"Failed to authenticate. API Error: 401"}' \
    | tee "$RUN_DIR/transcript.jsonl" > "$RUN_DIR/result.json"
  python3 -c "import json,sys; json.dump({'exit_code':1,'started_at':sys.argv[1],'ended_at':sys.argv[1],'wall_clock_seconds':1.0}, open(sys.argv[2],'w'))" "$started_at" "$RUN_DIR/launch.json"
  exit 1
fi
# AERA_FAKE_LAUNCH_FAIL names a marker file: if it exists, this run ends like an agent CLI that
# cannot start (empty transcript, no result event) and removes the marker
# (tests/framework/test_experiment_launch_fail.sh).
if [ -n "${AERA_FAKE_LAUNCH_FAIL:-}" ] && [ -f "$AERA_FAKE_LAUNCH_FAIL" ]; then
  rm -f "$AERA_FAKE_LAUNCH_FAIL"
  : > "$RUN_DIR/transcript.jsonl"; echo '{}' > "$RUN_DIR/result.json"
  echo "Error processing settings: EACCES: permission denied" > "$RUN_DIR/stderr.log"
  python3 -c "import json,sys; json.dump({'exit_code':1,'started_at':sys.argv[1],'ended_at':sys.argv[1],'wall_clock_seconds':0.4}, open(sys.argv[2],'w'))" "$started_at" "$RUN_DIR/launch.json"
  exit 1
fi
cat > "$RUN_DIR/transcript.jsonl" <<'EOF'
{"type":"system","subtype":"init","model":"fake"}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t1","name":"Read","input":{"file_path":"fixture/MODEL_CARD.md"}}]}}
{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t1","content":"card","is_error":false}]}}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t2","name":"Bash","input":{"command":"docker compose up -d --build"}}]}}
{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t2","content":"error","is_error":true}]}}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"tool_use","id":"t3","name":"Bash","input":{"command":"docker compose up -d --build"}}]}}
{"type":"user","message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"t3","content":"ok","is_error":false}]}}
{"type":"assistant","message":{"role":"assistant","content":[{"type":"text","text":"Done."}]}}
{"type":"result","subtype":"success","is_error":false,"num_turns":4,"duration_ms":1200,"duration_api_ms":1000,"total_cost_usd":0.01,"usage":{"input_tokens":100,"output_tokens":50,"cache_creation_input_tokens":10,"cache_read_input_tokens":20},"result":"Done."}
EOF
tail -1 "$RUN_DIR/transcript.jsonl" > "$RUN_DIR/result.json"
python3 -c "import json,sys; json.dump({'exit_code':0,'started_at':sys.argv[1],'ended_at':sys.argv[1],'wall_clock_seconds':1.2}, open(sys.argv[2],'w'))" "$started_at" "$RUN_DIR/launch.json"
