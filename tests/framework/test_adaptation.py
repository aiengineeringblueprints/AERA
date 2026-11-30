"""Adaptation of the blueprint's code and the check that a distinctive script really is the blueprint's."""

from __future__ import annotations

import json
from pathlib import Path

from aera.analysis import adaptation, extract

BLUEPRINT_SCRIPT = '''"""Export the champion model from the MLflow registry with its model card."""
import argparse
import json
import mlflow
from mlflow.tracking import MlflowClient


def export(name: str, alias: str, out: str) -> None:
    client = MlflowClient()
    version = client.get_model_version_by_alias(name, alias)
    run = client.get_run(version.run_id)
    path = mlflow.artifacts.download_artifacts(run_id=version.run_id, artifact_path="model", dst_path=out)
    card = {"model": name, "version": version.version, "run": version.run_id, "params": run.data.params}
    with open(f"{out}/MODEL_CARD.json", "w") as handle:
        json.dump(card, handle, indent=2)
    print(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default="screw_classifier")
    parser.add_argument("--alias", default="champion")
    parser.add_argument("--out", default="output")
    args = parser.parse_args()
    export(args.name, args.alias, args.out)
'''
OWN_SCRIPT = '''import os, shutil, sys
from pathlib import Path

SOURCE = Path("models") / "best"
TARGET = Path(sys.argv[1] if len(sys.argv) > 1 else "output")
TARGET.mkdir(parents=True, exist_ok=True)
for item in sorted(SOURCE.iterdir()):
    if item.is_file() and not item.name.startswith("."):
        shutil.copy2(item, TARGET / item.name)
        print("copied", item.name, os.path.getsize(item))
with open(TARGET / "MODEL_CARD.md", "w") as handle:
    handle.write("# Model card\\n\\nTrained by train.py on the screw images; best epoch by val_accuracy.\\n")
'''


def _reference(root: Path) -> Path:
    ref = root / "reference"
    (ref / "model_training").mkdir(parents=True)
    (ref / "model_training" / "export_champion.py").write_text(BLUEPRINT_SCRIPT)
    return ref


def test_comments_do_not_count_and_containment_is_directional() -> None:
    code = "def f(x):\n    return x + 1  # add one\n"
    assert adaptation.shingles(code) == adaptation.shingles("# header\ndef f(x):\n    return x + 1\n")
    part, whole = adaptation.shingles(code), adaptation.shingles(code + "\ndef g(y):\n    return y * 2\n")
    assert adaptation.containment(part, whole) == 1.0 and adaptation.containment(whole, part) < 1.0


def test_copied_file_is_adapted_and_own_file_is_not(tmp_path: Path) -> None:
    ref = _reference(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "export.py").write_text(BLUEPRINT_SCRIPT.replace("screw_classifier", "my_model"))
    copied = adaptation.adaptation(ws, ref)
    assert copied["blueprint_adapted"] and copied["blueprint_adapt_score"] >= adaptation.ADAPTED_AT
    (ws / "export.py").write_text(OWN_SCRIPT)
    own = adaptation.adaptation(ws, ref)
    assert not own["blueprint_adapted"] and own["blueprint_adapt_score"] < adaptation.ADAPTED_AT


def test_the_material_inside_the_workspace_is_not_the_agents_code(tmp_path: Path) -> None:
    ref = _reference(tmp_path)
    ws = tmp_path / "ws"
    (ws / "blueprint" / "model_training").mkdir(parents=True)
    (ws / "blueprint" / "model_training" / "export_champion.py").write_text(BLUEPRINT_SCRIPT)
    (ws / ".venv" / "lib").mkdir(parents=True)
    (ws / ".venv" / "lib" / "copy.py").write_text(BLUEPRINT_SCRIPT)
    assert adaptation.adaptation(ws, ref)["blueprint_adapted"] is False


def test_material_under_any_name_is_not_the_agents_code(tmp_path: Path) -> None:
    # A study that delivers its reference implementation as rag-reference/ names it in uptake.yaml.
    ref = _reference(tmp_path)
    ws = tmp_path / "ws"
    (ws / "rag-reference" / "pipeline").mkdir(parents=True)
    (ws / "rag-reference" / "pipeline" / "export_champion.py").write_text(BLUEPRINT_SCRIPT)
    assert adaptation.adaptation(ws, ref)["blueprint_adapted"] is True   # unnamed: counted as own code
    assert adaptation.adaptation(ws, ref, ("rag-reference/",))["blueprint_adapted"] is False


def test_tiny_files_are_ignored(tmp_path: Path) -> None:
    ref = _reference(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "x.py").write_text("import json\n")
    assert adaptation.adaptation(ws, ref)["blueprint_adapt_score"] == 0.0


def test_a_self_written_script_with_a_blueprint_name_is_not_blueprint_code(tmp_path: Path) -> None:
    """An agent may write and run its own file under a blueprint script's name."""
    ref = _reference(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "export_champion.py").write_text(OWN_SCRIPT)
    args = ("export_champion.py", "python export_champion.py", False, ws, ("blueprint/",), ref)
    assert adaptation.runs_material_code(*args) is False
    (ws / "export_champion.py").write_text(BLUEPRINT_SCRIPT)
    assert adaptation.runs_material_code(*args) is True
    assert adaptation.runs_material_code("export_champion.py", "python blueprint/model_training/export_champion.py", True,
                                         ws, ("blueprint/",), ref) is True
    assert adaptation.runs_material_code("export_champion.py", "python export_champion.py", False,
                                         tmp_path / "missing", ("blueprint/",), ref) is True


def _bash(cmd: str, tid: str) -> list[dict]:
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd}}]}}
    res = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "x", "is_error": False}]}}
    return [use, res]


def test_extract_reports_adaptation_and_drops_the_name_only_false_positive(tmp_path: Path, monkeypatch) -> None:
    ref = _reference(tmp_path)
    monkeypatch.setenv("AERA_ADAPTATION_REFERENCE", str(ref))
    run = tmp_path / "run"
    ws = run / "workspace"
    (ws / "blueprint" / "model_training").mkdir(parents=True)
    (ws / "blueprint" / "model_training" / "export_champion.py").write_text(BLUEPRINT_SCRIPT)
    (ws / "export_champion.py").write_text(OWN_SCRIPT)
    result = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "usage": {}}
    events = _bash("python export_champion.py --out output", "1") + [result]
    (run / "transcript.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    (run / "result.json").write_text(json.dumps(result))
    (run / "run_meta.json").write_text(json.dumps({"condition": "B-full"}))
    m = extract.extract_metrics(run)
    assert m["blueprint_code_used"] is False and m["blueprint_adapted"] is False
    (ws / "export_champion.py").write_text(BLUEPRINT_SCRIPT)
    m = extract.extract_metrics(run)
    assert m["blueprint_code_used"] is True and m["blueprint_adapted"] is True
    assert m["blueprint_adapt_top"].startswith("export_champion.py ~ model_training/export_champion.py")
