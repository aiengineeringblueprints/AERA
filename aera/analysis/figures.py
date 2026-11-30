"""Benchmark-style figures: requirement heatmap, workflow funnel, pass@k / pass^k, score against cost.

These complement the per-requirement bars of aera.analysis.requirements. The funnel follows the
workflow stages a task.yaml lists under `requirements.funnel`: a run reaches a stage when it
passed every check of that stage and of all earlier ones, so the curve shows how far runs get.
pass@k is the chance that at least one of k runs succeeds, pass^k that all k succeed (both
estimated without replacement from the n runs of a cell); the gap between them is the agent's
unreliability.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
import pandas as pd
import yaml

from aera.analysis.stats import CELL, _as_bool, _condition_rank, _order, successes, valid_runs

matplotlib.use("Agg")
import matplotlib.pyplot as plt

BOOTSTRAP_SAMPLES = 2000
BOOTSTRAP_SEED = 20260929
COLORS = {"A-baseline": "#2a78d6", "B-full": "#7c4ddb", "C-generic": "#1baf7a"}


@dataclass(frozen=True)
class Stage:
    name: str
    checks: tuple[str, ...]  # result columns, "check_<name>"


def load_funnel(task_dir: Path) -> tuple[Stage, ...]:
    """Workflow stages from `requirements.funnel` in task_dir/task.yaml, empty when absent."""
    raw = yaml.safe_load((Path(task_dir) / "task.yaml").read_text()) or {}
    stages = (raw.get("requirements") or {}).get("funnel") or []
    return tuple(Stage(str(s["stage"]), tuple(f"check_{c}" for c in s["checks"])) for s in stages)


def pass_at_k(n: int, c: int, k: int) -> float:
    """Probability that at least one of k runs drawn from n (c successful) succeeds."""
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float:
    """Probability that all k runs drawn from n (c successful) succeed."""
    return math.comb(c, k) / math.comb(n, k)


def pass_k_table(df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for key, g in valid_runs(df).groupby(CELL):
        n, c = len(g), successes(g)
        for k in range(1, n + 1):
            rows.append({**dict(zip(CELL, key)), "k": k, "n": n, "successes": c,
                         "pass_at_k": pass_at_k(n, c, k), "pass_hat_k": pass_hat_k(n, c, k)})
    return _order(pd.DataFrame(rows)).reset_index(drop=True) if rows else pd.DataFrame()


def funnel_rates(df: pd.DataFrame, stages: tuple[Stage, ...]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for key, g in valid_runs(df).groupby(CELL):
        reached = pd.Series(True, index=g.index)
        for order, stage in enumerate(stages):
            for check in stage.checks:
                reached &= _as_bool(g[check]) if check in g.columns else False
            rows.append({**dict(zip(CELL, key)), "order": order, "stage": stage.name, "n": len(g),
                         "reached": int(reached.sum()), "rate": float(reached.mean())})
    return _order(pd.DataFrame(rows)).reset_index(drop=True) if rows else pd.DataFrame()


def bootstrap_mean_ci(values: pd.Series, level: float = 0.95) -> tuple[float, float]:
    """Percentile bootstrap interval of the mean, seeded for reproducible figures."""
    x = values.dropna().to_numpy(dtype=float)
    if len(x) <= 1:
        v = float(x[0]) if len(x) else float("nan")
        return v, v
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    means = rng.choice(x, size=(BOOTSTRAP_SAMPLES, len(x)), replace=True).mean(axis=1)
    tail = (1.0 - level) / 2 * 100
    return float(np.percentile(means, tail)), float(np.percentile(means, 100 - tail))


def score_cells(df: pd.DataFrame) -> pd.DataFrame:
    """Mean requirement score (bootstrap interval) and mean cost per cell."""
    rows: list[dict[str, Any]] = []
    for key, g in valid_runs(df).groupby(CELL):
        score = g["requirement_score"].fillna(0.0)
        low, high = bootstrap_mean_ci(score)
        rows.append({**dict(zip(CELL, key)), "n": len(g), "mean_requirement_score": float(score.mean()),
                     "score_ci_low": low, "score_ci_high": high,
                     "mean_cost_usd": float(g["total_cost_usd"].mean())})
    return _order(pd.DataFrame(rows)).reset_index(drop=True) if rows else pd.DataFrame()


def _color(condition: str) -> str:
    return COLORS.get(condition, "#444444")


def _save(fig: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_heatmap(rates: pd.DataFrame, labels: dict[str, str], path: Path) -> None:
    items = list(dict.fromkeys(rates["item"]))
    conds = sorted(rates["condition"].unique(), key=_condition_rank)
    grid = rates.pivot_table(index="condition", columns="item", values="rate").reindex(index=conds, columns=items)
    fig, ax = plt.subplots(figsize=(1.2 * len(items) + 2.5, 0.6 * len(conds) + 1.6))
    values = grid.to_numpy(dtype=float)
    ax.imshow(values, cmap="Greens", vmin=0, vmax=1, aspect="auto")
    for i in range(len(conds)):
        for j in range(len(items)):
            v = float(values[i, j])
            ax.text(j, i, "–" if math.isnan(v) else f"{v:.0%}", ha="center", va="center",
                    color="white" if not math.isnan(v) and v > 0.6 else "black", fontsize=9)
    ax.set_xticks(range(len(items)))
    ax.set_xticklabels([labels.get(i, i).split(" ")[0] for i in items], fontsize=9)
    ax.set_yticks(range(len(conds)))
    ax.set_yticklabels(conds, fontsize=9)
    ax.set_title("Share of runs fulfilling each requirement")
    _save(fig, path)


def plot_funnel(funnel: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    stages = list(dict.fromkeys(funnel.sort_values("order")["stage"]))
    for cond, g in funnel.groupby("condition"):
        g = g.sort_values("order")
        ax.plot(range(len(g)), g["rate"], marker="o", color=_color(str(cond)), label=f"{cond} (n={int(g['n'].max())})")
    ax.set_xticks(range(len(stages)))
    ax.set_xticklabels(stages, fontsize=9)
    ax.set_ylim(-0.03, 1.05)
    ax.set_ylabel("Share of runs that reached the stage")
    ax.set_title("Workflow funnel (cumulative)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    _save(fig, path)


def plot_pass_k(table: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.0, 4.2))
    for cond, g in table.groupby("condition"):
        ax.plot(g["k"], g["pass_at_k"], marker="o", color=_color(str(cond)), label=f"{cond} pass@k")
        ax.plot(g["k"], g["pass_hat_k"], marker="s", linestyle="--", color=_color(str(cond)), label=f"{cond} pass^k")
    ax.set_xlabel("k (runs)")
    ax.set_ylabel("Probability")
    ax.set_ylim(-0.03, 1.05)
    ax.set_title("Success in at least one (pass@k) and in all (pass^k) of k runs")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    _save(fig, path)


def plot_score_vs_cost(cells: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    for _, c in cells.iterrows():
        err = [[c["mean_requirement_score"] - c["score_ci_low"]], [c["score_ci_high"] - c["mean_requirement_score"]]]
        ax.errorbar(c["mean_cost_usd"], c["mean_requirement_score"], yerr=err, marker="o", capsize=3,
                    color=_color(str(c["condition"])), label=f"{c['condition']} (n={int(c['n'])})")
    ax.set_xlabel("Mean cost per run (USD, API list price)")
    ax.set_ylabel("Mean share of requirements fulfilled")
    ax.set_ylim(-0.03, 1.05)
    ax.set_xlim(0, max(float(cells["mean_cost_usd"].max()) * 1.2, 0.01))
    ax.set_title("Requirements fulfilled against cost (bootstrap 95% CI)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    _save(fig, path)


def write_figures(df: pd.DataFrame, req_rates: pd.DataFrame, labels: dict[str, str],
                  stages: tuple[Stage, ...], out_dir: Path) -> str:
    """Write the four figures and their tables; return the report sections."""
    fig_dir = out_dir / "figures"
    plot_heatmap(req_rates, labels, fig_dir / "requirements_heatmap.png")
    cells = score_cells(df)
    plot_score_vs_cost(cells, fig_dir / "requirements_vs_cost.png")
    passk = pass_k_table(df)
    passk.to_csv(out_dir / "pass_k.csv", index=False)
    plot_pass_k(passk, fig_dir / "pass_k.png")
    parts = ["\n## Requirement score against cost\n", str(cells.round(3).to_markdown(index=False))]
    if stages:
        funnel = funnel_rates(df, stages)
        funnel.to_csv(out_dir / "funnel.csv", index=False)
        plot_funnel(funnel, fig_dir / "funnel.png")
        view = funnel.pivot_table(index=["order", "stage"], columns="condition", values="rate").reset_index()
        parts += ["\n\n## Workflow funnel\n", "Share of runs that passed every check up to and including the stage.\n",
                  str(view.drop(columns="order").round(3).to_markdown(index=False))]
    view = passk.pivot_table(index="k", columns="condition", values=["pass_at_k", "pass_hat_k"]).round(3)
    pairs: list[tuple[str, str]] = [(str(c[0]), str(c[1])) for c in view.columns]
    view.columns = pd.Index([f"{metric.replace('_', ' ')} · {cond}" for metric, cond in pairs])
    parts += ["\n\n## Reliability (pass@k, pass^k)\n",
              "pass@k: at least one of k runs succeeds; pass^k: all k succeed (k up to the cell's n).\n",
              str(view.reset_index().to_markdown(index=False, missingval="–")), "\n"]
    return "\n".join(parts)
