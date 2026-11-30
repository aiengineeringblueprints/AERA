# Architecture

AERA answers one question: does a reference architecture (here a blueprint, a reference
architecture with a reference implementation) help a coding agent accomplish a task of its
domain? It runs the same task under different context conditions, grades what the agent left
behind with a hidden contract test derived from the architecture's requirements catalog, and
turns the runs into comparable numbers and a dashboard. This document explains how the
framework works. `METHOD.md` is the method, the README shows how to operate it and `ADAPTING.md` how to extend it.

## 1. The method in two pictures

The two diagrams follow Figures 1 and 2 of the paper and add where each part lives in this
repository. The method has eight steps: S1 to S5 write the study specification once per
reference architecture, S6 to S8 carry out and analyse the runs.

```mermaid
flowchart LR
    ART["<b>Artefact under evaluation</b><br/>architecture description,<br/>reference implementation, usage docs<br/><i>conditions/B-full/overlay/</i>"]
    subgraph task ["Task (S1–S2)"]
        direction TB
        REQ["<b>Artefact requirements R</b><br/>concerns the artefact claims to address<br/><i>task.yaml: requirements.source</i>"]
        PR["<b>Task prompt</b><br/>scenario and interfaces, names no tool<br/><i>tasks/id/prompt.md</i>"]
        CT["<b>Contract</b><br/>names, ports, scripts, turn and time budgets<br/><i>task.yaml: contract, budgets</i>"]
        FX["<b>Inputs and hold-out</b><br/>data the agent sees, data only the grader sees<br/><i>tasks/id/fixture/, holdout/</i>"]
        TI["<b>Task-owned infrastructure</b><br/>seeded services the agent finds running<br/><i>no hook yet, see ADAPTING.md</i>"]
    end
    subgraph checks ["Checks (S3–S4)"]
        direction TB
        HC["<b>Hidden checks</b><br/>one gate, tool-neutral<br/><i>aera/grader/kind_run.py</i>"]
        MP["<b>Requirement mapping</b><br/>check to requirement, gives the requirement score<br/><i>task.yaml: requirements.items, gate</i>"]
        RF["<b>Validation</b><br/>a do-nothing agent fails,<br/>the reference implementation passes<br/><i>harness/fake, harness/reference</i>"]
        HC --> MP --> RF
    end
    subgraph conds ["Conditions (S5)"]
        direction TB
        CA["<b>A: no material</b><br/>prompt and task inputs only<br/><i>conditions/A-baseline</i>"]
        CB["<b>B: whole artefact</b><br/>description, code, usage documentation<br/><i>conditions/B-full</i>"]
        CC["<b>C: placebo</b><br/>generic text of the same form and length<br/><i>conditions/C-generic</i>"]
    end
    subgraph plan ["Experiment plan"]
        direction TB
        CE["<b>Cells</b><br/>task × condition × harness × model,<br/>k runs, interleaved<br/><i>experiments/name.yaml</i>"]
        CMP["<b>Comparisons</b><br/>B vs A, B vs C, C vs A in each cell<br/><i>aera/analysis/stats.py</i>"]
        PRO["<b>Protocol</b><br/>hypotheses, exclusion rules,<br/>frozen before the runs<br/><i>your study document, METHOD.md</i>"]
        CE --> CMP --> PRO
    end
    ART ==> task
    task ==> checks
    checks ==> conds
    conds ==> plan
    classDef art stroke-width:3px;
    classDef data stroke:#5b7fb5,stroke-width:2px;
    classDef cond stroke:#9b6fd0,stroke-width:2px;
    class ART art
    class REQ,PR,CT,FX,TI,HC,MP,RF,CE,CMP,PRO data
    class CA,CB,CC cond
```

*Study specification (S1 to S5), written once per reference architecture and frozen before
the runs. Blue border: study data you write. Purple border: the conditions.*

