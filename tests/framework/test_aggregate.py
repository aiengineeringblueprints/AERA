import json
from pathlib import Path

from aera.analysis import aggregate


def make_run(root: Path, name: str, condition: str, success: bool, cost: float, with_bench: bool) -> None:
    d = root / name
    d.mkdir(parents=True)
    (d / "run_meta.json").write_text(json.dumps({
        "run_id": name, "task": "deploy-compose", "condition": condition, "model": "m", "harness": "fake",
        "run_index": 1, "started_at": "2026-09-22T10:00:00+00:00", "framework_commit": "abc", "prompt_sha256": "p",
    }))
    (d / "grade.json").write_text(json.dumps({
        "success": success, "partial_score": 1.0 if success else 0.5, "passed": 7 if success else 3, "total": 7,
        "checks": [{"name": "health", "passed": True, "evidence": ""}, {"name": "predict", "passed": success, "evidence": ""}],
    }))
    (d / "metrics.json").write_text(json.dumps({
        "num_turns": 5, "total_cost_usd": cost, "tool_calls_by_name": {"Bash": 2}, "needed_interaction": False,
    }))
    if with_bench:
        (d / "benchmark.json").write_text(json.dumps({"p95_latency_ms": 12.0}))


def test_aggregate_builds_one_row_per_run(tmp_path: Path) -> None:
    make_run(tmp_path, "r1", "A-baseline", False, 1.0, False)
    make_run(tmp_path, "r2", "B-full", True, 0.5, True)
    (tmp_path / "junk").mkdir()
    df = aggregate.aggregate(tmp_path)
    assert list(df["run_id"]) == ["r1", "r2"]
    assert bool(df.loc[df.run_id == "r2", "check_predict"].item()) is True
    assert df.loc[df.run_id == "r2", "bench_p95_latency_ms"].item() == 12.0
    assert "tool_calls_by_name" not in df.columns
    assert df["total_cost_usd"].sum() == 1.5
    assert list(df.columns[:3]) == ["run_id", "task", "condition"]


def test_cli_writes_csv(tmp_path: Path, monkeypatch) -> None:
    make_run(tmp_path / "runs", "r1", "A-baseline", True, 0.1, False)
    out = tmp_path / "out" / "results.csv"
    monkeypatch.setattr("sys.argv", ["aera-aggregate", "--runs-dir", str(tmp_path / "runs"), "--out", str(out)])
    assert aggregate.main() == 0
    assert out.read_text().splitlines()[0].startswith("run_id,task,condition")


def test_corrupt_json_yields_row_with_missing_values(tmp_path: Path, caplog) -> None:
    """Corrupt JSON in one run doesn't prevent aggregation of other runs."""
    # Create a good run
    make_run(tmp_path, "r1", "A-baseline", True, 0.1, False)
    # Create a run with corrupt metrics.json
    d = tmp_path / "r2"
    d.mkdir()
    (d / "run_meta.json").write_text(json.dumps({
        "run_id": "r2", "task": "deploy-compose", "condition": "B-broken", "model": "m", "harness": "fake",
        "run_index": 1, "started_at": "2026-09-22T10:00:00+00:00", "framework_commit": "abc", "prompt_sha256": "p",
    }))
    (d / "grade.json").write_text(json.dumps({"success": False, "partial_score": 0.5}))
    (d / "metrics.json").write_text("{ invalid json ]")  # Corrupt JSON
    # Aggregation should still work
    df = aggregate.aggregate(tmp_path)
    assert len(df) == 2
    assert list(df["run_id"]) == ["r1", "r2"]
    # r2 should still have its run_id and metadata
    r2_row = df.loc[df.run_id == "r2"].iloc[0]
    assert r2_row["run_id"] == "r2"
    assert r2_row["task"] == "deploy-compose"
    # Warning should be logged
    assert "Failed to load JSON from" in caplog.text
    assert "metrics.json" in caplog.text


def test_harness_filter_keeps_only_the_named_harnesses(tmp_path: Path) -> None:
    make_run(tmp_path, "r1", "A-baseline", True, 0.1, False)
    df = aggregate.aggregate(tmp_path)
    assert list(aggregate.filter_harnesses(df, ["claude-code"])["run_id"]) == []
    assert list(aggregate.filter_harnesses(df, ["fake"])["run_id"]) == ["r1"]
    assert list(aggregate.filter_harnesses(df, None)["run_id"]) == ["r1"]


def test_cli_warns_about_synthetic_harness_rows(tmp_path: Path, monkeypatch, caplog) -> None:
    make_run(tmp_path / "runs", "r1", "A-baseline", True, 0.1, False)  # harness "fake"
    out = tmp_path / "results.csv"
    monkeypatch.setattr("sys.argv", ["aera-aggregate", "--runs-dir", str(tmp_path / "runs"), "--out", str(out)])
    assert aggregate.main() == 0
    assert "synthetic harness rows" in caplog.text


def test_cli_harness_option_drops_those_rows(tmp_path: Path, monkeypatch, caplog) -> None:
    make_run(tmp_path / "runs", "r1", "A-baseline", True, 0.1, False)  # harness "fake"
    out = tmp_path / "results.csv"
    monkeypatch.setattr(
        "sys.argv",
        ["aera-aggregate", "--runs-dir", str(tmp_path / "runs"), "--out", str(out), "--harness", "claude-code"],
    )
    assert aggregate.main() == 0
    assert "synthetic harness rows" not in caplog.text
    assert len(out.read_text().splitlines()) == 1


