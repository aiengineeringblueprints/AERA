import json
from pathlib import Path

from aera.analysis import extract
from aera.harness import opencode_transcript as oc


def step_start() -> dict:
    return {"type": "step_start", "sessionID": "s", "timestamp": 1, "part": {"type": "step-start"}}


def tool(name: str, inp: dict, status: str = "completed", output: str = "ok", exit_code: int | None = 0,
         call_id: str = "c1") -> dict:
    state: dict = {"status": status, "input": inp, "output": output, "title": name, "time": {"start": 1, "end": 2}}
    if exit_code is not None:
        state["metadata"] = {"exit": exit_code, "output": output}
    if status == "error":
        state = {"status": "error", "input": inp, "error": output, "time": {"start": 1, "end": 2}}
    return {"type": "tool_use", "sessionID": "s", "timestamp": 2, "part": {"type": "tool", "tool": name, "callID": call_id, "state": state}}


def text(t: str) -> dict:
    return {"type": "text", "sessionID": "s", "timestamp": 3, "part": {"type": "text", "text": t}}


def step_finish(reason: str, inp: int = 100, out: int = 10, cache_read: int = 5, cost: float = 0.01) -> dict:
    return {"type": "step_finish", "sessionID": "s", "timestamp": 4, "part": {
        "type": "step-finish", "reason": reason, "cost": cost,
        "tokens": {"total": inp + out, "input": inp, "output": out, "reasoning": 0, "cache": {"write": 2, "read": cache_read}}}}


EVENTS = [
    step_start(),
    tool("skill", {"name": "mlops-training"}, call_id="c1"),
    tool("bash", {"command": "ls /nonexistent"}, output="No such file", exit_code=2, call_id="c2"),
    tool("bash", {"command": "killall bash"}, status="error", output="rule prevents this", exit_code=None, call_id="c3"),
    tool("write", {"filePath": "/w/train.py", "content": "x"}, exit_code=None, call_id="c4"),
    step_finish("tool-calls"),
    step_start(),
    text("All done."),
    step_finish("stop", inp=200, out=20, cache_read=7, cost=0.02),
]


def test_convert_maps_tools_errors_and_result() -> None:
    transcript, result = oc.convert(EVENTS, exit_code=0)
    uses = [b for e in transcript if e["type"] == "assistant" for b in e["message"]["content"] if b["type"] == "tool_use"]
    assert [u["name"] for u in uses] == ["Skill", "Bash", "Bash", "Write"]
    assert uses[3]["input"]["file_path"] == "/w/train.py"  # Claude Code's key, so blueprint reads are recognised
    errors = {b["tool_use_id"]: b["is_error"] for e in transcript if e["type"] == "user" for b in e["message"]["content"]}
    assert errors == {"c1": False, "c2": True, "c3": True, "c4": False}
    assert result["type"] == "result" and result["subtype"] == "success" and result["is_error"] is False
    assert result["num_turns"] == 2 and result["result"] == "All done."
    assert result["usage"] == {"input_tokens": 300, "output_tokens": 30, "cache_creation_input_tokens": 4,
                               "cache_read_input_tokens": 12}
    assert abs(result["total_cost_usd"] - 0.03) < 1e-9
    assert transcript[0] == {"type": "system", "subtype": "init", "harness": "opencode",
                             "tools": [], "mcp_servers": [], "slash_commands": []}


def test_killed_run_has_no_result_event() -> None:
    transcript, result = oc.convert(EVENTS[:6], exit_code=124)
    assert result is None and all(e["type"] != "result" for e in transcript)


def test_run_that_stopped_without_final_answer_is_an_error() -> None:
    _, result = oc.convert(EVENTS[:6], exit_code=0)
    assert result is not None and result["subtype"] == "error_during_execution" and result["is_error"] is True


def test_provider_error_event_is_reported_as_api_error() -> None:
    events = [step_start(), {"type": "error", "sessionID": "s", "error": {"name": "APIError", "data": {"message": "429 rate limit exceeded"}}}]
    _, result = oc.convert(events, exit_code=1)
    assert result is not None and result["is_error"] is True and result["terminal_reason"] == "api_error"
    assert "rate limit" in result["result"]


def test_converted_run_feeds_the_metric_extraction(tmp_path: Path) -> None:
    raw = tmp_path / "opencode.jsonl"
    raw.write_text("\n".join(json.dumps(e) for e in EVENTS) + "\nnot json\n")
    assert oc.main([str(raw), str(tmp_path), "0"]) == 0
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 0, "wall_clock_seconds": 3.0}))
    (tmp_path / "diff_stat.txt").write_text("")
    m = extract.extract_metrics(tmp_path)
    assert m["subtype"] == "success" and m["num_turns"] == 2 and m["skill_calls"] == 1
    assert m["bash_calls"] == 2 and m["bash_calls_failed"] == 2 and m["total_tokens"] == 346
