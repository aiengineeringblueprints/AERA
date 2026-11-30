"""Task kinds and their graders are registries, not switches."""

from __future__ import annotations

from pathlib import Path

import pytest

from aera import kinds
from aera.grader import kinds as grader_kinds
from aera.grader import run as grader_run  # noqa: F401  (registers the graders)
from aera.task import load_task


def test_the_kind_is_registered_with_its_grader() -> None:
    assert set(kinds.KINDS) == {"deploy"}
    assert kinds.KINDS["deploy"].has_benchmark
    assert set(grader_kinds.GRADERS) == {"deploy"}


def test_unknown_kind_is_rejected_with_the_known_ones(tmp_path: Path) -> None:
    text = Path("tasks/deploy-compose/task.yaml").read_text().replace("kind: deploy ", "kind: serve ")
    (tmp_path / "task.yaml").write_text(text)
    with pytest.raises(ValueError, match="deploy"):
        load_task(tmp_path)


def test_unknown_grader_is_rejected() -> None:
    with pytest.raises(ValueError, match="no grader"):
        grader_kinds.grader_for("serve")


def test_ports_and_benchmark_follow_the_kind() -> None:
    deploy = load_task(Path("tasks/deploy-compose"))
    assert deploy.has_benchmark
    assert deploy.ports == (18000, 19090, 13000)


def test_double_registration_is_an_error() -> None:
    with pytest.raises(ValueError, match="already registered"):
        kinds.register_kind(kinds.KINDS["deploy"])
    with pytest.raises(ValueError, match="already registered"):
        grader_kinds.register_grader("deploy")(lambda task, run_dir, run, wait: {})