def test_checks_without_a_name_are_skipped(tmp_path: Path, caplog) -> None:
    make_run(tmp_path, "r1", "A-baseline", True, 0.1, False)
    grade = json.loads((tmp_path / "r1" / "grade.json").read_text())
    grade["checks"].append({"passed": True, "evidence": "no name"})
    grade["stray_containers"] = 2
    (tmp_path / "r1" / "grade.json").write_text(json.dumps(grade))
    row = aggregate.run_row(tmp_path / "r1")
    assert row["check_health"] is True
    assert row["stray_containers"] == 2
    assert "check without a name" in caplog.text


def test_filter_since_keeps_only_newer_runs(tmp_path: Path) -> None:
    make_run(tmp_path, "old", "A-baseline", True, 0.1, False)
    make_run(tmp_path, "new", "A-baseline", True, 0.1, False)
    (tmp_path / "new" / "run_meta.json").write_text(
        (tmp_path / "new" / "run_meta.json").read_text().replace("2026-09-22T10:00:00+00:00", "2026-09-23T10:00:00+00:00")
    )
    df = aggregate.aggregate(tmp_path)
    assert list(aggregate.filter_since(df, "2026-09-23T00:00:00Z")["run_id"]) == ["new"]
    assert len(aggregate.filter_since(df, None)) == 2


def test_cli_since_filters_rows(tmp_path: Path, monkeypatch) -> None:
    make_run(tmp_path / "runs", "old", "A-baseline", True, 0.1, False)
    make_run(tmp_path / "runs", "new", "A-baseline", True, 0.1, False)
    meta = tmp_path / "runs" / "new" / "run_meta.json"
    meta.write_text(meta.read_text().replace("2026-09-22T10:00:00+00:00", "2026-09-23T10:00:00+00:00"))
    out = tmp_path / "results.csv"
    monkeypatch.setattr("sys.argv", ["aera-aggregate", "--runs-dir", str(tmp_path / "runs"), "--since", "2026-09-23T00:00:00Z", "--out", str(out)])
    assert aggregate.main() == 0
    assert out.read_text().count("\n") == 2  # header + one row


def test_filter_task_keeps_only_that_task(tmp_path: Path) -> None:
    make_run(tmp_path, "other", "A-baseline", True, 0.1, False)
    make_run(tmp_path, "iris", "A-baseline", True, 0.1, False)
    meta = tmp_path / "other" / "run_meta.json"
    meta.write_text(meta.read_text().replace('"task": "deploy-compose"', '"task": "other-task"'))
    df = aggregate.aggregate(tmp_path)
    assert list(aggregate.filter_task(df, "other-task")["run_id"]) == ["other"]
    assert len(aggregate.filter_task(df, None)) == 2


def test_cli_task_filters_rows(tmp_path: Path, monkeypatch) -> None:
    make_run(tmp_path / "runs", "other", "A-baseline", True, 0.1, False)
    make_run(tmp_path / "runs", "iris", "A-baseline", True, 0.1, False)
    meta = tmp_path / "runs" / "other" / "run_meta.json"
    meta.write_text(meta.read_text().replace('"task": "deploy-compose"', '"task": "other-task"'))
    out = tmp_path / "results.csv"
    monkeypatch.setattr("sys.argv", [
        "aera-aggregate", "--runs-dir", str(tmp_path / "runs"), "--task", "other-task", "--out", str(out),
    ])
    assert aggregate.main() == 0
    rows = out.read_text().splitlines()
    assert len(rows) == 2 and rows[1].startswith("other,other-task,")


def test_filter_until_keeps_only_older_runs(tmp_path: Path) -> None:
    make_run(tmp_path, "old", "A-baseline", True, 0.1, False)
    make_run(tmp_path, "new", "A-baseline", True, 0.1, False)
    meta = tmp_path / "new" / "run_meta.json"
    meta.write_text(meta.read_text().replace("2026-09-22T10:00:00+00:00", "2026-09-23T10:00:00+00:00"))
    df = aggregate.aggregate(tmp_path)
    assert list(aggregate.filter_until(df, "2026-09-23T00:00:00Z")["run_id"]) == ["old"]
    assert len(aggregate.filter_until(df, None)) == 2


def test_cli_until_bounds_a_finished_batch(tmp_path: Path, monkeypatch) -> None:
    """Re-analysing an old batch must not pick up later runs of the same task and harness."""
    make_run(tmp_path / "runs", "old", "A-baseline", True, 0.1, False)
    make_run(tmp_path / "runs", "new", "A-baseline", True, 0.1, False)
    meta = tmp_path / "runs" / "new" / "run_meta.json"
    meta.write_text(meta.read_text().replace("2026-09-22T10:00:00+00:00", "2026-09-23T10:00:00+00:00"))
    out = tmp_path / "results.csv"
    monkeypatch.setattr("sys.argv", [
        "aera-aggregate", "--runs-dir", str(tmp_path / "runs"), "--since", "2026-09-22T00:00:00Z",
        "--until", "2026-09-23T00:00:00Z", "--out", str(out),
    ])
    assert aggregate.main() == 0
    assert out.read_text().count("\n") == 2 and "old" in out.read_text()


def test_measures_are_flattened_into_ops_columns(tmp_path: Path) -> None:
    make_run(tmp_path, "r1", "A-baseline", True, 0.1, False)
    grade = json.loads((tmp_path / "r1" / "grade.json").read_text())
    grade["measures"] = {"recovery_seconds": 41.0, "image_size_bytes": 5.0}
    (tmp_path / "r1" / "grade.json").write_text(json.dumps(grade))
    row = aggregate.run_row(tmp_path / "r1")
    assert row["ops_recovery_seconds"] == 41.0 and row["ops_image_size_bytes"] == 5.0
    assert "measures" not in row
