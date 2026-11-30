"""The ``deploy`` task kind: a monitored inference service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aera.kinds import TaskKind, register_kind, require

# keys: response must carry the expected keys; exact: values must be equal;
# approx: numeric leaves may differ within the tolerance in aera.grader.checks.
VALID_COMPARE = ("exact", "keys", "approx")


@dataclass(frozen=True)
class Endpoints:
    health: str
    predict: str
    metrics: str


@dataclass(frozen=True)
class Contract:
    model_port: int
    prometheus_port: int
    grafana_port: int
    grafana_user: str
    grafana_password: str
    endpoints: Endpoints
    requests_metric: str
    predict_compare: str

    @property
    def model_url(self) -> str:
        return f"http://127.0.0.1:{self.model_port}"

    @property
    def prometheus_url(self) -> str:
        return f"http://127.0.0.1:{self.prometheus_port}"

    @property
    def grafana_url(self) -> str:
        return f"http://127.0.0.1:{self.grafana_port}"


@dataclass(frozen=True)
class GraderConfig:
    load_requests: int
    startup_wait_seconds: int
    # How long the Prometheus check keeps querying before giving up; the model is only in
    # Prometheus' storage after the first scrape.
    prometheus_wait_seconds: int
    bench_requests: int
    bench_warmup: int
    bench_concurrency: int
    bench_timeout_seconds: int


def parse_contract(raw: dict[str, Any]) -> Contract:
    contract = require(raw, "contract", "root")
    endpoints = require(contract, "endpoints", "contract")
    compare = require(contract, "predict_compare", "contract")
    if compare not in VALID_COMPARE:
        raise ValueError(f"task.yaml: predict_compare must be one of {VALID_COMPARE}, got {compare!r}")
    return Contract(
        model_port=int(require(contract, "model_port", "contract")),
        prometheus_port=int(require(contract, "prometheus_port", "contract")),
        grafana_port=int(require(contract, "grafana_port", "contract")),
        grafana_user=str(require(contract, "grafana_user", "contract")),
        grafana_password=str(require(contract, "grafana_password", "contract")),
        endpoints=Endpoints(
            health=str(require(endpoints, "health", "endpoints")),
            predict=str(require(endpoints, "predict", "endpoints")),
            metrics=str(require(endpoints, "metrics", "endpoints")),
        ),
        requests_metric=str(require(contract, "requests_metric", "contract")),
        predict_compare=str(compare),
    )


def parse_grader(raw: dict[str, Any]) -> GraderConfig:
    grader = require(raw, "grader", "root")
    return GraderConfig(
        load_requests=int(require(grader, "load_requests", "grader")),
        startup_wait_seconds=int(require(grader, "startup_wait_seconds", "grader")),
        prometheus_wait_seconds=int(require(grader, "prometheus_wait_seconds", "grader")),
        bench_requests=int(require(grader, "bench_requests", "grader")),
        bench_warmup=int(require(grader, "bench_warmup", "grader")),
        bench_concurrency=int(require(grader, "bench_concurrency", "grader")),
        bench_timeout_seconds=int(require(grader, "bench_timeout_seconds", "grader")),
    )


def contract_ports(contract: Contract) -> tuple[int, ...]:
    return (contract.model_port, contract.prometheus_port, contract.grafana_port)


DEPLOY = register_kind(TaskKind(
    name="deploy", parse_contract=parse_contract, parse_grader=parse_grader,
    contract_ports=contract_ports, has_benchmark=True,
))
