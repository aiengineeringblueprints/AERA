# Reading the results

What an experiment leaves behind, what every file and column means, and how to follow one
failed check back to its cause. The definitions of the measures and the rules of the analysis
are in `docs/METHOD.md`, sections 6 and 7.

Contents: [One experiment](#one-experiment) · [One run](#one-run) ·
[How a run ended: subtypes](#how-a-run-ended-subtypes) ·
[Columns of results.csv](#columns-of-resultscsv) · [Columns of cells.csv](#columns-of-cellscsv) ·
[Columns of tests.csv](#columns-of-testscsv) · [Reading one run](#reading-one-run) ·
[Analysing again](#analysing-again)

## One experiment

`scripts/experiment.sh` writes everything for one experiment to `results/<name>/`.

| File | Content |
|---|---|
| `summary.txt` | One line per cell: n, success rate, median turns, mean cost, median wall clock. Start here |
| `dashboard.html` | Self-contained page: cell tiles, charts, requirement and check tables, and every run with its checks and tool timeline |
| `report.md` | The cell table, the pairwise tests and the requirement tables as text, with the rules for what is counted |
| `results.csv` | One row per run with every measure ([columns](#columns-of-resultscsv)) |
| `cells.csv` | One row per cell ([columns](#columns-of-cellscsv)) |
| `tests.csv` | One row per pair of conditions of the same model ([columns](#columns-of-testscsv)) |
| `requirements.csv`, `checks.csv` | Share of runs per requirement and per check and condition, with Wilson intervals, also among the runs that passed the gate check |
| `requirement_tests.csv`, `check_tests.csv` | Fisher's exact test per requirement or check and pair of conditions, Holm-adjusted over the items of a pair |
| `funnel.csv` | Share of runs that reached each workflow stage of the task (`funnel` in `task.yaml`) |
| `pass_k.csv` | Estimated probability that at least one of k runs (`pass_at_k`) or all of k runs (`pass_hat_k`) succeed, per condition |
| `figures/` | The charts as PNG |
| `experiment.yaml` | The experiment file as it was run |
| `experiment.log` | Everything the runner printed. Lines starting with `PAUSE`, `RESUME`, `RETRY`, `EXCLUDED`, `SKIP` and `STOP` mark where the batch deviated from the plan |
| `skipped.tsv` | Runs skipped because the preflight still failed after recovery (host mode) |
| `reference/` | `grade.json` and `run_meta.json` of the latest reference run of the task: the proof that the checks can be passed |
| `aborted/` | Run directories moved out of `runs/` because the agent could not authenticate |
| `*.before-<stamp>` | The previous version of a file that `scripts/reevaluate.sh` replaced |

## One run

Every run has a directory `runs/<stamp>_<task>_<condition>_<model>_<index>/`.

| File | Written by | Content |
|---|---|---|
| `run_meta.json` | `prepare_workspace.sh` | Task, condition, model, harness, start time, hash of the prompt and of the condition's overlay, framework commit, versions of the agent CLI and Docker, image list at the start |
| `prompt.txt` | `prepare_workspace.sh` | The prompt exactly as the agent got it: task prompt, harness note, condition suffix |
| `workspace/` | the agent | What the agent started from and what it left: the fixture, the condition's material and its own files, as a git repository whose first commit is the starting state |
| `claude-settings.json`, `opencode-config.json` | `prepare_workspace.sh` | The deny rules the agent CLI ran with |
| `transcript.jsonl` | the harness | Every event of the session: the agent's messages, tool calls and tool results, and the result events with usage and cost |
| `opencode.jsonl` | the OpenCode harness | OpenCode's own event stream, from which `transcript.jsonl` is converted |
| `result.json` | the harness | The last result event of the transcript |
| `stderr.log` | the harness | What the agent CLI wrote to standard error. The first place to look when an agent did not start |
| `launch.json` | the harness | Exit code of the agent CLI, start, end and wall clock |
| `before.json`, `after.json` | `prepare_workspace.sh`, the grader | Containers, networks, volumes and images before and after the run. The difference is what the run created and what the cleanup removes |
| `grade.json` | `aera-grade` | The hidden checks: `success`, `passed`, `total`, `partial_score`, and per check `name`, `passed` and `evidence` (what the grader saw) |
| `benchmark.json` | `aera-bench` | Latency and throughput of the produced service. Only for kinds with a benchmark and only when the service answered correctly |
| `diff_stat.txt` | `run.sh` | `git diff --stat` of the workspace against its starting state |
| `metrics.json` | `aera-extract` | The measures taken from the transcript and the workspace: turns, tokens, cost, tool calls, use of the material, how the run ended |
| `cleanup.log` | `cleanup.sh` | What was removed and what remained |
| `sandbox.json` | `run_in_vm.sh` | The machine: `image_sha256` and `etc_image_sha256` (which image), `boot_seconds`, `vm_name`, `concurrent_vms` (other machines alive at boot), `copy_manifest_ok` (the run directory arrived complete) and `sandbox_error` (empty unless the machine or the copy failed) |
| `guest-kernel.log` | `run_in_vm.sh` | Kernel messages of the machine about killed processes, empty when nothing was killed |

## How a run ended: subtypes

`subtype` in `metrics.json` and `results.csv` says how the session ended. It decides whether
a run enters the statistics.

| Subtype | Meaning | Success rate | Turn, token and cost statistics |
|---|---|---|---|
| `success` | The agent ended its session on its own. Whether the task is solved is a separate question, answered by `grade.json` | counts | counts |
| `error_max_turns` | The turn budget was exhausted | counts | counts |
| `error_during_execution` | The agent CLI reported an error in its result event | counts | counts |
| `timeout` | The wall-clock budget was exhausted and the CLI was stopped before it reported | counts as graded, usually a failure | left out, the run has no usage numbers |
| `missing_result` | The agent worked and then ended without a result event | counts as graded | left out |
| `launch_failed` | The agent CLI ended before its first turn, for example because it could not read its settings | **excluded** | excluded |
| `rate_limited` | The account's usage limit cut the run off | **excluded** | excluded |
| `ended_waiting` | The headless session ended while the agent waited for a background job it had started | **excluded** | excluded |
| `reference` | A run of the reference harness, no agent | not part of an experiment | |

Excluded runs stay in `runs/` and in `results.csv`. They are counted per cell in `n_excluded`
and marked "excluded" in the dashboard, and the runner repeats them. `timed_out` is a column
of its own: a run can exhaust the wall clock and still report a result event, in which case
its subtype is the reported one.

## Columns of results.csv

One row per run. The names contain `blueprint` for historical reasons. They mean "the
material of the run's condition", which for `C-generic` is the generic guide.

| Column | Meaning |
|---|---|
| `run_id`, `task`, `condition`, `model`, `harness`, `run_index`, `started_at` | Identity of the run |
| `framework_commit`, `prompt_sha256` | Commit of this repository and hash of the prompt the run used |
| `success` | Every check passed |
| `partial_score` | Passed checks divided by all checks |
| `check_<name>` | The check passed in this run |
| `req_<ID>` | The requirement is fulfilled: all checks mapped to it in `task.yaml` passed |
| `requirement_score` | Fulfilled requirements divided by all mapped requirements. The primary outcome |
| `ops_<measure>` | Numbers a grader records without scoring them (`measures` in `grade.json`) |
| `stray_containers` | Containers the run created outside its own Compose project (`deploy` kind) |
| `subtype`, `timed_out`, `rate_limited`, `ended_waiting`, `is_error`, `exit_code` | How the session ended, see above. `exit_code` is the agent CLI's |
| `num_turns`, `result_events` | Assistant turns, summed over the result events of the session. A session has more than one result event when it continued after a background job finished |
| `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `total_tokens` | Usage as reported by the harness |
| `total_cost_usd` | Cost at API list price, however the run was paid for |
| `wall_clock_seconds` | Start to exit of the agent CLI |
| `duration_ms`, `duration_api_ms` | Session and API time as reported by the harness |
| `tool_calls_total`, `bash_calls`, `bash_calls_failed`, `bash_repeats` | Tool calls, shell commands among them, shell commands that returned an error, identical commands issued again |
| `background_jobs` | Shell commands the agent started in the background |
| `ended_with_question`, `needed_interaction` | The last message asked the user something; that, or the turn budget was exhausted |
| `blueprint_reads` | Reads of the condition's material or skill, plus skill invocations |
| `skill_calls` | Skill invocations |
| `blueprint_code_runs`, `blueprint_code_used` | Shell commands that copied from the material or ran one of its distinctive scripts; whether there was any |
| `blueprint_adapt_score`, `blueprint_adapted`, `blueprint_adapted_files`, `blueprint_adapt_top` | Highest share of one of the agent's files that also occurs in a file of the reference implementation; whether a file reaches 0.5; how many do; the best pair of files |
| `files_changed`, `lines_added` | Size of what the agent wrote |
| `init_tools`, `init_mcp_servers`, `init_slash_commands` | What the agent CLI had available at the start. A check that no host configuration leaked in |
| `bench_*` | The benchmark of the produced service: requests, failures, latency (mean, median, p95, max), throughput |

## Columns of cells.csv

One row per task, harness, model and condition.

| Column | Meaning |
|---|---|
| `n` | Runs that count |
| `n_excluded` | Runs excluded by their subtype |
| `n_measured` | Runs with usage numbers, the basis of the turn, token and cost columns |
| `successes`, `success_rate`, `ci_low`, `ci_high` | Successful runs, their share and its Wilson 95 % interval |
| `median_turns`, `median_total_tokens`, `mean_cost_usd`, `median_wall_clock_seconds` | Effort |
| `mean_partial_score`, `mean_requirement_score` | Mean share of passed checks and of fulfilled requirements |
| `blueprint_read_rate`, `blueprint_use_rate`, `blueprint_adapt_rate`, `median_blueprint_adapt_score` | Share of runs that read the material, ran or copied its code, adapted its code; the median adaptation score |
| `blueprint_uptake_rate` | Share of runs that used or adapted the material. The manipulation check |
| `interaction_rate`, `timed_out_rate` | Share of runs that needed interaction or hit the wall-clock budget |

## Columns of tests.csv

One row per pair of conditions within one task, harness and model.

| Column | Meaning |
|---|---|
| `condition_a`, `condition_b`, `n_a`, `n_b`, `n_measured_a`, `n_measured_b` | The pair and its run counts |
| `fisher_p` | Fisher's exact test on success |
| `<measure>_mannwhitney_p`, `<measure>_rank_biserial` | Mann-Whitney U test and effect size for turns, tokens, cost, wall clock, `partial_score` and `requirement_score`. A positive effect size means condition a tends to be larger |
| `requirement_score_holm_p` | The p-value of the primary outcome, Holm-adjusted over the confirmatory comparisons. Confirmatory are the pairs that include `B-full`; other pairs are empty here |

Only `requirement_score_holm_p` is adjusted for multiple testing. With fewer than 10 runs per
cell all p-values are descriptive.

## Reading one run

To find out why a run failed a check:

1. Open `dashboard.html` and go to the run, or open `runs/<id>/grade.json`. Each check has
   `passed` and `evidence`, the response or state the grader saw.
2. Look up the check in `tasks/<task>/task.yaml` under `requirements.items` to see which
   requirement it stands for, and in `tasks/<task>/prompt.md` to see how the agent was told.
3. Check `subtype` in `metrics.json`. A run that hit the turn or time budget failed for a
   different reason than one that ended on its own and was wrong.
4. Read the end of `transcript.jsonl`, or the tool timeline in the dashboard: the agent's
   last messages say what it believed it had delivered. Search the transcript for the name
   of the failing part (a port, an endpoint, a file) to find where it went wrong.
5. Look at `workspace/` for what the agent actually built, and at `diff_stat.txt` for its
   size. `stderr.log` and `sandbox.json` tell whether the setup failed instead of the agent.

A check that fails in every run of every condition, the reference run included, points at
the task or the grader. `results/<name>/reference/grade.json` shows whether the reference
solution passes.

## Analysing again

`scripts/reevaluate.sh analyse results/<name>` recomputes all files of an experiment from the
kept runs, and `scripts/reevaluate.sh extract <run_dir>...` recomputes `metrics.json` of
single runs with the current code. Replaced files are kept as `*.before-<stamp>`. Grading
itself cannot be repeated for kinds whose checks need the running services.

Two experiments with the same task and harness must not run at the same time in one checkout:
the analysis selects runs by task, harness and start time, and would mix them.
