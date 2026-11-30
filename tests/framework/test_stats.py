import math
from pathlib import Path

import pandas as pd

from aera.analysis import stats


def frame() -> pd.DataFrame:
    rows = []
    for i in range(6):
        rows.append({
            "task": "t", "harness": "claude-code", "model": "m", "condition": "A-baseline",
            "success": i < 2, "partial_score": 0.5, "subtype": "success", "timed_out": False,
            "num_turns": 40 + i, "total_tokens": 1000 + i, "total_cost_usd": 2.0 + i * 0.1,
            "wall_clock_seconds": 600 + i, "blueprint_reads": 0, "needed_interaction": i == 5,
        })
        rows.append({
            "task": "t", "harness": "claude-code", "model": "m", "condition": "B-full",
            "success": i < 5, "partial_score": 0.9, "subtype": "success", "timed_out": False,
            "num_turns": 20 + i, "total_tokens": 800 + i, "total_cost_usd": 1.0 + i * 0.1,
            "wall_clock_seconds": 300 + i, "blueprint_reads": 3, "needed_interaction": False,
        })
    return pd.DataFrame(rows)


def test_wilson_interval_known_value() -> None:
    low, high = stats.wilson_interval(5, 10)
    assert abs(low - 0.2366) < 0.001 and abs(high - 0.7634) < 0.001
    assert stats.wilson_interval(0, 0) == (0.0, 0.0)


def test_cell_summary() -> None:
    s = stats.cell_summary(frame()).set_index("condition")
    assert s.loc["A-baseline", "n"] == 6 and s.loc["A-baseline", "successes"] == 2
    assert abs(s.loc["B-full", "success_rate"] - 5 / 6) < 1e-9
    assert s.loc["B-full", "median_turns"] == 22.5
    assert s.loc["B-full", "blueprint_read_rate"] == 1.0
    assert abs(s.loc["A-baseline", "interaction_rate"] - 1 / 6) < 1e-9
    assert list(s.index) == ["A-baseline", "B-full"]


def test_pairwise_tests_direction() -> None:
    t = stats.pairwise_tests(frame()).iloc[0]
    assert t["condition_a"] == "A-baseline" and t["condition_b"] == "B-full"
    assert 0 <= t["fisher_p"] <= 1
    assert t["num_turns_mannwhitney_p"] < 0.05
    assert t["num_turns_rank_biserial"] > 0.9  # A has more turns in every pair


def test_report_and_figure(tmp_path: Path) -> None:
    df = frame()
    summary = stats.cell_summary(df)
    stats.plot_cost_vs_success(summary, tmp_path / "fig.png")
    stats.write_report(summary, stats.pairwise_tests(df), tmp_path / "report.md")
    assert (tmp_path / "fig.png").stat().st_size > 1000
    text = (tmp_path / "report.md").read_text()
    assert "B-full" in text and "fisher_p" in text


def test_cli(tmp_path: Path, monkeypatch) -> None:
    frame().to_csv(tmp_path / "results.csv", index=False)
    monkeypatch.setattr("sys.argv", ["aera-stats", "--results", str(tmp_path / "results.csv"), "--out-dir", str(tmp_path / "out")])
    assert stats.main() == 0
    for name in ("cells.csv", "tests.csv", "report.md", "figures/cost_vs_success.png"):
        assert (tmp_path / "out" / name).exists(), name


def test_missing_success_counts_as_failure_in_both_summaries() -> None:
    """A run without a grade (NaN success) must not be counted as a success."""
    df = frame()
    df["success"] = df["success"].astype(object)
    successful_a = df.index[(df.condition == "A-baseline") & df.success.astype(bool)][0]
    df.loc[successful_a, "success"] = float("nan")
    summary = stats.cell_summary(df).set_index("condition")
    tests = stats.pairwise_tests(df).iloc[0]
    assert summary.loc["A-baseline", "successes"] == 1
    assert summary.loc["B-full", "successes"] == 5
    # The Fisher table uses exactly the counts the cell summary reports.
    assert tests["n_a"] == 6 and tests["n_b"] == 6
    assert stats.successes(df[df.condition == "A-baseline"]) == 1
    assert stats.successes(df[df.condition == "B-full"]) == 5


