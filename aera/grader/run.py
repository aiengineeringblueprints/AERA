"""Grade one run directory against its task's contract and write grade.json.

The grading function comes from the task kind's registration (``aera.grader.kinds``);
``deploy_run`` registers the kind of this repository; the grader of a new kind is imported below.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
from typing import Any

# The *_run modules register the graders; the check modules are patched by tests through this module.
from aera.grader import checks, deploy_run, docker_state  # noqa: F401
from aera.grader.common import compose_project, safe
from aera.grader.deploy_run import holdout_pair
from aera.grader.docker_state import Runner, default_runner
from aera.grader.kinds import grader_for
from aera.task import TaskConfig, load_task

__all__ = ["compose_project", "grade", "holdout_pair", "main", "safe"]

logger = logging.getLogger(__name__)
# Alias used by tests/example/test_grader_run.py.
_safe = safe


def grade(task: TaskConfig, run_dir: Path, run: Runner = default_runner, wait: bool = True) -> dict[str, Any]:
    """Grade with the task kind's grading function; writes grade.json in the run directory."""
    return grader_for(task.kind)(task, run_dir, run, wait)


def main() -> int:
    parser = argparse.ArgumentParser(description="Grade a run directory against the task contract.")
    parser.add_argument("--task-dir", required=True, type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--no-wait", action="store_true", help="Do not wait for the health endpoint")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = grade(load_task(args.task_dir), args.run_dir, wait=not args.no_wait)
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
