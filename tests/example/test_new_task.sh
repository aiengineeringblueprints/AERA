#!/usr/bin/env bash
# new_task.sh scaffolds a task from the deploy-compose template.
set -euo pipefail
cd "$(dirname "$0")/../.."
rm -rf tasks/zz-test-task
scripts/new_task.sh zz-test-task --model tasks/deploy-compose/fixture/model.pkl > /dev/null
grep -q "^id: zz-test-task" tasks/zz-test-task/task.yaml
grep -q "model.pkl" tasks/zz-test-task/prompt.md
[ -x tasks/zz-test-task/reference/run_reference.sh ]
[ -f tasks/zz-test-task/fixture/model.pkl ] && [ -f tasks/zz-test-task/fixture/MODEL_CARD.md ] && [ -d tasks/zz-test-task/holdout ]
uv run python -c "from aera.task import load_task; t=load_task('tasks/zz-test-task'); assert t.id=='zz-test-task'"
rm -rf tasks/zz-test-task
git rm -r -q --cached tasks/zz-test-task 2>/dev/null || true   # new_task.sh registers the script in the index
echo "new task test ok"
