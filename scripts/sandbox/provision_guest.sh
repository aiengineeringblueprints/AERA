#!/usr/bin/env bash
# Provision the golden image from inside the guest. Run as user aera by build_image.sh, with the
# repository at ~/aera-build/repo.
#
# Inputs (environment): CLAUDE_VERSION, OPENCODE_VERSION (may be empty), BASE_SHA256,
# BUILD_COMMIT, BUILD_DATE.
set -Eeuo pipefail
: "${CLAUDE_VERSION:?}" "${BASE_SHA256:?}" "${BUILD_COMMIT:?}" "${BUILD_DATE:?}"
OPENCODE_VERSION="${OPENCODE_VERSION:-}"
REPO="$HOME/aera-build/repo"
log() { printf '[provision_guest] %s\n' "$*"; }

log "base packages"
sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_SUSPEND=1 apt-get install -y -qq jq git curl ca-certificates iproute2 >/dev/null

log "docker"
command -v docker >/dev/null || curl -fsSL https://get.docker.com | sudo sh >/dev/null 2>&1

log "uv for aera and agent"
curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
sudo -u agent -H bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1'
# Non-login shells (vm.sh exec) do not source ~/.profile; the run scripts get PATH from the host
# side, this export covers the rest of this script.
export PATH="$HOME/.local/bin:$PATH"

log "agent CLIs (claude $CLAUDE_VERSION, opencode ${OPENCODE_VERSION:-not installed})"
sudo -u agent -H bash -c "curl -fsSL https://claude.ai/install.sh | bash -s $CLAUDE_VERSION >/dev/null"
if [ -n "$OPENCODE_VERSION" ]; then
  sudo -u agent -H bash -c "curl -fsSL https://opencode.ai/install | VERSION=$OPENCODE_VERSION bash >/dev/null"
fi

log "harness environment (the grader side only; the agent's caches stay cold)"
(cd "$REPO" && uv sync --all-extras >/dev/null 2>&1)

log "warm images of all tasks"
(cd "$REPO" && uv run python - <<'PY'
from pathlib import Path
from aera.task import load_task
images = sorted({i for t in Path("tasks").iterdir() if (t / "task.yaml").is_file() for i in load_task(t).warm_images})
print("\n".join(images))
PY
) | while read -r image; do
  [ -n "$image" ] || continue
  log "pull $image"
  sudo docker pull -q "$image" >/dev/null
done

log "/etc/aera-image"
printf 'BASE_SHA256=%s\nBUILD_COMMIT=%s\nBUILD_DATE=%s\nCLAUDE_VERSION=%s\nOPENCODE_VERSION=%s\n' \
  "$BASE_SHA256" "$BUILD_COMMIT" "$BUILD_DATE" "$CLAUDE_VERSION" "$OPENCODE_VERSION" | sudo tee /etc/aera-image >/dev/null

log "empty caches and seal boot behaviour"
sudo docker builder prune -af >/dev/null
sudo rm -rf /home/*/.cache/pip /home/agent/.cache/uv
sudo apt-get clean
rm -rf "$HOME/aera-build"
# Overlay boots carry no cloud-init seed; without this flag cloud-init would search for a
# datasource at every boot and slow the boot down.
sudo touch /etc/cloud/cloud-init.disabled
log "done"
