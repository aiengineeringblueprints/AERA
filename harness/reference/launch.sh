#!/usr/bin/env bash
# Reference harness: deploy the blueprint snapshot on the fixture (no agent).
set -euo pipefail
WORKSPACE="$1"; RUN_DIR="$(cd "$WORKSPACE/.." && pwd)"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TASK_ID="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['task'])" "$RUN_DIR/run_meta.json")"
started_at="$(date -Is)"; start_s="$(date +%s.%N)"
set +e
( cd "$WORKSPACE" && "$REPO_ROOT/tasks/$TASK_ID/reference/run_reference.sh" "$WORKSPACE" ) > "$RUN_DIR/stderr.log" 2>&1
exit_code=$?
set -e
end_s="$(date +%s.%N)"; ended_at="$(date -Is)"
echo '{"type":"result","subtype":"reference","is_error":false,"num_turns":0,"duration_ms":0,"duration_api_ms":0,"total_cost_usd":0.0,"usage":{"input_tokens":0,"output_tokens":0,"cache_creation_input_tokens":0,"cache_read_input_tokens":0}}' > "$RUN_DIR/result.json"
cp "$RUN_DIR/result.json" "$RUN_DIR/transcript.jsonl"
python3 -c "import json,sys; json.dump({'exit_code':int(sys.argv[1]),'started_at':sys.argv[2],'ended_at':sys.argv[3],'wall_clock_seconds':float(sys.argv[5])-float(sys.argv[4])}, open(sys.argv[6],'w'))" "$exit_code" "$started_at" "$ended_at" "$start_s" "$end_s" "$RUN_DIR/launch.json"
exit 0
