import json
from pathlib import Path

import pytest

from aera.analysis import usage
from aera.analysis.usage import Decision, Usage, Window

NOW = 1_790_000_000


def rate_event(five: float, seven: float, five_reset: int = NOW + 3600, seven_reset: int = NOW + 86400,
               status: str = "allowed") -> dict:
    return {"type": "rate_limit_event", "rate_limit_info": {
        "status": status, "resetsAt": five_reset, "rateLimitType": "five_hour",
        "unifiedWindows": {"five_hour": {"utilization": five, "resetsAt": five_reset},
                           "seven_day": {"utilization": seven, "resetsAt": seven_reset}}}}


def write(path: Path, events: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
    return path


def test_last_event_wins(tmp_path: Path) -> None:
    t = write(tmp_path / "t.jsonl", [rate_event(0.10, 0.2), {"type": "assistant"}, rate_event(0.42, 0.3)])
    assert usage.last_usage(t) == Usage(Window(0.42, NOW + 3600), Window(0.3, NOW + 86400))


def test_top_level_fields_when_unified_windows_missing(tmp_path: Path) -> None:
    event = {"type": "rate_limit_event", "rate_limit_info": {
        "status": "allowed_warning", "rateLimitType": "five_hour", "utilization": 0.95, "resetsAt": NOW + 60}}
    t = write(tmp_path / "t.jsonl", [event])
    assert usage.last_usage(t) == Usage(Window(0.95, NOW + 60), None)


@pytest.mark.parametrize("content", ["", "not json\n", json.dumps({"type": "result"}) + "\n"])
def test_no_usage_information(tmp_path: Path, content: str) -> None:
    t = tmp_path / "t.jsonl"
    t.write_text(content)
    assert usage.last_usage(t) is None


def test_missing_transcript_is_no_information(tmp_path: Path) -> None:
    assert usage.last_usage(tmp_path / "absent.jsonl") is None


def test_unknown_usage_runs() -> None:
    assert usage.decide(None, pause_at=0.8, now=NOW).action == "run"


def test_below_threshold_runs() -> None:
    assert usage.decide(Usage(Window(0.79, NOW + 60), Window(0.5, NOW + 9)), 0.8, NOW).action == "run"


def test_five_hour_at_threshold_waits_until_reset_plus_margin() -> None:
    decision = usage.decide(Usage(Window(0.8, NOW + 600), Window(0.5, NOW + 86400)), 0.8, NOW, margin_s=120)
    assert decision == Decision("wait", NOW + 720, "five_hour utilization 0.80 >= 0.80")


def test_five_hour_window_already_reset_runs() -> None:
    assert usage.decide(Usage(Window(0.95, NOW - 10), None), 0.8, NOW).action == "run"


def test_seven_day_at_threshold_stops_even_if_five_hour_is_low() -> None:
    decision = usage.decide(Usage(Window(0.1, NOW + 60), Window(0.85, NOW + 86400)), 0.8, NOW)
    assert decision.action == "stop" and "seven_day" in decision.reason


def test_seven_day_window_already_reset_runs() -> None:
    assert usage.decide(Usage(Window(0.1, NOW + 60), Window(0.99, NOW - 1)), 0.8, NOW).action == "run"


def test_cli_prints_one_decision_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tmp_path / "transcript.jsonl", [rate_event(0.9, 0.2)])
    assert usage.main([str(tmp_path), "--pause-at", "0.8", "--now", str(NOW), "--margin", "0"]) == 0
    assert capsys.readouterr().out == f"wait {NOW + 3600} five_hour utilization 0.90 >= 0.80\n"


def test_cli_without_transcript_prints_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert usage.main([str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("run ")
