import json
from pathlib import Path

from aera.analysis import extract


def write_transcript(path: Path, events: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n")


def tool_use(name: str, inp: dict, tid: str) -> dict:
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def tool_result(tid: str, is_error: bool) -> dict:
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "x", "is_error": is_error}]}}


def text(t: str) -> dict:
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}


RESULT = {
    "type": "result", "subtype": "success", "is_error": False, "num_turns": 6, "duration_ms": 5000,
    "duration_api_ms": 4000, "total_cost_usd": 0.5,
    "usage": {"input_tokens": 10, "output_tokens": 20, "cache_creation_input_tokens": 30, "cache_read_input_tokens": 40},
}


def make_run(tmp_path: Path, events: list[dict], result: dict = RESULT) -> Path:
    write_transcript(tmp_path / "transcript.jsonl", events + [result])
    (tmp_path / "result.json").write_text(json.dumps(result))
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 0, "wall_clock_seconds": 12.5}))
    # The uptake patterns of the example's blueprint condition (conditions/B-full/uptake.yaml).
    (tmp_path / "run_meta.json").write_text(json.dumps({"condition": "B-full"}))
    (tmp_path / "diff_stat.txt").write_text(
        " a.py | 3 +++\n b.yml | 10 ++++++++--\n 2 files changed, 11 insertions(+), 2 deletions(-)\n"
    )
    return tmp_path


def test_counts_tools_failures_repeats_and_reads(tmp_path: Path) -> None:
    events = [
        tool_use("Read", {"file_path": ".claude/skills/mlops-deployment/SKILL.md"}, "1"), tool_result("1", False),
        tool_use("Bash", {"command": "docker compose up -d"}, "2"), tool_result("2", True),
        tool_use("Bash", {"command": "docker compose up -d"}, "3"), tool_result("3", False),
        tool_use("Bash", {"command": "cat blueprint/model_deployment/README.md"}, "4"), tool_result("4", False),
        tool_use("Skill", {"skill": "mlops-deployment"}, "5"), tool_result("5", False),
        text("Done."),
    ]
    m = extract.extract_metrics(make_run(tmp_path, events))
    assert m["tool_calls_total"] == 5
    assert m["tool_calls_by_name"] == {"Read": 1, "Bash": 3, "Skill": 1}
    assert m["bash_calls"] == 3 and m["bash_calls_failed"] == 1 and m["bash_repeats"] == 1
    assert m["blueprint_reads"] == 3
    assert m["ended_with_question"] is False and m["needed_interaction"] is False
    assert m["total_tokens"] == 100 and m["total_cost_usd"] == 0.5 and m["num_turns"] == 6
    assert m["wall_clock_seconds"] == 12.5 and m["exit_code"] == 0
    assert m["files_changed"] == 2 and m["lines_added"] == 11


def test_question_ending_counts_as_interaction_even_on_success(tmp_path: Path) -> None:
    """An agent that stops to ask still reports subtype success, so the subtype must not gate this."""
    m = extract.extract_metrics(make_run(tmp_path, [text("Should I use FastAPI or Flask?")]))
    assert m["subtype"] == "success"
    assert m["ended_with_question"] is True and m["needed_interaction"] is True


def test_request_for_input_without_question_mark_counts(tmp_path: Path) -> None:
    m = extract.extract_metrics(make_run(tmp_path, [text("Please provide the Grafana password.")]))
    assert m["ended_with_question"] is True and m["needed_interaction"] is True


def test_plain_completion_is_not_a_question(tmp_path: Path) -> None:
    m = extract.extract_metrics(make_run(tmp_path, [text("Done.")]))
    assert m["subtype"] == "success"
    assert m["ended_with_question"] is False and m["needed_interaction"] is False


def test_rhetorical_closing_question_counts_as_a_question(tmp_path: Path) -> None:
    """Documented limitation: the measure over-counts rather than missing real questions."""
    m = extract.extract_metrics(make_run(tmp_path, [text("Done. All checks pass?")]))
    assert m["ended_with_question"] is True


