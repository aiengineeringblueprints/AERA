"""Per-cell summaries, pairwise tests and the cost-versus-success figure."""

from __future__ import annotations

import argparse
import logging
import math
from itertools import combinations
from pathlib import Path
from typing import Any

import matplotlib
import pandas as pd
from scipy import stats as sps

matplotlib.use("Agg")
import matplotlib.pyplot as plt

logger = logging.getLogger(__name__)
CELL = ["task", "harness", "model", "condition"]
PAIR_KEY = ["task", "harness", "model"]
# Runs without a result event have no cost, token or turn counts; they still
# count as failures for the success rate and still have a wall clock.
UNMEASURED_SUBTYPES = ("timeout", "missing_result")
# Runs cut off by something other than the agent: the subscription's usage limit
# (rate_limited), or the headless harness ending the session while the agent waited for a
# background job it expected to be notified about (ended_waiting, see extract.py), or the agent
# CLI failing before its first turn (launch_failed). They say
# nothing about the agent or the condition and are dropped from every statistic, success rate
# included; cell_summary counts them per cell (n_excluded) so the exclusion stays visible.
INVALID_SUBTYPES = ("rate_limited", "ended_waiting", "launch_failed")


def valid_runs(df: pd.DataFrame) -> pd.DataFrame:
    """Drop runs that must not enter any statistic (see INVALID_SUBTYPES)."""
    if "subtype" not in df.columns:
        return df
    return df[~df["subtype"].isin(INVALID_SUBTYPES)]
