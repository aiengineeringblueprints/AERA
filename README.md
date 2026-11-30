# AERA

AERA (Agent-Based Evaluation of Reference Architectures and Blueprints) measures whether a
reference architecture helps a coding agent accomplish a task of its domain. The same task
runs with and without the architecture's material in the agent's workspace. A hidden contract
test grades what the agent built, and the analysis compares the conditions on success,
fulfilled requirements, turns, tokens, cost and time.

This repository is the framework. It ships one complete example, an MLOps blueprint evaluated
on a small deployment task, and is meant to be adapted to your own reference architecture.
Every run executes in its own disposable virtual machine. The method is described in
[`docs/METHOD.md`](docs/METHOD.md), the inner workings in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), the adaptation step by step
in [`docs/ADAPTING.md`](docs/ADAPTING.md).

Contents: [How it works](#how-it-works) · [Repository layout](#repository-layout) ·
[1. Try the example](#1-try-the-example) ·
[2. Evaluate your own reference architecture](#2-evaluate-your-own-reference-architecture) ·
[3. Isolation](#3-isolation) ·
[4. Paper and replication package](#4-paper-and-replication-package)

## How it works

| Term | Meaning |
|---|---|
| Task | The job the agent gets: a frozen prompt, an interface contract, a fixture and a hidden hold-out |
| Condition | What the agent additionally finds in its workspace |
| Harness | How an agent is started and confined |
| Task kind | The shape of a contract and the grader with the hidden checks for it |
| Cell | One combination of task, harness, model and condition, run N times |

The three conditions of the example follow the method:

- `A-baseline` gives the agent the prompt and the fixture only.
- `B-full` adds the reference architecture, here the documentation, the reference
  implementation and usage skills of the MLOps blueprint.
- `C-generic` adds generic guidance of the same form and length without architecture or code.
  It separates "the reference architecture helps" from "more domain text helps".

The example is deliberately small: one deployment task that exercises a single part of the
blueprint. `B-full` still carries the whole blueprint as it is published, including the
training pipeline and the Kubernetes and SageMaker deployment targets that this task never
needs. The agent gets the architecture as a practitioner would find it and has to locate the
relevant part itself. Do not trim the material to fit a task when you adapt the framework.

One run boots a fresh virtual machine from a sealed image, prepares the workspace, starts one
headless agent session, grades the result with the hidden checks, extracts the measures,
copies the run directory to the host and destroys the machine.

## Repository layout

| Folder | What it holds | When you adapt AERA |
|---|---|---|
| `tasks/` | One directory per task: prompt, contract, fixture, hidden hold-out, reference solution. The example is `deploy-compose` | You add your tasks |
| `conditions/` | One directory per condition: the material copied into the agent's workspace, a prompt suffix and `uptake.yaml`. The example has `A-baseline`, `B-full`, `C-generic` | You replace the material of B and C |
| `experiments/` | One YAML file per experiment: task, harness, models, conditions, runs per cell | You add your experiments |
| `harness/` | One directory per agent CLI with its launch script and deny rules: `claude-code`, `opencode`, plus `fake` (no agent) and `reference` (the reference solution) for validation | Only for a further agent CLI |
| `scripts/` | The pipeline as shell scripts: `experiment.sh` runs a batch, `run.sh` one run, `new_task.sh` scaffolds a task. `scripts/sandbox/` builds the image and manages the virtual machines | Leave as it is |
| `aera/` | The Python package: task loader, task kinds (`kinds/`), graders with the hidden checks (`grader/`), analysis and dashboard (`analysis/`) | Only for a new task kind and its grader |
| `tests/` | `framework/` tests the pipeline and analysis, `example/` tests the example's checks, conditions and fixture | You add tests of your own checks |
| `docs/` | `METHOD.md` (the method and its rules), `ARCHITECTURE.md` (how the pipeline and the isolation work inside), `ADAPTING.md` (your own reference architecture step by step), `RESULTS.md` (every output file and column), `TROUBLESHOOTING.md` | Read |
| `runs/`, `results/` | Created when you run something: one directory per run, one per experiment. Not in git | Output |

A typical adaptation touches `tasks/`, `conditions/` and `experiments/`, and `aera/` only when
the domain needs checks of its own. Section 2 gives the overview, [`docs/ADAPTING.md`](docs/ADAPTING.md) the steps.

## 1. Try the example

### 1.1 Prerequisites

- A Linux host, x86_64 or aarch64, with KVM. `/dev/kvm` must be readable and writable for
  your user.
- QEMU for the host architecture with `qemu-img`, a tool that writes a cloud-init seed
  (`cloud-localds`, `genisoimage`, `mkisofs` or `xorrisofs`), `rsync`, `ssh`, `curl`, `git`
  and `uv`. On Ubuntu 24.04 x86_64 that is
  `sudo apt install qemu-system-x86 qemu-utils genisoimage rsync openssh-client`, on Fedora
  `sudo dnf install qemu-system-x86-core qemu-img xorriso rsync openssh-clients`.
- Per virtual machine 4 CPU cores, 8 GB of memory and up to 40 GB of disk by default
  (`AERA_SANDBOX_SMP`, `AERA_SANDBOX_MEM`, `AERA_SANDBOX_DISK`), plus about 8 GB for the
  image.
- For the `claude-code` harness the Claude Code CLI, logged in on the host. Its session is
  copied into each machine. OpenCode is optional, see [Harness and models](docs/ADAPTING.md#step-4-harness-and-models).

Docker is not needed on the host. It runs inside the machines.

### 1.2 Install

```bash
git clone https://github.com/aiengineeringblueprints/AERA.git
cd AERA
uv sync --all-extras
```

### 1.3 Build the sandbox image

```bash
scripts/sandbox/build_image.sh
```

This is done once and takes a few minutes on a fast connection. The script downloads a pinned Ubuntu cloud image
(`scripts/sandbox/IMAGE.lock`), boots it, installs Docker, `uv` and the agent CLIs, pulls the
`warm_images` of all tasks and seals the result as `~/aera-sandbox/golden.qcow2`. It ends
with a verification boot that must print `verification ok`.

| Variable | Effect |
|---|---|
| `AERA_SANDBOX_ROOT` | Directory for the image, the SSH key of the sandbox and the running machines, default `~/aera-sandbox` |
| `AERA_CLAUDE_VERSION`, `AERA_OPENCODE_VERSION` | Agent CLI versions in the image, by default the versions installed on the host. OpenCode is installed only when a version is known |
| `AERA_SANDBOX_APT_MIRROR` | Another Ubuntu package mirror for the build, for networks that cannot reach the default servers |

Rebuild the image after changing the `warm_images` of a task, the agent CLI versions or the
base image. The repository itself is not part of the image. It enters every machine fresh, as
it is in your working tree, including files that are not committed yet.

### 1.4 Validate without spending tokens

```bash
uv run pytest -q                              # unit tests of the framework and the example
tests/framework/test_sandbox_integration.sh   # a fake agent in a machine, isolation checks
tests/example/test_reference_solution.sh      # the blueprint itself deployed and graded, must print 7/7
```

The last one proves that the contract can be satisfied inside the sandbox. If it fails, the
task or the image is the problem, not the agent.

### 1.5 First agent runs

```bash
scripts/sandbox/run_in_vm.sh --task deploy-compose --condition A-baseline --model claude-haiku-4-5-20251001 --harness claude-code
scripts/sandbox/run_in_vm.sh --task deploy-compose --condition B-full --model claude-haiku-4-5-20251001 --harness claude-code
```

Each run takes 2 to 15 minutes and leaves a directory under `runs/` with `grade.json` (the
checks), `metrics.json` (turns, tokens, cost, use of the material), `transcript.jsonl`,
`sandbox.json` and, when the service answered correctly, `benchmark.json`. In `sandbox.json`,
`copy_manifest_ok` must be true and `sandbox_error` empty.

### 1.6 Run an experiment

An experiment file names the task, harness, models, conditions and runs per cell. The
example's task serves a small classifier trained on the iris data set:

```yaml
# experiments/pilot-iris.yaml
name: pilot-iris
task: deploy-compose
harness: claude-code
models: [claude-haiku-4-5-20251001]
conditions: [A-baseline, B-full, C-generic]
runs_per_cell: 3
interleave: true
```

```bash
scripts/experiment.sh experiments/pilot-iris.yaml --dry-run    # shows the plan
scripts/experiment.sh experiments/pilot-iris.yaml              # runs it, then analyses
```

Run long batches in `tmux`. A failing run never stops the batch, two failed machines in a row
do. The first run pins the image build, and every later machine of the experiment must match
it. With a Claude subscription the runner reads the account's usage windows after every run
and pauses before the limit (`AERA_PAUSE_AT`, default `0.8`). Runs cut off by the limit are
excluded and repeated, and so is a run whose agent never started.

### 1.7 Read the results

Everything for one experiment is under `results/<name>/`:

| File | Content |
|---|---|
| `summary.txt` | One line per cell with n, success rate, median turns, mean cost and median wall clock |
| `dashboard.html` | Self-contained page with cell tiles, charts, requirement and check sections and every run with its checks and tool timeline |
| `results.csv` | One row per run, every measure |
| `cells.csv`, `report.md` | Per-cell statistics with Wilson intervals, pairwise Fisher and Mann-Whitney tests |
| `requirements.csv`, `checks.csv` | Share of runs per requirement and per check and condition, with the tests in `requirement_tests.csv` and `check_tests.csv` |
| `figures/` | The charts as PNG |

`scripts/reevaluate.sh analyse results/<name>` recomputes these files from the kept runs.

[`docs/RESULTS.md`](docs/RESULTS.md) explains every file of an experiment and of a run, the
columns of the tables, how a run can end and which runs are excluded, and how to follow a
failed check back to the transcript.

## 2. Evaluate your own reference architecture

### 2.1 What you need before you start

AERA runs and analyses the comparison. The content of the comparison comes from you:

1. **A requirements catalog** of your reference architecture with stable IDs. The hidden
   checks are derived from it, and the results are reported per requirement.
2. **The material** an agent is to receive: the architecture documentation and, for a
   blueprint, the reference implementation.
3. **A task of the domain** with an interface that can be tested from outside, for example
   ports, endpoints, file names or a command to run.
4. **A reference solution**, a script that builds a passing result from your reference
   implementation. It proves that the task can be solved and that the checks are right.
5. **Agents and models** to compare, and a budget of turns and time per run.

### 2.2 What comes with the framework and what you write

| Part | Comes with AERA | You write | Where |
|---|---|---|---|
| Pipeline and isolation | Sandbox machines, preflight, workspace, launch, cleanup | Nothing, as long as your task results are Docker containers ([what the pipeline assumes](docs/ADAPTING.md#what-the-pipeline-assumes)) | `scripts/`, `harness/` |
| Analysis | Extraction, statistics, requirement analysis, figures, dashboard | Nothing | `aera/analysis/` |
| Conditions | `A-baseline` | The material of your architecture, a length-matched generic guide, and for both a prompt suffix and `uptake.yaml` | `conditions/<name>/` |
| Task | A scaffold script | Prompt, contract, fixture, hold-out, reference solution, requirement mapping | `tasks/<id>/` |
| Task kind and grader | The `deploy` kind for monitored HTTP inference services | For any other domain a kind module and a grader module with your hidden checks | `aera/kinds/`, `aera/grader/` |
| Experiment | Two examples | One file per experiment | `experiments/` |
| Tests of the repository | `tests/framework/`, independent of the example | Tests of your checks, conditions and fixtures | `tests/example/` as the template |

If your architecture describes a monitored HTTP inference service, you can reuse the `deploy`
kind and only write conditions and tasks. For any other domain you write your own kind and
grader. That is the expected case, because the checks operationalise the requirements of your
architecture.

### 2.3 The five steps

1. **[Conditions](docs/ADAPTING.md#step-1-conditions)**. Put your architecture's material into `conditions/B-full/overlay/`, write a
   length-matched generic guide for `C-generic`, and for both a prompt suffix and `uptake.yaml`.
2. **[A task](docs/ADAPTING.md#step-2-a-task)**. `scripts/new_task.sh` scaffolds one for the `deploy` kind. You write the prompt,
   the fixture, the hold-out, the reference solution and the requirement mapping.
3. **[A task kind and grader](docs/ADAPTING.md#step-3-your-own-task-kind-and-grader)**, if your domain is not a monitored HTTP inference service: one
   module under `aera/kinds/` for the contract and one under `aera/grader/` with your hidden
   checks.
4. **[Harness and models](docs/ADAPTING.md#step-4-harness-and-models)**. Choose `claude-code` or `opencode` and the models to compare.
5. **[Validate before spending tokens](docs/ADAPTING.md#step-5-validate-before-spending-tokens)**. The unit tests are green, the reference solution passes
   every check, a fake agent fails every check, and a small pilot calibrates the task.

[`docs/ADAPTING.md`](docs/ADAPTING.md) explains every step with the files to write, code templates for a kind and
a grader, the tests that go with them, a reference of all fields of `task.yaml`, `uptake.yaml`
and the experiment file, and what to do with the example once your own material is in place.

## 3. Isolation

Agents run with permissions bypassed and with Docker access, which is equivalent to root on
the machine they run on. AERA therefore gives every run its own virtual machine: it boots
from a sealed image, has its own kernel, Docker daemon and network, and is destroyed after
the run directory has been copied out and verified. The agent CLI runs as a separate OS user
that cannot read the hold-out, the reference solution, the other conditions or the grader.
Two things cross from the host into a machine: the repository as it is in the working tree,
and the credential the harness needs.

`AERA_SANDBOX=host` runs without a virtual machine. It is meant for developing the framework
and for a quick look, not for runs you report. The invariants, what exactly crosses the
boundary and host mode are described in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#8-isolation), section 8.

If something fails, see [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md).

## 4. Paper and replication package

The method and its demonstration on an MLOps blueprint are described in the paper "AERA:
Agent-Based Evaluation of Reference Architectures and Blueprints".

- The evaluated blueprint is public at
  [aiengineeringblueprints/mlops_blueprint](https://github.com/aiengineeringblueprints/mlops_blueprint),
  release `aera-evaluated-r1` ([10.5281/zenodo.24515075](https://doi.org/10.5281/zenodo.24515075)).
  `conditions/B-full/overlay/blueprint` is a snapshot of that version.
- The replication package ([10.5281/zenodo.24516418](https://doi.org/10.5281/zenodo.24516418))
  holds the instrument as it produced the reported runs, including the four study tasks with
  their task kinds and graders, all result files and the analysis scripts. In that archive
  the Python package is still called `bae`.

This repository is the cleaned and renamed successor of that instrument, reduced to the
framework and one example. The numbers of the paper are reproduced from the replication
package, not from here.

To cite the framework, use the metadata in [`CITATION.cff`](CITATION.cff) (GitHub shows it under "Cite this
repository").

## Licence

MIT, see [`LICENSE`](LICENSE).
