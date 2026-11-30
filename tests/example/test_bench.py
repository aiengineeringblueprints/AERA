from aera.grader import bench


def test_run_bench_counts_and_latency(mock_server) -> None:
    mock_server.set("POST", "/predict", 200, {"predictions": [0]})
    stats = bench.run_bench(
        mock_server.url + "/predict", {"instances": [[1]]}, requests_n=20, concurrency=4, warmup=2, timeout=5.0
    )
    assert stats["total_requests"] == 20
    assert stats["successful_requests"] == 20
    assert stats["success_rate"] == 1.0
    assert stats["p95_latency_ms"] >= stats["median_latency_ms"] > 0
    assert stats["throughput_rps"] > 0
    assert len(mock_server.request_log) == 22


def test_run_bench_counts_failures(mock_server) -> None:
    mock_server.set("POST", "/predict", 500, {"error": "boom"})
    stats = bench.run_bench(
        mock_server.url + "/predict", {"instances": [[1]]}, requests_n=5, concurrency=1, warmup=0, timeout=5.0
    )
    assert stats["failed_requests"] == 5 and stats["success_rate"] == 0.0


def test_percentile() -> None:
    assert bench.percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert bench.percentile([], 95) == 0.0