CONDITION_ORDER = ["A-baseline", "B-full", "C-generic"]
CONTINUOUS = ["num_turns", "total_tokens", "total_cost_usd", "wall_clock_seconds"]
# Metrics a run without a result event simply does not have: they are reported as
# zero and would drag a comparison towards zero, so they are tested over
# measurable() only - exactly the subset the matching cell_summary columns use.
# wall_clock_seconds is left out of this set on purpose: the wall clock of a
# timed-out run is real (it is the budget) and cell_summary keeps it as well.
MEASURED_ONLY = ("num_turns", "total_tokens", "total_cost_usd")
# Share of passed checks and of fulfilled requirements: every graded run has them, a timed-out
# run included, so they are tested over all runs like the success rate.
SCORES = ["partial_score", "requirement_score"]
# The confirmatory comparisons of the method (docs/METHOD.md, section 7): the reference
# architecture's condition against every other condition, on the primary outcome. Their p-values
# are Holm-adjusted over these comparisons within one task, harness and model.
REFERENCE_CONDITION = "B-full"
PRIMARY_OUTCOME = "requirement_score"


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion."""
    if n == 0:
        return 0.0, 0.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _as_bool(values: pd.Series) -> pd.Series:
    """Boolean view of a column in which a missing value means False."""
    return values.where(values.notna(), False).astype(bool)


def successes(group: pd.DataFrame) -> int:
    """Successful runs in a group; a missing success (no grade.json) is a failure.

    Both the cell summary and the Fisher table go through this function so they
    can never disagree on the count.
    """
    return int(_as_bool(group["success"]).sum())


def _condition_rank(condition: str) -> int:
    return CONDITION_ORDER.index(condition) if condition in CONDITION_ORDER else 99


def _order(df: pd.DataFrame) -> pd.DataFrame:
    ranked = df.assign(_o=df["condition"].map(_condition_rank))
    return ranked.sort_values([*PAIR_KEY, "_o"]).drop(columns="_o")


def measurable(group: pd.DataFrame) -> pd.DataFrame:
    """Runs whose cost, token and turn counts are meaningful.

    A run that timed out or never produced a result event reports zero cost and
    zero turns, which would drag the averages of a cell towards zero.
    """
    if "subtype" not in group.columns:
        return group
    return group[~group["subtype"].isin(UNMEASURED_SUBTYPES)]


def _timed_out_rate(group: pd.DataFrame) -> float:
    if "timed_out" in group.columns:
        return float(_as_bool(group["timed_out"]).mean())
    if "subtype" in group.columns:
        return float((group["subtype"] == "timeout").mean())
    return 0.0


def _excluded_counts(df: pd.DataFrame) -> dict[tuple[Any, ...], int]:
    if "subtype" not in df.columns:
        return {}
    invalid = df[df["subtype"].isin(INVALID_SUBTYPES)]
    return {tuple(k): len(g) for k, g in invalid.groupby(CELL)}


def cell_summary(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate runs per (task, harness, model, condition).

    Success rate and wall clock use every run; cost, tokens and turns use only
    the runs that produced a result event (see measurable()).
    """
    rows: list[dict[str, Any]] = []
    excluded = _excluded_counts(df)
    for (task, harness, model, condition), g in valid_runs(df).groupby(CELL):
        n = len(g)
        passed = successes(g)
        low, high = wilson_interval(passed, n)
        measured = measurable(g)
        rows.append({
            "task": task, "harness": harness, "model": model, "condition": condition,
            "n": n, "n_excluded": excluded.get((task, harness, model, condition), 0),
            "n_measured": len(measured), "successes": passed,
            "success_rate": passed / n, "ci_low": low, "ci_high": high,
            "median_turns": float(measured["num_turns"].median()),
            "median_total_tokens": float(measured["total_tokens"].median()),
            "mean_cost_usd": float(measured["total_cost_usd"].mean()),
            "median_wall_clock_seconds": float(g["wall_clock_seconds"].median()),
            "mean_partial_score": float(g["partial_score"].fillna(0.0).mean()),
            **({"mean_requirement_score": float(g["requirement_score"].mean())}
               if "requirement_score" in g.columns else {}),
            "blueprint_read_rate": float((g["blueprint_reads"].fillna(0) > 0).mean()),
            # Manipulation check: share of runs that copied or ran the blueprint's code.
            **({"blueprint_use_rate": float(_as_bool(g["blueprint_code_used"]).mean())}
               if "blueprint_code_used" in g.columns else {}),
            # Adaptation (code written after the blueprint) in every condition; A and C are the baseline.
            **({"blueprint_adapt_rate": float(_as_bool(g["blueprint_adapted"]).mean()),
                "median_blueprint_adapt_score": float(g["blueprint_adapt_score"].median()),
                "blueprint_uptake_rate": float((_as_bool(g["blueprint_code_used"]) | _as_bool(g["blueprint_adapted"])).mean())}
               if {"blueprint_adapted", "blueprint_code_used"} <= set(g.columns) else {}),
            "interaction_rate": float(_as_bool(g["needed_interaction"]).mean()),
            "timed_out_rate": _timed_out_rate(g),
        })
    return _order(pd.DataFrame(rows)).reset_index(drop=True)


