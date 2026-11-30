#!/usr/bin/env bash
# Host side of one sandboxed run: boot an overlay VM, run the unchanged per-run pipeline
# (scripts/run.sh) inside, copy the run directory back with a verified manifest, destroy the VM
# (isolation contract I1-I3).
#
#   scripts/sandbox/run_in_vm.sh --task ID --condition NAME --model ID --harness NAME [--skip-bench]
#
# The repository enters the VM as it is in the working tree (tracked and untracked files that are
# not ignored). Only credentials the harness needs cross over: the Claude Code session of this
# host for the claude-code harness (into the agent user's home), the provider file for OpenCode
# (into the harness user's home, unreadable for the agent user).
set -euo pipefail
# The body runs inside main(), called on the last line: bash then parses the whole file
# before executing it, so an edit or a git pull during a run cannot corrupt the running copy.
main() {
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/sandbox/lib.sh
. "$REPO_ROOT/scripts/sandbox/lib.sh"
ARGS=("$@")
harness=""; task=""
for ((i = 0; i < ${#ARGS[@]}; i++)); do
  [ "${ARGS[$i]}" = "--harness" ] && harness="${ARGS[$((i + 1))]:-}"
  [ "${ARGS[$i]}" = "--task" ] && task="${ARGS[$((i + 1))]:-}"
done
[ -n "$task" ] && [ -n "$harness" ] || { echo "usage: run_in_vm.sh --task ID --condition NAME --model ID --harness NAME [--skip-bench]" >&2; exit 2; }
ROOT="$(sandbox_root)"
[ -f "${AERA_SANDBOX_IMAGE:-$ROOT/golden.qcow2}" ] || { echo "run_in_vm.sh: no golden image; build it with scripts/sandbox/build_image.sh" >&2; exit 1; }
CLAUDE_CREDENTIALS="${AERA_CLAUDE_CREDENTIALS:-$HOME/.claude/.credentials.json}"
OPENCODE_ENV="${AERA_OPENCODE_ENV:-$HOME/.config/aera/opencode.env}"
if [ "$harness" = "claude-code" ] && [ ! -f "$CLAUDE_CREDENTIALS" ]; then
  echo "run_in_vm.sh: $CLAUDE_CREDENTIALS not found; log in with the Claude Code CLI on this host first" >&2; exit 1
fi
vm() { "$REPO_ROOT/scripts/sandbox/vm.sh" "$@"; }
name="run-$(date +%Y%m%d-%H%M%S)-$$"
# Agent budget plus a margin for grading, benchmark and cleanup.
budget="$(cd "$REPO_ROOT" && uv run python -c "from aera.task import load_task; import sys; print(load_task(sys.argv[1]).budgets.timeout_seconds + 3600)" "tasks/$task")"
t0=$(date +%s)
trap 'vm down "$name" >/dev/null 2>&1 || true' EXIT
vm up "$name" >/dev/null
boot=$(( $(date +%s) - t0 ))
# Other VMs alive when this one booted (parallel slots), for the wall-clock analysis.
concurrent=$(( $(find "$ROOT/vms" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l) - 1 ))
etc_sha="$(vm exec "$name" 'sha256sum /etc/aera-image' | cut -d' ' -f1)"
guest_put_repo "$REPO_ROOT" "$name"
if [ "$harness" = "opencode" ] && [ -f "$OPENCODE_ENV" ]; then
  vm copy-in "$name" "$OPENCODE_ENV" /home/aera/.config/aera/opencode.env
  vm exec "$name" 'chmod 0600 ~/.config/aera/opencode.env'
fi
if [ "$harness" = "claude-code" ]; then
  vm copy-in "$name" "$CLAUDE_CREDENTIALS" /tmp/claude-credentials.json
  vm exec "$name" 'sudo install -o agent -g agent -m 0600 -D /tmp/claude-credentials.json /home/agent/.claude/.credentials.json && rm /tmp/claude-credentials.json'
fi
err=""
commit="$(framework_commit "$REPO_ROOT")"
# Non-login ssh shells skip ~/.profile: put uv and the user-local bins on PATH explicitly.
# stdin from /dev/null: a harness that reads stdin (claude -p, the fake's cat) would otherwise
# block on the caller's open stdin, the same guard experiment.sh applies on the host.
timeout $((budget + 600)) "$REPO_ROOT/scripts/sandbox/vm.sh" exec "$name" "cd ~/aera && export PATH=\"\$HOME/.local/bin:\$PATH\" && AERA_SANDBOX=vm AERA_AGENT_USER=agent AERA_SANDBOX_EXPECT_IMAGE=${AERA_SANDBOX_EXPECT_IMAGE:-} AERA_FRAMEWORK_COMMIT=$commit $(forwarded_env)timeout $budget scripts/run.sh ${ARGS[*]} --runs 1" < /dev/null || err="run.sh exit $?"
# The CLI may renew the subscription session during the run; carry the renewed state back so
# the host's copy stays current (a disposable VM otherwise strands the renewal, and later runs
# fail to authenticate once the old session expires).
if [ "$harness" = "claude-code" ]; then
  if timeout 60 "$REPO_ROOT/scripts/sandbox/vm.sh" exec "$name" 'sudo cat /home/agent/.claude/.credentials.json' \
      > "$CLAUDE_CREDENTIALS.from-vm" 2>/dev/null && [ -s "$CLAUDE_CREDENTIALS.from-vm" ]; then
    chmod 0600 "$CLAUDE_CREDENTIALS.from-vm"
    mv "$CLAUDE_CREDENTIALS.from-vm" "$CLAUDE_CREDENTIALS"
  else
    rm -f "$CLAUDE_CREDENTIALS.from-vm"
  fi
fi
run_rel="$(timeout 300 "$REPO_ROOT/scripts/sandbox/vm.sh" exec "$name" 'cd ~/aera && ls -1td runs/*/ 2>/dev/null | head -1' | tr -d '\r' | sed 's:/$::')" || run_rel=""
manifest_ok=false
if [ -n "$run_rel" ]; then
  # The guest kernel's OOM and kill messages travel with the run: a SIGKILLed agent (exit 137)
  # can only be explained before the VM and its kernel log are disposed.
  timeout 60 "$REPO_ROOT/scripts/sandbox/vm.sh" exec "$name" \
    "sudo dmesg --ctime | grep -iE 'out of memory|oom|killed process' > ~/aera/$run_rel/guest-kernel.log || true" || true
  mkdir -p "$REPO_ROOT/runs"
  vm copy-out "$name" "/home/aera/aera/$run_rel" "$REPO_ROOT/runs/"
  # sudo: files the agent user wrote with mode 0600 are part of the manifest.
  remote="$(timeout 300 "$REPO_ROOT/scripts/sandbox/vm.sh" exec "$name" "cd ~/aera/$run_rel && { sudo find . -type f | wc -l; sudo sha256sum grade.json metrics.json transcript.jsonl 2>/dev/null; }")"
  local_="$(cd "$REPO_ROOT/$run_rel" && { find . -type f | wc -l; sha256sum grade.json metrics.json transcript.jsonl 2>/dev/null; })"
  [ "$remote" = "$local_" ] && manifest_ok=true
  image_sha="$(cat "$ROOT/golden.sha256" 2>/dev/null || true)"
  python3 - "$REPO_ROOT/$run_rel/sandbox.json" "$image_sha" "$etc_sha" "$boot" "$name" "$manifest_ok" "$err" "$concurrent" <<'PY'
import json, sys
path, sha, etc_sha, boot, name, ok, err, concurrent = sys.argv[1:]
json.dump({"image_sha256": sha or None, "etc_image_sha256": etc_sha, "boot_seconds": int(boot),
           "vm_name": name, "copy_manifest_ok": ok == "true",
           "sandbox_error": err or None, "concurrent_vms": int(concurrent)},
          open(path, "w"), indent=2)
PY
fi
[ -z "$err" ] && [ "$manifest_ok" = true ]
}
main "$@"
