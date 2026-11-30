#!/usr/bin/env bash
# Preflight inside the per-run VM: the isolation contract (docs/METHOD.md, section 4a) holds
# before the run. I1 is checked as the sha256 of /etc/aera-image (base image, build commit, date,
# agent CLI versions): the golden image cannot carry its own file hash, so the experiment pins
# the build identity instead. experiment.sh records the first run's value and every later run
# must match it.
set -euo pipefail
fail() { echo "PREFLIGHT FAIL: $*" >&2; exit 1; }
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
AGENT="${AERA_AGENT_USER:-agent}"

[ -f /etc/aera-image ] || fail "not inside an AERA sandbox VM (no /etc/aera-image). Start runs with scripts/experiment.sh or scripts/sandbox/run_in_vm.sh, or set AERA_SANDBOX=host to run on this host knowingly"
img="$(sha256sum /etc/aera-image | cut -d' ' -f1)"
[ -z "${AERA_SANDBOX_EXPECT_IMAGE:-}" ] || [ "$img" = "$AERA_SANDBOX_EXPECT_IMAGE" ] \
  || fail "image build $img differs from the experiment's $AERA_SANDBOX_EXPECT_IMAGE (I1)"

[ "$(hostname)" = "aera-sandbox" ] || fail "hostname $(hostname) is not the sandbox's (I2)"

[ "$(docker buildx du --format '{{.Size}}' 2>/dev/null | grep -vc '^0' || true)" -eq 0 ] \
  || fail "build cache not empty (I1)"
leftover="$(docker ps -a --format '{{.Names}}')"
[ -z "$leftover" ] || fail "containers present before the run: $leftover (I1)"

id "$AGENT" >/dev/null 2>&1 || fail "agent user $AGENT does not exist (I4)"
for f in "$HOME/.config/aera/opencode.env"; do
  [ -e "$f" ] || continue
  ! sudo -n -u "$AGENT" test -r "$f" || fail "agent can read $f (I4)"
done
# Hold-out, reference solution, the other conditions and the hidden checks.
for d in "$REPO_ROOT"/tasks "$REPO_ROOT"/conditions "$REPO_ROOT"/aera "$REPO_ROOT"/tests; do
  [ -d "$d" ] || continue
  ! sudo -n -u "$AGENT" test -x "$d" || fail "agent can enter $d (I4)"
done

echo "sandbox invariants ok: image build $img"
