#!/usr/bin/env bash
# Build the golden image of the per-run sandbox once; every run boots a disposable overlay of it.
#
#   scripts/sandbox/build_image.sh
#
# Needs KVM (/dev/kvm), QEMU with qemu-img, rsync, ssh, curl and one of cloud-localds,
# genisoimage, mkisofs or xorrisofs. Rebuild after changing warm_images of a task, the agent CLI
# versions or the base image; the repository itself enters each VM fresh at run time.
#
# The agent CLIs in the image are pinned: AERA_CLAUDE_VERSION and AERA_OPENCODE_VERSION, by
# default the versions installed on this host. Without an OpenCode version it is not installed.
# AERA_SANDBOX_APT_MIRROR names another package mirror for the build.
set -Eeuo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/sandbox/lib.sh
. "$REPO_ROOT/scripts/sandbox/lib.sh"
ROOT="$(sandbox_root)"; mkdir -p "$ROOT"; chmod 0700 "$ROOT"
# shellcheck source=scripts/sandbox/IMAGE.lock
. "$REPO_ROOT/scripts/sandbox/IMAGE.lock"
case "${AERA_SANDBOX_ARCH:-$(uname -m)}" in
  x86_64|amd64) BASE_URL="$BASE_URL_X86_64"; BASE_SHA256="$BASE_SHA256_X86_64";;
  aarch64|arm64) BASE_URL="$BASE_URL_AARCH64"; BASE_SHA256="$BASE_SHA256_AARCH64";;
  *) echo "build_image.sh: unsupported architecture $(uname -m)" >&2; exit 2;;
esac
[ -r /dev/kvm ] && [ -w /dev/kvm ] || { echo "build_image.sh: /dev/kvm is not accessible (add the user to the kvm group)" >&2; exit 1; }
for tool in qemu-img rsync ssh ssh-keygen curl sha256sum git; do
  command -v "$tool" >/dev/null || { echo "build_image.sh: $tool not found" >&2; exit 1; }
done

# A key of its own: the sandbox never sees a personal SSH key.
[ -f "$ROOT/id_ed25519" ] || ssh-keygen -q -t ed25519 -N '' -C aera-sandbox -f "$ROOT/id_ed25519"

base="$ROOT/$(basename "$BASE_URL")"
[ -f "$base" ] || { echo "downloading $BASE_URL ..."; curl -fsSL -o "$base.part" "$BASE_URL" && mv "$base.part" "$base"; }
echo "$BASE_SHA256  $base" | sha256sum -c -

sed "s|__AERA_SSH_PUBKEY__|$(cat "$ROOT/id_ed25519.pub")|" \
  "$REPO_ROOT/scripts/sandbox/cloud-init/user-data.yaml" > "$ROOT/user-data"
printf 'instance-id: aera-golden\nlocal-hostname: aera-sandbox\n' > "$ROOT/meta-data"
# The NoCloud seed is a volume labelled "cidata" holding user-data and meta-data.
rm -f "$ROOT/seed.iso"
if command -v cloud-localds >/dev/null; then
  cloud-localds "$ROOT/seed.iso" "$ROOT/user-data" "$ROOT/meta-data"
else
  mkiso="$(command -v genisoimage || command -v mkisofs || command -v xorrisofs || true)"
  [ -n "$mkiso" ] || { echo "build_image.sh: need cloud-localds, genisoimage, mkisofs or xorrisofs" >&2; exit 1; }
  ( cd "$ROOT" && "$mkiso" -quiet -output seed.iso -volid cidata -joliet -rock user-data meta-data )
fi

vm() { "$REPO_ROOT/scripts/sandbox/vm.sh" "$@"; }
vm down golden-build >/dev/null 2>&1 || true
trap 'vm down golden-build >/dev/null 2>&1 || true' EXIT
echo "booting the build VM ..."
AERA_SANDBOX_IMAGE="$base" AERA_SANDBOX_SEED="$ROOT/seed.iso" vm up golden-build >/dev/null
# Exit status 2 is "done with recoverable errors" in newer cloud-init releases.
vm exec golden-build 'cloud-init status --wait >/dev/null || [ $? -eq 2 ]'
# AERA_SANDBOX_APT_MIRROR replaces the distribution's package servers for the build, for
# networks that cannot reach them (for example https://ftp.fau.de/ubuntu/).
if [ -n "${AERA_SANDBOX_APT_MIRROR:-}" ]; then
  vm exec golden-build "sudo sed -i -E 's#^URIs: .*#URIs: ${AERA_SANDBOX_APT_MIRROR}#' /etc/apt/sources.list.d/ubuntu.sources"
fi
# rsync must exist in the guest before any copy-in (the base cloud image ships without it).
vm exec golden-build 'sudo apt-get update -qq && sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq rsync >/dev/null'

repo_tar "$REPO_ROOT" | vm exec golden-build 'mkdir -p ~/aera-build/repo && tar -x -C ~/aera-build/repo'

claude_host="$(claude --version 2>/dev/null | awk '{print $1}' || true)"
opencode_host="$("${OPENCODE_BIN:-$HOME/.opencode/bin/opencode}" --version 2>/dev/null || true)"
CLAUDE_VERSION="${AERA_CLAUDE_VERSION:-${claude_host:-latest}}"
OPENCODE_VERSION="${AERA_OPENCODE_VERSION:-$opencode_host}"
echo "provisioning the guest (claude $CLAUDE_VERSION, opencode ${OPENCODE_VERSION:-not installed}) ..."
vm exec golden-build "CLAUDE_VERSION=$CLAUDE_VERSION OPENCODE_VERSION=$OPENCODE_VERSION \
  BASE_SHA256=$BASE_SHA256 BUILD_COMMIT=$(framework_commit "$REPO_ROOT") BUILD_DATE=$(date -u +%F) \
  bash ~/aera-build/repo/scripts/sandbox/provision_guest.sh"
vm exec golden-build 'sudo shutdown -h now' || true
pid="$(cat "$ROOT/vms/golden-build/qemu.pid")"
for _ in $(seq 1 60); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done

rm -f "$ROOT/golden.qcow2.new"
qemu-img convert -O qcow2 "$ROOT/vms/golden-build/run.qcow2" "$ROOT/golden.qcow2.new"
vm down golden-build >/dev/null
[ -f "$ROOT/golden.qcow2" ] && chmod 0644 "$ROOT/golden.qcow2"
mv "$ROOT/golden.qcow2.new" "$ROOT/golden.qcow2"
chmod 0444 "$ROOT/golden.qcow2"
sha="$(sha256sum "$ROOT/golden.qcow2" | cut -d' ' -f1)"
echo "$sha" > "$ROOT/golden.sha256"
echo "golden image $ROOT/golden.qcow2 sha256 $sha"

# Verification boot of an overlay: image facts and the isolation invariants of a fresh VM.
vm down golden-verify >/dev/null 2>&1 || true
trap 'vm down golden-verify >/dev/null 2>&1 || true' EXIT
vm up golden-verify >/dev/null
guest_put_repo "$REPO_ROOT" golden-verify
vm exec golden-verify 'set -e
cat /etc/aera-image
docker images --format "{{.Repository}}:{{.Tag}}" | sort
~/aera/scripts/sandbox/check_invariants.sh'
vm down golden-verify >/dev/null
echo "verification ok"
