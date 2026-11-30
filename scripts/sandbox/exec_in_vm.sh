#!/usr/bin/env bash
# Run a command of this repository inside a disposable sandbox VM and copy chosen paths back.
# For helpers that need Docker but are not runs, such as recording expected responses.
#
#   scripts/sandbox/exec_in_vm.sh [--copy-back <repo-relative path>]... -- <command> [args...]
#
# The command runs in the repository copy inside the VM as the harness user, with
# AERA_SANDBOX=vm. Paths named by --copy-back are copied to the same place on the host when the
# command succeeded and they exist.
set -euo pipefail
main() {
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/sandbox/lib.sh
. "$REPO_ROOT/scripts/sandbox/lib.sh"
COPY_BACK=()
while [ $# -gt 0 ]; do
  case "$1" in
    --copy-back) COPY_BACK+=("$2"); shift 2;;
    --) shift; break;;
    *) echo "usage: exec_in_vm.sh [--copy-back <path>]... -- <command> [args...]" >&2; exit 2;;
  esac
done
[ $# -gt 0 ] || { echo "exec_in_vm.sh: no command" >&2; exit 2; }
[ -f "${AERA_SANDBOX_IMAGE:-$(sandbox_root)/golden.qcow2}" ] || { echo "exec_in_vm.sh: no golden image; build it with scripts/sandbox/build_image.sh" >&2; exit 1; }
vm() { "$REPO_ROOT/scripts/sandbox/vm.sh" "$@"; }
name="exec-$(date +%Y%m%d-%H%M%S)-$$"
trap 'vm down "$name" >/dev/null 2>&1 || true' EXIT
vm up "$name" >/dev/null
guest_put_repo "$REPO_ROOT" "$name"
command="$(printf '%q ' "$@")"
"$REPO_ROOT/scripts/sandbox/vm.sh" exec "$name" "cd ~/aera && export PATH=\"\$HOME/.local/bin:\$PATH\" && AERA_SANDBOX=vm AERA_AGENT_USER=agent AERA_FRAMEWORK_COMMIT=$(framework_commit "$REPO_ROOT") $(forwarded_env)$command" < /dev/null
for path in "${COPY_BACK[@]}"; do
  if vm exec "$name" "test -e ~/aera/$path"; then
    mkdir -p "$REPO_ROOT/$(dirname "$path")"
    vm copy-out "$name" "/home/aera/aera/$path" "$REPO_ROOT/$(dirname "$path")/"
    echo "copied back: $path"
  fi
done
}
main "$@"
