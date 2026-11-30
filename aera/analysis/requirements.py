"""Requirement-level evaluation: which requirements of a blueprint's catalog a run fulfils.

A task's `task.yaml` maps each requirement of the catalog the task operationalises to the hidden
checks that test it (section `requirements`). A requirement is fulfilled in a run when all its
checks passed; the requirement score of a run is the share of fulfilled requirements. Per cell
this module reports pass rates with Wilson intervals, optionally also among the runs that passed
a gate check (checks downstream of the gate fail together when it fails), and Fisher's test per
item between conditions with Holm's correction over the items.
"""

from __future__ import annotations

import re
import textwrap
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any

import matplotlib
import pandas as pd
import yaml
from scipy import stats as sps

from aera.analysis.stats import (
    CELL,
    PAIR_KEY,
    _as_bool,
    _condition_rank,
    _order,
    holm,
    valid_runs,
    wilson_interval,
)

matplotlib.use("Agg")
import matplotlib.pyplot as plt

SCORE = "requirement_score"


@dataclass(frozen=True)
class Requirement:
    id: str
    name: str
    checks: tuple[str, ...]  # result columns, "check_<name>"

    @property
    def column(self) -> str:
        return f"req_{self.id}"


@dataclass(frozen=True)
class RequirementSpec:
    source: str
    gate: str | None  # result column of the gate check, or None
    items: tuple[Requirement, ...]


def load_requirements(task_dir: Path) -> RequirementSpec | None:
    """The `requirements` section of task_dir/task.yaml, or None when the task has none."""
    raw = yaml.safe_load((Path(task_dir) / "task.yaml").read_text()) or {}
    section = raw.get("requirements")
    if not section:
        return None
    items = tuple(
        Requirement(str(item["id"]), str(item["name"]), tuple(f"check_{c}" for c in item["checks"]))
        for item in section["items"]
    )
    gate = section.get("gate")
    return RequirementSpec(str(section.get("source", "")), f"check_{gate}" if gate else None, items)


def with_requirement_columns(df: pd.DataFrame, reqs: tuple[Requirement, ...]) -> pd.DataFrame:
    """A copy of df with one boolean column per requirement and the requirement score."""
    missing = sorted({c for r in reqs for c in r.checks} - set(df.columns))
    if missing:
        raise ValueError(f"results have no column for checks {missing}; were the runs graded with this task version?")
    out = df.copy()
    for r in reqs:
        out[r.column] = pd.concat([_as_bool(df[c]) for c in r.checks], axis=1).all(axis=1)
    out[SCORE] = out[[r.column for r in reqs]].mean(axis=1) if reqs else float("nan")
    return out


def item_rates(df: pd.DataFrame, items: list[str], gate: str | None = None) -> pd.DataFrame:
    """Pass rate of each item (check or requirement column) per cell, with Wilson interval."""
    rows: list[dict[str, Any]] = []
    for key, g in valid_runs(df).groupby(CELL):
        cell = dict(zip(CELL, key))
        gated = g[_as_bool(g[gate])] if gate else g
        for item in items:
            passed = int(_as_bool(g[item]).sum())
            low, high = wilson_interval(passed, len(g))
            row: dict[str, Any] = {**cell, "item": item, "n": len(g), "passed": passed,
                                   "rate": passed / len(g), "ci_low": low, "ci_high": high}
            if gate:
                gated_passed = int(_as_bool(gated[item]).sum())
                row["n_gated"] = len(gated)
                row["gated_rate"] = gated_passed / len(gated) if len(gated) else float("nan")
            rows.append(row)
    return _order(pd.DataFrame(rows)).reset_index(drop=True) if rows else pd.DataFrame()


def item_tests(df: pd.DataFrame, items: list[str]) -> pd.DataFrame:
    """Fisher's exact test per item and condition pair; Holm over the items of one pair."""
    rows: list[dict[str, Any]] = []
    for key, g in valid_runs(df).groupby(PAIR_KEY):
        conditions = sorted(g["condition"].unique(), key=_condition_rank)
        for ca, cb in combinations(conditions, 2):
            a, b = g[g.condition == ca], g[g.condition == cb]
            pair_rows = []
            for item in items:
                pa, pb = int(_as_bool(a[item]).sum()), int(_as_bool(b[item]).sum())
                _, p = sps.fisher_exact([[pa, len(a) - pa], [pb, len(b) - pb]])
                pair_rows.append({**dict(zip(PAIR_KEY, key)), "condition_a": ca, "condition_b": cb, "item": item,
                                  "rate_a": pa / len(a), "rate_b": pb / len(b), "fisher_p": float(p)})
            for row, adj in zip(pair_rows, holm([r["fisher_p"] for r in pair_rows])):
                row["holm_p"] = adj
            rows.extend(pair_rows)
    return pd.DataFrame(rows)


