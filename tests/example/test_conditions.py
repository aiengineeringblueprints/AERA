import re
from pathlib import Path

import pytest

CONDITIONS = Path("conditions")
B_FULL = CONDITIONS / "B-full"
B_OVERLAY = B_FULL / "overlay"
C_GENERIC = CONDITIONS / "C-generic"


@pytest.mark.parametrize("condition", ["A-baseline", "B-full", "C-generic"])
def test_every_condition_has_a_prompt_suffix(condition: str) -> None:
    assert (CONDITIONS / condition / "prompt_suffix.md").is_file()


def test_b_full_carries_the_whole_blueprint() -> None:
    assert sorted(p.name for p in CONDITIONS.iterdir() if p.is_dir()) == ["A-baseline", "B-full", "C-generic"]
    for part in ("model_deployment", "model_training", "model_training_small", "docs"):
        assert (B_OVERLAY / "blueprint" / part).is_dir(), part
    assert (B_OVERLAY / "blueprint" / "BLUEPRINT_COMMIT").is_file()
    assert (B_OVERLAY / ".dvcignore").read_text().splitlines()[-1] == "blueprint/"


@pytest.mark.parametrize("skill", ["mlops-training", "mlops-deployment"])
def test_b_full_skills_point_to_the_architecture_documentation(skill: str) -> None:
    full = (B_OVERLAY / ".claude" / "skills" / skill / "SKILL.md").read_text()
    part = skill.removeprefix("mlops-")
    assert f"blueprint/docs/{part}-architecture.md" in full


# Named in the docs but not files of the implementation: written at run time, part of the
# thesis's DVC variant, or the thesis's original script that an implementation note refers to.
NOT_IN_CODE = {".lakefs_ref.yaml", "classes.json", "dvc.yaml", "main_seitlich.py"}


def test_files_named_in_the_architecture_docs_exist_in_the_implementation() -> None:
    code_files = {p.name for p in (B_OVERLAY / "blueprint").rglob("*") if p.is_file()} | NOT_IN_CODE
    for doc in (B_FULL / "overlay" / "blueprint" / "docs").glob("*-architecture.md"):
        named = set(re.findall(r"`([\w./-]+\.(?:py|ya?ml|json|toml|sh))`", doc.read_text()))
        missing = sorted(n for n in named if Path(n).name not in code_files and "<" not in n)
        assert not missing, f"{doc.name} names files that are not in the implementation: {missing}"


def _generic_files() -> list[Path]:
    return sorted(p for p in (C_GENERIC / "overlay").rglob("*.md"))


def test_generic_guide_says_nothing_about_the_blueprint() -> None:
    files = _generic_files()
    assert files, "C-generic has no documentation"
    for f in files:
        text = f.read_text().lower()
        for word in ("blueprint", "reference implementation", "reference architecture", "saur", "kachhadiya",
                     "seaweedfs", "```", "docker compose", "screw"):
            assert word not in text, f"{f}: contains {word!r}"


def test_generic_guide_matches_the_length_of_the_blueprint_documents() -> None:
    def words(paths: list[Path]) -> int:
        # Prose only: the Mermaid transcriptions of B-full's figures have no counterpart in C.
        return sum(len(re.sub(r"```.*?```", "", p.read_text(), flags=re.DOTALL).split()) for p in paths)
    # B-full's documents are the architecture documentation and the skills; the READMEs inside the
    # implementation are code, which C has no counterpart for by design.
    full = words(sorted((B_OVERLAY / "blueprint" / "docs").glob("*.md")) + sorted((B_OVERLAY / ".claude").rglob("*.md")))
    generic = words(_generic_files())
    assert abs(generic - full) / full < 0.1, f"C-generic {generic} words vs B-full {full}"


def test_architecture_docs_are_the_three_documents() -> None:
    # scripts/snapshot_blueprint.sh writes the blueprint repository's docs/ next to the code.
    docs = {p.name for p in (B_FULL / "overlay" / "blueprint" / "docs").glob("*.md")}
    assert docs == {"README.md", "training-architecture.md", "deployment-architecture.md"}


def test_every_figure_in_the_architecture_docs_exists() -> None:
    docs = B_FULL / "overlay" / "blueprint" / "docs"
    images = [m for doc in docs.glob("*.md") for m in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", doc.read_text())]
    assert len(images) == 4, images  # original figures of the theses, not generated diagrams
    assert all((docs / i).is_file() for i in images), images
    # Each figure is followed by a Mermaid transcription, so agents that do not open images read it.
    text = "".join(d.read_text() for d in docs.glob("*.md"))
    assert text.count("Transcription of Figure") == 4 and text.count("```mermaid") == 4

