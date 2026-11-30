"""Shared helpers for the graders of the task kinds (avoids an import cycle)."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aera.grader.checks import CheckResult

logger = logging.getLogger(__name__)


def _load_json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text())
    return data


def safe(name: str, check: Callable[..., CheckResult], *args: Any) -> CheckResult:
    """Run one check and turn any exception into a failed result.

    Checks talk to a deployment the agent built, so any of them can fail in ways
    the check does not anticipate. A raising check must not cost the whole run:
    grade.json is written either way, with the exception as evidence.
    """
    try:
        return check(*args)
    except Exception as exc:
        logger.exception("check %s raised", name)
        return CheckResult(name, False, f"check raised: {type(exc).__name__}: {exc}")


def compose_project(run_dir: Path) -> str | None:
    """The Compose project the run used: run_meta.json, else the environment, else None.

    None means "grade every container created during the run".
    """
    meta_path = run_dir / "run_meta.json"
    if meta_path.exists():
        try:
            recorded = _load_json(meta_path).get("compose_project")
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("cannot read %s: %s", meta_path, exc)
            recorded = None
        if recorded:
            return str(recorded)
    return os.environ.get("COMPOSE_PROJECT_NAME") or None
