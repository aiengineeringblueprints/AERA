"""Snapshot Docker containers, networks, volumes and images; detect what a run created."""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aera.grader.checks import CheckResult

logger = logging.getLogger(__name__)
Runner = Callable[[list[str]], str]
KINDS = ("containers", "networks", "volumes", "images")
LIST_COMMANDS = {
    "containers": ["docker", "ps", "-aq", "--no-trunc"],
    "networks": ["docker", "network", "ls", "-q"],
    "volumes": ["docker", "volume", "ls", "-q"],
    # -a includes untagged (dangling) layers so that an agent's tag-less build shows up too.
    "images": ["docker", "image", "ls", "-aq", "--no-trunc"],
}
COMPOSE_PROJECT_LABEL = "com.docker.compose.project"
# Id, state and the Compose project label; the label field is empty or the Go
# template placeholder "<no value>" for containers that were not started by Compose.
INSPECT_FORMAT = '{{.Id}} {{.State.Status}} {{index .Config.Labels "' + COMPOSE_PROJECT_LABEL + '"}}'
NO_LABEL = "<no value>"
# Image id, Compose project label and comma-separated repo tags, "|"-separated.
IMAGE_INSPECT_FORMAT = (
    '{{.Id}}|{{index .Config.Labels "' + COMPOSE_PROJECT_LABEL + '"}}|{{join .RepoTags ","}}'
)


@dataclass(frozen=True)
class ContainerInfo:
    """State and Compose project of one container."""

    status: str
    project: str


@dataclass(frozen=True)
class ImageInfo:
    """Compose project label and repo tags of one image."""

    project: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class ImageCleanupPlan:
    """Images the cleanup may remove, and the ones it leaves alone with the reason."""

    remove: tuple[str, ...]
    skipped: tuple[tuple[str, str], ...]


def default_runner(cmd: list[str]) -> str:
    """Run a command and return its stdout; raise on non-zero exit."""
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def _lines(text: str) -> list[str]:
    return sorted({line.strip() for line in text.splitlines() if line.strip()})


def snapshot(run: Runner = default_runner) -> dict[str, list[str]]:
    """Return sorted ids of all containers, networks and volumes."""
    return {kind: _lines(run(LIST_COMMANDS[kind])) for kind in KINDS}


def new_items(before: dict[str, list[str]], after: dict[str, list[str]]) -> dict[str, list[str]]:
    """Items present in after but not in before, per kind."""
    return {kind: sorted(set(after.get(kind, [])) - set(before.get(kind, []))) for kind in KINDS}


def container_info(ids: list[str], run: Runner = default_runner) -> dict[str, ContainerInfo]:
    """Map container id to its state and Compose project label.

    The project is an empty string when the container carries no Compose label,
    and for runners that emit only id and state (older inspect formats).
    """
    if not ids:
        return {}
    output = run(["docker", "inspect", "--format", INSPECT_FORMAT, *ids])
    info: dict[str, ContainerInfo] = {}
    for line in output.splitlines():
        parts = line.strip().split(maxsplit=2)
        if len(parts) < 2:
            continue
        project = parts[2].strip() if len(parts) > 2 else ""
        info[parts[0]] = ContainerInfo(status=parts[1], project="" if project == NO_LABEL else project)
    return info


def container_states(ids: list[str], run: Runner = default_runner) -> dict[str, str]:
    """Map container id to its Docker state (running, exited, ...)."""
    return {cid: info.status for cid, info in container_info(ids, run).items()}


def check_compose_running(
    before: dict[str, list[str]],
    after: dict[str, list[str]],
    project: str | None = None,
    run: Runner = default_runner,
) -> CheckResult:
    """Every container of the run's Compose project is running; at least one exists.

    With ``project`` set, only containers carrying that ``com.docker.compose.project``
    label are graded. Containers created during the run under a different or absent
    project label (an ad-hoc ``docker run`` without ``--rm``, for example) are
    reported as strays in the evidence and in ``details`` but never fail the check.
    Without ``project`` every created container has to be running.
    """
    created = new_items(before, after)["containers"]
    if not created:
        return CheckResult("compose_running", False, "no containers were created during the run")
    try:
        info = container_info(created, run)
    except subprocess.CalledProcessError as exc:
        return CheckResult("compose_running", False, f"docker inspect failed: {exc}")
    if project:
        scoped = [cid for cid in created if cid in info and info[cid].project == project]
    else:
        scoped = list(created)
    stray = [cid for cid in created if cid not in scoped]
    details = {"stray_containers": len(stray), "stray_ids": [cid[:12] for cid in stray]}
    suffix = f"; stray={[cid[:12] for cid in stray]}" if stray else ""
    if not scoped:
        evidence = f"no container of compose project {project!r} was created{suffix}"
        return CheckResult("compose_running", False, evidence, details)
    not_running = {cid[:12]: info[cid].status if cid in info else "missing" for cid in scoped}
    not_running = {cid: state for cid, state in not_running.items() if state != "running"}
    if not_running:
        return CheckResult("compose_running", False, f"not running: {not_running}{suffix}", details)
    return CheckResult("compose_running", True, f"{len(scoped)} containers running{suffix}", details)


