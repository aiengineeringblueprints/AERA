"""Uptake patterns: which agent actions count as reading or using a condition's material."""

from __future__ import annotations

import json
from pathlib import Path

from aera.analysis import uptake


def _condition(root: Path, name: str, text: str | None = None) -> Path:
    cond = root / name
    cond.mkdir(parents=True, exist_ok=True)
    if text is not None:
        (cond / "uptake.yaml").write_text(text)
    return cond


def test_default_patterns_name_no_material() -> None:
    p = uptake.DEFAULT
    assert p.material_dirs == () and p.distinctive_scripts == ()
    assert p.skill_marker == ".claude/skills/"


def test_condition_file_is_read(tmp_path: Path) -> None:
    _condition(tmp_path, "X", "material_dirs: [docs/]\ndistinctive_scripts: []\n")
    p = uptake.load_uptake(tmp_path / "X")
    assert p.material_dirs == ("docs/",) and p.distinctive_scripts == ()
    assert p.skill_marker == ".claude/skills/"


def test_condition_without_file_gets_the_default(tmp_path: Path) -> None:
    _condition(tmp_path, "Plain")
    assert uptake.load_uptake(tmp_path / "Plain") == uptake.DEFAULT
    assert uptake.load_uptake(tmp_path / "missing") == uptake.DEFAULT


def test_patterns_for_run_follow_run_meta(tmp_path: Path) -> None:
    conditions = tmp_path / "conditions"
    _condition(conditions, "C-generic", "material_dirs: [docs/]\ndistinctive_scripts: []\n")
    run = tmp_path / "run"
    run.mkdir()
    (run / "run_meta.json").write_text(json.dumps({"condition": "C-generic"}))
    assert uptake.patterns_for_run(run, conditions).material_dirs == ("docs/",)
    (run / "run_meta.json").write_text(json.dumps({}))
    assert uptake.patterns_for_run(run, conditions) == uptake.DEFAULT


def test_material_matching_uses_path_boundaries_and_scripts() -> None:
    p = uptake.UptakePatterns(".claude/skills/", ("blueprint/",), ("setup_lakefs.py",))
    assert p.mentions_material({"file_path": "blueprint/README.md"})
    assert p.mentions_material({"command": "cat .claude/skills/x/SKILL.md"})
    assert not p.mentions_material({"file_path": "notes-about-blueprint/x"})
    assert p.is_material_copy("cp -r blueprint/model_training ./mt")
    assert p.is_material_copy("rsync -a blueprint/ dest/")
    assert not p.is_material_copy("ls blueprint/")
    assert p.runs_material_script("python blueprint/model_training/setup_lakefs.py")
    assert p.runs_material_script("uv run setup_lakefs.py --repo x")
    assert not p.runs_material_script("python train.py")


def test_empty_material_never_matches() -> None:
    p = uptake.UptakePatterns(".claude/skills/", (), ())
    assert not p.mentions_material({"file_path": "docs/README.md"})
    assert not p.is_material_copy("cp -r docs/ x")
    assert not p.runs_material_script("python setup_lakefs.py")


def test_adaptation_reference_comes_from_the_reference_conditions_uptake_file(tmp_path: Path, monkeypatch) -> None:
    conditions = tmp_path / "conditions"
    (conditions / "B-full").mkdir(parents=True)
    assert uptake.adaptation_reference(conditions) == conditions / "B-full" / "overlay" / "blueprint"
    (conditions / "B-full" / "uptake.yaml").write_text("material_dirs: [rag/]\nadaptation_reference: rag/impl\n")
    assert uptake.adaptation_reference(conditions) == conditions / "B-full" / "overlay" / "rag" / "impl"
    monkeypatch.setenv("AERA_ADAPTATION_REFERENCE", "/elsewhere")
    assert uptake.adaptation_reference(conditions) == Path("/elsewhere")
