"""Fixtures of the framework tests: they must not depend on the example's conditions."""

from __future__ import annotations

from pathlib import Path

import pytest

# A reference condition as a study would write it: the material lives under blueprint/, and a few
# script names are distinctive enough to count as running the material's code.
REFERENCE_UPTAKE = """\
material_dirs: [blueprint/]
distinctive_scripts:
  - setup_lakefs.py
  - export_champion.py
  - model_deployment/deploy.py
  - model_deployment.deploy
"""


@pytest.fixture(autouse=True)
def conditions_dir(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A conditions directory of its own per test, with a B-full condition and an empty reference."""
    root = tmp_path_factory.mktemp("conditions")
    (root / "B-full" / "overlay" / "blueprint").mkdir(parents=True)
    (root / "B-full" / "uptake.yaml").write_text(REFERENCE_UPTAKE)
    monkeypatch.setenv("AERA_CONDITIONS_DIR", str(root))
    monkeypatch.delenv("AERA_ADAPTATION_REFERENCE", raising=False)
    return root