def timed_out_row() -> dict:
    """A run killed by the wall-clock budget: no result event, hence zero cost and turns."""
    return {
        "task": "t", "harness": "claude-code", "model": "m", "condition": "A-baseline",
        "success": False, "partial_score": 0.0, "subtype": "timeout", "timed_out": True,
        "num_turns": 0, "total_tokens": 0, "total_cost_usd": 0.0,
        "wall_clock_seconds": 1800, "blueprint_reads": 0, "needed_interaction": False,
    }


def test_timed_out_runs_are_excluded_from_cost_but_not_from_the_success_rate() -> None:
    df = pd.concat([frame(), pd.DataFrame([timed_out_row()])], ignore_index=True)
    s = stats.cell_summary(df).set_index("condition")
    baseline = stats.cell_summary(frame()).set_index("condition")
    assert s.loc["A-baseline", "n"] == 7 and s.loc["A-baseline", "n_measured"] == 6
    assert abs(s.loc["A-baseline", "success_rate"] - 2 / 7) < 1e-9
    assert abs(s.loc["A-baseline", "timed_out_rate"] - 1 / 7) < 1e-9
    # Cost, tokens and turns ignore the timed-out run entirely.
    assert s.loc["A-baseline", "mean_cost_usd"] == baseline.loc["A-baseline", "mean_cost_usd"]
    assert s.loc["A-baseline", "median_turns"] == baseline.loc["A-baseline", "median_turns"]
    assert s.loc["A-baseline", "median_total_tokens"] == baseline.loc["A-baseline", "median_total_tokens"]
    # The wall clock of a timed-out run is real and stays in.
    assert s.loc["A-baseline", "median_wall_clock_seconds"] > baseline.loc["A-baseline", "median_wall_clock_seconds"]


def test_report_notes_the_timeout_handling(tmp_path: Path) -> None:
    df = frame()
    stats.write_report(stats.cell_summary(df), stats.pairwise_tests(df), tmp_path / "report.md")
    text = (tmp_path / "report.md").read_text()
    assert "n_measured" in text and "timed_out_rate" in text


def test_harness_is_part_of_the_cell_and_of_the_pair_key() -> None:
    other = frame().assign(harness="opencode")
    df = pd.concat([frame(), other], ignore_index=True)
    s = stats.cell_summary(df)
    assert set(s["harness"]) == {"claude-code", "opencode"}
    assert len(s) == 4
    tests = stats.pairwise_tests(df)
    # One A-vs-B comparison per harness, never across harnesses.
    assert len(tests) == 2
    assert set(tests["harness"]) == {"claude-code", "opencode"}


def test_figure_labels_name_the_harness_only_when_several_are_present(tmp_path: Path) -> None:
    single = stats.cell_summary(frame())
    stats.plot_cost_vs_success(single, tmp_path / "one.png")
    both = stats.cell_summary(pd.concat([frame(), frame().assign(harness="opencode")], ignore_index=True))
    stats.plot_cost_vs_success(both, tmp_path / "two.png")
    assert (tmp_path / "one.png").stat().st_size > 1000
    assert (tmp_path / "two.png").stat().st_size > 1000
    assert stats.series_label("t", "claude-code", "m", False) == "m (t)"
    assert stats.series_label("t", "claude-code", "m", True) == "m (t, claude-code)"


def test_timed_out_runs_do_not_enter_the_mann_whitney_sample() -> None:
    """Turns, tokens and cost are tested over the same runs the cell summary averages."""
    df = pd.concat([frame(), pd.DataFrame([timed_out_row()])], ignore_index=True)
    with_timeout = stats.pairwise_tests(df).iloc[0]
    baseline = stats.pairwise_tests(frame()).iloc[0]
    assert with_timeout["n_a"] == 7 and with_timeout["n_measured_a"] == 6
    assert with_timeout["n_b"] == 6 and with_timeout["n_measured_b"] == 6
    for metric in ("num_turns", "total_tokens", "total_cost_usd"):
        assert with_timeout[f"{metric}_mannwhitney_p"] == baseline[f"{metric}_mannwhitney_p"]
        assert with_timeout[f"{metric}_rank_biserial"] == baseline[f"{metric}_rank_biserial"]
    # Fisher sees the extra failure, and the wall clock of a timed-out run is real.
    assert with_timeout["fisher_p"] != baseline["fisher_p"]
    assert with_timeout["wall_clock_seconds_mannwhitney_p"] != baseline["wall_clock_seconds_mannwhitney_p"]


