"""The requirement mapping and the funnel of each task name checks its grader really runs."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from aera.analysis import requirements
from aera.analysis.figures import load_funnel
from aera.task import load_task

# The grader modules whose ``safe("<name>", ...)`` calls name a kind's checks. Add your kind here.
GRADER_SOURCES = {
    "deploy": (Path("aera/grader/deploy_run.py"),),
}
TASKS = sorted(p.parent.name for p in Path("tasks").glob("*/task.yaml"))


@pytest.mark.parametrize("task", TASKS)
def test_task_requirements_name_real_checks(task: str) -> None:
    spec = requirements.load_requirements(Path("tasks") / task)
    assert spec is not None
    kind = load_task(Path("tasks") / task).kind
    source = "\n".join(p.read_text() for p in GRADER_SOURCES[kind])
    graded = {f"check_{name}" for name in re.findall(r'_?safe\(\s*"([a-z_]+)"', source)}
    named = {c for r in spec.items for c in r.checks} | ({spec.gate} if spec.gate else set())
    named |= {c for stage in load_funnel(Path("tasks") / task) for c in stage.checks}
    assert named <= graded, named - graded
