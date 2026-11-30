"""Registry of grading functions per task kind (the counterpart of ``aera.kinds``)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from aera.grader.docker_state import Runner
from aera.task import TaskConfig

GradeFn = Callable[[TaskConfig, Path, Runner, bool], dict[str, Any]]
GRADERS: dict[str, GradeFn] = {}


def register_grader(kind: str) -> Callable[[GradeFn], GradeFn]:
    """Decorator: the grading function of a task kind ``(task, run_dir, run, wait) -> grade``."""

    def decorator(fn: GradeFn) -> GradeFn:
        if kind in GRADERS:
            raise ValueError(f"grader for kind {kind!r} is already registered")
        GRADERS[kind] = fn
        return fn

    return decorator


def grader_for(kind: str) -> GradeFn:
    try:
        return GRADERS[kind]
    except KeyError:
        raise ValueError(f"no grader registered for task kind {kind!r} (known: {tuple(GRADERS)})") from None
