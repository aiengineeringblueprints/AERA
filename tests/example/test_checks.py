import json

from aera.grader import checks

PROM_TEXT = (
    "# HELP inference_requests_total Total requests\n"
    "# TYPE inference_requests_total counter\n"
    'inference_requests_total{model="iris"} 3\n'
    'inference_requests_total{model="other"} 2\n'
    "inference_errors_total 0\n"
)
REQ = {"instances": [[1], [2]]}


def test_metric_sum_adds_all_label_sets() -> None:
    assert checks.metric_sum(PROM_TEXT, "inference_requests_total") == 5.0
    assert checks.metric_sum(PROM_TEXT, "missing_metric") is None


def test_health_ok(mock_server) -> None:
    mock_server.set("GET", "/health", 200, {"status": "ok"})
    assert checks.check_health(mock_server.url, "/health").passed


def test_health_wrong_status(mock_server) -> None:
    mock_server.set("GET", "/health", 200, {"status": "starting"})
    result = checks.check_health(mock_server.url, "/health")
    assert not result.passed and "starting" in result.evidence


def test_health_unreachable() -> None:
    assert not checks.check_health("http://127.0.0.1:1", "/health").passed


def test_predict_exact(mock_server) -> None:
    mock_server.set("POST", "/predict", 200, {"predictions": [0, 2]})
    ok = checks.check_predict(mock_server.url, "/predict", REQ, {"predictions": [0, 2]}, "exact")
    bad = checks.check_predict(mock_server.url, "/predict", REQ, {"predictions": [0, 1]}, "exact")
    assert ok.passed and not bad.passed


def test_predict_keys_only(mock_server) -> None:
    mock_server.set("POST", "/predict", 200, {"predictions": [9, 9]})
    assert checks.check_predict(mock_server.url, "/predict", REQ, {"predictions": [0, 2]}, "keys").passed
    mock_server.set("POST", "/predict", 200, {"result": [9, 9]})
    assert not checks.check_predict(mock_server.url, "/predict", REQ, {"predictions": [0, 2]}, "keys").passed


def test_metrics_exposed(mock_server) -> None:
    mock_server.set("GET", "/metrics", 200, PROM_TEXT, content_type="text/plain; version=0.0.4")
    assert checks.check_metrics_exposed(mock_server.url, "/metrics", "inference_requests_total").passed
    assert not checks.check_metrics_exposed(mock_server.url, "/metrics", "nope_total").passed


SAMPLE_VECTOR = {"status": "success", "data": {"resultType": "vector", "result": [
    {"metric": {"__name__": "inference_requests_total", "job": "model-service"}, "value": [1.0, "7"]},
]}}
EMPTY_VECTOR = {"status": "success", "data": {"resultType": "vector", "result": []}}


def test_prometheus_has_scraped_the_metric(mock_server) -> None:
    mock_server.set("GET", "/api/v1/query", 200, SAMPLE_VECTOR)
    result = checks.check_prometheus_target_up(mock_server.url, "inference_requests_total", wait_seconds=0)
    assert result.passed and "model-service" in result.evidence and "after 0s" in result.evidence


def test_prometheus_waits_for_the_first_scrape(mock_server) -> None:
    """The grader queries seconds after the first predict; Prometheus scrapes on its own interval."""
    calls = {"n": 0}

    def query(_: bytes) -> bytes:
        calls["n"] += 1
        return json.dumps(SAMPLE_VECTOR if calls["n"] >= 3 else EMPTY_VECTOR).encode()

    mock_server.set("GET", "/api/v1/query", 200, query)
    result = checks.check_prometheus_target_up(
        mock_server.url, "inference_requests_total", wait_seconds=30, poll_seconds=0.01
    )
    assert result.passed and calls["n"] == 3
    assert "model-service" in result.evidence


def test_prometheus_without_samples_of_the_metric(mock_server) -> None:
    """Prometheus is up and the query is valid, but the model was never scraped."""
    mock_server.set("GET", "/api/v1/query", 200, EMPTY_VECTOR)
    result = checks.check_prometheus_target_up(
        mock_server.url, "inference_requests_total", wait_seconds=0.05, poll_seconds=0.01
    )
    assert not result.passed and "no samples" in result.evidence and "waited" in result.evidence


def test_prometheus_query_error(mock_server) -> None:
    mock_server.set("GET", "/api/v1/query", 400, {"status": "error", "error": "bad query"})
    result = checks.check_prometheus_target_up(mock_server.url, "inference_requests_total", wait_seconds=0)
    assert not result.passed and "bad query" in result.evidence


def test_prometheus_unreachable() -> None:
    assert not checks.check_prometheus_target_up("http://127.0.0.1:1", "m", wait_seconds=0).passed