def test_pairwise_tests_survive_a_condition_without_measurable_runs() -> None:
    rows = [dict(timed_out_row(), condition="A-baseline"), dict(timed_out_row(), condition="A-baseline")]
    df = pd.concat([frame()[frame().condition == "B-full"], pd.DataFrame(rows)], ignore_index=True)
    row = stats.pairwise_tests(df).iloc[0]
    assert row["n_measured_a"] == 0
    assert math.isnan(row["num_turns_mannwhitney_p"])
    assert not math.isnan(row["fisher_p"])


def test_launch_failed_runs_are_dropped_and_counted_as_excluded() -> None:
    failed = dict(timed_out_row(), subtype="launch_failed", timed_out=False, wall_clock_seconds=1)
    df = pd.concat([frame(), pd.DataFrame([failed])], ignore_index=True)
    s = stats.cell_summary(df).set_index("condition")
    base = stats.cell_summary(frame()).set_index("condition")
    assert s.loc["A-baseline", "n"] == base.loc["A-baseline", "n"]
    assert s.loc["A-baseline", "success_rate"] == base.loc["A-baseline", "success_rate"]
    assert s.loc["A-baseline", "n_excluded"] == 1


def test_rate_limited_runs_are_dropped_from_every_statistic() -> None:
    limited = dict(timed_out_row(), subtype="rate_limited", timed_out=False, wall_clock_seconds=2)
    df = pd.concat([frame(), pd.DataFrame([limited, limited])], ignore_index=True)
    s = stats.cell_summary(df).set_index("condition")
    base = stats.cell_summary(frame()).set_index("condition")
    assert s.loc["A-baseline", "n"] == 6
    assert s.loc["A-baseline", "success_rate"] == base.loc["A-baseline", "success_rate"]
    assert s.loc["A-baseline", "median_wall_clock_seconds"] == base.loc["A-baseline", "median_wall_clock_seconds"]
    t, tb = stats.pairwise_tests(df).iloc[0], stats.pairwise_tests(frame()).iloc[0]
    assert t["n_a"] == 6 and t["fisher_p"] == tb["fisher_p"]


def test_scores_are_tested_between_conditions() -> None:
    df = frame().assign(requirement_score=lambda d: d["partial_score"])
    row = stats.pairwise_tests(df).iloc[0]
    assert row["partial_score_mannwhitney_p"] < 0.05
    # A's scores (0.5) are all below B's (0.9): rank-biserial of A vs B is -1.
    assert row["partial_score_rank_biserial"] == -1.0
    assert "requirement_score_mannwhitney_p" in row.index


def test_confirmatory_comparisons_of_the_requirement_score_are_holm_adjusted() -> None:
    # Three conditions: B against A and B against C are confirmatory, A against C is not.
    base = frame().assign(requirement_score=lambda d: d["partial_score"])
    generic = base[base.condition == "A-baseline"].assign(condition="C-generic", requirement_score=0.6)
    tests = stats.pairwise_tests(pd.concat([base, generic], ignore_index=True))
    pairs = {(r["condition_a"], r["condition_b"]): r for _, r in tests.iterrows()}
    raw = [pairs[("A-baseline", "B-full")]["requirement_score_mannwhitney_p"],
           pairs[("B-full", "C-generic")]["requirement_score_mannwhitney_p"]]
    expected = stats.holm(raw)
    assert pairs[("A-baseline", "B-full")]["requirement_score_holm_p"] == expected[0]
    assert pairs[("B-full", "C-generic")]["requirement_score_holm_p"] == expected[1]
    assert expected[0] >= raw[0] and expected[1] >= raw[1]
    assert math.isnan(pairs[("A-baseline", "C-generic")]["requirement_score_holm_p"])
    # Without a requirement mapping there is no primary outcome and no adjusted column.
    assert "requirement_score_holm_p" not in stats.pairwise_tests(frame()).columns


