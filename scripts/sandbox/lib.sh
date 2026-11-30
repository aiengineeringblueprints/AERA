#!/usr/bin/env bash
# Shared by the host-side sandbox scripts (sourced, not executed).

sandbox_root() { echo "${AERA_SANDBOX_ROOT:-$HOME/aera-sandbox}"; }

# The repository as a tar stream: every tracked file and every untracked file that is not
# ignored, as it is in the working tree. A task that is still being written reaches the VM
# without a commit; runs/, results/ and virtual environments stay out (.gitignore).
repo_tar() {
  ( cd "$1" && git ls-files -z --cached --others --exclude-standard \
      | tar --null --ignore-failed-read -c -T - )
}

# The commit the runs are recorded with: "-dirty" marks uncommitted changes.
framework_commit() {
  local commit
  commit="$(git -C "$1" rev-parse --short HEAD 2>/dev/null)" || { echo "uncommitted"; return; }
  [ -z "$(git -C "$1" status --porcelain 2>/dev/null)" ] || commit="$commit-dirty"
  echo "$commit"
}

# Host settings that must also hold inside the VM, as "NAME=value " pairs for the remote command
# line. Everything else stays on the host: a VM starts from the image and the repository only.
FORWARDED_ENV=(AERA_SKIP_NET_CHECK AERA_NET_CHECK_IMAGE)
forwarded_env() {
  local name
  for name in "${FORWARDED_ENV[@]}"; do
    [ -z "${!name:-}" ] || printf '%s=%q ' "$name" "${!name}"
  done
}

# Put the repository into a booted VM as ~/aera and close it to the agent user: the agent
# reaches its workspace under runs/ by absolute path, everything else (tasks with hold-out and
# reference solution, conditions, the grader) is unreadable for it (isolation contract I4).
guest_put_repo() {
  local repo_root="$1" name="$2"
  repo_tar "$repo_root" | "$repo_root/scripts/sandbox/vm.sh" exec "$name" 'mkdir -p ~/aera && tar -x -C ~/aera'
  "$repo_root/scripts/sandbox/vm.sh" exec "$name" 'set -e
chmod 0711 "$HOME" "$HOME/aera"
mkdir -p "$HOME/aera/runs" "$HOME/.config/aera"
chmod 0711 "$HOME/aera/runs"
chmod 0700 "$HOME/.config/aera"
find "$HOME/aera" -mindepth 1 -maxdepth 1 ! -name runs -exec chmod -R go-rwx {} +'
}