```mermaid
flowchart LR
    SPEC["<b>Study specification (S1–S5)</b><br/>tasks, checks, mapping,<br/>conditions, experiment plan<br/><i>tasks/, conditions/, experiments/</i>"]
    subgraph exec ["Execution (S6–S7), per run"]
        direction TB
        SBX["<b>Sandbox</b><br/>isolated, disposable, identical start state,<br/>invariants checked<br/><i>scripts/sandbox/</i>"]
        WS["<b>Workspace</b><br/>inputs + material of one condition + prompt<br/><i>scripts/prepare_workspace.sh</i>"]
        HAR["<b>Harness adapter</b><br/>headless agent, deny list, budgets<br/><i>harness/name/</i>"]
        AG["<b>Agent</b><br/>builds the result<br/><i>transcript.jsonl, result.json</i>"]
        SBX --> WS --> HAR --> AG
    end
    subgraph grade ["Grading (S8)"]
        direction TB
        GRD["<b>Grader core</b><br/>after the agent's turn: runs the hidden checks<br/>with rights the agent lacks<br/><i>aera/grader/run.py</i>"]
        KND["<b>Task-kind module</b><br/>contract and check library of the kind<br/><i>aera/kinds/kind.py, aera/grader/kind_run.py</i>"]
        OPS["<b>Operation measures</b><br/>defined by the task kind<br/><i>grade.json: measures</i>"]
        GRD --> KND --> OPS
    end
    subgraph ana ["Analysis (S8)"]
        direction TB
        EXT["<b>Extraction</b><br/>turns, tokens, cost, uptake<br/><i>aera/analysis/extract.py</i>"]
        AGG["<b>Aggregation</b><br/>requirement score via the mapping<br/><i>aggregate.py, requirements.py</i>"]
        STA["<b>Statistics</b><br/>the planned comparisons<br/><i>stats.py</i>"]
        STM["<b>Statements per task and agent</b><br/>benefit, readiness, requirements the artefact<br/>does not carry, tasks at the ceiling<br/><i>results/name/: report.md, dashboard.html</i>"]
        EXT --> AGG --> STA --> STM
    end
    SPEC ==> exec
    exec ==> grade
    grade ==> ana
    classDef data stroke:#5b7fb5,stroke-width:2px;
    classDef plug stroke:#c37a26,stroke-width:2px,stroke-dasharray: 5 4;
    class SPEC data
    class HAR,KND plug
```

*The instrument at run time (S6 to S8). Plain boxes: the fixed core, unchanged across studies.
Dashed orange border: the plug-in points, one per harness or task kind.*

