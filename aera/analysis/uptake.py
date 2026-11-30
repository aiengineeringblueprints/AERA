"""Uptake patterns: which agent actions count as reading or using a condition's material.

The manipulation check of the study asks whether an agent read the material its condition
delivered and whether it built on it (copied from it or ran its distinctive scripts). What
"the material" is depends on the condition and the blueprint, so the patterns live next to
the condition (`conditions/<name>/uptake.yaml`), not in code. A condition without the file
has no material beyond its skills.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)
UPTAKE_FILE = "uptake.yaml"
COPY_COMMANDS = ("cp", "rsync", "install")


@dataclass(frozen=True)
class UptakePatterns:
    """What counts as the condition's material in tool inputs and shell commands."""

    skill_marker: str
    material_dirs: tuple[str, ...]
    distinctive_scripts: tuple[str, ...]

    def _dir_pattern(self) -> re.Pattern[str] | None:
        if not self.material_dirs:
            return None
        # A material directory only counts at a path boundary, so that an unrelated path such as
        # "notes-about-blueprint/x" does not inflate the check.
        alternatives = "|".join(re.escape(d) for d in self.material_dirs)
        return re.compile(rf"""(^|["' /])(?:{alternatives})""")

    def mentions_material(self, tool_input: dict[str, Any]) -> bool:
        """True when a tool input points at the skill directory or at the material."""
        text = json.dumps(tool_input)
        if self.skill_marker and self.skill_marker in text:
            return True
        pattern = self._dir_pattern()
        return pattern is not None and pattern.search(text) is not None

    def is_material_copy(self, command: str) -> bool:
        """A shell command that copies from the material (cp, rsync, install)."""
        if not self.material_dirs:
            return False
        alternatives = "|".join(re.escape(d) for d in self.material_dirs)
        verbs = "|".join(COPY_COMMANDS)
        return re.search(rf"\b(?:{verbs})\b[^|;&]*\b(?:{alternatives})", command) is not None

    def material_script_in(self, command: str) -> str | None:
        """The distinctive script a shell command runs, if any (by name only)."""
        if not self.distinctive_scripts:
            return None
        alternatives = "|".join(re.escape(s) for s in self.distinctive_scripts)
        match = re.search(rf"(?:^|[\s/\"'])({alternatives})\b", command)
        return match.group(1) if match else None

    def runs_material_script(self, command: str) -> bool:
        """A shell command that runs one of the material's distinctive scripts (by name only)."""
        return self.material_script_in(command) is not None

    def mentions_material_dir(self, command: str) -> bool:
        """A shell command that names a material directory at a path boundary."""
        pattern = self._dir_pattern()
        return pattern is not None and pattern.search(command) is not None


# A condition without uptake.yaml: only reading a skill counts, nothing counts as use.
DEFAULT = UptakePatterns(skill_marker=".claude/skills/", material_dirs=(), distinctive_scripts=())


def _parse(path: Path) -> UptakePatterns:
    raw = yaml.safe_load(path.read_text()) or {}
    return UptakePatterns(
        skill_marker=str(raw.get("skill_marker", DEFAULT.skill_marker)),
        material_dirs=tuple(str(d) for d in raw.get("material_dirs") or ()),
        distinctive_scripts=tuple(str(s) for s in raw.get("distinctive_scripts") or ()),
    )


def load_uptake(condition_dir: Path) -> UptakePatterns:
    """The condition's patterns: its own file, else the default."""
    own = condition_dir / UPTAKE_FILE
    return _parse(own) if own.is_file() else DEFAULT


# The condition whose material is the reference architecture, and the directory inside its
# overlay that holds the reference implementation every condition's code is compared with
# (adaptation.py). `adaptation_reference` in that condition's uptake.yaml names another directory.
REFERENCE_CONDITION = "B-full"
DEFAULT_ADAPTATION_REFERENCE = "blueprint"


def adaptation_reference(conditions: Path | None = None) -> Path:
    """The reference implementation all conditions are compared with.

    Read from `adaptation_reference` in the reference condition's uptake.yaml (a path inside its
    overlay, default `blueprint`). AERA_ADAPTATION_REFERENCE overrides it with a path on this
    machine, for re-analysis on the host.
    """
    override = os.environ.get("AERA_ADAPTATION_REFERENCE")
    if override:
        return Path(override)
    condition_dir = (conditions or conditions_root()) / REFERENCE_CONDITION
    own = condition_dir / UPTAKE_FILE
    raw = (yaml.safe_load(own.read_text()) or {}) if own.is_file() else {}
    return condition_dir / "overlay" / str(raw.get("adaptation_reference", DEFAULT_ADAPTATION_REFERENCE))


def conditions_root() -> Path:
    """The conditions directory of this repository; AERA_CONDITIONS_DIR names another one."""
    override = os.environ.get("AERA_CONDITIONS_DIR")
    return Path(override) if override else Path(__file__).resolve().parents[2] / "conditions"


def patterns_for_run(run_dir: Path, conditions: Path | None = None) -> UptakePatterns:
    """Patterns for a run directory, looked up through the condition in run_meta.json."""
    meta_path = run_dir / "run_meta.json"
    if not meta_path.is_file():
        return DEFAULT
    try:
        condition = json.loads(meta_path.read_text()).get("condition")
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("cannot read %s: %s", meta_path, exc)
        return DEFAULT
    if not condition:
        return DEFAULT
    return load_uptake((conditions or conditions_root()) / str(condition))
