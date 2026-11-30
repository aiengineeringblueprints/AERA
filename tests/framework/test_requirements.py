import math
from pathlib import Path

import pandas as pd
import pytest

from aera.analysis import requirements
from aera.analysis.requirements import Requirement

REQS = (
    Requirement("R1", "tracking", ("check_a", "check_b")),
    Requirement("R2", "versioning", ("check_c",)),
)


def frame() -> pd.DataFrame:
    rows = []
    for i in range(4):
        # A: check_a always, check_b in half the runs, check_c never; gate passed in 2 runs.
        rows.append({"task": "t", "harness": "h", "model": "m", "condition": "A-baseline", "subtype": "success",
                     "check_a": True, "check_b": i < 2, "check_c": False, "check_gate": i < 2})
        # B: everything passes except check_c in the last run.
        rows.append({"task": "t", "harness": "h", "model": "m", "condition": "B-full", "subtype": "success",
                     "check_a": True, "check_b": True, "check_c": i < 3, "check_gate": True})
    return pd.DataFrame(rows)


def test_load_requirements_from_task_yaml(tmp_path: Path) -> None:
    (tmp_path / "task.yaml").write_text(
        "requirements:\n"
        "  source: catalog X\n"
        "  gate: service_running\n"
        "  items:\n"
        "    - {id: R_1, name: Serving, checks: [health, predict]}\n"
        "    - {id: R_2, name: Deployment, checks: [service_running]}\n"
    )
    spec = requirements.load_requirements(tmp_path)
    assert spec is not None and spec.source == "catalog X" and spec.gate == "check_service_running"
    assert spec.items[0] == Requirement("R_1", "Serving", ("check_health", "check_predict"))


def test_task_without_requirements(tmp_path: Path) -> None:
    (tmp_path / "task.yaml").write_text("id: x\n")
    assert requirements.load_requirements(tmp_path) is None


def test_requirement_columns_and_score() -> None:
    df = requirements.with_requirement_columns(frame(), REQS)
    a = df[df.condition == "A-baseline"]
    assert list(a["req_R1"]) == [True, True, False, False]
    assert not a["req_R2"].any()
    assert list(a["requirement_score"]) == [0.5, 0.5, 0.0, 0.0]
    assert "req_R1" not in frame().columns  # input not mutated


def test_missing_check_column_is_an_error() -> None:
    with pytest.raises(ValueError, match="check_zzz"):
        requirements.with_requirement_columns(frame(), (Requirement("R9", "x", ("check_zzz",)),))


def test_missing_check_value_counts_as_failed() -> None:
    df = frame().astype({"check_c": object})
    df.loc[df.condition == "B-full", "check_c"] = None
    out = requirements.with_requirement_columns(df, REQS)
    assert not out[out.condition == "B-full"]["req_R2"].any()


def test_item_rates_with_interval_and_gate() -> None:
    df = requirements.with_requirement_columns(frame(), REQS)
    rates = requirements.item_rates(df, ["req_R1", "req_R2"], gate="check_gate").set_index(["condition", "item"])
    r1a = rates.loc[("A-baseline", "req_R1")]
    assert r1a["n"] == 4 and r1a["passed"] == 2 and r1a["rate"] == 0.5
    assert 0 < r1a["ci_low"] < 0.5 < r1a["ci_high"] < 1
    # Gated: only runs that passed the gate; A's two gated runs both fulfil R1.
    assert r1a["n_gated"] == 2 and r1a["gated_rate"] == 1.0
    assert rates.loc[("B-full", "req_R2"), "rate"] == 0.75


def test_item_tests_holm_adjusted() -> None:
    df = requirements.with_requirement_columns(frame(), REQS)
    tests = requirements.item_tests(df, ["req_R1", "req_R2"]).set_index("item")
    assert set(tests.columns) >= {"condition_a", "condition_b", "rate_a", "rate_b", "fisher_p", "holm_p"}
    assert tests.loc["req_R2", "rate_a"] == 0.0 and tests.loc["req_R2", "rate_b"] == 0.75
    assert (tests["holm_p"] >= tests["fisher_p"]).all() and (tests["holm_p"] <= 1).all()


def test_holm_known_values() -> None:
    assert requirements.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert requirements.holm([]) == []
    assert math.isnan(requirements.holm([float("nan"), 0.01])[0])


def test_write_tables_one_figure_per_model(tmp_path: Path) -> None:
    """Several models in one experiment get one figure each instead of a crash."""
    spec = requirements.RequirementSpec(source="catalog", gate=None, items=REQS)
    two = pd.concat([frame(), frame().assign(model="other/model")], ignore_index=True)
    requirements.write_tables(requirements.with_requirement_columns(two, REQS), spec, tmp_path)
    figures = sorted(p.name for p in (tmp_path / "figures").glob("*.png"))
    assert figures == ["checks_m.png", "checks_other-model.png", "requirements_m.png", "requirements_other-model.png"]
    # A single model keeps the plain file names the reports link to.
    single = tmp_path / "single"
    single.mkdir()
    requirements.write_tables(requirements.with_requirement_columns(frame(), REQS), spec, single)
    assert sorted(p.name for p in (single / "figures").glob("*.png")) == ["checks.png", "requirements.png"]


def test_plot_item_rates_rejects_two_models() -> None:
    df = requirements.with_requirement_columns(pd.concat([frame(), frame().assign(model="m2")]), REQS)
    rates = requirements.item_rates(df, ["req_R1"])
    with pytest.raises(ValueError, match="one task x harness x model"):
        requirements.plot_item_rates(rates, {}, Path("/nonexistent/x.png"), "t")

