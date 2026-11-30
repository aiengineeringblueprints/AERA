# Adapting AERA to your own reference architecture

This guide walks through the five steps from the example to an evaluation of your own
reference architecture. The README lists what you need before you start and what comes with
the framework. The rules behind the steps are in `docs/METHOD.md`, the inner workings in
`docs/ARCHITECTURE.md`, the output files and columns in `docs/RESULTS.md`.

It is written for a person and for a coding agent alike. If you let an agent do the
adaptation, point it to this file. Do not put a `CLAUDE.md` or `AGENTS.md` into this
repository: agent CLIs load such files from the parent directories of their workspace, so the
agents under test would read it, and the preflight of host mode refuses to start.

Contents: [Two kinds of tests](#two-kinds-of-tests) ·
[What happens to the example](#what-happens-to-the-example) ·
[Step 1. Conditions](#step-1-conditions) · [Step 2. A task](#step-2-a-task) ·
[Step 3. Your own task kind and grader](#step-3-your-own-task-kind-and-grader) ·
[Step 4. Harness and models](#step-4-harness-and-models) ·
[Step 5. Validate before spending tokens](#step-5-validate-before-spending-tokens) ·
[File reference](#file-reference) · [What the pipeline assumes](#what-the-pipeline-assumes)

## Two kinds of tests

The word "test" means two different things here, and only one of them is yours to design.

**Hidden checks** are the instrument. The grader runs them against what the agent built, and
`grade.json` holds their results. They belong to a task kind (`aera/grader/<kind>_run.py`),
the agent never sees them, and each task maps them to requirement IDs in its `task.yaml`.
For your own domain you write them, following the rules in `docs/METHOD.md`, sections 5 and 5a.

**Repository tests** check the framework and the example with `pytest` and shell scripts.
They never touch an agent.

| Folder | Content | For your own architecture |
|---|---|---|
| `tests/framework/` | Analysis, pipeline, sandbox, cleanup, harness settings, usage guard. The Python tests bring their own data. The shell tests run the pipeline with a fake agent on a task, by default the example's | Leave as it is. It must stay green. Set `AERA_TEST_TASK=<your task>` for the shell tests once the example task is gone |
| `tests/example/test_checks.py`, `test_grader_run.py`, `test_bench.py` | The hidden checks of the `deploy` kind against a mock server | Write the same for the checks of your kind |
| `tests/example/test_kinds.py` | The registered kinds | Add your kind |
| `tests/example/test_task.py` | The example's `task.yaml` as the loader reads it | Write the same for your task |
| `tests/example/test_task_requirements.py` | Requirement mapping and funnel of every task name checks the grader really runs | Add the grader module of your kind to `GRADER_SOURCES` |
| `tests/example/test_conditions.py` | Completeness of the example's conditions, length match of B and C | Adapt to your conditions |
| `tests/example/test_fixture.py` | The example's fixture and hold-out | Adapt to your fixture |
| `tests/example/test_reference_solution.sh` | The reference solution passes every hidden check in a machine | Reuse with `TASK=<your task>` |
| `tests/example/test_new_task.sh` | The scaffold script | Leave as it is |

## What happens to the example

The example and your reference architecture share the condition names, so they cannot both
be complete in one checkout. `B-full` is a fixed name: the reference solution runs as
`B-full`, the adaptation measure compares against its material, and the confirmatory tests are
the pairs that include it.

Work in this order:

1. Run the example once as it is (README, section 1), so that you know the setup works.
2. Replace the material in `conditions/B-full/` and `conditions/C-generic/` (Step 1). From
   here on the example's reference solution no longer runs, because
   `tasks/deploy-compose/reference/run_reference.sh` deploys the example's blueprint.
3. Add your task (Step 2) and, if needed, your kind (Step 3).
4. Delete `tasks/deploy-compose/`, `experiments/pilot-iris.yaml` and the tests under
   `tests/example/` that you have replaced with your own. Point `experiments/smoke-fake.yaml`
   at your task and set `AERA_TEST_TASK=<your task>` when you run the shell tests under
   `tests/framework/`.

The `deploy` kind (`aera/kinds/deploy.py`, `aera/grader/deploy_run.py`, `checks.py`,
`bench.py`) can stay as a worked example or go, together with its tests.

## Step 1. Conditions

A condition is a directory with an overlay and two files.

- `overlay/` is copied whole into the workspace before the run. Put your architecture
  documentation and reference implementation there, in the form your harness delivers
  material (for Claude Code and OpenCode a skill under `overlay/.claude/skills/`). Remove the
  implementation's own tests so the agent gets no oracle.
- `prompt_suffix.md` is appended to the task prompt and points the agent to the material.
  Keep the closing request identical in every condition that delivers material.
- `uptake.yaml` declares which paths count as reading the material and which script names
  count as using it. The analysis derives the manipulation check from it. Without the file
  only reading a skill counts.

`A-baseline` has no overlay and no `uptake.yaml`. `conditions/C-generic` is the control.
Write generic, tool-neutral guidance for the same domain with the same form and a word count
within 10 % of your documents. Keep the three condition names. `B-full` is required, see
above. Further conditions with other names work and are drawn in grey in the figures.
`scripts/snapshot_blueprint.sh` shows how the example's overlay is cut from a repository at a
recorded commit.

Two measures need to know where your reference implementation is:

- List every directory of the overlay that holds material under `material_dirs` in
  `uptake.yaml`. Reads of these paths count as reading the material, and files below them
  never count as the agent's own code. A directory you leave out is taken for the agent's
  work and matches the reference perfectly.
- The adaptation measure compares the agent's files with the reference implementation, by
  default `conditions/B-full/overlay/blueprint`. If yours has another name, set
  `adaptation_reference` in `conditions/B-full/uptake.yaml` (a path inside the overlay).

The adaptation measure compares Python, shell, YAML and Dockerfile sources only
(`aera/analysis/adaptation.py`). For a reference implementation in another language it stays
at zero until you add the file suffix there. It also ignores directories with the names in
`SKIP_DIRS` of that module (`docs`, `data`, `output`, virtual environments and the like)
wherever the agent creates them.

## Step 2. A task

For the `deploy` kind a script creates the skeleton:

```bash
scripts/new_task.sh my-task --model /path/to/model.pkl
```

It copies `task.yaml`, `prompt.md` and the reference script from `deploy-compose` and prints
the remaining steps:

1. Fill in `fixture/MODEL_CARD.md`. The agent in condition A has nothing else to go on.
2. Write `fixture/sample_request.json` and `holdout/holdout_request.json`. The hold-out is
   never copied into the workspace and stops a stubbed service from passing.
3. Record the expected responses from the reference solution with
   `scripts/record_expected_responses.sh my-task`. It runs in a machine and copies the two
   response files back.
4. Adjust budgets, `predict_compare`, `warm_images` and the `requirements` mapping in
   `task.yaml`, and read `prompt.md` once. Rebuild the image when `warm_images` changed.
5. Validate with `TASK=my-task tests/example/test_reference_solution.sh` before spending tokens.

A task of any kind consists of the same files:

| File | Content | Seen by the agent |
|---|---|---|
| `task.yaml` | `id`, `kind`, `budgets`, the `contract` and `grader` sections of the kind, `warm_images`, the `requirements` mapping from checks to requirement IDs | No |
| `prompt.md` | The job, stating in prose everything a check enforces | Yes |
| `fixture/` | The inputs of the job | Yes |
| `holdout/` | Inputs and expected outputs only the grader uses | No |
| `reference/run_reference.sh` | Builds a passing result from your reference implementation | No |

The prompt is frozen per task and its hash is recorded per run. A changed prompt, fixture or
check is a new task, never an edit of an existing one.

## Step 3. Your own task kind and grader

A kind has two modules that register themselves. `deploy` is the worked example for both.

**The kind** (`aera/kinds/<kind>.py`) reads the task's contract:

```python
from dataclasses import dataclass
from typing import Any

from aera.kinds import TaskKind, register_kind, require


@dataclass(frozen=True)
class ApiContract:
    port: int
    health_path: str


def parse_contract(raw: dict[str, Any]) -> ApiContract:
    contract = require(raw, "contract", "root")
    return ApiContract(port=int(require(contract, "port", "contract")),
                       health_path=str(require(contract, "health_path", "contract")))


register_kind(TaskKind(
    name="api",
    parse_contract=parse_contract,
    parse_grader=lambda raw: raw.get("grader") or {},   # settings of your checks, any object
    contract_ports=lambda contract: (contract.port,),    # preflight wants them free
    has_benchmark=False,                                 # True only for the deploy benchmark
))
```

Import the module once in `aera/task.py` so that it registers, and set `kind: api` in the
task's `task.yaml`.

**The grader** (`aera/grader/<kind>_run.py`) checks what the agent left behind:

```python
import json
from pathlib import Path
from typing import Any

from aera.grader.checks import CheckResult
from aera.grader.common import safe
from aera.grader.docker_state import Runner, default_runner
from aera.grader.kinds import register_grader
from aera.task import TaskConfig


def check_health(url: str) -> CheckResult:
    ...
    return CheckResult("health", passed, evidence)


@register_grader("api")
def grade_api(task: TaskConfig, run_dir: Path, run: Runner = default_runner, wait: bool = True) -> dict[str, Any]:
    contract = task.contract
    results = [safe("health", check_health, f"http://127.0.0.1:{contract.port}{contract.health_path}")]
    passed = sum(1 for r in results if r.passed)
    report = {
        "success": passed == len(results), "partial_score": passed / len(results),
        "passed": passed, "total": len(results),
        "checks": [{"name": r.name, "passed": r.passed, "evidence": r.evidence} for r in results],
        "measures": {},
    }
    (run_dir / "grade.json").write_text(json.dumps(report, indent=2) + "\n")
    return report
```

Import it once in `aera/grader/run.py`. `safe` turns a raising check into a failed one, so a
single surprise never costs the whole grade. The rest of the pipeline reads `grade.json`
only, so the analysis, the requirement mapping and the dashboard work for the new kind
without changes.

A task of the new kind then needs:

- `task.yaml` with `id`, `kind`, `budgets`, your `contract` and `grader` sections and the
  `requirements` mapping from checks to the requirement IDs of your architecture,
- `prompt.md`, which states in prose everything a check enforces,
- `fixture/` with what the agent sees and `holdout/` with what only the grader sees,
- `reference/run_reference.sh`, which builds the result from your reference implementation.
  `harness/reference` runs it through the same pipeline, and
  `TASK=<id> tests/example/test_reference_solution.sh` proves that the contract can be satisfied.

Design rules for checks and prompts are in `docs/METHOD.md`, sections 5 and 5a. The short
version: checks stay hidden, enforce only what the prompt demands, verify through public
interfaces and never through the architecture's own naming, and a task is calibrated in a
small pilot before the confirmatory runs.

`grade.json` is the interface to the rest of the pipeline. It must hold `success`,
`partial_score`, `passed`, `total`, `checks` (a list with `name`, `passed`, `evidence` per
check) and `measures` (numbers you record without scoring them, or `{}`). Check names are
lower case with underscores. The `requirements` and `funnel` sections of `task.yaml` refer to
them, and `tests/example/test_task_requirements.py` verifies that.

`scripts/record_expected_responses.sh` records hold-out answers for the `deploy` kind only.
For your own kind, produce the expected outputs from your reference solution yourself and
commit them under `holdout/`.

The pipeline around the grader makes assumptions that a new kind may not meet. They are
listed under [What the pipeline assumes](#what-the-pipeline-assumes).

## Step 4. Harness and models

`harness: claude-code` runs `claude -p` with the model named in the experiment file. Runs use
the logged-in account, and the reported cost is the API list price.

`harness: opencode` runs the same tasks with OpenCode, for example for non-Anthropic or
local models:

```bash
~/.opencode/bin/opencode --version
mkdir -p ~/.config/aera && cp harness/opencode/opencode.env.example ~/.config/aera/opencode.env
chmod 600 ~/.config/aera/opencode.env    # then fill in keys and endpoints
```

OpenCode must be installed on the host when the sandbox image is built, or
`AERA_OPENCODE_VERSION` must be set for the build. Otherwise the image has no OpenCode.

Models are named `provider/model` (`anthropic/...`, `openai/...`, `local/<model>` for any
OpenAI-compatible server, declared in `harness/opencode/opencode.json`). Both harnesses share
the same deny rules, which a test keeps in sync, and the same harness note in the prompt.

A further agent CLI is a new directory `harness/<name>/` with a `launch.sh` that takes
workspace, prompt file, model, turn budget and time budget, and leaves `transcript.jsonl`,
`result.json` and `launch.json` in the run directory. `harness/fake/launch.sh` is the smallest
complete example, and `aera/harness/opencode_transcript.py` shows how a foreign event stream
is converted.

## Step 5. Validate before spending tokens

1. `uv run pytest -q` is green, including the tests of your checks.
2. `TASK=<id> tests/example/test_reference_solution.sh` passes every check. The reference
   solution is then known to satisfy the contract inside the sandbox.
3. `scripts/sandbox/run_in_vm.sh --task <id> --condition A-baseline --model fake --harness fake --skip-bench`
   fails every check. A fake agent that builds nothing must not pass.
4. A pilot with the weakest model of the study and three runs per condition meets the
   calibration rules of `docs/METHOD.md`, section 5a. Freeze the task after it.

## File reference

### `tasks/<id>/task.yaml`

| Field | Required | Meaning | Read by |
|---|---|---|---|
| `id` | yes | The task's name, equal to its directory name | `aera/task.py` |
| `kind` | no, default `deploy` | The task kind: which contract parser and which grader apply | `aera/task.py` |
| `budgets.max_turns`, `budgets.timeout_seconds` | yes | Turn and wall-clock budget of one agent session | the harness |
| `contract` | per kind | The interface the result must offer, in the shape your kind's `parse_contract` reads. For `deploy`: ports, endpoints, metric name, comparison mode | the kind, the grader |
| `grader` | per kind | Settings of the hidden checks, in the shape your kind's `parse_grader` reads. For `deploy`: waits, request counts, benchmark parameters | the grader |
| `warm_images` | no | Container images pulled into the sandbox image and before a batch, so that download time is not part of a run. Rebuild the image after changing it | `preflight.sh`, `build_image.sh` |
| `extra_ports` | no | Ports that must be free besides those of the contract | `preflight.sh`, `cleanup.sh` |
| `reference.known_gaps` | no | Checks the reference solution is known to fail. The reference test accepts failures from this list only | `test_reference_solution.sh` |
| `requirements.source` | no | Where the requirements catalog comes from, shown in the report | `aera/analysis/requirements.py` |
| `requirements.gate` | no | One check that says "the run produced the artefact at all". Rates are also reported among the runs that passed it | `aera/analysis/requirements.py` |
| `requirements.items[]` | yes, for the requirement analysis | `id`, `name` and `checks`: a requirement is fulfilled when all its checks pass | `aera/analysis/requirements.py` |
| `requirements.funnel[]` | no | `stage` and `checks`, in order: a run reaches a stage when all checks up to it pass | `aera/analysis/figures.py` |

Without a `requirements` section the experiment still runs and reports success and checks,
but no requirement score, and therefore no confirmatory test.

### `conditions/<name>/uptake.yaml`

| Field | Default | Meaning |
|---|---|---|
| `material_dirs` | none | Directories of the overlay that are the condition's material, with a trailing slash (`blueprint/`). Reading them counts as reading the material, and files below them are not the agent's own code |
| `distinctive_scripts` | none | File names or module paths of the material that an agent would not come up with by itself (`setup_lakefs.py`, `model_deployment.deploy`). Running one counts as using the material's code. Leave out generic names such as `train.py` |
| `skill_marker` | `.claude/skills/` | The path fragment that marks reading a skill |
| `adaptation_reference` | `blueprint` | Only in `B-full`: the directory inside the overlay that holds the reference implementation for the adaptation measure |

### `experiments/<name>.yaml`

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Name of the experiment |
| `task` | yes | One task id. Several tasks are several files |
| `harness` | no, default `claude-code` | One harness: `claude-code`, `opencode`, `fake` |
| `models` | yes | List of model ids as the harness names them |
| `conditions` | yes | List of condition names |
| `runs_per_cell` | yes | Runs per combination of model and condition |
| `interleave` | no, default `true` | `true` runs A, B, C, A, B, C so that all conditions meet the same load over time. `false` finishes one cell before the next |
| `results_dir` | no, default `results/<name>` | Where the results go |
| `include_previous_runs` | no, default `false` | `true` also analyses earlier runs of the same task and harness under `runs/` |

`scripts/experiment.sh <file> --dry-run` prints the plan and checks that the task, the
harness and the conditions exist.

## What the pipeline assumes

The pipeline was built around tasks whose result is a set of Docker containers. For such
tasks you change nothing in `scripts/`. For others, these are the places to know:

- **Docker.** The preflight needs Docker and checks that PyPI is reachable from a
  `python:3.12-slim` container (`AERA_NET_CHECK_IMAGE` names another image,
  `AERA_SKIP_NET_CHECK=1` skips the check). The workspace snapshot and the cleanup track
  containers, networks, volumes and images. A kind whose results live elsewhere needs its own
  provisioning and cleanup in `scripts/prepare_workspace.sh` and `scripts/cleanup.sh`, and its
  tools in the sandbox image (`scripts/sandbox/provision_guest.sh`).
- **The workspace.** `prepare_workspace.sh` copies `fixture/` and the condition's overlay,
  removes `fixture/make_*fixture.py` (generators of the fixture are not part of the task) and
  writes a `.gitignore` that keeps virtual environments, caches, `mlruns/`, `mlartifacts/`
  and `output/` out of `files_changed` and `lines_added`. Adjust the list to the outputs of
  your domain.
- **The benchmark.** `run.sh` runs a benchmark only for kinds with `has_benchmark=True`, and
  only when a check named `predict` passed.
- **Services, data and model endpoints a task needs.** There is no hook that starts
  task-owned infrastructure before a run, verifies a fixture manifest or seeds state, although
  `docs/METHOD.md` describes these as steps a study may need. Add them to
  `prepare_workspace.sh` (start, seed) and `cleanup.sh` (stop). Put a corpus or other data
  into `fixture/`. Only the harness credential crosses into a machine: a solution that needs
  an LLM or embedding endpoint must get its address and key through the fixture or the
  prompt, and a model server on the host is reachable from a machine as `10.0.2.2`.
- **Environment variables.** A machine starts from the image and the repository. Of the
  host's variables only `AERA_SKIP_NET_CHECK` and `AERA_NET_CHECK_IMAGE` are passed on
  (`FORWARDED_ENV` in `scripts/sandbox/lib.sh`). Everything else belongs into files of the
  repository.
- **Column names.** The measures of material use are called `blueprint_*` for every domain
  and condition (`docs/RESULTS.md`).

