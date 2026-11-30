"""Task kinds: what a task's contract looks like and which ports and grader it needs.

A task kind (here ``deploy``) bundles the parsing of its contract section in
``task.yaml``, the grader configuration it reads, the ports a run of it must find free and
whether its result is benchmarked. Kinds register themselves here; the grading function of a
kind is registered separately in ``aera.grader.kinds`` so that loading a task never imports
the grader. A new kind is a module under ``aera/kinds/`` plus a grading module
(``aera/kinds/deploy.py`` and ``aera/grader/deploy_run.py`` are the worked example).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Budgets:
    max_turns: int
    timeout_seconds: int


@dataclass(frozen=True)
class TaskKind:
    """One task kind: how to read its contract and what a run of it needs."""

    name: str
    parse_contract: Callable[[dict[str, Any]], Any]
    # The kind's grader settings (waits, request counts, ...), from the grader section.
    parse_grader: Callable[[dict[str, Any]], Any]
    # Ports the contract needs free, from the parsed contract object.
    contract_ports: Callable[[Any], tuple[int, ...]]
    has_benchmark: bool


KINDS: dict[str, TaskKind] = {}


def register_kind(kind: TaskKind) -> TaskKind:
    if kind.name in KINDS:
        raise ValueError(f"task kind {kind.name!r} is already registered")
    KINDS[kind.name] = kind
    return kind


def get_kind(name: str) -> TaskKind:
    try:
        return KINDS[name]
    except KeyError:
        raise ValueError(f"task.yaml: kind must be one of {tuple(KINDS)}, got {name!r}") from None


def require(mapping: dict[str, Any], key: str, section: str) -> Any:
    """A required key of a task.yaml section."""
    if key not in mapping:
        raise ValueError(f"task.yaml: missing '{key}' in section '{section}'")
    return mapping[key]
