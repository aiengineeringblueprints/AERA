"""Extract per-run metrics from transcript.jsonl, result.json, launch.json and diff_stat.txt."""

from __future__ import annotations

import argparse
import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from aera.analysis import adaptation
from aera.analysis.uptake import adaptation_reference, patterns_for_run

logger = logging.getLogger(__name__)
READ_TOOLS = ("Read", "Glob", "Grep", "Bash")
# timeout(1) reports 124 when it had to signal, 128+9 when SIGKILL was needed
# after --kill-after. Both mean the run hit the wall-clock budget.
TIMEOUT_EXIT_CODES = (124, 137)
QUESTION_PHRASES = (
    "let me know", "please confirm", "should i", "which one", "do you want",
    "please provide", "could you",
)
# An ending that defers work to a later turn: "I'll be notified", "waiting for training to
# complete", "I'll continue once the install finishes". In headless `claude -p` the session ends
# with the turn, so a run that ends like this while a background job runs is cut off by the
# harness, not finished by the agent. "The server remains/is still running" is a normal ending.
WAITING_PATTERN = re.compile(
    r"(?i)\b(?:i'll|i will) (?:be notified|continue|check back|check again|wait)"
    r"|\bwaiting for\b"
    r"|\bonce (?:the )?\S+(?: \S+){0,4} (?:completes?|finishes|is done|is complete)\b"
    r"|\bin progress\b"
    r"|\bscheduled an? (?:check|wake-?up)\b"
)
# Tools that hand work to a later turn; denied by the harness settings, still counted if they occur.
DEFERRING_TOOLS = ("ScheduleWakeup", "Monitor", "CronCreate")
WAITING_TAIL_CHARS = 600
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
SUMMED_RESULT_KEYS = ("num_turns", "duration_ms", "duration_api_ms")
INIT_LIST_KEYS = {
    "init_mcp_servers": "mcp_servers",
    "init_tools": "tools",
    "init_slash_commands": "slash_commands",
}


def _events(path: Path) -> Iterator[dict[str, Any]]:
    if not path.exists():
        return
    with path.open() as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                logger.warning("skipping malformed transcript line")
                continue
            if not isinstance(parsed, dict):
                logger.warning("skipping non-dict transcript event")
                continue
            yield parsed


