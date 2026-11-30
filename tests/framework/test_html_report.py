import json
from pathlib import Path

from aera.analysis import html_report

RESULT = {"type": "result", "subtype": "success", "num_turns": 3}


def make_run(root: Path, name: str, condition: str, success: bool, with_transcript: bool = True) -> Path:
    d = root / name
    (d / "workspace").mkdir(parents=True)
    (d / "run_meta.json").write_text(json.dumps({
        "run_id": name, "task": "deploy-compose", "condition": condition, "model": "m", "harness": "claude-code",
        "run_index": 1, "started_at": "2026-09-22T10:00:00+00:00", "framework_commit": "abc", "prompt_sha256": "p",
    }))
    (d / "grade.json").write_text(json.dumps({
        "success": success, "partial_score": 1.0 if success else 0.5, "passed": 7 if success else 3, "total": 7,
        "stray_containers": 0,
        "checks": [{"name": "health", "passed": True, "evidence": "HTTP 200"}, {"name": "predict", "passed": success, "evidence": "x"}],
    }))
    (d / "metrics.json").write_text(json.dumps({
        "num_turns": 5, "total_tokens": 1000, "total_cost_usd": 0.1, "wall_clock_seconds": 60.0,
        "blueprint_reads": 2 if condition.startswith("B") else 0, "needed_interaction": False, "subtype": "success",
        "tool_calls_by_name": {"Bash": 2}, "partial_score": 1.0,
    }))
    if with_transcript:
        ws = str(d / "workspace")
        events = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "docker compose up -d"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "1", "content": "boom", "is_error": True}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "2", "name": "Read", "input": {"file_path": ws + "/fixture/MODEL_CARD.md"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "2", "content": "ok", "is_error": False}]}},
            RESULT,
        ]
        (d / "transcript.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    return d


def test_tool_events_mark_errors_and_relative_paths(tmp_path: Path) -> None:
    d = make_run(tmp_path, "r1", "A-baseline", True)
    events = html_report.tool_events(d)
    assert [e["t"] for e in events] == ["Bash", "Read"]
    assert events[0]["e"] is True and events[1]["e"] is False
    assert events[1]["l"] == "fixture/MODEL_CARD.md"


def test_tool_label_strips_foreign_host_prefix() -> None:
    label = html_report._tool_label({"command": "cat /srv/x/runs/r9/workspace/app.py && ls /srv/x/runs/r9/prompt.txt"}, "r9")
    assert label == "cat app.py && ls prompt.txt"


def test_build_payload_and_render(tmp_path: Path) -> None:
    make_run(tmp_path, "r1", "A-baseline", False)
    make_run(tmp_path, "r2", "B-full", True, with_transcript=False)
    payload = html_report.build_payload(tmp_path, ["claude-code"])
    assert payload["n_runs"] == 2
    assert {c["condition"] for c in payload["cells"]} == {"A-baseline", "B-full"}
    assert payload["runs"][1]["events"] == []
    html = html_report.render(payload, "Test Title")
    assert "<title>Test Title</title>" in html
    assert '"run_id": "r1"' in html or '"run_id":"r1"' in html
    assert "</script>" in html and "<\\/script" not in json.dumps(payload)
    json.loads(html.split("const DATA = ", 1)[1].split(";\n", 1)[0])


def test_cli_writes_file(tmp_path: Path, monkeypatch) -> None:
    make_run(tmp_path / "runs", "r1", "A-baseline", True)
    out = tmp_path / "out" / "dashboard.html"
    monkeypatch.setattr("sys.argv", ["aera-html", "--runs-dir", str(tmp_path / "runs"), "--out", str(out), "--title", "T"])
    assert html_report.main() == 0
    assert out.stat().st_size > 5000


def test_build_payload_task_filter_drops_other_tasks(tmp_path: Path) -> None:
    make_run(tmp_path, "r1", "A-baseline", False)
    make_run(tmp_path, "r2", "B-full", True, with_transcript=False)
    meta = tmp_path / "r2" / "run_meta.json"
    data = json.loads(meta.read_text())
    meta.write_text(json.dumps({**data, "task": "other-task"}))
    payload = html_report.build_payload(tmp_path, ["claude-code"], task=data["task"])
    assert payload["n_runs"] == 1 and [r["run_id"] for r in payload["runs"]] == ["r1"]
    assert {c["condition"] for c in payload["cells"]} == {"A-baseline"}


def test_build_payload_with_requirements(tmp_path: Path) -> None:
    runs, task = tmp_path / "runs", tmp_path / "task"
    make_run(runs, "r1", "A-baseline", False)
    make_run(runs, "r2", "B-full", True)
    task.mkdir()
    (task / "task.yaml").write_text(
        "requirements:\n  source: catalog X\n  gate: health\n  items:\n"
        "    - {id: FR-04, name: Serving, checks: [health, predict]}\n"
    )
    payload = html_report.build_payload(runs, ["claude-code"], task_dir=task)
    req = payload["requirements"]
    assert req["source"] == "catalog X" and req["gate"] == "health"
    assert req["items"] == [{"id": "FR-04", "name": "Serving", "checks": ["health", "predict"], "column": "req_FR-04"}]
    rates = {r["condition"]: r["rate"] for r in req["rates"] if r["item"] == "req_FR-04"}
    assert rates == {"A-baseline": 0.0, "B-full": 1.0}
    assert {r["item"] for r in req["check_rates"]} == {"check_health", "check_predict"}
    assert any(t["item"] == "req_FR-04" and "holm_p" in t for t in req["tests"])
    assert {c["condition"]: c["mean_requirement_score"] for c in payload["cells"]} == {"A-baseline": 0.0, "B-full": 1.0}
    assert "Requirements" in html_report.render(payload, "t")


def test_build_payload_without_task_dir_has_no_requirements(tmp_path: Path) -> None:
    make_run(tmp_path, "r1", "A-baseline", False)
    assert html_report.build_payload(tmp_path, ["claude-code"])["requirements"] is None