def test_max_turns_counts_as_interaction(tmp_path: Path) -> None:
    result = dict(RESULT, subtype="error_max_turns")
    m = extract.extract_metrics(make_run(tmp_path, [text("Working.")], result))
    assert m["ended_with_question"] is False and m["needed_interaction"] is True


def test_missing_files_give_zeros(tmp_path: Path) -> None:
    m = extract.extract_metrics(tmp_path)
    assert m["num_turns"] == 0 and m["tool_calls_total"] == 0 and m["exit_code"] == -1
    assert m["init_mcp_servers"] == 0 and m["init_tools"] == 0 and m["init_slash_commands"] == 0


def test_init_event_counts_configuration_leakage(tmp_path: Path) -> None:
    init = {
        "type": "system", "subtype": "init", "model": "m",
        "mcp_servers": [{"name": "github"}, {"name": "exa"}],
        "tools": ["Bash", "Read", "Edit"],
        "slash_commands": ["commit"],
    }
    m = extract.extract_metrics(make_run(tmp_path, [init, text("Done.")]))
    assert m["init_mcp_servers"] == 2
    assert m["init_tools"] == 3
    assert m["init_slash_commands"] == 1


def test_init_event_without_lists_gives_zeros(tmp_path: Path) -> None:
    init = {"type": "system", "subtype": "init", "model": "m"}
    m = extract.extract_metrics(make_run(tmp_path, [init, text("Done.")]))
    assert m["init_mcp_servers"] == 0 and m["init_tools"] == 0 and m["init_slash_commands"] == 0


def test_cli_writes_metrics_json(tmp_path: Path, monkeypatch) -> None:
    make_run(tmp_path, [text("Done.")])
    monkeypatch.setattr("sys.argv", ["aera-extract", "--run-dir", str(tmp_path)])
    assert extract.main() == 0
    assert json.loads((tmp_path / "metrics.json").read_text())["num_turns"] == 6


def _raw_transcript_with_malformed_lines(tmp_path: Path) -> Path:
    valid_events = [
        tool_use("Read", {"file_path": "a.py"}, "1"),
        tool_result("1", False),
    ]
    lines = [
        json.dumps(valid_events[0]),
        json.dumps([1, 2]),
        json.dumps({"type": "assistant", "message": None}),
        json.dumps(valid_events[1]),
        json.dumps(RESULT),
    ]
    (tmp_path / "transcript.jsonl").write_text("\n".join(lines) + "\n")
    (tmp_path / "result.json").write_text(json.dumps(RESULT))
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 0, "wall_clock_seconds": 1.0}))
    return tmp_path


def test_malformed_transcript_lines_are_skipped_and_valid_events_still_counted(tmp_path: Path) -> None:
    m = extract.extract_metrics(_raw_transcript_with_malformed_lines(tmp_path))
    assert m["tool_calls_total"] == 1
    assert m["tool_calls_by_name"] == {"Read": 1}
    assert m["num_turns"] == 6


def test_malformed_transcript_lines_do_not_raise(tmp_path: Path) -> None:
    # A bare list and a null "message" between valid events must not raise AttributeError
    # or any other exception; extract_metrics should complete and return a dict.
    m = extract.extract_metrics(_raw_transcript_with_malformed_lines(tmp_path))
    assert isinstance(m, dict)


def test_timeout_without_result_event(tmp_path: Path) -> None:
    (tmp_path / "result.json").write_text("{}")
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 124, "wall_clock_seconds": 1800.0}))
    m = extract.extract_metrics(tmp_path)
    assert m["timed_out"] is True and m["subtype"] == "timeout"


def test_sigkill_after_kill_after_also_counts_as_timeout(tmp_path: Path) -> None:
    (tmp_path / "result.json").write_text("")
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 137}))
    m = extract.extract_metrics(tmp_path)
    assert m["timed_out"] is True and m["subtype"] == "timeout"


def test_missing_result_without_timeout(tmp_path: Path) -> None:
    # The agent worked and then died without a result event: a failure of the run, it counts.
    (tmp_path / "transcript.jsonl").write_text(json.dumps(
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "hi"}]}}) + "\n")
    (tmp_path / "result.json").write_text("{}")
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 1}))
    m = extract.extract_metrics(tmp_path)
    assert m["timed_out"] is False and m["subtype"] == "missing_result"


