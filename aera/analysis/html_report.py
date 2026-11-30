"""Render a self-contained HTML dashboard from run directories and results.csv (aera-html)."""

from __future__ import annotations

import argparse
import json
import logging
import math
import re
from pathlib import Path
from typing import Any

import pandas as pd

from aera.analysis import aggregate as agg
from aera.analysis import requirements as req_mod
from aera.analysis import stats
from aera.analysis.extract import _blocks, _events
from aera.analysis.html_template import TEMPLATE

logger = logging.getLogger(__name__)

RUN_METRIC_KEYS = (
    "num_turns", "tool_calls_total", "bash_calls", "bash_calls_failed", "bash_repeats",
    "blueprint_reads", "skill_calls", "blueprint_code_runs", "needed_interaction", "ended_with_question", "subtype", "timed_out",
    "total_cost_usd", "input_tokens", "output_tokens", "cache_creation_input_tokens",
    "cache_read_input_tokens", "total_tokens", "wall_clock_seconds", "result_events", "files_changed",
    "lines_added", "init_mcp_servers", "init_tools", "init_slash_commands",
)
BENCH_KEYS = ("median_latency_ms", "p95_latency_ms", "max_latency_ms", "throughput_rps", "success_rate")
MAX_LABEL = 160


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text() or "{}")
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("could not read %s: %s", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def _tool_label(tool_input: dict[str, Any], run_id: str) -> str:
    """Short label for a tool call; any absolute path into the run directory is made relative.

    The prefix up to the run id is dropped by pattern, so transcripts copied from another
    host (different absolute location) are shortened just the same.
    """
    raw = tool_input.get("command") or tool_input.get("file_path") or tool_input.get("skill") or tool_input.get("pattern") or ""
    pattern = re.compile(r"\S*/" + re.escape(run_id) + r"/(workspace/)?")
    return pattern.sub("", str(raw))[:MAX_LABEL]


def tool_events(run_dir: Path) -> list[dict[str, Any]]:
    """Ordered tool calls of a run with an error flag from the matching tool_result."""
    events: list[dict[str, Any]] = []
    pending: dict[str, dict[str, Any]] = {}
    run_id = run_dir.name
    for event in _events(run_dir / "transcript.jsonl"):
        if event.get("type") == "assistant":
            for block in _blocks(event, "tool_use"):
                entry = {"t": str(block.get("name", "?")), "l": _tool_label(block.get("input", {}) or {}, run_id), "e": False}
                pending[str(block.get("id"))] = entry
                events.append(entry)
        elif event.get("type") == "user":
            for block in _blocks(event, "tool_result"):
                if block.get("is_error") and str(block.get("tool_use_id")) in pending:
                    pending[str(block.get("tool_use_id"))]["e"] = True
    return events


def run_payload(run_dir: Path) -> dict[str, Any] | None:
    """Everything the page shows for one run; None when run_meta.json is missing."""
    meta = _load(run_dir / "run_meta.json")
    if not meta:
        return None
    grade = _load(run_dir / "grade.json")
    metrics = _load(run_dir / "metrics.json")
    bench = _load(run_dir / "benchmark.json")
    return {
        "run_id": meta.get("run_id", run_dir.name),
        "task": meta.get("task"), "condition": meta.get("condition"), "model": meta.get("model"),
        "harness": meta.get("harness"), "run_index": meta.get("run_index"), "started_at": meta.get("started_at"),
        "success": grade.get("success"), "passed": grade.get("passed"), "total": grade.get("total"),
        "stray_containers": grade.get("stray_containers", 0),
        "checks": [{"name": c.get("name"), "passed": c.get("passed"), "evidence": str(c.get("evidence", ""))[:300]}
                   for c in grade.get("checks", []) if isinstance(c, dict)],
        "metrics": {k: metrics.get(k) for k in RUN_METRIC_KEYS},
        "tools": metrics.get("tool_calls_by_name", {}),
        "bench": {k: bench.get(k) for k in BENCH_KEYS} if bench else None,
        # Non-scoring measures a task kind may record besides its checks (name -> number).
        "measures": grade.get("measures") or {},
        "events": tool_events(run_dir),
    }


def _clean(value: Any) -> Any:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if hasattr(value, "item"):
        return _clean(value.item())
    return value


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    return [{str(k): _clean(v) for k, v in row.items()} for row in df.to_dict(orient="records")]


def requirements_payload(df: pd.DataFrame, spec: req_mod.RequirementSpec) -> dict[str, Any]:
    """Rates and tests per requirement and per check, for the dashboard's requirement sections."""
    reqs = [r.column for r in spec.items]
    checks = [c for c in df.columns if c.startswith("check_") and df[c].notna().any()]
    gate = spec.gate if spec.gate in df.columns else None
    return {
        "source": spec.source,
        "gate": gate.removeprefix("check_") if gate else None,
        "items": [{"id": r.id, "name": r.name, "checks": [c.removeprefix("check_") for c in r.checks], "column": r.column}
                  for r in spec.items],
        "rates": _records(req_mod.item_rates(df, reqs, gate)),
        "tests": _records(req_mod.item_tests(df, reqs)),
        "check_rates": _records(req_mod.item_rates(df, checks, gate)),
        "check_tests": _records(req_mod.item_tests(df, checks)),
    }


def build_payload(
    runs_dir: Path, harnesses: list[str] | None, since: str | None = None, task: str | None = None,
    task_dir: Path | None = None, until: str | None = None,
) -> dict[str, Any]:
    """Aggregate runs, summarise cells and pairwise tests, and collect per-run details.

    With task_dir, the requirement mapping of its task.yaml adds the requirement score to the
    cells and the requirement and check sections to the page.
    """
    df = agg.filter_task(agg.filter_until(agg.filter_since(agg.aggregate(runs_dir), since), until), task)
    if harnesses:
        df = agg.filter_harnesses(df, harnesses)
    spec = req_mod.load_requirements(task_dir) if task_dir else None
    if spec is not None and len(df):
        df = req_mod.with_requirement_columns(df, spec.items)
    kept = set(df["run_id"].dropna().astype(str)) if len(df) else set()
    runs = [r for r in (run_payload(d) for d in sorted(runs_dir.iterdir()) if d.is_dir()) if r and r["run_id"] in kept]
    cells = _records(stats.cell_summary(df)) if len(df) else []
    tests = _records(stats.pairwise_tests(df)) if len(df) else []
    requirements = requirements_payload(df, spec) if spec is not None and len(df) else None
    return {"cells": cells, "tests": tests, "runs": runs, "n_runs": len(runs), "requirements": requirements}


def render(payload: dict[str, Any], title: str) -> str:
    """Inject the payload into the static template."""
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return TEMPLATE.replace("__TITLE__", title).replace("__PAYLOAD__", data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render an HTML dashboard for a set of runs.")
    parser.add_argument("--runs-dir", default=Path("runs"), type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--harness", action="append", help="keep only these harnesses (repeatable)")
    parser.add_argument("--title", default="Blueprint Agent Evaluation")
    parser.add_argument("--since", help="keep only runs started at or after this ISO 8601 timestamp")
    parser.add_argument("--until", help="keep only runs started before this ISO 8601 timestamp")
    parser.add_argument("--task", help="keep only runs of this task id")
    parser.add_argument("--task-dir", type=Path, default=None, help="task directory with the requirement mapping")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    payload = build_payload(args.runs_dir, args.harness, args.since, args.task, args.task_dir, until=args.until)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(payload, args.title), encoding="utf-8")
    logger.info("%d runs, %d cells written to %s", payload["n_runs"], len(payload["cells"]), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
