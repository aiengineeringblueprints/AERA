"""Convert an OpenCode run (`opencode run --format json`) into Claude Code's stream-json transcript.

The metric extraction, the dashboard and the artefact detection read Claude Code's format
(assistant tool_use / text blocks, user tool_result blocks, one final result event). Converting
OpenCode's events once, right after the run, keeps every downstream step harness-independent;
the raw OpenCode record is kept next to it (`opencode.jsonl`).

OpenCode events used: `step_start`, `tool_use` (`part.tool`, `part.callID`, `part.state` with
`status`, `input`, `output`/`error`, `metadata.exit` for bash), `text`, `step_finish`
(`part.reason`, `part.tokens`, `part.cost`) and `error`. A turn is one `step_finish`.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

TOOL_NAMES = {
    "bash": "Bash", "read": "Read", "write": "Write", "edit": "Edit", "patch": "Edit", "multiedit": "Edit",
    "glob": "Glob", "grep": "Grep", "list": "LS", "skill": "Skill", "task": "Task", "todowrite": "TodoWrite",
    "todoread": "TodoRead", "webfetch": "WebFetch", "websearch": "WebSearch",
}
# OpenCode's camelCase input keys, renamed to Claude Code's so path-based metrics see them.
INPUT_KEYS = {"filePath": "file_path", "oldString": "old_string", "newString": "new_string"}
INIT = {"type": "system", "subtype": "init", "harness": "opencode", "tools": [], "mcp_servers": [], "slash_commands": []}


def _tool_blocks(part: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    state = part.get("state") or {}
    name = str(part.get("tool", "unknown"))
    call_id = str(part.get("callID") or part.get("id") or "")
    raw_input = state.get("input") or {}
    tool_input = {INPUT_KEYS.get(k, k): v for k, v in raw_input.items()} if isinstance(raw_input, dict) else {}
    exit_code = (state.get("metadata") or {}).get("exit")
    failed = state.get("status") == "error" or (isinstance(exit_code, int) and exit_code != 0)
    output = state.get("output") if state.get("status") != "error" else state.get("error")
    use = {"type": "tool_use", "id": call_id, "name": TOOL_NAMES.get(name, name), "input": tool_input}
    result = {"type": "tool_result", "tool_use_id": call_id, "content": str(output or ""), "is_error": bool(failed)}
    return use, result


def _error_text(event: dict[str, Any]) -> str:
    err = event.get("error") or (event.get("part") or {}).get("error") or {}
    if isinstance(err, dict):
        raw_data = err.get("data")
        data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else {}
        return str(data.get("message") or err.get("message") or err.get("name") or err)
    return str(err)


def convert(events: list[dict[str, Any]], exit_code: int) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Transcript events and the result event (None when the run was killed before it ended)."""
    transcript: list[dict[str, Any]] = [dict(INIT)]
    turns, last_text, last_reason, error = 0, "", "", ""
    usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    cost = 0.0
    for event in events:
        kind, part = event.get("type"), event.get("part") or {}
        if kind == "tool_use":
            use, tool_result = _tool_blocks(part)
            transcript.append({"type": "assistant", "message": {"role": "assistant", "content": [use]}})
            transcript.append({"type": "user", "message": {"role": "user", "content": [tool_result]}})
        elif kind == "text" and part.get("text"):
            last_text = str(part["text"])
            transcript.append({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": last_text}]}})
        elif kind == "step_finish":
            turns += 1
            last_reason = str(part.get("reason") or "")
            tokens = part.get("tokens") or {}
            cache = tokens.get("cache") or {}
            usage["input_tokens"] += int(tokens.get("input") or 0)
            usage["output_tokens"] += int(tokens.get("output") or 0)
            usage["cache_creation_input_tokens"] += int(cache.get("write") or 0)
            usage["cache_read_input_tokens"] += int(cache.get("read") or 0)
            cost += float(part.get("cost") or 0.0)
        elif kind == "error":
            error = _error_text(event)
    if exit_code in (124, 137) and not error:
        return transcript, None  # killed by the wall-clock budget, like a Claude Code run without result
    finished = last_reason == "stop" and not error
    result: dict[str, Any] = {
        "type": "result", "subtype": "success" if finished else "error_during_execution",
        "is_error": not finished, "num_turns": turns, "total_cost_usd": cost, "usage": usage,
        "result": error or last_text,
    }
    if error:
        result["terminal_reason"] = "api_error"
    transcript.append(result)
    return transcript, result


def _read_events(path: Path) -> list[dict[str, Any]]:
    events = []
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            logger.warning("skipping a non-JSON line in %s", path)
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    return events


def main(argv: list[str] | None = None) -> int:
    """opencode_transcript <opencode.jsonl> <run_dir> <exit_code>: write transcript.jsonl and result.json."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        print("usage: opencode_transcript.py <opencode.jsonl> <run_dir> <exit_code>", file=sys.stderr)
        return 2
    raw, run_dir, exit_code = Path(args[0]), Path(args[1]), int(args[2])
    events = _read_events(raw) if raw.exists() else []
    transcript, result = convert(events, exit_code)
    (run_dir / "transcript.jsonl").write_text("\n".join(json.dumps(e) for e in transcript) + "\n")
    (run_dir / "result.json").write_text(json.dumps(result) + "\n" if result else "{}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