def test_cell_summary_reports_requirement_score_when_present() -> None:
    s = stats.cell_summary(frame().assign(requirement_score=0.25)).set_index("condition")
    assert s.loc["A-baseline", "mean_requirement_score"] == 0.25
    assert "mean_requirement_score" not in stats.cell_summary(frame()).columns


def test_main_writes_requirement_tables(tmp_path: Path) -> None:
    task = tmp_path / "task"
    task.mkdir()
    (task / "task.yaml").write_text(
        "requirements:\n  source: test\n  gate: a\n  items:\n"
        "    - {id: R1, name: One, checks: [a]}\n    - {id: R2, name: Two, checks: [a, b]}\n"
    )
    df = frame().assign(check_a=True, check_b=lambda d: d["condition"] == "B-full")
    df.to_csv(tmp_path / "results.csv", index=False)
    out = tmp_path / "out"
    assert stats.main(["--results", str(tmp_path / "results.csv"), "--out-dir", str(out), "--task-dir", str(task)]) == 0
    for name in ("checks.csv", "requirements.csv", "requirement_tests.csv", "check_tests.csv",
                 "figures/requirements.png", "figures/checks.png"):
        assert (out / name).exists(), name
    req = pd.read_csv(out / "requirements.csv").set_index(["condition", "item"])
    assert req.loc[("A-baseline", "req_R2"), "rate"] == 0.0 and req.loc[("B-full", "req_R2"), "rate"] == 1.0
    report = (out / "report.md").read_text()
    assert "## Requirements" in report and "R2 Two" in report
    # The primary outcome is written back next to the other per-run measures.
    scored = pd.read_csv(tmp_path / "results.csv")
    assert {"requirement_score", "req_R1", "req_R2"} <= set(scored.columns)
    assert set(scored[scored.condition == "A-baseline"]["requirement_score"]) == {0.5}
    assert "requirement_score_holm_p" in pd.read_csv(out / "tests.csv").columns


def test_ended_waiting_runs_are_excluded_and_counted() -> None:
    df = frame()
    df.loc[0, "subtype"] = "ended_waiting"  # an A run
    df.loc[1, "subtype"] = "rate_limited"   # a B run
    s = stats.cell_summary(df).set_index("condition")
    assert s.loc["A-baseline", "n"] == 5 and s.loc["A-baseline", "n_excluded"] == 1
    assert s.loc["B-full", "n"] == 5 and s.loc["B-full", "n_excluded"] == 1


def test_a_run_without_grade_scores_zero_like_a_failure() -> None:
    df = frame()
    df.loc[0, "partial_score"] = float("nan")  # an A run that was never graded
    row = stats.pairwise_tests(df).iloc[0]
    assert not math.isnan(row["partial_score_mannwhitney_p"])
    s = stats.cell_summary(df).set_index("condition")
    assert abs(s.loc["A-baseline", "mean_partial_score"] - 0.5 * 5 / 6) < 1e-9


def test_cell_summary_reports_blueprint_use_rate() -> None:
    df = frame().assign(blueprint_code_used=lambda d: d["condition"] == "B-full")
    s = stats.cell_summary(df).set_index("condition")
    assert s.loc["B-full", "blueprint_use_rate"] == 1.0 and s.loc["A-baseline", "blueprint_use_rate"] == 0.0


def test_cli_with_no_runs_writes_a_report_instead_of_crashing(tmp_path: Path) -> None:
    """An experiment whose every run was skipped leaves a results.csv without rows (or even
    without a header); the analysis must say so, not raise KeyError('condition')."""
    for content in ("", "task,harness,model,condition,success\n"):
        results = tmp_path / "results.csv"
        results.write_text(content)
        out = tmp_path / f"out{len(content)}"
        assert stats.main(["--results", str(results), "--out-dir", str(out)]) == 0
        assert "no runs" in (out / "report.md").read_text()