def plot_item_rates(rates: pd.DataFrame, labels: dict[str, str], out_path: Path, title: str) -> None:
    """Grouped bars: one group per item, one bar per condition, Wilson intervals as error bars.

    `rates` must belong to one task x harness x model: with two models the same condition would
    have two rows per item.
    """
    if rates.duplicated(["condition", "item"]).any():
        raise ValueError("plot_item_rates expects the rates of one task x harness x model; use plot_item_rates_per_cell")
    items = list(dict.fromkeys(rates["item"]))
    conditions = sorted(rates["condition"].unique(), key=_condition_rank)
    width = 0.8 / max(len(conditions), 1)
    fig, ax = plt.subplots(figsize=(max(7.0, 1.3 * len(items) + 2.5), 4.8))
    for k, cond in enumerate(conditions):
        sub = rates[rates.condition == cond].set_index("item").reindex(items)
        x = [i + (k - (len(conditions) - 1) / 2) * width for i in range(len(items))]
        # Clipped at 0: floating-point rounding can put a Wilson bound a hair past the rate.
        err = [(sub["rate"] - sub["ci_low"]).clip(lower=0), (sub["ci_high"] - sub["rate"]).clip(lower=0)]
        ax.bar(x, sub["rate"], width, yerr=err, capsize=3, label=f"{cond} (n={int(sub['n'].max())})")
    ax.set_xticks(range(len(items)))
    ax.set_xticklabels([textwrap.fill(labels.get(i, i).replace("_", " "), 16, break_long_words=False) for i in items], fontsize=8)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Share of runs")
    ax.set_title(title)
    ax.grid(True, axis="y", alpha=0.3)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "-", str(text)).strip("-")


def plot_item_rates_per_cell(rates: pd.DataFrame, labels: dict[str, str], out_dir: Path, stem: str, title: str) -> list[Path]:
    """One figure per task x harness x model; a single group keeps the plain `<stem>.png` name."""
    if rates.empty:
        return []
    groups = list(rates.groupby(PAIR_KEY, sort=False))
    paths: list[Path] = []
    for (_task, harness, model), sub in groups:
        single = len(groups) == 1
        path = out_dir / "figures" / (f"{stem}.png" if single else f"{stem}_{_slug(str(model))}.png")
        plot_item_rates(sub, labels, path, title if single else f"{title} ({harness}, {model})")
        paths.append(path)
    return paths


def _check_columns(df: pd.DataFrame) -> list[str]:
    """Check columns that were graded for these runs (a check a run was not graded on stays empty)."""
    return [c for c in df.columns if c.startswith("check_") and df[c].notna().any()]


def _rate_table(rates: pd.DataFrame, labels: dict[str, str], gated: bool) -> str:
    view = rates.assign(item=rates["item"].map(lambda i: labels.get(i, i)))
    cols = ["condition", "item", "n", "passed", "rate", "ci_low", "ci_high"]
    cols += ["n_gated", "gated_rate"] if gated and "gated_rate" in view.columns else []
    return str(view[cols].round(3).to_markdown(index=False))


def write_tables(df: pd.DataFrame, spec: RequirementSpec, out_dir: Path) -> str:
    """Write per-check and per-requirement rates, tests and figures; return the report sections."""
    checks = _check_columns(df)
    reqs = [r.column for r in spec.items]
    labels = {r.column: f"{r.id} {r.name}" for r in spec.items} | {c: c.removeprefix("check_") for c in checks}
    gate = spec.gate if spec.gate in df.columns else None
    req_rates, check_rates = item_rates(df, reqs, gate), item_rates(df, checks, gate)
    req_tests, check_tests = item_tests(df, reqs), item_tests(df, checks)
    req_rates.to_csv(out_dir / "requirements.csv", index=False)
    check_rates.to_csv(out_dir / "checks.csv", index=False)
    req_tests.to_csv(out_dir / "requirement_tests.csv", index=False)
    check_tests.to_csv(out_dir / "check_tests.csv", index=False)
    plot_item_rates_per_cell(req_rates, labels, out_dir, "requirements", "Requirements fulfilled")
    plot_item_rates_per_cell(check_rates, labels, out_dir, "checks", "Hidden checks passed")
    gate_note = (f" `gated_rate` is the rate among the `n_gated` runs that passed `{gate.removeprefix('check_')}`;"
                 " checks downstream of it fail together when it fails, so the gated rate separates"
                 " 'did not get that far' from 'got there and did it wrong'." if gate else "")
    parts = [
        "\n## Requirements\n",
        f"Catalog: {spec.source}. A requirement is fulfilled when all its checks passed; the requirement"
        f" score of a run is the share of the {len(reqs)} requirements it fulfils (`mean_requirement_score`"
        " above, tested with Mann-Whitney U in the pairwise tests)." + gate_note + "\n",
        _rate_table(req_rates, labels, gated=True),
        "\n\n### Requirement tests (Fisher, Holm-adjusted over the requirements of a pair)\n",
        str(req_tests.assign(item=req_tests["item"].map(labels)).round(4).to_markdown(index=False))
        if len(req_tests) else "_fewer than two conditions_",
        "\n\n## Hidden checks\n",
        _rate_table(check_rates, labels, gated=True),
        "\n\n### Check tests (Fisher, Holm-adjusted over the checks of a pair)\n",
        str(check_tests.assign(item=check_tests["item"].map(labels)).round(4).to_markdown(index=False))
        if len(check_tests) else "_fewer than two conditions_",
        "\n",
    ]
    return "\n".join(parts)
