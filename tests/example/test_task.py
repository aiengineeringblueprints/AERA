from pathlib import Path

import pytest

from aera.task import load_task

TASK_DIR = Path("tasks/deploy-compose")


def test_load_task_reads_contract() -> None:
    task = load_task(TASK_DIR)
    assert task.id == "deploy-compose"
    assert task.kind == "deploy"
    assert task.root == TASK_DIR.resolve()
    assert task.fixture_dir == TASK_DIR.resolve() / "fixture"
    assert task.budgets.max_turns == 80
    assert task.contract.model_port == 18000
    assert task.contract.model_url == "http://127.0.0.1:18000"
    assert task.contract.endpoints.predict == "/predict"
    assert task.contract.requests_metric == "inference_requests_total"
    assert task.contract.predict_compare == "exact"
    assert task.grader.load_requests == 20
    assert task.grader.bench_concurrency == 5


def test_load_task_rejects_bad_compare(tmp_path: Path) -> None:
    text = (TASK_DIR / "task.yaml").read_text().replace("predict_compare: exact", "predict_compare: fuzzy")
    (tmp_path / "task.yaml").write_text(text)
    with pytest.raises(ValueError, match="predict_compare"):
        load_task(tmp_path)


def test_holdout_dir_is_outside_the_fixture() -> None:
    task = load_task(TASK_DIR)
    assert task.holdout_dir == TASK_DIR.resolve() / "holdout"
    assert (task.holdout_dir / "holdout_request.json").is_file()
    assert (task.holdout_dir / "holdout_response.json").is_file()


def test_load_task_accepts_approx_compare(tmp_path: Path) -> None:
    text = (TASK_DIR / "task.yaml").read_text().replace("predict_compare: exact", "predict_compare: approx")
    (tmp_path / "task.yaml").write_text(text)
    assert load_task(tmp_path).contract.predict_compare == "approx"


def test_warm_images_are_read_and_default_to_empty(tmp_path: Path) -> None:
    assert load_task(TASK_DIR).warm_images == (
        "python:3.12-slim", "prom/prometheus:latest", "grafana/grafana:latest",
    )
    lines = (TASK_DIR / "task.yaml").read_text().splitlines(keepends=True)
    without = [line for line in lines if "warm_images" not in line and not line.startswith("  - ")]
    (tmp_path / "task.yaml").write_text("".join(without))
    assert load_task(tmp_path).warm_images == ()


def test_prometheus_wait_seconds_is_required_and_read() -> None:
    assert load_task(TASK_DIR).grader.prometheus_wait_seconds == 90


def test_load_task_rejects_a_grader_without_the_prometheus_wait(tmp_path: Path) -> None:
    text = (TASK_DIR / "task.yaml").read_text().replace("  prometheus_wait_seconds: 90\n", "")
    (tmp_path / "task.yaml").write_text(text)
    with pytest.raises(ValueError, match="prometheus_wait_seconds"):
        load_task(tmp_path)


def test_ports_are_the_contract_ports_plus_extra_ports(tmp_path: Path) -> None:
    assert load_task(TASK_DIR).ports == (18000, 19090, 13000)
    (tmp_path / "task.yaml").write_text((TASK_DIR / "task.yaml").read_text() + "extra_ports: [15000]\n")
    assert load_task(tmp_path).ports == (18000, 19090, 13000, 15000)


def test_reference_known_gaps_are_read(tmp_path: Path) -> None:
    assert load_task(TASK_DIR).reference_known_gaps == ()
    text = (TASK_DIR / "task.yaml").read_text() + "reference:\n  known_gaps: [grafana_datasource]\n"
    (tmp_path / "task.yaml").write_text(text)
    assert load_task(tmp_path).reference_known_gaps == ("grafana_datasource",)
