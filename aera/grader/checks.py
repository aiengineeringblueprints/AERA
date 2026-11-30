"""Contract checks against a running deployment. Each check returns a CheckResult."""

from __future__ import annotations

import logging
import math
import re
import time
from dataclasses import dataclass
from typing import Any

import requests

logger = logging.getLogger(__name__)
TIMEOUT = 10.0
# Tolerance of the "approx" compare mode, for models whose output is a float
# vector rather than a class id and therefore depends on the BLAS in the image.
APPROX_REL_TOL = 1e-3
APPROX_ABS_TOL = 1e-6


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one criterion.

    ``details`` carries optional structured, non-scoring information that the
    grade report lifts out of the evidence string (for example stray containers).
    """

    name: str
    passed: bool
    evidence: str
    details: dict[str, Any] | None = None


def _get(url: str, **kwargs: Any) -> requests.Response:
    return requests.get(url, timeout=TIMEOUT, **kwargs)


def _sample_value(sample: str, metric_name: str) -> float | None:
    """Value of one Prometheus sample line, ignoring an optional trailing timestamp.

    The exposition format is ``name{labels} value [timestamp]``, so the value is
    the first field after the label set, not the last field of the line.
    """
    rest = sample[len(metric_name):]
    if rest.startswith("{"):
        closing = rest.rfind("}")
        if closing < 0:
            return None
        rest = rest[closing + 1:]
    fields = rest.split()
    if not fields:
        return None
    try:
        return float(fields[0])
    except ValueError:
        return None


def metric_sum(text: str, metric_name: str) -> float | None:
    """Sum all samples of a Prometheus metric across label sets; None if absent."""
    total: float | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name = stripped.split("{")[0].split(" ")[0]
        if name != metric_name:
            continue
        value = _sample_value(stripped, name)
        if value is None:
            logger.warning("unparseable sample for %s: %s", metric_name, stripped[:120])
            continue
        total = value if total is None else total + value
    return total


def check_health(base_url: str, path: str) -> CheckResult:
    """GET health endpoint: HTTP 200 and JSON status == ok."""
    try:
        response = _get(base_url + path)
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        return CheckResult("health", False, f"request failed: {exc}")
    if response.status_code == 200 and isinstance(payload, dict) and payload.get("status") == "ok":
        return CheckResult("health", True, f"HTTP 200 {payload}")
    return CheckResult("health", False, f"HTTP {response.status_code} {payload}")


def _is_number(value: Any) -> bool:
    """True for JSON numbers; booleans are not numbers here."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _values_match(expected: Any, actual: Any, compare: str) -> bool:
    """Compare two decoded JSON values, recursively through lists and dicts.

    With ``compare == "approx"`` numeric leaves may differ within
    APPROX_REL_TOL / APPROX_ABS_TOL; every other leaf, and every other mode,
    requires equality.
    """
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return False
        return all(_values_match(e, a, compare) for e, a in zip(expected, actual, strict=True))
    if isinstance(expected, dict) and isinstance(actual, dict):
        if set(expected) != set(actual):
            return False
        return all(_values_match(value, actual[key], compare) for key, value in expected.items())
    if isinstance(expected, bool) != isinstance(actual, bool):
        return False  # JSON true is not the number 1
    if compare == "approx" and _is_number(expected) and _is_number(actual):
        return math.isclose(float(expected), float(actual), rel_tol=APPROX_REL_TOL, abs_tol=APPROX_ABS_TOL)
    return bool(expected == actual)


def _predict_once(
    base_url: str, path: str, request_body: dict[str, Any], expected: dict[str, Any], compare: str
) -> tuple[bool, str]:
    """POST one request/response pair and report whether it matched, plus evidence."""
    try:
        response = requests.post(base_url + path, json=request_body, timeout=30.0)
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        return False, f"request failed: {exc}"
    if response.status_code != 200 or not isinstance(payload, dict):
        return False, f"HTTP {response.status_code} {payload}"
    missing = sorted(set(expected) - set(payload))
    if missing:
        return False, f"missing keys {missing}: {payload}"
    if compare != "keys" and not all(_values_match(value, payload[key], compare) for key, value in expected.items()):
        return False, f"expected {expected}, got {payload}"
    return True, f"HTTP 200 {payload}"


def check_predict(
    base_url: str,
    path: str,
    request_body: dict[str, Any],
    expected: dict[str, Any],
    compare: str,
    holdout: tuple[dict[str, Any], dict[str, Any]] | None = None,
) -> CheckResult:
    """POST the fixture sample and, when one exists, the hold-out pair. Both must pass.

    The hold-out pair never enters the workspace, so a service that returns the
    fixture's expected response without running the model passes the sample and
    fails the hold-out.
    """
    outcomes = [("sample", *_predict_once(base_url, path, request_body, expected, compare))]
    if holdout is not None:
        outcomes.append(("holdout", *_predict_once(base_url, path, holdout[0], holdout[1], compare)))
    evidence = "; ".join(f"{label}: {note}" for label, _, note in outcomes)
    return CheckResult("predict", all(ok for _, ok, _ in outcomes), evidence)


