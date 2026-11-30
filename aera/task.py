"""Load a task definition (task.yaml) into immutable configuration objects.

The parts common to every task (id, budgets, warm images, extra ports, reference gaps) are
read here; the contract and grader sections are read by the task's kind (``aera.kinds``).
A kind module must be imported here once so that it registers itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from aera.kinds import KINDS, Budgets, get_kind, require
from aera.kinds.deploy import (  # registers the kind; re-exported below
    VALID_COMPARE,
    Contract,
    Endpoints,
    GraderConfig,
)

VALID_KINDS = tuple(KINDS)

__all__ = [
    "VALID_COMPARE", "VALID_KINDS", "Budgets", "Contract", "Endpoints", "GraderConfig", "TaskConfig", "load_task",
]


@dataclass(frozen=True)
class TaskConfig:
    id: str
    root: Path
    budgets: Budgets
    # Parsed by the task's kind: its grader settings and its contract object.
    grader: Any
    kind: str = "deploy"
    contract: Any = None
    # Images preflight.sh pulls before a batch, so that image download time does
    # not fall into whichever run happens to be first.
    warm_images: tuple[str, ...] = ()
    # Ports a run needs free besides the contract ports (e.g. services only the reference solution starts).
    extra_ports: tuple[int, ...] = ()
    # Checks the reference solution (the blueprint as shipped) is known to fail; the reference
    # test accepts failures from this list only, and the study reports them as blueprint gaps.
    reference_known_gaps: tuple[str, ...] = ()

    @property
    def fixture_dir(self) -> Path:
        return self.root / "fixture"

    @property
    def holdout_dir(self) -> Path:
        """Hold-out request/response pair; never copied into the workspace."""
        return self.root / "holdout"

    @property
    def has_benchmark(self) -> bool:
        return get_kind(self.kind).has_benchmark

    @property
    def ports(self) -> tuple[int, ...]:
        """Every port preflight must find free and cleanup may reclaim."""
        contract_ports = get_kind(self.kind).contract_ports(self.contract) if self.contract is not None else ()
        return (*contract_ports, *self.extra_ports)


def load_task(task_dir: Path) -> TaskConfig:
    """Parse task_dir/task.yaml and validate it.

    Raises:
        FileNotFoundError: task.yaml is missing.
        ValueError: a required key is missing, has an invalid value, or the kind is unknown.
    """
    path = Path(task_dir) / "task.yaml"
    raw = yaml.safe_load(path.read_text())
    kind = get_kind(str(raw.get("kind", "deploy")))
    budgets = require(raw, "budgets", "root")
    reference = raw.get("reference") or {}
    return TaskConfig(
        id=str(require(raw, "id", "root")),
        root=Path(task_dir).resolve(),
        kind=kind.name,
        budgets=Budgets(
            max_turns=int(require(budgets, "max_turns", "budgets")),
            timeout_seconds=int(require(budgets, "timeout_seconds", "budgets")),
        ),
        grader=kind.parse_grader(raw),
        warm_images=tuple(str(image) for image in raw.get("warm_images") or ()),
        extra_ports=tuple(int(p) for p in raw.get("extra_ports") or ()),
        reference_known_gaps=tuple(str(name) for name in (reference.get("known_gaps") or ())),
        contract=kind.parse_contract(raw),
    )
