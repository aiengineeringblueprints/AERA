#!/usr/bin/env bash
# tests/framework/test_vm_sh_dry_run.sh: vm.sh builds an overlay on the golden image, binds SSH to loopback
# only, publishes no other port, attaches a seed drive only when asked, picks the machine of the
# architecture and destroys the overlay on down. Needs neither QEMU nor KVM.
set -euo pipefail
cd "$(dirname "$0")/../.."
export AERA_SANDBOX_DRY_RUN=1 AERA_SANDBOX_IMAGE=/img/golden.qcow2
AERA_SANDBOX_ROOT="$(mktemp -d)"; export AERA_SANDBOX_ROOT
trap 'rm -rf "$AERA_SANDBOX_ROOT"' EXIT
out="$(AERA_SANDBOX_ARCH=x86_64 scripts/sandbox/vm.sh up run-1)"
grep -q "qemu-img create -q -f qcow2 -b /img/golden.qcow2 -F qcow2 $AERA_SANDBOX_ROOT/vms/run-1/run.qcow2" <<< "$out"
grep -q "hostfwd=tcp:127.0.0.1:[0-9]*-:22" <<< "$out"
[ "$(grep -o "hostfwd=" <<< "$out" | wc -l)" -eq 1 ] || { echo "more than one port forward"; exit 1; }
grep -q "q35,accel=kvm" <<< "$out"
if grep -q "format=raw" <<< "$out"; then echo "seed drive attached without AERA_SANDBOX_SEED"; exit 1; fi
arm="$(AERA_SANDBOX_ARCH=aarch64 scripts/sandbox/vm.sh up run-1)"
grep -q "qemu-system-aarch64 -machine virt,accel=kvm,gic-version=host -cpu host -bios " <<< "$arm"
seeded="$(AERA_SANDBOX_ARCH=x86_64 AERA_SANDBOX_SEED=/img/seed.iso scripts/sandbox/vm.sh up run-1)"
grep -q "file=/img/seed.iso,format=raw,readonly=on" <<< "$seeded"
down="$(scripts/sandbox/vm.sh down run-1)"
grep -q "rm -rf $AERA_SANDBOX_ROOT/vms/run-1" <<< "$down"
if scripts/sandbox/vm.sh up "Bad Name" 2>/dev/null; then echo "accepted an unsafe name"; exit 1; fi
if AERA_SANDBOX_ARCH=riscv64 scripts/sandbox/vm.sh up run-1 2>/dev/null; then echo "accepted an unsupported architecture"; exit 1; fi
echo "vm.sh dry-run test ok"