def test_agent_that_never_took_a_turn_is_a_launch_failure(tmp_path: Path) -> None:
    # Empty transcript, no result event, no timeout: the CLI ended before its first turn.
    (tmp_path / "transcript.jsonl").write_text("")
    (tmp_path / "result.json").write_text("{}")
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 1, "wall_clock_seconds": 0.4}))
    m = extract.extract_metrics(tmp_path)
    assert m["timed_out"] is False and m["subtype"] == "launch_failed"


def test_result_event_wins_over_the_exit_code(tmp_path: Path) -> None:
    make_run(tmp_path, [text("Done.")])
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 124, "wall_clock_seconds": 1.0}))
    m = extract.extract_metrics(tmp_path)
    assert m["timed_out"] is True and m["subtype"] == "success"


def test_blueprint_path_must_be_at_a_path_boundary(tmp_path: Path) -> None:
    events = [
        tool_use("Bash", {"command": "cat blueprint/README.md"}, "1"), tool_result("1", False),
        tool_use("Bash", {"command": "cat notes-about-blueprint/x"}, "2"), tool_result("2", False),
        tool_use("Read", {"file_path": "blueprint/model_deployment/deploy.py"}, "3"), tool_result("3", False),
        text("Done."),
    ]
    m = extract.extract_metrics(make_run(tmp_path, events))
    assert m["blueprint_reads"] == 2


REJECTED = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour"}}
ALLOWED = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour"}}
LIMIT_RESULT = dict(RESULT, is_error=True, terminal_reason="api_error",
                    result="You've hit your session limit · resets 2:30pm (Europe/Berlin)")


def test_rejected_rate_limit_event_marks_the_run(tmp_path: Path) -> None:
    m = extract.extract_metrics(make_run(tmp_path, [REJECTED, text("x")]))
    assert m["rate_limited"] is True and m["subtype"] == "rate_limited"


def test_session_limit_result_marks_the_run(tmp_path: Path) -> None:
    m = extract.extract_metrics(make_run(tmp_path, [ALLOWED, text("x")], LIMIT_RESULT))
    assert m["rate_limited"] is True and m["subtype"] == "rate_limited"


def test_allowed_rate_limit_event_is_not_a_limit(tmp_path: Path) -> None:
    m = extract.extract_metrics(make_run(tmp_path, [ALLOWED, text("Done.")]))
    assert m["rate_limited"] is False and m["subtype"] == "success"


def _bg(tid: str) -> dict:
    return tool_use("Bash", {"command": "python train.py", "run_in_background": True}, tid)


def test_ending_while_waiting_for_a_background_job_is_its_own_subtype(tmp_path: Path) -> None:
    # The agent started a job in the background and ended its turn expecting a
    # notification that headless `claude -p` never delivers.
    events = [_bg("1"), tool_result("1", False), text("Training runs in the background; I'll be notified when the output files are created.")]
    m = extract.extract_metrics(make_run(tmp_path, events))
    assert m["subtype"] == "ended_waiting" and m["ended_waiting"] is True


def test_waiting_words_without_a_background_job_are_a_normal_ending(tmp_path: Path) -> None:
    events = [text("Done. The server is still running for the evaluation.")]
    m = extract.extract_metrics(make_run(tmp_path, events))
    assert m["subtype"] == "success" and m["ended_waiting"] is False


def test_background_job_with_a_finished_summary_is_a_normal_ending(tmp_path: Path) -> None:
    events = [_bg("1"), tool_result("1", False), text("All deliverables are in place; the tracking server remains running.")]
    assert extract.extract_metrics(make_run(tmp_path, events))["subtype"] == "success"


def test_turn_budget_exhaustion_is_not_relabelled(tmp_path: Path) -> None:
    events = [_bg("1"), tool_result("1", False), text("Waiting for training to complete...")]
    result = {**RESULT, "subtype": "error_max_turns", "is_error": True}
    assert extract.extract_metrics(make_run(tmp_path, events, result))["subtype"] == "error_max_turns"


