#!/usr/bin/env bash
# tests/framework/test_sandbox_integration.sh: a fake-harness run in a VM yields a complete run directory on
# the host, the VM and its overlay are gone afterwards, nothing was published on the host, and the
# isolation invariants hold inside a fresh VM. Needs KVM and a built golden image
# (scripts/sandbox/build_image.sh); skips without them.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="${AERA_SANDBOX_ROOT:-$HOME/aera-sandbox}"
# AERA_TEST_TASK selects the task the pipeline is exercised with (default: the example).
TASK="${AERA_TEST_TASK:-deploy-compose}"
[ -r /dev/kvm ] && [ -w /dev/kvm ] || { echo "skip: no KVM access"; exit 0; }
[ -f "${AERA_SANDBOX_IMAGE:-$ROOT/golden.qcow2}" ] || { echo "skip: no golden image (scripts/sandbox/build_image.sh)"; exit 0; }
# Only this user's listeners: other users' services come and go between the two captures.
# ss annotates processes (users:...) only for one's own sockets.
own_ports() { ss -ltnpH 2>/dev/null | awk '/users:/{print $4}' | sort; }
ports_before="$(own_ports)"
scripts/sandbox/run_in_vm.sh --task "$TASK" --condition A-baseline --model fake --harness fake --skip-bench
run="$(ls -1td runs/*_"${TASK}"_A-baseline_fake_1 | head -1)"
for f in run_meta.json grade.json metrics.json sandbox.json cleanup.log; do [ -s "$run/$f" ] || { echo "missing $f"; exit 1; }; done
# The guest kernel log is empty when nothing was killed; it must exist.
[ -e "$run/guest-kernel.log" ] || { echo "missing guest-kernel.log"; exit 1; }
# The VM gets the repository without .git: the commit must still be recorded.
python3 -c "import json,sys; c=json.load(open(sys.argv[1]))['framework_commit']; assert c and not c.startswith('unavailable'), c" "$run/run_meta.json"
python3 -c "import json,sys; s=json.load(open(sys.argv[1])); assert s['copy_manifest_ok'] and not s['sandbox_error'], s" "$run/sandbox.json"
[ -z "$(ls -A "$ROOT/vms" 2>/dev/null)" ] || { echo "VM directory left behind"; exit 1; }
# Appear-only: a run must leave no new listener behind; unrelated own services may come and go.
new_ports="$(comm -13 <(printf '%s\n' "$ports_before") <(own_ports))"
[ -z "$new_ports" ] || { echo "host listening ports appeared: $new_ports"; exit 1; }
echo "sandbox integration test ok"

# A VM killed during the run: run_in_vm.sh returns non-zero and leaves no VM.
( sleep 45; pkill -f "qemu.*$ROOT/vms/run-" ) &
if scripts/sandbox/run_in_vm.sh --task "$TASK" --condition A-baseline --model fake --harness fake --skip-bench; then
  echo "expected a sandbox error"; exit 1
fi
wait
[ -z "$(ls -A "$ROOT/vms" 2>/dev/null)" ] || { echo "VM directory left behind after a crash"; exit 1; }
echo "sandbox crash test ok"

# Credential and material separation (I4), and the invariant checks: a clean VM passes, a foreign
# image build and a leftover container fail (I1).
# shellcheck source=scripts/sandbox/lib.sh
. scripts/sandbox/lib.sh
scripts/sandbox/vm.sh up probe >/dev/null
trap 'scripts/sandbox/vm.sh down probe >/dev/null 2>&1 || true' EXIT
guest_put_repo "$PWD" probe
scripts/sandbox/vm.sh exec probe 'echo SECRET=1 > ~/.config/aera/opencode.env && chmod 0600 ~/.config/aera/opencode.env'
for path in .config/aera/opencode.env "aera/tasks/$TASK/task.yaml" "aera/tasks/$TASK/holdout" \
            aera/conditions/B-full/prompt_suffix.md aera/aera/grader/kinds.py; do
  # ls succeeds on a readable file and on a listable directory alike.
  if scripts/sandbox/vm.sh exec probe "sudo -u agent ls /home/aera/$path" >/dev/null 2>&1; then
    echo "agent could read /home/aera/$path"; exit 1
  fi
done
scripts/sandbox/vm.sh exec probe 'sudo -u agent test -x /home/aera/aera/runs' || { echo "agent cannot reach runs/"; exit 1; }
# What the agent CLI must reach as the agent user: the harness settings next to the workspace
# (their source under harness/ is closed) and the workspace itself.
scripts/sandbox/vm.sh exec probe 'cd ~/aera && export PATH="$HOME/.local/bin:$PATH" COMPOSE_PROJECT_NAME=aera-probe AERA_AGENT_USER=agent \
  && scripts/prepare_workspace.sh ~/aera/runs/probe '"$TASK"' A-baseline probe-model claude-code 1 >/dev/null' \
  || { echo "prepare_workspace failed in the probe VM"; exit 1; }
scripts/sandbox/vm.sh exec probe 'sudo -u agent cat /home/aera/aera/runs/probe/claude-settings.json >/dev/null' \
  || { echo "agent cannot read the harness settings of its run"; exit 1; }
scripts/sandbox/vm.sh exec probe 'sudo -u agent touch /home/aera/aera/runs/probe/workspace/.probe' \
  || { echo "agent cannot write its workspace"; exit 1; }
scripts/sandbox/vm.sh exec probe 'rm -rf ~/aera/runs/probe 2>/dev/null || sudo rm -rf ~/aera/runs/probe'
echo "credential separation test ok"

scripts/sandbox/vm.sh exec probe '~/aera/scripts/sandbox/check_invariants.sh' | grep -q "sandbox invariants ok" \
  || { echo "invariants should pass on a clean VM"; exit 1; }
if scripts/sandbox/vm.sh exec probe 'AERA_SANDBOX_EXPECT_IMAGE=0000 ~/aera/scripts/sandbox/check_invariants.sh' 2>/dev/null; then
  echo "a foreign image build should fail I1"; exit 1
fi
scripts/sandbox/vm.sh exec probe 'docker create --name leftover python:3.12-slim true >/dev/null'
if scripts/sandbox/vm.sh exec probe '~/aera/scripts/sandbox/check_invariants.sh' 2>/dev/null; then
  echo "a leftover container should fail I1"; exit 1
fi
scripts/sandbox/vm.sh down probe >/dev/null
echo "invariant checks test ok"