Three parts of the method have no counterpart in the shipped example. Task-owned
infrastructure is not needed by it and the pipeline has no hook for it (`ADAPTING.md`, "What
the pipeline assumes"). The `deploy` kind records no operation measures. The protocol with
hypotheses is your study document, the framework only applies the exclusion rules of
`METHOD.md`, section 7.

A **task** is the job, frozen: the prompt, the interface contract and the fixture. A **condition** is
what the agent additionally gets in its workspace; every condition delivers its whole
overlay whatever the task. A **cell** is one (task, harness, model, condition) combination;
an experiment runs N independent runs per cell and compares the cells.

## 2. Repository layout

```
tasks/<task-id>/          the job: task.yaml (kind, contract, budgets, requirement mapping, reference gaps),
                          prompt.md, fixture/, holdout/, reference/run_reference.sh
conditions/<name>/        prompt_suffix.md + overlay/ copied whole into the workspace + uptake.yaml
                          (B-full = the blueprint's code, skills and architecture docs)
harness/<name>/           how an agent is started and confined: claude-code, opencode, fake (no agent),
                          reference (the blueprint itself); settings/deny lists, harness note
experiments/<name>.yaml   which cells to run, how often, in which order
scripts/                  the pipeline: experiment.sh -> sandbox/run_in_vm.sh -> run.sh -> preflight,
                          prepare_workspace, launch, grade, bench, extract, cleanup; task scaffolding
                          and recording helpers
scripts/sandbox/          one disposable VM per run: build_image.sh (sealed golden image), vm.sh
                          (overlay lifecycle), run_in_vm.sh, exec_in_vm.sh, check_invariants.sh
aera/                     Python: task loader, kind registry, grader (check library per task kind, docker
                          state, benchmark), harness adapters, analysis (extract, aggregate, requirements,
                          stats, figures, html report)
runs/<run-id>/            everything one run produced (gitignored)
results/<experiment>/     csv, report, figures, dashboard of an experiment (gitignored)
docs/                     METHOD, this file, ADAPTING, RESULTS, TROUBLESHOOTING
```

What is general and what is specific to a reference architecture or a task kind:

| Part | General | Specific |
|---|---|---|
| `scripts/`, `harness/` | the whole pipeline, isolation, budgets, usage guard | nothing for tasks built with Docker; see `ADAPTING.md`, "What the pipeline assumes" |
| `aera/task.py`, `aera/kinds/` | loader, budgets, warm images, extra ports, reference gaps; the kind registry | one module per task kind (`kinds/deploy.py`: contract dataclass, parser, grader settings, ports, benchmark flag) |
| `aera/grader/` | `run.py` dispatches to the kind's registered grader (`grader/kinds.py`); safe execution, docker state | one grading module and check library per kind (`deploy_run.py` with `checks.py`, and the benchmark `bench.py`) |
| `aera/analysis/` | extraction, aggregation, requirement analysis, statistics, figures, dashboard | nothing: what counts as reading or using a condition's material comes from `conditions/<c>/uptake.yaml` |
| `tasks/`, `conditions/` | the file layout | everything inside: prompts, fixtures, contract parameters, mappings, overlays |

A new reference architecture of the same domain needs new tasks and conditions (overlay, suffix, `uptake.yaml`), no code.
A new task kind needs one kind module and one grading module; both register themselves.

## 3. What happens in one run, step by step

```mermaid
sequenceDiagram
    participant E as experiment.sh
    participant R as run.sh
    participant P as preflight.sh
    participant W as prepare_workspace.sh
    participant L as harness/id/launch.sh
    participant A as Agent (headless)
    participant G as aera-grade
    participant B as aera-bench
    participant X as aera-extract
    participant C as cleanup.sh

    E->>R: --task --condition --model --harness --runs 1
    R->>P: check the machine (in a VM: isolation invariants first)
    P-->>R: docker, contract ports free, no leftover aera-* containers or images,<br/>no host agent configuration, warm images pulled,<br/>PyPI reachable from a container
    R->>W: build runs/id/workspace
    W-->>R: fixture copied, condition overlay applied,<br/>prompt.txt = task prompt + harness note + condition suffix, git init,<br/>before.json (docker snapshot), run_meta.json (versions, hashes)
    R->>L: launch with COMPOSE_PROJECT_NAME exported
    L->>A: prompt, turn and time budget, deny rules, no host configuration
    A-->>L: transcript.jsonl (every tool call), result.json (tokens, cost, turns)
    R->>G: grade what the agent left running
    G-->>R: grade.json: checks of the task kind, success, partial_score,<br/>measures, stray_containers
    R->>B: only for kinds with a benchmark and if the service answers correctly
    B-->>R: benchmark.json: latency p50/p95, throughput
    R->>X: parse transcript
    X-->>R: metrics.json: turns, tokens, cost, failed commands, blueprint reads and use,<br/>interaction, timeouts, result events
    R->>C: compose down, then remove only what before.json did not contain
    C-->>R: cleanup.log
```

The sequence above runs inside a virtual machine. `scripts/sandbox/run_in_vm.sh` wraps it on
the host: it boots a copy-on-write overlay of the sealed golden image, copies the repository
in as it is in the working tree, closes everything but `runs/` to the agent user, hands in
the credential the harness needs, calls `run.sh` in the machine, copies the run directory
back, verifies it against a manifest, writes `sandbox.json` and destroys the machine. Inside
the machine the pipeline runs as user `aera` and the agent CLI as user `agent`. With
`AERA_SANDBOX=host` the sequence runs on the host itself.

Each run directory is self-contained. Nothing is shared between runs: its own machine,
fresh workspace, fresh git repository, its own Compose project name, cold image and build
cache, and the agent is started without the host's agent configuration.

## 4. The grader: what "success" means

The contract lives in `task.yaml` and the prompt states it in prose, so every condition aims
at the same target. The grader never sees the reference architecture: it reads names and ports
from the contract and verifies through public interfaces (for the `deploy` kind HTTP endpoints
and the Docker CLI).

- **Checks**: each check is a function returning a `CheckResult` (name, passed, evidence,
  optional details); a raising check fails alone (`aera/grader/common.py`). The `deploy` kind
  has seven service checks: the run's Compose project is running, `/health` says ok, `/predict`
  matches the expected response for the sample and the hold-out request, `/metrics` exposes the
  request counter, Prometheus has scraped it, Grafana is healthy with a Prometheus datasource,
  and the counter rises after a burst of requests. `METHOD.md`, section 5, names further check
  kinds (workflow checks, operation checks, quality floors) for task kinds of your own.
- **Gate**: one check marks that the run produced the artefact at all; the analysis reports
  rates behind the gate separately.
- **Requirement mapping**: `task.yaml` maps checks to requirement IDs of the architecture's
  catalog and to stages of a workflow funnel; `aera/analysis/requirements.py` and `figures.py` turn them into the
  requirement score, per-requirement rates and the funnel.
- **Measures**: a grader may record non-scoring numbers (`grade.json["measures"]`), which the
  aggregation carries as `ops_*` columns.
- **Reference validation**: `tests/example/test_reference_solution.sh` deploys the blueprint itself
  by the same pipeline; every check must pass except the ones `task.yaml` lists as
  `reference.known_gaps`. If the reference cannot pass, the contract is wrong, not the agent.

## 5. From runs to numbers

```mermaid
flowchart TB
    subgraph per_run [Per run]
        t[transcript.jsonl] --> x[aera-extract] --> m[metrics.json]
        g[grade.json]
        b[benchmark.json]
        meta[run_meta.json]
    end
    m --> agg[aera-aggregate<br/>one row per run, --since/--until]
    g --> agg
    b --> agg
    meta --> agg
    agg --> csv[results.csv]
    csv --> st[aera-stats --task-dir<br/>Wilson CI, Fisher, Mann-Whitney, Holm,<br/>requirements, funnel, pass@k]
    st --> rep[report.md, cells.csv, tests.csv, requirements.csv,<br/>checks.csv, funnel.csv, pass_k.csv, figures/]
    csv --> html[aera-html]
    m --> html
    html --> dash[dashboard.html<br/>tiles, charts, requirement and check sections,<br/>run drill-down, tool timeline]
```

Per run: success, partial and requirement score, per-check and per-requirement outcomes,
operation measures; turns (summed over result events), tool calls, failed and repeated
commands; tokens by type, cost at API list price, wall clock; blueprint reads, skill calls and
blueprint code use (manipulation check); interaction, timeout and exclusion subtypes; files
and lines written; latency and throughput of the produced service. Per cell and between
conditions: see `METHOD.md`, sections 6 and 7.

## 6. Running an experiment

```bash
scripts/experiment.sh experiments/<name>.yaml
```

```yaml
name: pilot-iris
task: deploy-compose
harness: claude-code
models: [claude-haiku-4-5-20251001]
conditions: [A-baseline, B-full, C-generic]
runs_per_cell: 3
interleave: true          # A, B, C, A, B, C ... so host and network load treat all alike
results_dir: results/pilot-iris
```

The runner executes every cell run by run (a failing run never stops the batch), pauses
before the account's usage window is exhausted, then aggregates, computes statistics, renders
the dashboard and writes a `summary.txt` under `results/<name>/`.
Finished batches are analysed again with `scripts/reevaluate.sh analyse results/<name>`, which
calls `aera-aggregate`, `aera-stats` and `aera-html` for the experiment's time window. The output
files and their columns are described in `RESULTS.md`.

## 7. Adding a task, a condition or a task kind

The prompt is frozen per task: every run of a task uses the identical text, and its hash is
recorded in `run_meta.json`. To change the prompt, the fixture or the checks, create a new task
rather than editing an existing one, so old and new runs never mix.

- **Task of an existing kind**: `scripts/new_task.sh` copies a task; then write the prompt, the
  fixture and the model card, record the expected responses from the reference
  (`scripts/record_expected_responses.sh`), set the contract parameters and the requirement
  mapping in `task.yaml`, and validate with `tests/example/test_reference_solution.sh` before spending tokens.
- **Condition**: a directory with `prompt_suffix.md`, `overlay/` and `uptake.yaml` (which paths
  and scripts count as reading or using the material). `tests/example/test_conditions.py` keeps the
  placebo's length within 10 % of B-full's prose.
- **Reference architecture**: snapshot it into a B overlay (`scripts/snapshot_blueprint.sh` is the
  example: code, docs, tests removed, commit recorded), write its usage skills and a placebo,
  define tasks against its requirements catalog and write the conditions' `uptake.yaml`.
- **Task kind**: a module under `aera/kinds/` that registers the kind (contract dataclass and
  parser, grader settings, ports, benchmark flag), a grading module under `aera/grader/`
  that registers its grading function (`@register_grader("<kind>")`) with its check library,
  and a reference script that can build the artefact. `ADAPTING.md` walks through each of these.

## 8. Isolation

Agents run with permissions bypassed and with Docker access, which is equivalent to root on
the machine they run on. On a shared or reused machine that causes interference that a
cleanup cannot fully undo: leftover containers, images and caches give later runs a head
start, ports stay taken, and an agent can stop processes that are not its own. AERA therefore
gives every run its own virtual machine.

| # | Invariant (`docs/METHOD.md`, section 4a) | How it is realised |
|---|---|---|
| I1 | Every run starts from the same state | A copy-on-write overlay of the sealed image. The image build is pinned per experiment |
| I2 | Daemon, network and ports belong to the run alone | Own kernel, Docker daemon and network per machine. The host reaches it by SSH on a loopback port only |
| I3 | Nothing survives the run | The run directory is copied out and verified against a manifest, then the machine is killed and its overlay deleted |
| I4 | The agent cannot reach harness credentials or hidden material | The agent CLI runs as its own OS user. Tasks with hold-out and reference solution, the other conditions and the grader are unreadable for it |
| I5 | The setup is verifiable | `scripts/sandbox/check_invariants.sh` runs inside every machine before the run and fails closed. The fake agent and the reference solution run through the same path |

Two things cross from the host into a machine: the repository as it is in the working tree,
and the credential the harness needs. For `claude-code` that is the session file of the
Claude Code CLI, which is copied back afterwards because the CLI may renew it during a run.
For `opencode` it is the provider file `~/.config/aera/opencode.env`. A model server on the
host is reachable from inside a machine as `10.0.2.2`, not as `localhost`.

The deny lists per harness (`harness/claude-code/settings.json`,
`harness/opencode/opencode.json`) stay active inside the machines as a second layer.

### Host mode

`AERA_SANDBOX=host` runs on the host itself, without a virtual machine:

```bash
AERA_SANDBOX=host scripts/run.sh --task deploy-compose --condition A-baseline --model claude-haiku-4-5-20251001 --runs 1
AERA_SANDBOX=host scripts/experiment.sh experiments/pilot-iris.yaml
```

It needs Docker with Compose v2 and `ss` on the host and free contract ports (18000, 19090
and 13000 for the example). The preflight refuses to start while agent configuration of your
own exists, so move it aside for the duration of the runs:

```bash
mv ~/.claude/plugins ~/.claude/plugins.off        # if present
ls ~/.claude/CLAUDE.md ~/.claude/skills ~/.claude/agents ~/.claude/commands 2>/dev/null   # must be absent or empty
```

A `CLAUDE.md` or `AGENTS.md` in any parent directory of the repository is refused as well.
Isolation then rests on the deny lists, a preflight that refuses leftovers and a cleanup that
removes only what the run created. The cleanup prunes the BuildKit cache host-wide
(`AERA_KEEP_BUILD_CACHE=1` keeps it and accepts the warm-cache confound). This mode is meant
for developing the framework and for a quick look, not for runs you report. The pipeline
tests `tests/framework/test_pipeline_fake.sh` and `tests/framework/test_experiment_fake.sh`
use it with a fake agent.

`run_meta.json` records the host name, Docker image list and versions per run. Check
`results/` before publishing it.

Host mode rests on three layers, which also stay active inside the machines:

- a deny list per harness (`harness/<name>/settings.json`, `opencode.json`): prune, stop,
  rm, kill of foreign processes, image and volume removal, `docker compose -f` outside the
  workspace, sudo, cloud CLIs, session-ending commands and tools that act after the turn;
  verified to be enforced in bypass mode;
- a per-run Compose project name and a snapshot-based cleanup that removes only resources
  created during the run (containers, networks, volumes and the images attributable to the
  run), skips foreign Compose projects and prunes the BuildKit cache so the next run starts cold;
- a preflight that refuses to start when ports are taken, leftovers (containers or `aera-*`
  images) exist, PyPI is unreachable from inside a container, or the host's agent
  configuration could leak into the agent.

## 9. Validity notes for the write-up

- Every condition is delivered as files in the workspace plus one suffix in the prompt;
  `blueprint_reads` and `blueprint_code_used` show whether the agent used the material.
- `needed_interaction` counts runs that ended with a question or hit the turn limit; the
  prompt forbids questions, so this measures non-compliance and exhaustion.
- Runs that ended waiting for a background job or were cut off by the usage limit are
  excluded and counted; headless sessions with several result events are summed.
- Cost is the API list price regardless of how the runs were paid for.
- With fewer than 10 runs per cell, p-values are descriptive.
- Latency numbers include TCP connection setup per request (no connection pooling) and are
  comparable across conditions, not absolute.
