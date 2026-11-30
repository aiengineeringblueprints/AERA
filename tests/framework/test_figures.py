from pathlib import Path

import pandas as pd
import pytest

from aera.analysis import figures
from aera.analysis.figures import Stage


def runs() -> pd.DataFrame:
    rows = []
    for i in range(4):
        rows.append({"task": "t", "harness": "h", "model": "m", "condition": "A-baseline", "subtype": "success",
                     "success": False, "total_cost_usd": 1.0 + i, "requirement_score": 0.25 * i,
                     "check_a": True, "check_b": i >= 2, "check_c": False})
        rows.append({"task": "t", "harness": "h", "model": "m", "condition": "B-full", "subtype": "success",
                     "success": i >= 1, "total_cost_usd": 0.5, "requirement_score": 1.0 if i >= 1 else 0.5,
                     "check_a": True, "check_b": True, "check_c": i >= 1})
    return pd.DataFrame(rows)


STAGES = (Stage("Infra", ("check_a",)), Stage("Tracking", ("check_b",)), Stage("Versioning", ("check_c",)))


def test_pass_at_k_and_pass_hat_k_known_values() -> None:
    # n=4, c=2: pass@1 = 0.5, pass@2 = 1 - C(2,2)/C(4,2) = 5/6; pass^2 = C(2,2)/C(4,2) = 1/6.
    assert figures.pass_at_k(4, 2, 1) == pytest.approx(0.5)
    assert figures.pass_at_k(4, 2, 2) == pytest.approx(5 / 6)
    assert figures.pass_hat_k(4, 2, 2) == pytest.approx(1 / 6)
    assert figures.pass_at_k(4, 0, 3) == 0.0 and figures.pass_hat_k(4, 4, 4) == 1.0
    assert figures.pass_at_k(4, 3, 2) == 1.0  # any 2 of 4 contain a success when only one run fails


def test_pass_k_table() -> None:
    table = figures.pass_k_table(runs()).set_index(["condition", "k"])
    assert table.loc[("B-full", 1), "pass_at_k"] == pytest.approx(0.75)
    assert table.loc[("B-full", 4), "pass_hat_k"] == 0.0
    assert table.loc[("A-baseline", 4), "pass_at_k"] == 0.0
    assert table.index.get_level_values("k").max() == 4


def test_funnel_is_cumulative() -> None:
    funnel = figures.funnel_rates(runs(), STAGES).set_index(["condition", "stage"])
    assert list(funnel.loc["A-baseline"]["rate"]) == [1.0, 0.5, 0.0]
    assert list(funnel.loc["B-full"]["rate"]) == [1.0, 1.0, 0.75]
    assert list(funnel.loc["A-baseline"]["order"]) == [0, 1, 2]


def test_load_funnel_stages(tmp_path: Path) -> None:
    (tmp_path / "task.yaml").write_text(
        "requirements:\n  items: []\n  funnel:\n"
        "    - {stage: Infra, checks: [compose_running]}\n    - {stage: Serving, checks: [health, predict]}\n"
    )
    assert figures.load_funnel(tmp_path) == (Stage("Infra", ("check_compose_running",)),
                                             Stage("Serving", ("check_health", "check_predict")))
    (tmp_path / "task.yaml").write_text("id: x\n")
    assert figures.load_funnel(tmp_path) == ()


def test_bootstrap_interval_is_seeded_and_brackets_the_mean() -> None:
    values = pd.Series([0.0, 0.25, 0.5, 0.75, 1.0])
    low, high = figures.bootstrap_mean_ci(values)
    assert (low, high) == figures.bootstrap_mean_ci(values)
    assert low < 0.5 < high and 0.0 <= low and high <= 1.0
    assert figures.bootstrap_mean_ci(pd.Series([0.4])) == (0.4, 0.4)


def test_score_cells_and_all_figures_are_written(tmp_path: Path) -> None:
    df = runs()
    cells = figures.score_cells(df).set_index("condition")
    assert cells.loc["B-full", "mean_requirement_score"] == pytest.approx(0.875)
    assert cells.loc["A-baseline", "mean_cost_usd"] == pytest.approx(2.5)
    rates = pd.DataFrame([
        {"condition": "A-baseline", "item": "req_R1", "rate": 0.5}, {"condition": "B-full", "item": "req_R1", "rate": 1.0},
    ])
    section = figures.write_figures(df, rates, {"req_R1": "R1 One"}, STAGES, tmp_path)
    for name in ("requirements_heatmap.png", "funnel.png", "pass_k.png", "requirements_vs_cost.png"):
        assert (tmp_path / "figures" / name).exists(), name
    assert (tmp_path / "funnel.csv").exists() and (tmp_path / "pass_k.csv").exists()
    assert "## Workflow funnel" in section and "## Reliability" in section
