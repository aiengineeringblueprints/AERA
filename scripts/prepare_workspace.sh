#!/usr/bin/env bash
# Build a fresh run directory: workspace with fixture + condition overlay, settings, prompt, snapshot, meta.
set -euo pipefail
RUN_DIR="$1"; TASK_ID="$2"; CONDITION="$3"; MODEL="$4"; HARNESS="$5"; RUN_INDEX="$6"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TASK_DIR="$REPO_ROOT/tasks/$TASK_ID"; COND_DIR="$REPO_ROOT/conditions/$CONDITION"
WORKSPACE="$RUN_DIR/workspace"

mkdir -p "$WORKSPACE/fixture"
cp -r "$TASK_DIR/fixture/." "$WORKSPACE/fixture/"
# The fixture generator (split seed and share) and its bytecode cache are not part of the task.
rm -f "$WORKSPACE"/fixture/make_*fixture.py
rm -rf "$WORKSPACE"/fixture/__pycache__
# The condition's material: conditions/<c>/overlay is copied whole into the workspace, whatever the task.
if [ -d "$COND_DIR/overlay" ]; then cp -r "$COND_DIR/overlay/." "$WORKSPACE/"; fi
mkdir -p "$WORKSPACE/.claude"
if [ -f "$REPO_ROOT/harness/$HARNESS/settings.json" ]; then
  # Two copies: one the agent can see (and could edit, which is then visible in
  # the diff) and one outside the workspace that launch.sh passes via --settings.
  cp "$REPO_ROOT/harness/$HARNESS/settings.json" "$WORKSPACE/.claude/settings.json"
  cp "$REPO_ROOT/harness/$HARNESS/settings.json" "$RUN_DIR/claude-settings.json"
  # The copy inherits the mode of the source, which the sandbox closes to the agent user
  # (guest_put_repo); the agent CLI reads this file, so open it again. It holds deny rules only.
  chmod 0644 "$RUN_DIR/claude-settings.json"
fi
# OpenCode: the config goes next to the workspace only (launch.sh passes it via OPENCODE_CONFIG);
# a project opencode.json would take precedence over it, so the workspace starts without one.
if [ -f "$REPO_ROOT/harness/$HARNESS/opencode.json" ]; then
  cp "$REPO_ROOT/harness/$HARNESS/opencode.json" "$RUN_DIR/opencode-config.json"
  chmod 0644 "$RUN_DIR/opencode-config.json"   # read by the agent CLI, see above
fi

# Task prompt, then the harness note (how the session runs; the same for every condition,
# added after headless agents ended their session while waiting for background jobs), then
# the condition's suffix.
HARNESS_SUFFIX="$REPO_ROOT/harness/$HARNESS/prompt_suffix.md"
[ -f "$HARNESS_SUFFIX" ] || HARNESS_SUFFIX=/dev/null
cat "$TASK_DIR/prompt.md" "$HARNESS_SUFFIX" "$COND_DIR/prompt_suffix.md" > "$RUN_DIR/prompt.txt"

# Part of the initial commit, so that `git add -A` in run.sh keeps virtual
# environments and caches out of the diff metrics of the run.
cat > "$WORKSPACE/.gitignore" <<'IGNORE'
.venv/
venv/
env/
node_modules/
__pycache__/
*.pyc
.pytest_cache/
.mypy_cache/
mlruns/
mlartifacts/
output/
IGNORE

( cd "$WORKSPACE" && git init -q && git add -A && git -c user.name=aera -c user.email=aera@local commit -qm "initial workspace" )

# Inside the sandbox the agent user owns its workspace (isolation contract I4); on the host
# AERA_AGENT_USER is unset and nothing changes. Only the agent CLI harnesses switch user: the
# reference and fake harnesses run as the harness user and must keep writing the workspace.
if [ -n "${AERA_AGENT_USER:-}" ] && { [ "$HARNESS" = "claude-code" ] || [ "$HARNESS" = "opencode" ]; }; then
  sudo chown -R "$AERA_AGENT_USER:" "$WORKSPACE"
fi

( cd "$REPO_ROOT" && uv run python -c "from aera.grader import docker_state as d; from pathlib import Path; import sys; d.write_snapshot(Path(sys.argv[1]), d.snapshot())" "$RUN_DIR/before.json" )

dir_hash() { ( cd "$1" && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16 ); }
if [ -d "$COND_DIR/overlay" ]; then overlay_hash="$(dir_hash "$COND_DIR/overlay")"; else overlay_hash="none"; fi
( cd "$REPO_ROOT" && uv run python - "$RUN_DIR" "$TASK_ID" "$CONDITION" "$MODEL" "$HARNESS" "$RUN_INDEX" "$overlay_hash" "$REPO_ROOT" "${COMPOSE_PROJECT_NAME:-}" <<'PY'
import hashlib, json, os, platform, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
run_dir, task, cond, model, harness, idx, overlay_hash, root, compose_project = sys.argv[1:]
def out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
    except Exception as exc:
        return f"unavailable: {exc}"
prompt = Path(run_dir, "prompt.txt").read_bytes()
settings = Path.home() / ".claude" / "settings.json"
def listing(path):
    """Names inside a host Claude Code directory, so contamination is visible in the data."""
    try:
        return sorted(p.name for p in path.iterdir())
    except OSError:
        return []
def settings_keys(path):
    """Top-level keys of the host's Claude Code settings, so contamination is visible in the data."""
    try:
        return sorted(json.loads(path.read_text()))
    except (OSError, ValueError):
        return None
claude_home = Path.home() / ".claude"
# Inside the sandbox the agent CLI is installed for the agent user only (launch.sh runs it there).
agent = os.environ.get("AERA_AGENT_USER")
claude_version_cmd = (["sudo", "-n", "-u", agent, f"/home/{agent}/.local/bin/claude", "--version"] if agent
                      else ["claude", "--version"])
meta = {
    "run_id": Path(run_dir).name, "task": task, "condition": cond, "model": model, "harness": harness,
    "run_index": int(idx), "started_at": datetime.now(timezone.utc).isoformat(),
    "compose_project": compose_project or None,
    "prompt_sha256": hashlib.sha256(prompt).hexdigest(), "overlay_sha256_16": overlay_hash,
    # AERA_FRAMEWORK_COMMIT names the commit when the framework runs from a copy without .git.
    "framework_commit": os.environ.get("AERA_FRAMEWORK_COMMIT") or out(["git", "-C", root, "rev-parse", "--short", "HEAD"]),
    "harness_version": out(claude_version_cmd) if harness == "claude-code" else harness,
    "docker_version": out(["docker", "--version"]),
    "compose_version": out(["docker", "compose", "version", "--short"]),
    "host": platform.node(), "uname": platform.platform(),
    # Key names only: the file may hold tokens, and run_meta.json is copied into results/.
    "global_claude_settings_keys": settings_keys(settings),
    # Image cache state at the start of the run; a cold cache costs wall clock.
    "docker_images": out(["docker", "images", "--digests", "--format",
                          "{{.Repository}}:{{.Tag}} {{.Digest}}"]).splitlines(),
    "host_claude_dirs": {
        "agents": listing(claude_home / "agents"),
        "commands": listing(claude_home / "commands"),
        "plugins_cache": listing(claude_home / "plugins" / "cache"),
    },
}
Path(run_dir, "run_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
PY
)
echo "workspace ready: $WORKSPACE"