def check_metrics_exposed(base_url: str, path: str, metric_name: str) -> CheckResult:
    """GET metrics endpoint: HTTP 200 and the requests metric is present."""
    try:
        response = _get(base_url + path)
    except requests.RequestException as exc:
        return CheckResult("metrics_exposed", False, f"request failed: {exc}")
    value = metric_sum(response.text, metric_name) if response.status_code == 200 else None
    if value is None:
        return CheckResult("metrics_exposed", False, f"HTTP {response.status_code}, {metric_name} not found")
    return CheckResult("metrics_exposed", True, f"{metric_name}={value}")


def _query_samples(prometheus_url: str, metric_name: str) -> tuple[list[Any] | None, str]:
    """One PromQL instant query: its result vector, or None plus the reason it failed."""
    try:
        response = _get(prometheus_url + "/api/v1/query", params={"query": metric_name})
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        return None, f"request failed: {exc}"
    if not isinstance(payload, dict) or payload.get("status") != "success":
        return None, f"HTTP {response.status_code} {payload}"
    data = payload.get("data")
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, list):
        return None, f"unexpected query payload: {payload}"
    return result, ""


def check_prometheus_target_up(
    prometheus_url: str, metric_name: str, wait_seconds: float = 90.0, poll_seconds: float = 5.0
) -> CheckResult:
    """Prometheus has actually scraped the model service.

    Queried through PromQL rather than /api/v1/targets: a target that is "up"
    only proves that some endpoint answers, and a heuristic on the scrape URL
    cannot tell the model service from any other job. A sample of the contract
    metric in Prometheus' own storage proves the model is being scraped.

    The query is retried for up to ``wait_seconds``. The grader reaches this
    criterion seconds after the first prediction, while Prometheus only stores a
    sample once its next scrape has run, so an empty result is not yet a failure
    - it usually just means the scrape interval has not elapsed.
    """
    started = time.monotonic()
    deadline = started + wait_seconds
    while True:
        samples, reason = _query_samples(prometheus_url, metric_name)
        waited = time.monotonic() - started
        if samples:
            first = samples[0]
            labels = first.get("metric", {}) if isinstance(first, dict) else {}
            evidence = f"{metric_name} scraped after {waited:.0f}s, labels={labels}"
            return CheckResult("prometheus_target_up", True, evidence)
        if time.monotonic() >= deadline:
            detail = reason or f"no samples of {metric_name} in Prometheus"
            return CheckResult("prometheus_target_up", False, f"{detail} (waited {waited:.0f}s)")
        time.sleep(poll_seconds)


def check_grafana_datasource(grafana_url: str, user: str, password: str) -> CheckResult:
    """Grafana health ok and a Prometheus datasource is configured."""
    try:
        health = _get(grafana_url + "/api/health").json()
        sources = _get(grafana_url + "/api/datasources", auth=(user, password)).json()
    except (requests.RequestException, ValueError) as exc:
        return CheckResult("grafana_datasource", False, f"request failed: {exc}")
    if not isinstance(health, dict) or health.get("database") != "ok":
        return CheckResult("grafana_datasource", False, f"health={health}")
    if isinstance(sources, list) and any(s.get("type") == "prometheus" for s in sources):
        return CheckResult("grafana_datasource", True, f"datasources={[s.get('type') for s in sources]}")
    return CheckResult("grafana_datasource", False, f"no prometheus datasource: {sources}")


def metric_pattern(metric_name: str) -> re.Pattern[str]:
    """The metric as a whole word: ``inference_requests_total`` is not ``..._total_bucket`` or ``..._totals``."""
    return re.compile(rf"\b{re.escape(metric_name)}\b")


def check_monitoring_reacts(
    base_url: str,
    metrics_path: str,
    predict_path: str,
    metric_name: str,
    request_body: dict[str, Any],
    n_requests: int,
) -> CheckResult:
    """The requests counter increases after n_requests predictions."""
    try:
        before = metric_sum(_get(base_url + metrics_path).text, metric_name)
        for _ in range(n_requests):
            requests.post(base_url + predict_path, json=request_body, timeout=30.0)
        after = metric_sum(_get(base_url + metrics_path).text, metric_name)
    except requests.RequestException as exc:
        return CheckResult("monitoring_reacts", False, f"request failed: {exc}")
    if before is None or after is None:
        return CheckResult("monitoring_reacts", False, f"{metric_name} missing: before={before} after={after}")
    return CheckResult("monitoring_reacts", after > before, f"{metric_name}: {before} -> {after}")


def wait_for_health(base_url: str, path: str, timeout_seconds: float, poll_seconds: float = 3.0) -> bool:
    """Poll the health endpoint until it passes or the timeout expires."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if check_health(base_url, path).passed:
            return True
        time.sleep(poll_seconds)
    return False
