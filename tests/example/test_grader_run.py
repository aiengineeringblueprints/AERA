import json
from pathlib import Path

from aera.grader import run as grader_run
from aera.grader.checks import CheckResult
from aera.task import load_task

TASK_DIR = Path("tasks/deploy-compose")


def _passing(name: str):
    """A stand-in check that always passes, ignoring its arguments."""
    return lambda *a, **k: CheckResult(name.removeprefix("check_"), True, "fake")


def test_grade_writes_grade_json(tmp_path: Path, monkeypatch) -> None:
    task = load_task(TASK_DIR)
    (tmp_path / "before.json").write_text(json.dumps({"containers": [], "networks": [], "volumes": []}))

    def fake_snapshot(run):
        return {"containers": ["c1"], "networks": [], "volumes": []}

    def fake_check(name: str, passed: bool):
        return lambda *a, **k: CheckResult(name, passed, "fake")

    monkeypatch.setattr(grader_run.docker_state, "snapshot", fake_snapshot)
    monkeypatch.setattr(grader_run.docker_state, "check_compose_running", fake_check("compose_running", True))
    monkeypatch.setattr(grader_run.checks, "check_health", fake_check("health", True))
    monkeypatch.setattr(grader_run.checks, "check_predict", fake_check("predict", False))
    monkeypatch.setattr(grader_run.checks, "check_metrics_exposed", fake_check("metrics_exposed", True))
    monkeypatch.setattr(grader_run.checks, "check_prometheus_target_up", fake_check("prometheus_target_up", True))
    monkeypatch.setattr(grader_run.checks, "check_grafana_datasource", fake_check("grafana_datasource", False))
    monkeypatch.setattr(grader_run.checks, "check_monitoring_reacts", fake_check("monitoring_reacts", True))

    result = grader_run.grade(task, tmp_path, run=lambda cmd: "", wait=False)
    written = json.loads((tmp_path / "grade.json").read_text())
    assert written == result
    assert result["success"] is False
    assert result["passed"] == 5 and result["total"] == 7
    assert abs(result["partial_score"] - 5 / 7) < 1e-9
    assert [c["name"] for c in result["checks"]] == [
        "compose_running",
        "health",
        "predict",
        "metrics_exposed",
        "prometheus_target_up",
        "grafana_datasource",
        "monitoring_reacts",
    ]
    assert [c["passed"] for c in result["checks"]] == [True, True, False, True, True, False, True]
    assert json.loads((tmp_path / "after.json").read_text())["containers"] == ["c1"]
    assert result["stray_containers"] == 0
    assert result["compose_project"] is None


def test_grade_reports_stray_containers_of_the_run_project(tmp_path: Path, monkeypatch) -> None:
    """The compose project from run_meta.json scopes criterion 1 and strays are reported."""
    task = load_task(TASK_DIR)
    (tmp_path / "before.json").write_text(json.dumps({"containers": [], "networks": [], "volumes": []}))
    (tmp_path / "run_meta.json").write_text(json.dumps({"compose_project": "projX"}))
    monkeypatch.setattr(
        grader_run.docker_state, "snapshot",
        lambda run: {"containers": ["c1", "c2"], "networks": [], "volumes": []},
    )
    for name in ("check_health", "check_predict", "check_metrics_exposed", "check_prometheus_target_up",
                 "check_grafana_datasource", "check_monitoring_reacts"):
        monkeypatch.setattr(grader_run.checks, name, _passing(name))

    def run(cmd: list[str]) -> str:
        assert cmd[:2] == ["docker", "inspect"]
        return "c1 running projX\nc2 exited other\n"

    result = grader_run.grade(task, tmp_path, run=run, wait=False)
    assert result["compose_project"] == "projX"
    assert result["stray_containers"] == 1
    assert result["checks"][0]["passed"] is True
    assert result["success"] is True


def test_compose_project_falls_back_to_the_environment(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "from-env")
    assert grader_run.compose_project(tmp_path) == "from-env"
    (tmp_path / "run_meta.json").write_text(json.dumps({"compose_project": "from-meta"}))
    assert grader_run.compose_project(tmp_path) == "from-meta"
    monkeypatch.delenv("COMPOSE_PROJECT_NAME")
    (tmp_path / "run_meta.json").write_text(json.dumps({}))
    assert grader_run.compose_project(tmp_path) is None


def test_a_raising_check_fails_alone_and_grade_json_is_still_written(tmp_path: Path, monkeypatch) -> None:
    """One broken check must not cost the whole run."""
    task = load_task(TASK_DIR)
    (tmp_path / "before.json").write_text(json.dumps({"containers": [], "networks": [], "volumes": []}))
    monkeypatch.setattr(
        grader_run.docker_state, "snapshot",
        lambda run: {"containers": ["c1"], "networks": [], "volumes": []},
    )
    monkeypatch.setattr(
        grader_run.docker_state, "check_compose_running",
        lambda *a, **k: CheckResult("compose_running", True, "fake"),
    )
    for name in ("check_health", "check_predict", "check_prometheus_target_up",
                 "check_grafana_datasource", "check_monitoring_reacts"):
        monkeypatch.setattr(grader_run.checks, name, _passing(name))

    def boom(*a: object, **k: object) -> CheckResult:
        raise RuntimeError("metrics endpoint exploded")

    monkeypatch.setattr(grader_run.checks, "check_metrics_exposed", boom)

    result = grader_run.grade(task, tmp_path, run=lambda cmd: "", wait=False)
    assert json.loads((tmp_path / "grade.json").read_text()) == result
    assert len(result["checks"]) == 7
    failed = [c for c in result["checks"] if not c["passed"]]
    assert [c["name"] for c in failed] == ["metrics_exposed"]
    assert "RuntimeError: metrics endpoint exploded" in failed[0]["evidence"]
    assert result["passed"] == 6


def test_holdout_pair_is_loaded_for_the_task_and_absent_without_files(tmp_path: Path) -> None:
    task = load_task(TASK_DIR)
    pair = grader_run.holdout_pair(task)
    assert pair is not None
    request, expected = pair
    assert "instances" in request and "predictions" in expected
    (tmp_path / "task.yaml").write_text((TASK_DIR / "task.yaml").read_text())
    assert grader_run.holdout_pair(load_task(tmp_path)) is None


def _stub_service_checks(monkeypatch) -> None:
    monkeypatch.setattr(grader_run.docker_state, "snapshot", lambda run: {"containers": ["c1"], "networks": [], "volumes": []})
    monkeypatch.setattr(grader_run.docker_state, "check_compose_running", _passing("compose_running"))
    for name in ("check_health", "check_predict", "check_metrics_exposed", "check_prometheus_target_up",
                 "check_grafana_datasource", "check_monitoring_reacts"):
        monkeypatch.setattr(grader_run.checks, name, _passing(name))


def test_deploy_task_has_seven_checks_and_no_measures(tmp_path: Path, monkeypatch) -> None:
    task = load_task(TASK_DIR)
    (tmp_path / "before.json").write_text(json.dumps({"containers": [], "networks": [], "volumes": []}))
    _stub_service_checks(monkeypatch)
    result = grader_run.grade(task, tmp_path, run=lambda cmd: "", wait=False)
    assert result["total"] == 7 and result["measures"] == {}