def holm(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values; NaN entries stay NaN and do not count."""
    valid = sorted((p, i) for i, p in enumerate(p_values) if not math.isnan(p))
    adjusted = [float("nan")] * len(p_values)
    running = 0.0
    for rank, (p, i) in enumerate(valid):
        running = max(running, min(1.0, (len(valid) - rank) * p))
        adjusted[i] = running
    return adjusted


def _with_confirmatory_holm(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add the Holm-adjusted p-value of the primary outcome to the confirmatory pairs of one group.

    Confirmatory are the pairs that include the reference condition; every other pair is
    exploratory and gets NaN. Without the primary outcome (a task without a requirement
    mapping) the rows stay as they are.
    """
    key = f"{PRIMARY_OUTCOME}_mannwhitney_p"
    if not rows or key not in rows[0]:
        return rows
    confirmatory = [i for i, r in enumerate(rows) if REFERENCE_CONDITION in (r["condition_a"], r["condition_b"])]
    adjusted = dict(zip(confirmatory, holm([rows[i][key] for i in confirmatory])))
    return [{**r, f"{PRIMARY_OUTCOME}_holm_p": adjusted.get(i, float("nan"))} for i, r in enumerate(rows)]


def _rank_biserial(n_a: int, n_b: int, u_stat: float) -> float:
    """Rank-biserial effect size: positive when group a tends to be larger than group b.

    ``u_stat`` is scipy's U statistic for the first sample (``a``); it is at its
    maximum (``n_a * n_b``) when every value in ``a`` exceeds every value in ``b``,
    so the effect size is derived as ``2U/(n_a*n_b) - 1`` to keep that case positive.
    """
    return 2.0 * u_stat / (n_a * n_b) - 1.0


def pairwise_tests(df: pd.DataFrame) -> pd.DataFrame:
    """Fisher's exact test on success and Mann-Whitney U on continuous metrics per condition pair.

    Pairs are formed within one (task, harness, model); conditions run under
    different harnesses are never compared with each other. Fisher's test uses
    every run (a timed-out run is a failure); turns, tokens and cost are tested
    over the measurable() subset only, so the tests and the cell summary always
    describe the same runs.
    """
    rows: list[dict[str, Any]] = []
    for (task, harness, model), g in valid_runs(df).groupby(PAIR_KEY):
        conditions = sorted(g["condition"].unique(), key=_condition_rank)
        group_rows: list[dict[str, Any]] = []
        for ca, cb in combinations(conditions, 2):
            a, b = g[g.condition == ca], g[g.condition == cb]
            ma, mb = measurable(a), measurable(b)
            sa, sb = successes(a), successes(b)
            _, fisher_p = sps.fisher_exact([[sa, len(a) - sa], [sb, len(b) - sb]])
            row: dict[str, Any] = {
                "task": task, "harness": harness, "model": model, "condition_a": ca, "condition_b": cb,
                "n_a": len(a), "n_b": len(b), "n_measured_a": len(ma), "n_measured_b": len(mb),
                "fisher_p": float(fisher_p),
            }
            for metric in [*CONTINUOUS, *(m for m in SCORES if m in g.columns)]:
                xa, xb = (ma, mb) if metric in MEASURED_ONLY else (a, b)
                if xa.empty or xb.empty:
                    row[f"{metric}_mannwhitney_p"] = float("nan")
                    row[f"{metric}_rank_biserial"] = float("nan")
                    continue
                # A run without grade.json has no score; like its success, it counts as a failure (0).
                va, vb = (xa[metric].fillna(0.0), xb[metric].fillna(0.0)) if metric in SCORES else (xa[metric], xb[metric])
                u_stat, p_value = sps.mannwhitneyu(va, vb, alternative="two-sided")
                row[f"{metric}_mannwhitney_p"] = float(p_value)
                row[f"{metric}_rank_biserial"] = _rank_biserial(len(xa), len(xb), float(u_stat))
            group_rows.append(row)
        rows.extend(_with_confirmatory_holm(group_rows))
    return pd.DataFrame(rows)


def series_label(task: str, harness: str, model: str, multi_harness: bool) -> str:
    """Legend entry of one line; the harness is only named when the data has several."""
    return f"{model} ({task}, {harness})" if multi_harness else f"{model} ({task})"


def plot_cost_vs_success(summary: pd.DataFrame, out_path: Path) -> None:
    """Cost on x, success rate on y, one marker per cell, conditions of a model connected."""
    fig, ax = plt.subplots(figsize=(7, 5))
    multi_harness = summary["harness"].nunique() > 1
    for (task, harness, model), g in summary.groupby(PAIR_KEY):
        g = _order(g)
        err = [g["success_rate"] - g["ci_low"], g["ci_high"] - g["success_rate"]]
        label = series_label(str(task), str(harness), str(model), multi_harness)
        ax.errorbar(g["mean_cost_usd"], g["success_rate"], yerr=err, marker="o", capsize=3, label=label)
        for _, r in g.iterrows():
            ax.annotate(str(r["condition"]).split("-")[0], (r["mean_cost_usd"], r["success_rate"]),
                        textcoords="offset points", xytext=(5, 5))
    ax.set_xlabel("Mean cost per run (USD)")
    ax.set_ylabel("Success rate")
    ax.set_ylim(-0.02, 1.02)
    ax.grid(True, alpha=0.3)
    ax.legend()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def write_report(summary: pd.DataFrame, tests: pd.DataFrame, out_path: Path, extra: str = "") -> None:
    """Markdown report with the cell summary, pairwise tests and optional extra sections."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    parts = ["# Results\n", "## Cells\n", summary.round(3).to_markdown(index=False), "\n\n## Pairwise tests\n"]
    parts.append(tests.round(4).to_markdown(index=False) if len(tests) else "_fewer than two conditions per model_")
    parts.append(
        "\n\nWith fewer than 10 runs per cell, p-values are reported for completeness and interpreted descriptively."
        "\nCost, token and turn statistics cover the `n_measured` runs that produced a result event; runs with"
        " subtype `timeout` or `missing_result` are excluded there but still count for the success rate,"
        " `timed_out_rate` and the wall clock. The Mann-Whitney tests on turns, tokens and cost use the same"
        " subset (`n_measured_a`, `n_measured_b`); Fisher's test and the wall-clock test use every run."
        " `requirement_score_holm_p` is the Mann-Whitney p-value of the requirement score, Holm-adjusted"
        " over the confirmatory comparisons (the pairs that include `B-full`); the other p-values are"
        " not adjusted."
        " Runs with subtype `rate_limited` (cut off by the subscription's usage limit), `ended_waiting`"
        " (the headless session ended while the agent waited for a background job) or `launch_failed`"
        " (the agent CLI ended before its first turn) are excluded from"
        " every statistic and counted per cell in `n_excluded`.\n"
    )
    parts.append(extra)
    out_path.write_text("\n".join(parts))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarise results.csv into report.md and figures.")
    parser.add_argument("--results", default=Path("results.csv"), type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--task-dir", type=Path, default=None,
                        help="task directory whose task.yaml maps checks to requirements")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        df = pd.read_csv(args.results)
    except pd.errors.EmptyDataError:
        df = pd.DataFrame()
    # Every run skipped (preflight) or lost: report that instead of failing on missing columns.
    if df.empty or "condition" not in df.columns:
        logger.warning("no runs in %s; writing an empty report", args.results)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "report.md").write_text("# Report\n\nThis experiment recorded no runs.\n")
        return 0
    # Imported here: aera.analysis.requirements builds on this module.
    from aera.analysis import requirements as req_mod

    spec = req_mod.load_requirements(args.task_dir) if args.task_dir else None
    if spec is not None:
        df = req_mod.with_requirement_columns(df, spec.items)
        # The primary outcome belongs next to the other per-run measures: results.csv gains the
        # requirement score and one column per requirement.
        df.to_csv(args.results, index=False)
    summary = cell_summary(df)
    tests = pairwise_tests(df)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary.to_csv(args.out_dir / "cells.csv", index=False)
    tests.to_csv(args.out_dir / "tests.csv", index=False)
    plot_cost_vs_success(summary, args.out_dir / "figures" / "cost_vs_success.png")
    extra = req_mod.write_tables(df, spec, args.out_dir) if spec is not None else ""
    if spec is not None:
        from aera.analysis import figures as fig_mod

        labels = {r.column: f"{r.id} {r.name}" for r in spec.items}
        req_rates = req_mod.item_rates(df, [r.column for r in spec.items])
        extra += fig_mod.write_figures(df, req_rates, labels, fig_mod.load_funnel(args.task_dir), args.out_dir)
    write_report(summary, tests, args.out_dir / "report.md", extra)
    logger.info("report written to %s", args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
