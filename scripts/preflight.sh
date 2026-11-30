#!/usr/bin/env bash
# Verify the machine a run executes on is in a clean, known state before the run.
# AERA_SANDBOX selects where that is: "vm" (default) is a disposable sandbox VM, "host" this host.
set -euo pipefail
if [ $# -lt 2 ]; then
  echo "usage: preflight.sh HARNESS TASK_DIR [MODEL]" >&2
  exit 2
fi
HARNESS="$1"; TASK_DIR="$2"; MODEL="${3:-}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

fail() { echo "PREFLIGHT FAIL: $*" >&2; exit 1; }

# True if $1 exists and contains at least one entry.
dir_not_empty() { [ -d "$1" ] && [ -n "$(ls -A "$1" 2>/dev/null)" ]; }

# True if $1 exists and contains at least one subdirectory (installed plugins).
has_subdir() { [ -d "$1" ] && [ -n "$(find "$1" -mindepth 1 -maxdepth 1 -type d -print -quit 2>/dev/null)" ]; }

# Inside the per-run VM the isolation contract is checked first. The host checks below run as
# well: on a freshly booted overlay they hold by construction and verify exactly that.
case "${AERA_SANDBOX:-vm}" in
  vm) "$REPO_ROOT/scripts/sandbox/check_invariants.sh";;
  host) ;;
  *) fail "AERA_SANDBOX must be vm or host, not '${AERA_SANDBOX}'";;
esac

command -v docker >/dev/null || fail "docker not found"
docker compose version >/dev/null 2>&1 || fail "docker compose v2 not available"
command -v uv >/dev/null || fail "uv not found"

if [ "$HARNESS" = "claude-code" ]; then
  # Inside the sandbox the CLI belongs to the agent user; its home is not traversable by the
  # harness user, so the existence test runs as the agent.
  command -v claude >/dev/null \
    || { [ -n "${AERA_AGENT_USER:-}" ] && sudo -n -u "$AERA_AGENT_USER" test -x "/home/$AERA_AGENT_USER/.local/bin/claude"; } \
    || fail "claude not found"