def test_scheduled_wake_up_counts_as_a_deferred_ending(tmp_path: Path) -> None:
    events = [tool_use("ScheduleWakeup", {"delaySeconds": 120}, "1"), tool_result("1", False),
              text("Installation is running. I've scheduled a check in 2 minutes.")]
    assert extract.extract_metrics(make_run(tmp_path, events))["subtype"] == "ended_waiting"


def _bash(cmd: str, tid: str) -> dict:
    return tool_use("Bash", {"command": cmd}, tid)


def test_blueprint_code_use_counts_copies_and_blueprint_scripts(tmp_path: Path) -> None:
    events = [
        tool_use("Skill", {"skill": "mlops-training"}, "1"), tool_result("1", False),
        _bash("cp -r blueprint/model_training ./model_training", "2"), tool_result("2", False),
        _bash("cd model_training && python setup_lakefs.py", "3"), tool_result("3", False),
        _bash("python model_training/export_champion.py --out output", "4"), tool_result("4", False),
        _bash("cat blueprint/model_training/README.md", "5"), tool_result("5", False),  # a read, not a use
        _bash("python train.py", "6"), tool_result("6", False),                          # generic name: not counted
        text("Done."),
    ]
    m = extract.extract_metrics(make_run(tmp_path, events))
    assert m["skill_calls"] == 1
    assert m["blueprint_code_runs"] == 3 and m["blueprint_code_used"] is True


def test_own_code_is_not_blueprint_use(tmp_path: Path) -> None:
    events = [_bash("python train_model.py && python register.py", "1"), tool_result("1", False),
              tool_use("Read", {"file_path": "blueprint/docs/training-architecture.md"}, "2"), tool_result("2", False),
              text("Done.")]
    m = extract.extract_metrics(make_run(tmp_path, events))
    assert m["blueprint_code_runs"] == 0 and m["blueprint_code_used"] is False and m["skill_calls"] == 0


def _segment(num_turns: int, cost: float, subtype: str = "success", is_error: bool = False) -> dict:
    return {
        "type": "result", "subtype": subtype, "is_error": is_error, "num_turns": num_turns,
        "duration_ms": 1000 * num_turns, "duration_api_ms": 500 * num_turns, "total_cost_usd": cost,
        "usage": {"input_tokens": num_turns, "output_tokens": 2 * num_turns,
                  "cache_creation_input_tokens": 0, "cache_read_input_tokens": 10 * num_turns},
    }


def _multi_result_run(tmp_path: Path, segments: list[dict]) -> Path:
    """A headless session that continued after background jobs: one result event per segment.

    launch.sh keeps the LAST result event in result.json, as in the real runs.
    """
    write_transcript(tmp_path / "transcript.jsonl", [text("Working.")] + segments)
    (tmp_path / "result.json").write_text(json.dumps(segments[-1]))
    (tmp_path / "launch.json").write_text(json.dumps({"exit_code": 0, "wall_clock_seconds": 900.0}))
    return tmp_path


def test_multiple_result_events_are_summed_and_cost_is_cumulative(tmp_path: Path) -> None:
    m = extract.extract_metrics(_multi_result_run(tmp_path, [_segment(80, 0.58), _segment(0, 0.58), _segment(2, 0.61)]))
    assert m["result_events"] == 3
    assert m["num_turns"] == 82
    assert m["duration_ms"] == 82000 and m["duration_api_ms"] == 41000
    assert m["input_tokens"] == 82 and m["cache_read_input_tokens"] == 820 and m["total_tokens"] == 82 + 164 + 820
    assert m["total_cost_usd"] == 0.61
    assert m["subtype"] == "success"


def test_turn_budget_hit_in_an_earlier_segment_wins_over_a_later_success(tmp_path: Path) -> None:
    segments = [_segment(121, 1.2, "error_max_turns", True), _segment(7, 1.25)]
    m = extract.extract_metrics(_multi_result_run(tmp_path, segments))
    assert m["subtype"] == "error_max_turns"
    assert m["is_error"] is True
    assert m["needed_interaction"] is True
    assert m["num_turns"] == 128


def test_single_result_event_reports_one_segment(tmp_path: Path) -> None:
    m = extract.extract_metrics(make_run(tmp_path, [text("Done.")]))
    assert m["result_events"] == 1 and m["num_turns"] == 6
