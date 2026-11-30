#!/usr/bin/env bash
# Remove only what the run created: compose project down, then diff-based removal of
# containers, networks, volumes and images, then the BuildKit cache.
#
# Images matter for validity: an agent that finds a previous run's serving image on the
# host can `FROM` it and skip the hard part of the task, and a Dockerfile identical to an
# earlier run's (condition B) would hit the layer cache while condition A never does.
# Set AERA_KEEP_BUILD_CACHE=1 to skip the (host-wide) `docker builder prune`.
set -euo pipefail

# True if any conventional compose file name exists directly under $1.
compose_file_exists() {
  local dir="$1" name
  for name in docker-compose.yml docker-compose.yaml compose.yml compose.yaml; do
    [ -f "$dir/$name" ] && return 0
  done
  return 1
}

# True if something listens on TCP port $1.
port_busy() {
  [ -n "$(ss -ltnH "sport = :$1" 2>/dev/null)" ]
}

# Kill host processes (not containers) that listen on the given ports. An agent may start
# a server outside Docker; preflight would refuse the next run, so end it here.
# Preflight found these ports free before the run, but only processes of the current user
# are touched: SIGTERM, up to 10 s for the port to close, then SIGKILL. Never fails.
kill_port_listeners() {
  local port pid pids owner waited
  for port in "$@"; do
    pids="$(ss -ltnpH "sport = :$port" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u || true)"
    if [ -z "$pids" ]; then
      if port_busy "$port"; then
        echo "port $port: busy, listener pid not visible to $(id -un), not killed"
      else
        echo "port $port: free"
      fi
      continue
    fi
    for pid in $pids; do
      owner="$(ps -o user= -p "$pid" 2>/dev/null | tr -d ' ' || true)"
      if [ "$owner" != "${USER:-$(id -un)}" ]; then
        echo "port $port: pid $pid owned by ${owner:-unknown}, not killed"
        continue
      fi
      echo "port $port: sending SIGTERM to pid $pid"
      kill "$pid" 2>/dev/null || true
      waited=0
      while port_busy "$port" && [ "$waited" -lt 10 ]; do
        sleep 1
        waited=$((waited + 1))
      done
      if port_busy "$port"; then
        echo "port $port: still busy after ${waited} s, sending SIGKILL to pid $pid"
        kill -9 "$pid" 2>/dev/null || true
        sleep 1
        if port_busy "$port"; then
          echo "port $port still busy after SIGKILL"
        else
          echo "port $port freed after SIGKILL"
        fi
      else
        echo "port $port freed after ${waited} s"
      fi
    done
  done
  return 0
}