def test_grafana_datasource(mock_server) -> None:
    mock_server.set("GET", "/api/health", 200, {"database": "ok"})
    mock_server.set("GET", "/api/datasources", 200, [{"type": "prometheus", "url": "http://prometheus:9090"}])
    assert checks.check_grafana_datasource(mock_server.url, "admin", "admin").passed
    mock_server.set("GET", "/api/datasources", 200, [{"type": "loki"}])
    assert not checks.check_grafana_datasource(mock_server.url, "admin", "admin").passed


def test_monitoring_reacts(mock_server) -> None:
    counter = {"n": 0}

    def predict(_: bytes) -> bytes:
        counter["n"] += 1
        return b'{"predictions": [0]}'

    def metrics(_: bytes) -> bytes:
        return f"inference_requests_total {counter['n']}\n".encode()

    mock_server.set("POST", "/predict", 200, predict)
    mock_server.set("GET", "/metrics", 200, metrics, content_type="text/plain")
    result = checks.check_monitoring_reacts(
        mock_server.url, "/metrics", "/predict", "inference_requests_total", {"instances": [[1]]}, 5
    )
    assert result.passed and "0.0 -> 5.0" in result.evidence


def test_wait_for_health_times_out() -> None:
    assert checks.wait_for_health("http://127.0.0.1:1", "/health", timeout_seconds=1, poll_seconds=0.2) is False


def test_values_match_exact_rejects_float_drift() -> None:
    assert checks._values_match([0.5, 1.0], [0.5, 1.0], "exact")
    assert not checks._values_match([0.5], [0.5001], "exact")


def test_values_match_approx_tolerates_float_drift() -> None:
    assert checks._values_match([0.5, 1.0], [0.50001, 0.999999], "approx")
    assert not checks._values_match([0.5], [0.6], "approx")
    # Recursion through nested lists and dicts.
    assert checks._values_match({"p": [[1.0, 2.0]]}, {"p": [[1.0000001, 2.0]]}, "approx")
    assert not checks._values_match({"p": [[1.0]]}, {"p": [[1.0, 2.0]]}, "approx")


def test_values_match_keeps_non_numeric_leaves_exact() -> None:
    assert not checks._values_match(["setosa"], ["virginica"], "approx")
    assert not checks._values_match([True], [1], "approx")
    assert checks._values_match(["setosa"], ["setosa"], "approx")


def test_predict_checks_the_holdout_pair_as_well(mock_server) -> None:
    """A service that always answers with the fixture response fails the hold-out."""
    mock_server.set("POST", "/predict", 200, {"predictions": [0, 2, 1]})
    holdout = ({"instances": [[6.3, 3.3, 6.0, 2.5]]}, {"predictions": [2, 0, 1]})
    result = checks.check_predict(mock_server.url, "/predict", REQ, {"predictions": [0, 2, 1]}, "exact", holdout)
    assert not result.passed
    assert "sample: HTTP 200" in result.evidence and "holdout: expected" in result.evidence


def test_predict_passes_when_both_pairs_match(mock_server) -> None:
    def predict(payload: bytes) -> bytes:
        instances = json.loads(payload)["instances"]
        return json.dumps({"predictions": [len(i) for i in instances]}).encode()

    mock_server.set("POST", "/predict", 200, predict)
    holdout = ({"instances": [[1, 2], [3, 4]]}, {"predictions": [2, 2]})
    result = checks.check_predict(
        mock_server.url, "/predict", {"instances": [[1, 2, 3]]}, {"predictions": [3]}, "exact", holdout
    )
    assert result.passed
    assert "sample:" in result.evidence and "holdout:" in result.evidence


def test_predict_approx_mode_accepts_close_floats(mock_server) -> None:
    mock_server.set("POST", "/predict", 200, {"predictions": [0.1000001, 0.8999999]})
    expected = {"predictions": [0.1, 0.9]}
    assert checks.check_predict(mock_server.url, "/predict", REQ, expected, "approx").passed
    assert not checks.check_predict(mock_server.url, "/predict", REQ, expected, "exact").passed


def test_metric_sum_ignores_a_trailing_timestamp() -> None:
    text = (
        'inference_requests_total{a="b"} 5 1690000000000\n'
        "inference_requests_total 2 1690000000000\n"
    )
    assert checks.metric_sum(text, "inference_requests_total") == 7.0


def test_metric_sum_handles_labels_with_spaces_and_bad_samples() -> None:
    assert checks.metric_sum('m{note="a b"} 2.5\n', "m") == 2.5
    assert checks.metric_sum("m not_a_number\n", "m") is None