fi
if [ "$HARNESS" = "opencode" ]; then
  OPENCODE_BIN="${OPENCODE_BIN:-$HOME/.opencode/bin/opencode}"
  if [ ! -x "$OPENCODE_BIN" ] && [ -n "${AERA_AGENT_USER:-}" ]; then
    OPENCODE_BIN="/home/$AERA_AGENT_USER/.opencode/bin/opencode"
  fi
  [ -x "$OPENCODE_BIN" ] \
    || { [ -n "${AERA_AGENT_USER:-}" ] && sudo -n -u "$AERA_AGENT_USER" test -x "$OPENCODE_BIN"; } \
    || fail "opencode not found at $OPENCODE_BIN (set OPENCODE_BIN, or rebuild the sandbox image with AERA_OPENCODE_VERSION)"
  for f in opencode.json opencode.jsonc AGENTS.md; do
    if [ -e "$HOME/.config/opencode/$f" ]; then fail "global $HOME/.config/opencode/$f exists; move it away"; fi
  done
  for d in agent agents command commands plugin plugins; do
    if dir_not_empty "$HOME/.config/opencode/$d"; then fail "$HOME/.config/opencode/$d is not empty"; fi
  done
  if dir_not_empty "$HOME/.agents/skills"; then fail "$HOME/.agents/skills is not empty"; fi
  # Credentials come from the environment or AERA_OPENCODE_ENV (see harness/opencode/launch.sh).
  env_file="${AERA_OPENCODE_ENV:-$HOME/.config/aera/opencode.env}"
  has_var() { [ -n "${!1:-}" ] || { [ -f "$env_file" ] && grep -q "^$1=." "$env_file"; }; }
  case "$MODEL" in
    anthropic/*) has_var ANTHROPIC_API_KEY || fail "ANTHROPIC_API_KEY not set (environment or $env_file)";;
    openai/*) has_var OPENAI_API_KEY || fail "OPENAI_API_KEY not set (environment or $env_file)";;
    local/*) has_var AERA_LOCAL_BASE_URL || fail "AERA_LOCAL_BASE_URL not set (environment or $env_file)";;
    "") ;;
    *) fail "unknown OpenCode provider in model $MODEL";;
  esac
fi
# Host configuration both harnesses read: Claude Code's global files, OpenCode reads ~/.claude/skills
# as well, and both load CLAUDE.md / AGENTS.md from the ancestors of the working directory.
if [ "$HARNESS" = "claude-code" ] || [ "$HARNESS" = "opencode" ]; then
  if [ -e "$HOME/.claude/CLAUDE.md" ]; then
    fail "global $HOME/.claude/CLAUDE.md exists; move it away for a clean condition A"
  fi
  for d in skills agents commands; do
    if dir_not_empty "$HOME/.claude/$d"; then
      hint=""
      [ -d "$HOME/.claude/$d/synced" ] && hint=" (synced/ means claude.ai skill sync is on: set syncClaudeAiSkills=false in ~/.claude/settings.json and delete it)"
      fail "$HOME/.claude/$d is not empty; move it away$hint"
    fi
  done
  if dir_not_empty "$HOME/.config/opencode/skills"; then fail "$HOME/.config/opencode/skills is not empty"; fi
  for d in cache marketplaces; do
    if has_subdir "$HOME/.claude/plugins/$d"; then
      fail "plugins are installed in $HOME/.claude/plugins/$d; remove them for a clean condition A"
    fi
  done
  # Claude Code reads CLAUDE.md and AGENTS.md from every ancestor of its working
  # directory, so any such file above the repository would leak into every run.
  dir="$REPO_ROOT"
  while :; do
    for name in CLAUDE.md AGENTS.md; do
      if [ -e "$dir/$name" ]; then fail "$dir/$name would be loaded into every run; move it away"; fi
    done
    [ "$dir" = "/" ] && break
    dir="$(dirname "$dir")"
  done
fi

cd "$REPO_ROOT"
ports="$(uv run python -c "from aera.task import load_task; import sys; print(' '.join(str(p) for p in load_task(sys.argv[1]).ports))" "$TASK_DIR")"
for port in $ports; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then fail "port $port is in use"; fi
done

leftover_containers="$(docker ps -a --format '{{.Names}}' | grep '^aera-' || true)"
if [ -n "$leftover_containers" ]; then fail "containers from a previous run still exist: $(echo "$leftover_containers" | tr '\n' ' ')"; fi
# Compose-built images are named aera-<run>-<service>.
if docker image ls --format '{{.Repository}}' | grep -qE '^aera-'; then
  fail "images from a previous run still exist (aera-*); remove them with: docker image rm \$(docker image ls -q 'aera-*')"
fi

# Every run starts with a cold BuildKit cache, so a Dockerfile that repeats an earlier
# run's (condition B always does) gets no head start. Host-wide; AERA_KEEP_BUILD_CACHE=1 skips it.
if [ "${AERA_KEEP_BUILD_CACHE:-0}" = "1" ]; then
  echo "build cache kept (AERA_KEEP_BUILD_CACHE=1)"
else
  docker builder prune -af >/dev/null 2>&1 || fail "docker builder prune failed"
  echo "build cache pruned"
fi

# Warm the image cache so that a pull does not land in whichever run is first.
# Idempotent: an image that is already local is only revalidated.
warm_images="$(uv run python -c "from aera.task import load_task; import sys; print('\n'.join(load_task(sys.argv[1]).warm_images))" "$TASK_DIR")"
# Pulled for the host's platform: an agent may have re-tagged one for another architecture.
host_platform="linux/$(docker version --format '{{.Server.Arch}}')"
for image in $warm_images; do
  if docker pull -q --platform "$host_platform" "$image" >/dev/null 2>&1; then
    echo "warm image ok: $image"
  else
    echo "warm image unavailable (continuing): $image" >&2
  fi
done

# Builders an agent created (docker buildx create) keep running BuildKit containers across runs.
extra_builders="$(docker buildx ls --format '{{.Name}}' 2>/dev/null | grep -vx 'default' | sed 's/^ *\\_.*//' | grep -v '^$' || true)"
[ -z "$extra_builders" ] || fail "buildx builders left by a previous run: $(echo "$extra_builders" | tr '\n' ' ')"

# Builds install packages from PyPI inside containers. A TLS-intercepting network (self-signed
# certificate in the chain) lets the host's pip work but breaks every `docker build`, which
# would fail one condition silently while the other rides the layer cache. Check from inside a
# container, with the standard library only, against the index host AND the file host: a
# firewall may intercept files.pythonhosted.org while pypi.org passes. An HTTP error
# status still proves the TLS connection worked. AERA_SKIP_NET_CHECK=1 skips the check.
if [ "${AERA_SKIP_NET_CHECK:-0}" = "1" ]; then
  echo "container network check skipped (AERA_SKIP_NET_CHECK=1)"
else
  net_image="${AERA_NET_CHECK_IMAGE:-python:3.12-slim}"
  net_check='
import sys, urllib.error, urllib.request
failed = []
for url in ("https://pypi.org/simple/pip/", "https://files.pythonhosted.org/packages/"):
    try:
        urllib.request.urlopen(url, timeout=20)
    except urllib.error.HTTPError:
        pass  # the TLS handshake and the request worked; the status code is irrelevant here
    except Exception as exc:  # noqa: BLE001 - report whatever broke the connection
        failed.append(f"{url}: {exc}")
if failed:
    sys.exit("; ".join(failed))
'
  if ! net_error="$(timeout 90 docker run --rm "$net_image" python -c "$net_check" 2>&1)"; then
    net_last="$(printf '%s\n' "$net_error" | tail -1)"
    fail "PyPI is not reachable from inside a container ($net_image): $net_last. A self-signed certificate means the network intercepts TLS; wait for the network to be fixed or set AERA_SKIP_NET_CHECK=1 knowingly"
  fi
  echo "container network ok: pypi.org and files.pythonhosted.org reachable from $net_image"
fi
echo "preflight ok"