def write_snapshot(path: Path, snap: dict[str, list[str]]) -> None:
    path.write_text(json.dumps(snap, indent=2) + "\n")


def read_snapshot(path: Path) -> dict[str, list[str]]:
    data: dict[str, list[str]] = json.loads(path.read_text())
    return data


def container_images(ids: list[str], run: Runner = default_runner) -> set[str]:
    """Image ids (full sha256) the given containers were created from."""
    if not ids:
        return set()
    output = run(["docker", "inspect", "--format", "{{.Image}}", *ids])
    return {line.strip() for line in output.splitlines() if line.strip()}


def image_info(ids: list[str], run: Runner = default_runner) -> dict[str, ImageInfo]:
    """Map image id to its Compose project label and repo tags.

    The project is empty for images without the label; tags are empty for dangling images.
    Images are inspected one by one: ``docker image inspect`` fails for the whole call when a
    single id no longer exists (``compose down --rmi local`` removes some just before), and
    a vanished image simply has nothing left to clean up.
    """
    outputs: list[str] = []
    for image in ids:
        try:
            outputs.append(run(["docker", "image", "inspect", "--format", IMAGE_INSPECT_FORMAT, image]))
        except subprocess.CalledProcessError:
            logger.info("image %s no longer exists, skipping", image[:19])
    info: dict[str, ImageInfo] = {}
    for line in "\n".join(outputs).splitlines():
        parts = line.strip().split("|", 2)
        if len(parts) < 3 or not parts[0]:
            continue
        project = "" if parts[1] == NO_LABEL else parts[1].strip()
        tags = tuple(tag for tag in parts[2].split(",") if tag and tag != NO_LABEL)
        info[parts[0]] = ImageInfo(project=project, tags=tags)
    return info


def _tagged_for_project(tags: tuple[str, ...], project: str) -> bool:
    """True when a repo tag follows Compose's ``<project>-<service>`` (or ``_``) naming, or names
    the project as a repository path segment (``<registry>/<project>/<name>``)."""
    return any(
        tag.startswith((f"{project}-", f"{project}_")) or f"/{project}/" in tag for tag in tags
    )


def image_ref_belongs_to_project(image_ref: str, project: str) -> bool:
    """True when a container's image reference is one of the run's own images.

    Attributes an unlabelled container the agent started with ``docker run`` on its own image
    (for example from ``<registry>/<project>/<name>:test``); another user's container never runs an image under the run's unique project name.
    """
    return _tagged_for_project((image_ref,), project)


# The preflight reserves the framework's image prefix: no other user names images aera-*, so an image created
# during a run under it is the run's, also when the agent chose the name itself.
STUDY_IMAGE_PREFIX = "aera-"



def _study_named(tag: str) -> bool:
    """True for a aera-* name that is not another run's project name (those are aera-<stamp>-<i>...)."""
    rest = tag[len(STUDY_IMAGE_PREFIX):]
    return tag.startswith(STUDY_IMAGE_PREFIX) and bool(rest) and not rest[0].isdigit()


def plan_image_cleanup(
    created: list[str],
    infos: dict[str, ImageInfo],
    project: str,
    used_by_run: set[str],
) -> ImageCleanupPlan:
    """Decide which images created during a run belong to it and may be removed.

    An image is attributed to the run when it carries the run's Compose project label,
    when a repo tag follows Compose's ``<project>-<service>`` naming, or when a container
    of the run was created from it, or when a tag carries the reserved ``aera-`` prefix. Images labelled with another project are foreign;
    images with none of these marks are left alone as well, because on a shared host a
    colleague may have built them during the run. Both groups are reported as skipped.
    """
    remove: list[str] = []
    skipped: list[tuple[str, str]] = []
    for image in created:
        info = infos.get(image, ImageInfo(project="", tags=()))
        if info.project and info.project != project:
            skipped.append((image, f"foreign compose project {info.project}"))
        elif (info.project == project or _tagged_for_project(info.tags, project) or image in used_by_run
              or any(_study_named(tag) for tag in info.tags)):
            remove.append(image)
        else:
            skipped.append((image, "not attributable to this run"))
    return ImageCleanupPlan(remove=tuple(remove), skipped=tuple(skipped))
