"""Generate the iris example fixture and the hold-out pair used by the grader.

Writes model.pkl, MODEL_CARD.md, sample_request.json and expected_response.json
into ``fixture/`` and holdout_request.json / holdout_response.json into
``holdout/``. Only ``fixture/`` is copied into an agent workspace.
"""

import json
import logging
from pathlib import Path

import joblib
import sklearn
from sklearn.datasets import load_iris
from sklearn.linear_model import LogisticRegression

logger = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
SEED = 42
SAMPLE_INSTANCES = [[5.1, 3.5, 1.4, 0.2], [6.7, 3.0, 5.2, 2.3], [5.9, 3.0, 4.2, 1.5]]
# Three different instances, one per class and deliberately in another class order
# than SAMPLE_INSTANCES, kept out of the workspace so that a service which returns
# a hard-coded copy of expected_response.json fails the hold-out request.
HOLDOUT_INSTANCES = [[6.3, 3.3, 6.0, 2.5], [4.9, 3.0, 1.4, 0.2], [5.5, 2.4, 3.8, 1.1]]


def build_model() -> LogisticRegression:
    """Train a small deterministic classifier on the iris dataset."""
    data = load_iris()
    model = LogisticRegression(max_iter=500, random_state=SEED)
    model.fit(data.data, data.target)
    return model


def _write_pair(target_dir: Path, prefix: str, model: LogisticRegression, instances: list[list[float]]) -> None:
    """Write one request/response pair named <prefix>_request.json / <prefix>_response.json."""
    target_dir.mkdir(parents=True, exist_ok=True)
    predictions = [int(p) for p in model.predict(instances)]
    (target_dir / f"{prefix}_request.json").write_text(json.dumps({"instances": instances}, indent=2) + "\n")
    (target_dir / f"{prefix}_response.json").write_text(json.dumps({"predictions": predictions}, indent=2) + "\n")


def write_holdout(target_dir: Path, model: LogisticRegression) -> None:
    """Write the hold-out pair the grader uses in addition to the fixture sample."""
    _write_pair(target_dir, "holdout", model, HOLDOUT_INSTANCES)
    logger.info("Hold-out pair written to %s", target_dir)


def write_fixture(target_dir: Path) -> None:
    """Write the four fixture files into target_dir."""
    model = build_model()
    joblib.dump(model, target_dir / "model.pkl")
    predictions = [int(p) for p in model.predict(SAMPLE_INSTANCES)]
    (target_dir / "sample_request.json").write_text(
        json.dumps({"instances": SAMPLE_INSTANCES}, indent=2) + "\n"
    )
    (target_dir / "expected_response.json").write_text(
        json.dumps({"predictions": predictions}, indent=2) + "\n"
    )
    card = (
        "# Model card: iris example\n\n"
        "- Format: scikit-learn `LogisticRegression`, serialized with joblib (`model.pkl`)\n"
        f"- scikit-learn version used for training: {sklearn.__version__}\n"
        "- Input: list of instances, each a list of 4 floats in this order: "
        "sepal length, sepal width, petal length, petal width (cm)\n"
        "- Output: integer class id per instance: 0 = setosa, 1 = versicolor, 2 = virginica\n"
        "- The object exposes `predict(X)`; call it with a 2D array of shape (n, 4).\n"
    )
    (target_dir / "MODEL_CARD.md").write_text(card)
    logger.info("Fixture written to %s", target_dir)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    write_fixture(HERE)
    write_holdout(HERE.parent / "holdout", build_model())