def _blocks(event: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    message = event.get("message", {})
    if not isinstance(message, dict):
        return []
    content = message.get("content", [])
    if not isinstance(content, list):
        return []
    return [b for b in content if isinstance(b, dict) and b.get("type") == kind]


def ended_with_question(last_text: str) -> bool:
    """True when the final assistant message asks the user for something.

    A trailing question mark or one of QUESTION_PHRASES in the last 200
    characters counts. This is deliberately independent of the result subtype: an
    agent that stops to ask and is then cut off reports subtype "success" just as
    often as "error_max_turns".

    Limitation: a rhetorical closing question ("Done. All checks pass?") is
    counted as a question. The measure therefore slightly over-counts the need
    for interaction rather than silently missing real questions.
    """
    stripped = last_text.strip()
    if not stripped:
        return False
    tail = stripped.lower()[-200:]
    return stripped.endswith("?") or any(phrase in tail for phrase in QUESTION_PHRASES)


def _init_counts(event: dict[str, Any]) -> dict[str, int]:
    """Sizes of the lists the Claude Code init event advertises.

    A non-zero ``init_mcp_servers``, or a slash-command or tool count above the
    built-in baseline, means host configuration leaked into the run.
    """
    counts: dict[str, int] = {}
    for metric, key in INIT_LIST_KEYS.items():
        value = event.get(key)
        counts[metric] = len(value) if isinstance(value, list) else 0
    return counts


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text() or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _aggregate_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Fold the result events of one run into a single summary.

    Headless Claude Code emits one result event per segment: the session continues
    after the first result whenever a background job it started finishes, and each
    continuation reports its own turns, duration and usage while ``total_cost_usd`` is
    cumulative. A run therefore has as many result events as segments, and only their
    sum describes the run; the last event alone describes the final continuation.
    An error subtype (turn budget, execution error) in any segment is the run's subtype,
    because the later segments were not started by the agent finishing its work.
    """
    if not results:
        return {}
    summary: dict[str, Any] = dict(results[-1])
    for key in SUMMED_RESULT_KEYS:
        summary[key] = sum(int(r.get(key, 0) or 0) for r in results)
    summary["usage"] = {
        key: sum(int((r.get("usage", {}) or {}).get(key, 0) or 0) for r in results) for key in TOKEN_KEYS
    }
    summary["total_cost_usd"] = max(float(r.get("total_cost_usd", 0.0) or 0.0) for r in results)
    summary["is_error"] = any(bool(r.get("is_error")) for r in results)
    errors = [r for r in results if str(r.get("subtype", "success")).startswith("error")]
    if errors:
        summary["subtype"] = errors[0]["subtype"]
        summary["result"] = errors[0].get("result", summary.get("result"))
    summary["result_events"] = len(results)
    return summary


def _diff_stats(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
    lines = path.read_text().strip().splitlines()
    summary = lines[-1] if lines else ""
    changed = re.search(r"(\d+) files? changed", summary)
    added = re.search(r"(\d+) insertions?", summary)
    return (int(changed.group(1)) if changed else 0, int(added.group(1)) if added else 0)


def extract_metrics(run_dir: Path) -> dict[str, Any]:
    """Compute the metric set for one run directory."""
    tool_calls: dict[str, int] = {}
    bash_commands: list[str] = []
    bash_failed = 0
    blueprint_reads = 0
    pending_bash: dict[str, str] = {}
    last_text = ""
    init_counts = dict.fromkeys(INIT_LIST_KEYS, 0)
    seen_init = False
    rate_limited = False
    agent_events = 0
    background_jobs = 0
    skill_calls = 0
    blueprint_code_runs = 0
    results: list[dict[str, Any]] = []
    # What counts as the condition's material (conditions/<c>/uptake.yaml, default: its skills only).
    material = patterns_for_run(run_dir)
    ws = run_dir / "workspace"
    reference = adaptation_reference()
    for event in _events(run_dir / "transcript.jsonl"):
        if event.get("type") == "result":
            results.append(event)
        if event.get("type") == "rate_limit_event":
            info = event.get("rate_limit_info", {}) or {}
            rate_limited = rate_limited or info.get("status") == "rejected"
        if not seen_init and event.get("type") == "system" and event.get("subtype") == "init":
            init_counts = _init_counts(event)
            seen_init = True
        if event.get("type") == "assistant":
            agent_events += 1
            for block in _blocks(event, "tool_use"):
                name = str(block.get("name", "unknown"))
                tool_calls[name] = tool_calls.get(name, 0) + 1
                background_jobs += name in DEFERRING_TOOLS
                tool_input = block.get("input", {}) or {}
                skill_calls += name == "Skill"
                if name == "Bash":
                    background_jobs += bool(tool_input.get("run_in_background"))
                    command = str(tool_input.get("command", ""))
                    script = material.material_script_in(command)
                    blueprint_code_runs += material.is_material_copy(command) or (
                        script is not None and adaptation.runs_material_code(
                            script, command, material.mentions_material_dir(command), ws, material.material_dirs, reference))
                    bash_commands.append(command)
                    pending_bash[str(block.get("id"))] = command
                if name == "Skill" or (name in READ_TOOLS and material.mentions_material(tool_input)):
                    blueprint_reads += 1
            for block in _blocks(event, "text"):
                last_text = str(block.get("text", "")) or last_text
        elif event.get("type") == "user":
            for block in _blocks(event, "tool_result"):
                if block.get("is_error") and str(block.get("tool_use_id")) in pending_bash:
                    bash_failed += 1

    # result.json holds the last result event; the transcript holds them all.
    result = _aggregate_results(results) or _load(run_dir / "result.json")
    usage = result.get("usage", {}) or {}
    launch = _load(run_dir / "launch.json")
    exit_code_raw = launch.get("exit_code")
    exit_code = int(exit_code_raw) if exit_code_raw is not None else -1
    timed_out = exit_code in TIMEOUT_EXIT_CODES
    # The subscription's usage limit ends a run early with subtype "success" and is_error
    # true; such a run measures the account, not the agent, and must not count as a failure.
    rate_limited = rate_limited or (
        bool(result.get("is_error")) and "limit" in str(result.get("result", "")).lower()
        and result.get("terminal_reason") == "api_error"
    )
    if rate_limited:
        subtype = "rate_limited"
    elif "type" in result:
        subtype = str(result.get("subtype", "unknown"))
    elif timed_out:
        subtype = "timeout"
    elif agent_events == 0:
        # No result event and not one turn: the agent CLI never started working (unreadable
        # settings, missing binary, a crash at start-up). The run measures the setup.
        subtype = "launch_failed"
    else:
        # No result event: the agent was killed before it could report.
        subtype = "missing_result"
    ended_waiting = (
        subtype == "success" and background_jobs > 0
        and WAITING_PATTERN.search(last_text[-WAITING_TAIL_CHARS:]) is not None
    )
    if ended_waiting:
        subtype = "ended_waiting"
    asked = ended_with_question(last_text)
    files_changed, lines_added = _diff_stats(run_dir / "diff_stat.txt")
    tokens = {k: int(usage.get(k, 0) or 0) for k in TOKEN_KEYS}
    return {
        "num_turns": int(result.get("num_turns", 0) or 0),
        "duration_ms": int(result.get("duration_ms", 0) or 0),
        "duration_api_ms": int(result.get("duration_api_ms", 0) or 0),
        "total_cost_usd": float(result.get("total_cost_usd", 0.0) or 0.0),
        **tokens,
        "total_tokens": sum(tokens.values()),
        "is_error": bool(result.get("is_error", False)),
        "subtype": subtype,
        "result_events": int(result.get("result_events", 1 if "type" in result else 0)),
        "tool_calls_total": sum(tool_calls.values()),
        "tool_calls_by_name": tool_calls,
        "bash_calls": len(bash_commands),
        "bash_calls_failed": bash_failed,
        "bash_repeats": len(bash_commands) - len(set(bash_commands)),
        "blueprint_reads": blueprint_reads,
        "skill_calls": skill_calls,
        "blueprint_code_runs": blueprint_code_runs,
        "blueprint_code_used": blueprint_code_runs > 0,
        # Code written after the blueprint, measured the same way in every condition (A and C: baseline).
        **adaptation.adaptation(ws, reference, material.material_dirs),
        **init_counts,
        "ended_with_question": asked,
        "needed_interaction": asked or subtype == "error_max_turns",
        "wall_clock_seconds": float(launch.get("wall_clock_seconds", 0.0) or 0.0),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "rate_limited": rate_limited,
        "ended_waiting": ended_waiting,
        "background_jobs": background_jobs,
        "files_changed": files_changed,
        "lines_added": lines_added,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract metrics from a run directory.")
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    metrics = extract_metrics(args.run_dir)
    (args.run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    logger.info("metrics written: turns=%s cost=%s", metrics["num_turns"], metrics["total_cost_usd"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
