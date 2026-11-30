"""Latency and throughput benchmark of a deployed service (warm-up, N requests, fixed concurrency)."""

from __future__ import annotations

import argparse
import json
import logging
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import requests

from aera.task import load_task

logger = logging.getLogger(__name__)


def percentile(values: list[float], pct: float) -> float:
    """Linear-interpolated percentile; 0.0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = (len(ordered) - 1) * pct / 100.0
    low, high = math.floor(rank), math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def _one_request(url: str, body: dict[str, Any], timeout: float) -> tuple[float, bool]:
    started = time.perf_counter()
    try:
        response = requests.post(url, json=body, timeout=timeout)
        ok = response.status_code == 200
    except requests.RequestException:
        ok = False
    return (time.perf_counter() - started) * 1000.0, ok


def run_bench(
    url: str, body: dict[str, Any], requests_n: int, concurrency: int, warmup: int, timeout: float
) -> dict[str, Any]:
    """Send warm-up requests, then requests_n measured requests with the given concurrency."""
    for _ in range(warmup):
        _one_request(url, body, timeout)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        outcomes = list(pool.map(lambda _: _one_request(url, body, timeout), range(requests_n)))
    duration = time.perf_counter() - started
    latencies = [ms for ms, ok in outcomes if ok]
    successful = len(latencies)
    return {
        "total_requests": requests_n,
        "successful_requests": successful,
        "failed_requests": requests_n - successful,
        "success_rate": successful / requests_n if requests_n else 0.0,
        "duration_seconds": duration,
        "mean_latency_ms": statistics.fmean(latencies) if latencies else 0.0,
        "median_latency_ms": statistics.median(latencies) if latencies else 0.0,
        "p95_latency_ms": percentile(latencies, 95),
        "max_latency_ms": max(latencies) if latencies else 0.0,
        "throughput_rps": successful / duration if duration > 0 else 0.0,
        "concurrency": concurrency,
        "warmup": warmup,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark the deployed predict endpoint.")
    parser.add_argument("--task-dir", required=True, type=Path)
    parser.add_argument("--run-dir", required=True, type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    task = load_task(args.task_dir)
    if task.contract is None:
        raise ValueError(f"task {task.id} has no deployment contract (kind={task.kind})")
    body = json.loads((task.fixture_dir / "sample_request.json").read_text())
    stats = run_bench(
        task.contract.model_url + task.contract.endpoints.predict,
        body,
        task.grader.bench_requests,
        task.grader.bench_concurrency,
        task.grader.bench_warmup,
        float(task.grader.bench_timeout_seconds),
    )
    (args.run_dir / "benchmark.json").write_text(json.dumps(stats, indent=2) + "\n")
    logger.info("benchmark: %s", stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
