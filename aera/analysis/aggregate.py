"""Aggregate run directories into one results.csv (one row per run)."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)
META_COLUMNS = (
    "run_id", "task", "condition", "model", "harness", "run_index", "started_at", "framework_commit", "prompt_sha256",
)
# Harnesses that produce rows which must never enter a statistical comparison:
# "fake" writes a canned transcript, "reference" deploys the blueprint itself.
SYNTHETIC_HARNESSES = ("fake", "reference")


def _load(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to load JSON from %s: %s", path, e)
        return {}


def run_row(run_dir: Path) -> dict[str, Any]:
    """Flatten meta, grade, metrics and benchmark of one run into a single dict."""
    meta = _load(run_dir / "run_meta.json")
    grade = _load(run_dir / "grade.json")
    metrics = _load(run_dir / "metrics.json")
    bench = _load(run_dir / "benchmark.json")
    row: dict[str, Any] = {col: meta.get(col) for col in META_COLUMNS}
    row["success"] = grade.get("success")
    row["partial_score"] = grade.get("partial_score")
    row["stray_containers"] = grade.get("stray_containers")
    for check in grade.get("checks", []):
        name = check.get("name")
        if not name:
            logger.warning("check without a name in %s", run_dir / "grade.json")
            continue
        row[f"check_{name}"] = check.get("passed")
    for key, value in (grade.get("measures") or {}).items():
        row[f"ops_{key}"] = value
    for key, value in metrics.items():
        if key != "tool_calls_by_name":
            row[key] = value
    for key, value in bench.items():
        row[f"bench_{key}"] = value
    return row


def _bound(value: str) -> pd.Timestamp:
    stamp = pd.Timestamp(value)
    return stamp.tz_convert("UTC") if stamp.tzinfo else stamp.tz_localize("UTC")


def filter_since(df: pd.DataFrame, since: str | None) -> pd.DataFrame:
    """Keep runs whose started_at (ISO 8601) is at or after `since`; None keeps everything."""
    if not since or "started_at" not in df.columns or not len(df):
        return df
    started = pd.to_datetime(df["started_at"], utc=True, errors="coerce")
    return df[started >= _bound(since)]


def filter_until(df: pd.DataFrame, until: str | None) -> pd.DataFrame:
    """Keep runs whose started_at is before `until`; None keeps everything.

    Bounds a finished batch when later runs of the same task and harness exist.
    """
    if not until or "started_at" not in df.columns or not len(df):
        return df
    started = pd.to_datetime(df["started_at"], utc=True, errors="coerce")
    return df[started < _bound(until)]


def filter_task(df: pd.DataFrame, task: str | None) -> pd.DataFrame:
    """Keep only rows of the named task; None keeps every row."""
    if not task or "task" not in df.columns:
        return df
    return df[df["task"] == task].reset_index(drop=True)


def filter_harnesses(df: pd.DataFrame, harnesses: Sequence[str] | None) -> pd.DataFrame:
    """Keep only rows of the named harnesses; without a selection keep every row."""
    if not harnesses:
        return df
    return df[df["harness"].isin(list(harnesses))].reset_index(drop=True)


def aggregate(runs_dir: Path) -> pd.DataFrame:
    """One row per run directory containing run_meta.json, ordered by directory name."""
    dirs = sorted(d for d in runs_dir.iterdir() if d.is_dir() and (d / "run_meta.json").exists())
    rows = [run_row(d) for d in dirs]
    extra = sorted({key for row in rows for key in row} - set(META_COLUMNS))
    return pd.DataFrame(rows, columns=list(META_COLUMNS) + extra)


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate runs into results.csv.")
    parser.add_argument("--runs-dir", default=Path("runs"), type=Path)
    parser.add_argument("--out", default=Path("results.csv"), type=Path)
    parser.add_argument("--since", help="keep only runs started at or after this ISO 8601 timestamp")
    parser.add_argument("--until", help="keep only runs started before this ISO 8601 timestamp")
    parser.add_argument("--task", help="keep only runs of this task id")
    parser.add_argument(
        "--harness", action="append", default=None,
        help="keep only runs of this harness; repeatable. Default: keep all.",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    df = filter_since(aggregate(args.runs_dir), args.since)
    df = filter_harnesses(filter_task(filter_until(df, args.until), args.task), args.harness)
    synthetic = sorted(set(df.get("harness", pd.Series(dtype=object)).dropna()) & set(SYNTHETIC_HARNESSES))
    if synthetic:
        logger.warning(
            "results contain synthetic harness rows %s; pass --harness to restrict the comparison", synthetic
        )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    logger.info("%d runs written to %s", len(df), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
