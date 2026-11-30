"""Grading of ``deploy`` tasks: the seven service checks."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from aera.grader import checks, docker_state
from aera.grader.common import compose_project, safe
from aera.grader.docker_state import Runner, default_runner
from aera.grader.kinds import register_grader
from aera.task import TaskConfig

logger = logging.getLogger(__name__)


def _load_json(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text())
    return data


def holdout_pair(task: TaskConfig) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The hold-out request/response pair of a task, or None when it has none."""
    request_path = task.holdout_dir / "holdout_request.json"
    response_path = task.holdout_dir / "holdout_response.json"
    if not (request_path.exists() and response_path.exists()):
        logger.info("no hold-out pair in %s; grading the fixture sample only", task.holdout_dir)
        return None
    return _load_json(request_path), _load_json(response_path)


@register_grader("deploy")
def grade_deploy(task: TaskConfig, run_dir: Path, run: Runner = default_runner, wait: bool = True) -> dict[str, Any]:
    """Run a deploy task's checks, write after.json and grade.json, return the grade.

    Seven service checks, all of which must pass.
    """
    if task.contract is None:
        raise ValueError(f"task {task.id} has no deployment contract (kind={task.kind})")
    contract = task.contract
    project = compose_project(run_dir)
    logger.info("grading compose project: %s", project or "<all created containers>")
    before = docker_state.read_snapshot(run_dir / "before.json")
    after = docker_state.snapshot(run)
    docker_state.write_snapshot(run_dir / "after.json", after)
    request_body = _load_json(task.fixture_dir / "sample_request.json")
    expected = _load_json(task.fixture_dir / "expected_response.json")
    holdout = holdout_pair(task)

    if wait:
        healthy = checks.wait_for_health(
            contract.model_url, contract.endpoints.health, task.grader.startup_wait_seconds
        )
        logger.info("health after wait: %s", healthy)

    results = [
        safe("compose_running", docker_state.check_compose_running, before, after, project, run),
        safe("health", checks.check_health, contract.model_url, contract.endpoints.health),
        safe(
            "predict", checks.check_predict, contract.model_url, contract.endpoints.predict,
            request_body, expected, contract.predict_compare, holdout,
        ),
        safe(
            "metrics_exposed", checks.check_metrics_exposed,
            contract.model_url, contract.endpoints.metrics, contract.requests_metric,
        ),
        safe(
            "prometheus_target_up", checks.check_prometheus_target_up,
            contract.prometheus_url, contract.requests_metric, task.grader.prometheus_wait_seconds,
        ),
        safe(
            "grafana_datasource", checks.check_grafana_datasource,
            contract.grafana_url, contract.grafana_user, contract.grafana_password,
        ),
        safe(
            "monitoring_reacts", checks.check_monitoring_reacts,
            contract.model_url,
            contract.endpoints.metrics,
            contract.endpoints.predict,
            contract.requests_metric,
            request_body,
            task.grader.load_requests,
        ),
    ]
    passed = sum(1 for r in results if r.passed)
    compose_details = next((r.details for r in results if r.name == "compose_running"), None) or {}
    report: dict[str, Any] = {
        "success": passed == len(results),
        "partial_score": passed / len(results),
        "passed": passed,
        "total": len(results),
        "compose_project": project,
        # Non-scoring: containers created during the run that belong to no or to
        # another Compose project. High values point at host contamination.
        "stray_containers": int(compose_details.get("stray_containers", 0)),
        "checks": [{"name": r.name, "passed": r.passed, "evidence": r.evidence} for r in results],
        # Non-scoring measures a kind may record besides its checks (name -> number); none here.
        "measures": {},
    }
    (run_dir / "grade.json").write_text(json.dumps(report, indent=2) + "\n")
    for r in results:
        logger.info("%-22s %s  %s", r.name, "PASS" if r.passed else "FAIL", r.evidence[:120])
    return report
