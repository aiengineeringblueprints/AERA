import json
from pathlib import Path

import pytest

joblib = pytest.importorskip("joblib")  # optional extra `fixture` (uv sync --all-extras)

FIXTURE = Path("tasks/deploy-compose/fixture")
HOLDOUT = Path("tasks/deploy-compose/holdout")


def test_fixture_files_exist() -> None:
    for name in ("model.pkl", "MODEL_CARD.md", "sample_request.json", "expected_response.json"):
        assert (FIXTURE / name).is_file(), name


def test_model_reproduces_expected_response() -> None:
    model = joblib.load(FIXTURE / "model.pkl")
    request = json.loads((FIXTURE / "sample_request.json").read_text())
    expected = json.loads((FIXTURE / "expected_response.json").read_text())
    predictions = [int(p) for p in model.predict(request["instances"])]
    assert predictions == expected["predictions"]


def test_holdout_pair_is_reproduced_by_the_model_and_differs_from_the_sample() -> None:
    model = joblib.load(FIXTURE / "model.pkl")
    request = json.loads((HOLDOUT / "holdout_request.json").read_text())
    expected = json.loads((HOLDOUT / "holdout_response.json").read_text())
    sample = json.loads((FIXTURE / "sample_request.json").read_text())
    sample_expected = json.loads((FIXTURE / "expected_response.json").read_text())
    assert [int(p) for p in model.predict(request["instances"])] == expected["predictions"]
    # A service that echoes the fixture response must fail the hold-out request.
    assert request["instances"] != sample["instances"]
    assert expected["predictions"] != sample_expected["predictions"]
