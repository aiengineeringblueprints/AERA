#!/usr/bin/env bash
# Lifecycle of one per-run VM: a copy-on-write overlay of the golden image, booted with KVM,
# reachable only by SSH on a loopback port (docs/METHOD.md, isolation contract I1-I3).
#
#   vm.sh up <name>                 # create overlay, boot, wait for SSH; prints the port
#   vm.sh exec <name> <cmd...>      # run a command as the harness user "aera"
#   vm.sh copy-in <name> <src> <dst> / copy-out <name> <src> <dst>
#   vm.sh down <name>               # kill the VM, delete the overlay (idempotent)
#
# Environment: AERA_SANDBOX_ROOT (default ~/aera-sandbox), AERA_SANDBOX_IMAGE (default
# <root>/golden.qcow2), AERA_SANDBOX_SMP, AERA_SANDBOX_MEM, AERA_SANDBOX_DISK, AERA_SANDBOX_ARCH
# (default: the host's), AERA_SANDBOX_QEMU and AERA_SANDBOX_FIRMWARE (override the detection).
# AERA_SANDBOX_SEED, when set, is attached as a second raw virtio drive (the cloud-init seed
# of the golden image build). AERA_SANDBOX_DRY_RUN=1 prints the commands instead of running them.
set -euo pipefail
# The body runs inside main(), called on the last line: bash then parses the whole file
# before executing it, so an edit or a git pull during a run cannot corrupt the running copy.
main() {
ROOT="${AERA_SANDBOX_ROOT:-$HOME/aera-sandbox}"
IMAGE="${AERA_SANDBOX_IMAGE:-$ROOT/golden.qcow2}"
KEY="${AERA_SANDBOX_KEY:-$ROOT/id_ed25519}"
ARCH="${AERA_SANDBOX_ARCH:-$(uname -m)}"
SMP="${AERA_SANDBOX_SMP:-4}"; MEM="${AERA_SANDBOX_MEM:-8G}"; DISK="${AERA_SANDBOX_DISK:-40G}"
DRY="${AERA_SANDBOX_DRY_RUN:-0}"
ACTION="${1:?up|exec|copy-in|copy-out|down}"; NAME="${2:?vm name}"; shift 2
[[ "$NAME" =~ ^[a-z0-9-]+$ ]] || { echo "vm.sh: refusing name '$NAME'" >&2; exit 2; }
DIR="$ROOT/vms/$NAME"
SSH_OPTS=(-i "$KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null
  -o LogLevel=ERROR -o ConnectTimeout=5 -o ServerAliveInterval=15 -o ServerAliveCountMax=8)

run() { if [ "$DRY" = "1" ]; then echo "$*"; else "$@"; fi; }
port() { cat "$DIR/port"; }
free_port() { python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1])"; }
first_existing() { local f; for f in "$@"; do [ -e "$f" ] && { echo "$f"; return; }; done; echo "$1"; }

# QEMU binary and machine arguments of the host architecture. The guest has the host's
# architecture, so KVM runs it without emulation.
machine() {
  case "$ARCH" in
    x86_64|amd64)
      QEMU="${AERA_SANDBOX_QEMU:-qemu-system-x86_64}"
      # Distributions of the RHEL family ship the binary outside PATH.
      command -v "$QEMU" >/dev/null 2>&1 || [ ! -x /usr/libexec/qemu-kvm ] || QEMU=/usr/libexec/qemu-kvm
      MACHINE=(-machine q35,accel=kvm -cpu host);;
    aarch64|arm64)
      QEMU="${AERA_SANDBOX_QEMU:-qemu-system-aarch64}"
      firmware="${AERA_SANDBOX_FIRMWARE:-$(first_existing /usr/share/qemu-efi-aarch64/QEMU_EFI.fd \
        /usr/share/edk2/aarch64/QEMU_EFI.fd /usr/share/AAVMF/AAVMF_CODE.fd)}"
      MACHINE=(-machine virt,accel=kvm,gic-version=host -cpu host -bios "$firmware");;
    *) echo "vm.sh: unsupported architecture '$ARCH' (x86_64 and aarch64 are supported)" >&2; exit 2;;
  esac
}

case "$ACTION" in
  up)
    machine
    run mkdir -p "$DIR"
    # Concurrent slots: choosing a free port and binding it in QEMU happen under one lock,
    # released once QEMU has daemonized (the port is then held).
    if [ "$DRY" != "1" ]; then mkdir -p "$ROOT"; exec 9>"$ROOT/.up.lock"; flock 9; fi
    p="$(free_port)"; [ "$DRY" = "1" ] || echo "$p" > "$DIR/port"
    seed_args=()
    [ -n "${AERA_SANDBOX_SEED:-}" ] && seed_args=(-drive "if=virtio,file=$AERA_SANDBOX_SEED,format=raw,readonly=on")
    run qemu-img create -q -f qcow2 -b "$IMAGE" -F qcow2 "$DIR/run.qcow2" "$DISK"
    run "$QEMU" "${MACHINE[@]}" -smp "$SMP" -m "$MEM" \
      -drive "if=virtio,file=$DIR/run.qcow2,format=qcow2" "${seed_args[@]}" \
      -netdev "user,id=n0,hostfwd=tcp:127.0.0.1:$p-:22" -device virtio-net-pci,netdev=n0 \
      -display none -serial "file:$DIR/console.log" -daemonize -pidfile "$DIR/qemu.pid"
    if [ "$DRY" != "1" ]; then
      flock -u 9
      for _ in $(seq 1 150); do ssh "${SSH_OPTS[@]}" -p "$p" aera@127.0.0.1 true 2>/dev/null && { echo "$p"; exit 0; }; sleep 2; done
      echo "vm.sh: $NAME not reachable by SSH after 300 s (console: $DIR/console.log)" >&2; exit 1
    fi
    echo "$p";;
  exec) run ssh "${SSH_OPTS[@]}" -p "$(port)" aera@127.0.0.1 "$@";;
  copy-in) run rsync -a -e "ssh ${SSH_OPTS[*]} -p $(port)" "$1" "aera@127.0.0.1:$2";;
  # sudo on the sending side: the agent user's files (0600) belong to the run directory too.
  # Ownership is not carried over, the host user owns every copied file.
  copy-out) run rsync -a --no-owner --no-group --rsync-path="sudo rsync" -e "ssh ${SSH_OPTS[*]} -p $(port)" "aera@127.0.0.1:$1" "$2";;
  down)
    if [ -f "$DIR/qemu.pid" ]; then
      pid="$(cat "$DIR/qemu.pid")"
      run kill "$pid" || true
      # Wait for the process to die: disposal is complete (I3) and the SSH forward's listener
      # is gone before the caller measures the host.
      if [ "$DRY" != "1" ]; then
        for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
      fi
    fi
    run rm -rf "$DIR";;
  *) echo "usage: vm.sh up|exec|copy-in|copy-out|down <name> ..." >&2; exit 2;;
esac
}
main "$@"