# Only run the cleanup itself when this file is executed, not when it is
# sourced (e.g. by tests/framework/test_cleanup_compose_detection.sh to reuse the
# compose_file_exists helper without needing RUN_DIR or Docker).
if [ "${BASH_SOURCE[0]}" = "${0}" ]; then
  # Without the project name the label check below cannot tell the run's own
  # resources from a foreign stack, so refuse before touching Docker at all.
  : "${COMPOSE_PROJECT_NAME:?cleanup requires COMPOSE_PROJECT_NAME}"
  # AERA_CLEANUP_LOG: a recovery re-run (scripts/preflight_recovery.sh) keeps the original cleanup.log.
  RUN_DIR="$1"; WORKSPACE="$RUN_DIR/workspace"; LOG="${AERA_CLEANUP_LOG:-$RUN_DIR/cleanup.log}"
  REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  : > "$LOG"
  if compose_file_exists "$WORKSPACE"; then
    # --rmi local also drops the images Compose built for the project (those without a
    # custom tag); pulled images such as prom/prometheus keep their tag and stay warm.
    # --profile '*' includes services behind a profile, which some Compose versions skip otherwise. A Compose that rejects '*' falls
    # back to the plain call; the diff-based removal below catches whatever survives.
    ( cd "$WORKSPACE" && { docker compose --profile '*' down -v --remove-orphans --rmi local \
        || docker compose down -v --remove-orphans --rmi local; } ) >> "$LOG" 2>&1 || true
  fi
  # An agent may start a server directly on the host, outside
  # Docker; preflight would then refuse the next run because the port is still bound.
  # A run directory without a task in run_meta.json is skipped instead of failing the cleanup.
  TASK_ID="$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('task', ''))" "$RUN_DIR/run_meta.json")"
  if [ -n "$TASK_ID" ]; then
    task_ports="$(cd "$REPO_ROOT" && uv run python -c "from aera.task import load_task; import sys; print(' '.join(str(p) for p in load_task(sys.argv[1]).ports))" "tasks/$TASK_ID")"
    kill_port_listeners $task_ports >> "$LOG" 2>&1
  else
    echo "run_meta.json has no task key; skipping port cleanup" >> "$LOG"
  fi
  ( cd "$REPO_ROOT" && uv run python - "$RUN_DIR" >> "$LOG" 2>&1 <<'PY'
import os, subprocess, sys
from pathlib import Path
from aera.grader import docker_state as d
run_dir = Path(sys.argv[1])
project = os.environ["COMPOSE_PROJECT_NAME"]
before = d.read_snapshot(run_dir / "before.json")
created = d.new_items(before, d.snapshot())
LABEL = "com.docker.compose.project"
INSPECT = {
    "container": (["docker", "inspect"], '{{index .Config.Labels "%s"}}' % LABEL),
    "network": (["docker", "network", "inspect"], '{{index .Labels "%s"}}' % LABEL),
    "volume": (["docker", "volume", "inspect"], '{{index .Labels "%s"}}' % LABEL),
}
def owner(kind, ident):
    """Compose project a resource belongs to; empty when it carries no label."""
    base, fmt = INSPECT[kind]
    r = subprocess.run([*base, "--format", fmt, ident], capture_output=True, text=True)
    value = r.stdout.strip()
    return "" if r.returncode != 0 or value == "<no value>" else value
def ours(kind, ident):
    """True when a resource belongs to this run: its Compose label, or, for an unlabelled
    container, an image reference under the run's project (the agent's own `docker run`)."""
    label = owner(kind, ident)
    if label or kind != "container":
        return label == project
    r = subprocess.run(["docker", "inspect", "--format", "{{.Config.Image}}", ident], capture_output=True, text=True)
    return r.returncode == 0 and d.image_ref_belongs_to_project(r.stdout.strip(), project)
# Image ids of the run's own containers (its Compose project), taken before they disappear; images
# of foreign containers started during the run are not attributed to it.
used_images = d.container_images([c for c in created["containers"] if ours("container", c)])
def rm(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(" ".join(cmd), "->", r.returncode, (r.stdout + r.stderr).strip()[:200])
def remove(kind, ident, cmd):
    """Remove a resource only when it carries this run's Compose project label.

    Resources without a label cannot be attributed to the run: on a shared host another user may
    start a container with `docker run` while a run is active, and the snapshot diff cannot tell it
    from the agent's. They are logged
    and left in place, unless an unlabelled container runs one of the run's own images (`ours`);
    any other leftover the agent created outside Compose shows up in the next preflight.
    """
    if not ours(kind, ident):
        label = owner(kind, ident)
        reason = "foreign compose project %s" % label if label else "no compose label (not attributable to the run)"
        print("SKIP %s: %s %s" % (reason, kind, ident))
        return
    rm(cmd)
for cid in created["containers"]:
    remove("container", cid, ["docker", "rm", "-f", cid])
for net in created["networks"]:
    remove("network", net, ["docker", "network", "rm", net])
for vol in created["volumes"]:
    remove("volume", vol, ["docker", "volume", "rm", "-f", vol])
# Images the run built or pulled; only those attributable to the run are removed.
plan = d.plan_image_cleanup(created["images"], d.image_info(created["images"]), project, used_images)
for image, reason in plan.skipped:
    print("SKIP image %s: %s" % (image[:19], reason))
for image in plan.remove:
    rm(["docker", "image", "rm", "-f", image])
left = d.new_items(before, d.snapshot())
# Only what this run owns counts as left over; unlabelled resources of other users are not ours.
for kind, key in (("container", "containers"), ("network", "networks"), ("volume", "volumes")):
    left[key] = [i for i in left[key] if ours(kind, i)]
left["images"] = [image for image in left["images"] if image not in dict(plan.skipped)]
print("remaining after cleanup:", left)
PY
  )
  # Cold BuildKit cache for the next run, whatever its condition. Host-wide by nature,
  # hence the opt-out for hosts where somebody else's build cache must survive.
  if [ "${AERA_KEEP_BUILD_CACHE:-0}" = "1" ]; then
    echo "build cache kept (AERA_KEEP_BUILD_CACHE=1)" >> "$LOG"
  else
    docker builder prune -af >> "$LOG" 2>&1 || echo "builder prune failed (continuing)" >> "$LOG"
  fi
fi
