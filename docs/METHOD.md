# Method: evaluating a reference architecture by its usability for coding agents

This document describes the evaluation method in the form a paper's method section needs:
question, design, materials, procedure, outcome, measures, analysis and threats to validity.
It is independent of the reference architecture under evaluation. It speaks of a blueprint,
a reference architecture with a reference implementation, because that is the richest case.
Everything that depends on a concrete blueprint (its requirements catalog, the tasks, the
hidden checks and their mapping to the catalog, calibrated thresholds, the reference
solution's known gaps, pilot decisions) belongs in a study document. Places that a study must
fill are marked **[Instantiate]**. The study of the MLOps blueprint that this repository uses
as its example is documented in the paper and its replication package (README, section 4).
`ARCHITECTURE.md` explains how the framework works, the README how to operate it and
`ADAPTING.md` how to apply it to your own reference architecture.

The method covers more than the example task of this repository exercises. Task-owned
infrastructure, fixture manifests, workflow and operation checks and quality floors are part
of the method and were used in the study, but the `deploy` example needs none of them.

## 1. Research question

Does a blueprint (a reference architecture with a reference implementation) help a coding
agent accomplish a task of the blueprint's domain, compared with the same agent working from
the task description alone and with the same agent given generic guidance of the same form
and length?

Rationale. Practitioners increasingly adapt reference architectures with coding agents as
their tool. Whether a blueprint is complete and unambiguous enough for an agent to follow
("agent-readiness") is therefore a quality attribute of the artifact in its own right, next
to human understandability. It is measured here as a proxy: it does not replace expert
evaluation with practitioners, it complements it. The claim the method supports is about the
practitioner-with-agent scenario, not about agents replacing practitioners. The method treats
the blueprint as one unit; which of its parts carry an effect is a separate question.

**[Instantiate]** the blueprint, its domain and the task kinds (for example "deploy a model as
a monitored service", "build a reproducible training workflow").

## 2. Design

A between-conditions experiment with independent runs.

- **Task** (fixed per experiment): a job an agent can do alone in a fresh directory on the
  evaluation host, with a prompt, an interface contract and a fixture. The prompt, the
  contract and the fixture are identical in every run of a task; the prompt's hash is
  recorded per run. A changed prompt or fixture is a new task, never an edit of an existing one.
- **Conditions** (manipulated):
  - **A-baseline**: the agent receives the prompt and the fixture only.
  - **B-full**: the whole blueprint is in the workspace: the reference architecture
    documentation and the reference implementation, delivered the way the harness delivers
    material (skills for Claude Code and OpenCode); the prompt points to both.
  - **C-generic**: generic, tool-neutral guidance of the same form and the same length as
    B-full's documents (within 10 %), without project architecture, implementation or code;
    it separates "the blueprint helps" from "more domain text helps". A test guards length and
    content (`tests/example/test_conditions.py`).
  - Early pilots may use a reduced variant of B (implementation and usage skills without the
    architecture documentation) to build and validate the instrument; such a variant is not a
    condition of the comparison, because splitting the artefact into implementation and
    architecture is a different study.
- **Uptake instruction**: the suffixes of B-full and C-generic end with the same request
  ("treat the provided material as the basis of your solution: start from it, build on it, and adapt
  it only where your task requires something different"), and B-full names the implementation
  before the documentation. The request is symmetric (A has no material), so it removes the
  discovery effect without favouring a condition.
- **Cell**: one combination of task, harness, model and condition. Each cell has N
  independent runs (pilot: N = 3; a paper-grade comparison needs N >= 10).
- **Unit of analysis**: the run. Runs are independent: fresh workspace, fresh git
  repository, own Compose project, no shared agent session, and the agent is started without
  the host's agent configuration (no user settings, plugins, hooks or MCP servers).
- **Held constant**: prompt, fixture, contract, budgets (maximum turns and wall clock),
  harness version, model identifier, permission rules, host, and the Docker state at the
  start: base images pre-pulled, BuildKit cache empty, no image of an earlier run present.
  Runs alternate between conditions (A, B, C, A, B, C, ...) so that network and host load
  affect all alike.
- **Scenario sentences**: a prompt may describe the setting in which the result will be used
  (scale, users, audits, who operates the result) without naming a tool. This makes the
  blueprint's own selection rules applicable and is identical for all conditions.
- **Contract ports and names**: the interface contract fixes host ports, endpoints and names
  where a hidden test needs a fixed interface; the prompt states them; the blueprint takes
  them from its configuration.

**[Instantiate]** the tasks, their scenario sentences and the condition texts (B-full's
documentation, C-generic's guide).

## 3. Materials

- **Blueprint**: a snapshot of the reference implementation at a recorded commit, with its
  own tests removed so the agent gets no oracle, plus the architecture documentation at the
  same commit, delivered as one or more usage skills. **[Instantiate]** the repository, the
  commit, the parts and the skills.
- **Fixture**: what the agent sees per task (model card, sample request and expected
  response, data), and a hold-out request/response pair outside the workspace that prevents
  a stubbed service from passing. Large files are kept out of git behind a manifest that the
  preflight verifies. **[Instantiate]** the models, the data and their provenance.
- **Task-owned infrastructure**: services the agent finds running and must use but never
  starts (for example a model registry). They are started by the harness before the run from
  a seeded state and stopped after grading. **[Instantiate]** what is provided and how it was seeded.
- **Agent harnesses**: headless coding agents (Claude Code `claude -p`; OpenCode `run`) with
  the model named in the experiment file, permission mode bypass with an explicit deny list
  for destructive Docker and host operations and for tools that act after the turn has ended.
- **Host**: one evaluation host per experiment; versions of the CLI, Docker, Compose and the
  framework are recorded per run in `run_meta.json`.

## 4. Procedure per run

1. Preflight: required ports free, no leftover containers or images of earlier runs, no host
   agent configuration, base images pre-pulled, BuildKit cache pruned, fixture matching its
   manifest, seeded infrastructure present, and the package index reachable from inside a
   container (a TLS-intercepting network would fail every image build).
2. Workspace: fixture copied, condition overlay applied, prompt assembled (task prompt, harness
   note, condition suffix), git initialised, task-owned infrastructure started, Docker state
   snapshotted.
3. Agent launched with the prompt and a turn and time budget; every tool call and the final
   usage report are captured (`transcript.jsonl`, `result.json`).
4. Grading of what the agent left running (section 5). Where the contract names operation
   scripts, the grader runs them in the workspace and grades their effect.
5. Benchmark of the produced service, where the task kind has one (only when prediction
   works): warm-up requests, then N measured requests at fixed concurrency.
6. Metric extraction from the transcript.
7. Cleanup: only resources created during the run are removed; task-owned infrastructure is
   stopped.

The pipeline is validated before any agent run by two checks: a fake agent exercising every
step, and the blueprint itself deployed by the same pipeline and graded (the reference
solution), which must pass every check except the ones the study lists as known gaps of the
blueprint (proof that the contract is satisfiable on the host).

## 4a. Isolation contract

A study that lets agents operate infrastructure must guarantee that runs cannot influence each
other, other users or later runs. The contract names the invariants; a realisation may differ:

| # | Invariant | Example realisation (one virtual machine per run) |
|---|---|---|
| I1 | Equal start state: every run starts from the same immutable snapshot | overlay on a read-only golden image whose hash is pinned and recorded per run |
| I2 | Exclusive resources: daemon, network and ports belong to the run alone | own kernel, Docker daemon and network per virtual machine |
| I3 | Complete disposal: after export, all run state is discarded | overlay deleted, machine killed; the export is verified by a copy manifest |
| I4 | Separated credentials: the agent cannot reach harness or admin credentials | separate OS users for harness and agent; deny lists stay as defence in depth |
| I5 | Verifiable: a preflight checks I1-I4 and fails closed; reference solution and fake agent validate the setup before every experiment | invariant check inside the machine, reference and fake runs in the machine |

This repository realises the invariants additively with one disposable virtual machine per run
(`scripts/sandbox/`, the default). A host mode (`AERA_SANDBOX=host`) realises them
subtractively: a preflight that refuses leftovers, deny lists and a cleanup by attribution.
It cannot exclude every interference on a shared host and is meant for developing the
framework, not for reported runs.

## 5. Outcome: the contract test

Success is binary and requires all hidden checks of the task; the share of passed checks is
the partial score, and the share of fulfilled requirements the requirement score (section 6).
The checks are the operationalisation of the blueprint's requirements catalog for the task:

- **Hidden**: the agent sees the prompt and the contract, not the checks. The prompt states
  in prose everything a check enforces, so both conditions aim at the same target.
- **Only what the prompt demands**: a gated check enforces nothing the prompt did not ask
  for; otherwise the study would measure prompt compliance instead of the blueprint's
  contribution. Qualities the prompt does not demand are measured, not gated.
- **Tool-neutral where the requirement is**: checks read names, ports and scripts from the
  contract and verify results through public interfaces (HTTP endpoints, a tracking server's
  REST API, the Docker CLI, the workspace), never through the blueprint's own naming or
  tooling, so a correct result built differently in condition A passes exactly like a
  blueprint-based one. A tool is fixed only where a hidden test needs a fixed interface.
- **Gate**: one check marks that the run got as far as producing the artefact (a running
  stack, a registered model); checks downstream of it fail together when it fails, and the
  analysis reports rates among the runs that passed the gate separately.
- **Check kinds**: service checks (the result works: health, correct predictions, metrics
  collected), workflow checks (the process left the required traces: tracked runs, versioned
  data, registered and documented models), operation checks (the result can be operated: the
  served version is traceable, the service recovers, runs unprivileged, exposes only contract
  ports, and the contract's deploy and rollback scripts work when the grader runs them), and
  quality floors (a calibrated accuracy threshold that certifies a trained model rather than
  a loadable file).
- **Requirement mapping**: each check operationalises one or more requirements of the
  blueprint's catalog; a requirement is fulfilled in a run when all its checks pass. The
  mapping is data (`requirements` in `task.yaml`) and drives the requirement-level analysis.
  It is derived for the study from the requirement descriptions and reviewed by the
  blueprint's authors; it is not part of the catalog itself. Requirements that no agent test
  can cover are listed with the reason.
- **Reference validation**: the blueprint as shipped, deployed by the same pipeline, must
  pass the checks. Checks it fails are recorded as known gaps of the blueprint, accepted by
  the reference test and reported as findings; the reference is not an expert's hardened
  variant of the blueprint.

**[Instantiate]** per task: the check table, the gate, the mapping, what is not
operationalised and why, calibrated thresholds, known gaps of the reference.

## 5a. Task calibration before the freeze

A task measures the blueprint only when task, prompt, checks and harness are calibrated before the
confirmatory runs. Every task passes the following rules in pilots with the weakest model of the
study (k = 3 per condition is enough) before the freeze; the study document records the pilot
history per task. The rules come from the pilots of the first instantiation, each of which failed
one of them.

1. **Prompt and checks trace to each other.** Every gated check has a sentence in the prompt, and
   every demand of the prompt has a check (or is listed as measured, not gated). The prompt fixes
   interfaces (file names, ports, formats, script names), never solutions or tools.
2. **One capability, one requirement item.** A capability that is added to a task (for example a
   data update) becomes a requirement item of its own and is not hung into existing items. A
   requirement is fulfilled only when all its checks pass, so a check shared by several items
   lets one failure fail all of them, and the score measures the coupling instead of the
   capability.
3. **The reference runs with the agent's means.** The reference solution passes the checks with
   exactly the permissions, budgets, tools and infrastructure the agent gets; checks it fails are
   recorded as known gaps of the blueprint. Otherwise a failure cannot be attributed to the agent.
4. **Discrimination window.** In the pilot, no requirement item lies at 0 % or at 100 % in every
   condition, and no task-level score lies at the ceiling or the floor in every condition. An
   item that does is sharpened (rule 1 and 2) or reported as non-discriminating; a task that does
   is hardened or reported as a ceiling (or floor) finding.
5. **No budget artefacts.** No condition systematically reaches the turn or time budget. Waiting
   for slow builds or deploys must not count as work (tool timeouts long enough for one cycle).
6. **Every pilot failure is attributed.** Each failed check of a pilot run is classified as agent,
   prompt, harness or grader. Causes in prompt, harness and grader are fixed before the freeze;
   agent failures are never "fixed".
7. **Calibration is blind to the effect.** Calibration decisions use condition-independent
   criteria only: ceiling, floor, budget hits and the attributed failure causes of rules 4 to 6,
   pooled over conditions. The difference between B and A or C is never a calibration criterion;
   tuning a task until the blueprint wins would be analytic flexibility. Calibration ends with the
   freeze; confirmatory runs start from the tag, and pilot runs are reported as calibration
   evidence, not as results.

**[Instantiate]** per task: the pilot history (pilot, finding, rule, change), the attribution of
pilot failures, and the state of each rule at the freeze.

## 6. Measures

Per run (from `grade.json`, `metrics.json` and, for tasks with a benchmark, `benchmark.json`):

| Measure | Definition |
|---|---|
| success, partial_score | all checks of the task passed; passed / total |
| requirement_score | fulfilled / operationalised requirements of the catalog; a requirement is fulfilled when all its checks pass (section 5) |
| req_<ID>, check_<name> | per requirement and per check: fulfilled or passed in this run |
| ops_<measure> | non-scoring measures a grader records (none in the shipped `deploy` kind); for tasks with operation checks for example: seconds to recover after the serving process was killed, to redeploy, to update to another version (with the downtime seen by a health probe) and to roll back; image size and memory of the serving container |
| num_turns | assistant turns reported by the harness, summed over the run's result events |
| result_events | result events in the transcript. Headless Claude Code emits one per segment: the session continues after the first result whenever a background job the agent started finishes, and each continuation reports its own turns, duration and usage (cost is cumulative). Turns, duration and tokens are summed over the segments; an error subtype in any segment is the run's subtype |
| tool_calls_total, bash_calls | number of tool calls, of which shell commands |
| bash_calls_failed, bash_repeats | shell commands that returned an error; identical commands issued more than once |
| total_tokens (input, output, cache read, cache write), total_cost_usd | usage reported by the harness; cost at API list price, independent of how runs were paid |
| wall_clock_seconds | launch to exit of the agent |
| needed_interaction | the run ended with a question to the user or exhausted the turn budget (the prompt forbids questions, so this measures non-compliance and exhaustion) |
| timed_out | the wall-clock budget was exhausted; such runs count as graded, and those stopped before they reported usage (subtype `timeout`) are left out of the turn, token and cost statistics |
| blueprint_reads | reads of files under the condition's material directories or skill directory plus skill invocations; what counts as material is declared per condition (`conditions/<c>/uptake.yaml`) |
| skill_calls, blueprint_code_runs, blueprint_code_used | skill invocations; shell commands that copy from the material or run one of its distinctive scripts (declared in `uptake.yaml`); a script counts only if the command points into the material or the agent's file of that name is a near-copy (containment >= 0.8) of the blueprint's; whether any did |
| blueprint_adapt_score, blueprint_adapted, blueprint_adapted_files | adaptation: for each of the agent's source files (.py, .sh, YAML, Dockerfile, outside the material, toolchains and outputs) the share of its 5-token shingles that occur in one blueprint file of the same language; the run's highest share, whether any file reaches 0.5, and how many do. Computed in every condition against the B-full blueprint, so A and C give the coincidental baseline. `blueprint_uptake_rate` per cell (used or adapted) is the manipulation check: reading the blueprint is not using it |
| files_changed, lines_added | size of what the agent wrote, excluding virtual environments |
| p95 latency, throughput | quality of the produced service under the fixed benchmark protocol (tasks with a benchmark only) |

Per cell (`cells.csv`): n, n excluded, success rate with a Wilson 95 % interval, medians of
turns, tokens and wall clock, mean cost, mean partial and requirement score, blueprint read
and use rate, interaction rate, timeout rate. Per cell and item (`requirements.csv`,
`checks.csv`): share of runs that fulfil each requirement or pass each check, with a Wilson
95 % interval, and the same share among the runs that passed the task's gate (`gated_rate`).
Per cell and workflow stage (`funnel.csv`): share of runs that reached each stage of the
task's funnel. pass@k and pass^k per cell (`pass_k.csv`).

## 7. Analysis

- Primary outcome: the requirement score per run; B-full against A and B-full against C are
  the two confirmatory comparisons per task and model, Mann-Whitney U with the rank-biserial
  correlation as effect size, Holm-adjusted over the two (`requirement_score_holm_p` in
  `tests.csv`). All other p-values are unadjusted.
- Success: Fisher's exact test between conditions of the same model. Turns, tokens, cost,
  wall clock and partial score: Mann-Whitney U with the rank-biserial correlation.
- Per requirement and per check: Fisher's exact test between conditions, Holm-adjusted over
  the items of one condition pair (`requirement_tests.csv`, `check_tests.csv`); exploratory,
  it locates where the conditions differ.
- Intervals: Wilson for proportions, seeded percentile bootstrap for mean scores.
- Figures: mean cost per run against success rate and against requirement score, one mark
  per model and condition, conditions of one model connected, Wilson intervals as error bars;
  share of runs per requirement and per check with Wilson intervals; requirement heatmap;
  workflow funnel; pass@k.
- Robustness across harnesses and model families is descriptive: direction and size of the
  effect per cell, no pooling.
- With fewer than 10 runs per cell, p-values are reported for completeness and interpreted
  descriptively; such a batch is a feasibility and effect-direction study.

Exclusion rules, fixed in advance: a run is excluded from every statistic and counted per
cell when it was cut off by the account's usage limit (`rate_limited`), ended while waiting
for a background job the headless session could not deliver (`ended_waiting`), never started
because the agent CLI ended before its first turn (`launch_failed`), or was interrupted by the
operator or a host failure. Everything else counts, including timeouts, turn-budget
exhaustion, failed builds and an agent that stopped without a result after it had started
working (`missing_result`). An excluded run is repeated so that N is reached.

## 8. Threats to validity

- **Construct**: agent success is a proxy for the blueprint's clarity and completeness, not
  for its usefulness to practitioners; expert evaluation covers the latter. The requirement
  mapping is the study's operationalisation of the catalog, reviewed by the authors but not
  part of it. Checks enforce only what the prompt demands; qualities beyond that are measured.
- **Internal**: condition B receives more material than A; C-generic (generic documentation
  of equal length) is the control for that. Contamination between runs is prevented by one disposable
  virtual machine per run, booted from a sealed image whose build is pinned per experiment
  (section 4a); fresh workspaces and a cold Docker state per run follow from it. Cache warmth for the pre-pulled base images and ordering effects are balanced by
  interleaving. Each run gets an empty package cache.
- **Harness artefacts**: a headless agent session ends with the turn. Agents may schedule
  wake-ups, wait for background jobs or move long commands to the background; such endings
  measure the harness, not the condition, so tools that act after the turn are denied,
  commands that end foreign processes or the session are denied, a harness note in every
  prompt states the session rules (identical for all conditions), and runs that still end
  waiting are excluded and counted. Runs cut off by an account's usage limit measure the
  account and are excluded; the runner pauses before the limit. In host mode the runs are
  protected by deny rules and cleanup only; section 4a names the stronger realisation for
  confirmatory runs.
- **Statistical conclusion**: small N; report intervals and effect sizes, not only p-values.
  Agent behaviour is stochastic; single runs are anecdotes.
- **External**: few tasks, one host, few harnesses and model families per experiment; a task
  at the ceiling (every condition succeeds) does not discriminate and must be hardened with
  further requirements of the catalog or replaced.
- **Reliability**: the grader is validated against the reference solution before any agent
  run; every run records versions and hashes; grader-driven operation steps (scripts, kills)
  are the same for every run.

**[Instantiate]** the task-specific threats (preprocessing mismatches, thresholds, overlay
changes between pilots, fixed tools) and the incidents that led to harness rules.

## 9. Reproducibility package

For an appendix or a repository release:

- per task: `task.yaml` (contract and requirement mapping), `prompt.md` verbatim, the model
  card, the seed record of task-owned infrastructure, the blueprint commit;
- the experiment file (the exact cells and N) and the study document;
- the results directory (results.csv, cells.csv, requirements.csv, checks.csv, tests.csv,
  report.md, figures, dashboard.html, summary.txt, experiment.log);
- one `run_meta.json` as the environment record (harness version, Docker and Compose
  versions, host, framework commit, prompt hash);
- the reference-test log showing the checks passed on the evaluation host, with the known gaps.

`runs/` (transcripts, workspaces) is not published by default; individual transcripts can be
quoted as evidence for qualitative observations (for example, whether and how the agent used
the blueprint).
