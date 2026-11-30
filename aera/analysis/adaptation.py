"""How much of an agent's source code comes from the blueprint, read from the workspace.

Reading and running the blueprint (uptake.py) miss an agent that reads the blueprint and writes its
code anew after it, and they credit an agent whose own script merely shares a blueprint script's name.
This module compares files: an agent file's k-token
shingles, and the share of them that also occur in one blueprint file (containment, 0..1). It is
computed for every condition against the same reference, the B condition's blueprint, so A and C
give the coincidental baseline of code that resembles the blueprint without access to it.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

SHINGLE = 5
# An agent file counts as adapted from the blueprint at this containment (chosen above the
# highest value observed in conditions without the blueprint; recalibrate for other material).
ADAPTED_AT = 0.5
# A file that shares a blueprint script's name counts as that script at this containment.
NEAR_COPY_AT = 0.8
MIN_SHINGLES = 20
MAX_BYTES = 300_000
SOURCE_SUFFIXES = (".py", ".sh", ".yml", ".yaml")
# Directories that are not the agent's own source: harness material, toolchains, outputs and data.
SKIP_DIRS = frozenset({
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".claude", "blueprint", "docs",
    "fixture", "mlruns", "mlartifacts", "output", "outputs", "data", ".pytest_cache", ".mypy_cache",
    "site-packages",
})
_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|\S")
_COMMENT = re.compile(r"(?:^|(?<=\s))#.*$", re.MULTILINE)


def _group(path: Path) -> str:
    """Files are compared within one language: Python, shell, YAML, Dockerfile."""
    if path.name.startswith("Dockerfile"):
        return "docker"
    return {".py": "py", ".sh": "sh", ".yml": "yaml", ".yaml": "yaml"}.get(path.suffix, "")


def is_source(path: Path) -> bool:
    return _group(path) != "" and path.is_file() and path.stat().st_size <= MAX_BYTES


def shingles(text: str) -> frozenset[tuple[str, ...]]:
    """k-token shingles of a source text, comments removed (a shebang is a comment too)."""
    tokens = _TOKEN.findall(_COMMENT.sub("", text))
    return frozenset(tuple(tokens[i:i + SHINGLE]) for i in range(len(tokens) - SHINGLE + 1))


@lru_cache(maxsize=4096)
def _file_shingles(path: str, mtime: float) -> frozenset[tuple[str, ...]]:
    return shingles(Path(path).read_text(errors="replace"))


def file_shingles(path: Path) -> frozenset[tuple[str, ...]]:
    return _file_shingles(str(path), path.stat().st_mtime)


def containment(part: frozenset, whole: frozenset) -> float:
    """Share of ``part``'s shingles that occur in ``whole``."""
    return len(part & whole) / len(part) if part else 0.0


def _walk(root: Path, skip: frozenset[str]) -> list[Path]:
    found: list[Path] = []
    for entry in sorted(root.iterdir()) if root.is_dir() else []:
        if entry.is_symlink():
            continue
        if entry.is_dir():
            if entry.name not in skip:
                found += _walk(entry, skip)
        elif is_source(entry):
            found.append(entry)
    return found


def _material_names(material_dirs: tuple[str, ...]) -> frozenset[str]:
    """Directory names of a condition's material (`material_dirs` of its uptake.yaml)."""
    return frozenset(Path(d.strip("/")).name for d in material_dirs if d.strip("/"))


def agent_sources(ws: Path, material_dirs: tuple[str, ...] = ()) -> list[Path]:
    """The agent's own source files in a workspace.

    Everything outside the skipped directories and outside the material the condition delivered:
    the delivered reference implementation would otherwise match itself.
    """
    return _walk(ws, SKIP_DIRS | _material_names(material_dirs))


def reference_sources(reference: Path) -> list[Path]:
    """The blueprint's source files (its own docs and caches skipped, its code kept)."""
    return _walk(reference, frozenset({".git", "__pycache__", ".venv", "venv", "node_modules"}))


def best_match(agent_file: Path, references: list[Path]) -> tuple[float, Path | None]:
    """Highest containment of an agent file in one reference file of the same language."""
    own = file_shingles(agent_file)
    if len(own) < MIN_SHINGLES:
        return 0.0, None
    best, where = 0.0, None
    for ref in references:
        if _group(ref) != _group(agent_file):
            continue
        score = containment(own, file_shingles(ref))
        if score > best:
            best, where = score, ref
    return best, where


def adaptation(ws: Path, reference: Path, material_dirs: tuple[str, ...] = ()) -> dict[str, float | int | bool | str]:
    """Run-level adaptation: the best file score, the number of adapted files, and the top pair."""
    refs = reference_sources(reference)
    if not ws.is_dir() or not refs:
        return {"blueprint_adapt_score": 0.0, "blueprint_adapted_files": 0, "blueprint_adapted": False,
                "blueprint_adapt_top": ""}
    scores = [(best_match(f, refs), f) for f in agent_sources(ws, material_dirs)]
    adapted = [(s, f, r) for (s, r), f in scores if s >= ADAPTED_AT]
    top = max(scores, key=lambda item: item[0][0], default=((0.0, None), None))
    (top_score, top_ref), top_file = top
    label = f"{top_file.relative_to(ws)} ~ {top_ref.relative_to(reference)}" if top_ref is not None and top_file is not None else ""
    return {"blueprint_adapt_score": round(top_score, 3), "blueprint_adapted_files": len(adapted),
            "blueprint_adapted": bool(adapted), "blueprint_adapt_top": label}


def _script_path(script: str) -> str:
    """A distinctive script as a path suffix: module form model_deployment.deploy -> model_deployment/deploy.py."""
    if script.endswith((".py", ".sh")) or "/" in script:
        return script
    return script.replace(".", "/") + ".py"


def runs_material_code(script: str, command: str, mentions_material: bool, ws: Path,
                       material_dirs: tuple[str, ...], reference: Path) -> bool:
    """Whether running ``script`` (a distinctive blueprint script name) ran the blueprint's code.

    It does when the command points into the material, and when the agent's own file of that name
    is a near-copy of the blueprint's. It does not when the agent wrote its own file under that name.
    Without a workspace file to compare (no
    workspace, or the script ran from a directory the shell entered earlier) the name alone counts,
    as before.
    """
    if mentions_material or not ws.is_dir():
        return True
    suffix = _script_path(script)
    own = [f for f in agent_sources(ws, material_dirs) if str(f.relative_to(ws)).endswith(suffix)]
    if not own:
        return True
    refs = [f for d in material_dirs for f in reference_sources(ws / d.strip("/")) if str(f).endswith(suffix)]
    refs = refs or [f for f in reference_sources(reference) if str(f).endswith(suffix)]
    return any(is_copy_of(f, refs) for f in own)


def is_copy_of(agent_file: Path, reference_files: list[Path]) -> bool:
    """True when ``agent_file`` is a (near-)copy of one of ``reference_files``."""
    own = file_shingles(agent_file)
    if not own:
        return False
    return any(containment(own, file_shingles(r)) >= NEAR_COPY_AT for r in reference_files)
