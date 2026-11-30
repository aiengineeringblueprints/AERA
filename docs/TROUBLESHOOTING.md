# Troubleshooting

Messages of the pipeline, their cause and the fix. Rows marked "Host mode" apply only with
`AERA_SANDBOX=host`.

| Symptom | Cause and fix |
|---|---|
| `PREFLIGHT FAIL: not inside an AERA sandbox VM` | `scripts/run.sh` was started on the host. Use `scripts/sandbox/run_in_vm.sh` or `scripts/experiment.sh`, or set `AERA_SANDBOX=host` knowingly. |
| `no golden image` | Build it with `scripts/sandbox/build_image.sh`. |
| `/dev/kvm is not accessible` | Virtualisation is off in the firmware, or your user lacks access. Add the user to the `kvm` group and log in again. |
| `vm.sh: ... not reachable by SSH after 300 s` | The machine did not boot. Read `~/aera-sandbox/vms/<name>/console.log`. Too little memory for `AERA_SANDBOX_MEM` is a common cause. |
| The image build hangs at `base packages` or while booting | The Ubuntu package servers are not reachable. Set `AERA_SANDBOX_APT_MIRROR` to a mirror. |
| `PREFLIGHT FAIL: golden image sha ... differs` | The image file changed after its build. Rebuild it. |
| `PREFLIGHT FAIL: image build ... differs from the experiment's` | The image was rebuilt during an experiment. Restart the experiment so that all runs share one image. |
| `STOP: two VM runs in a row failed` | Read the last lines of `results/<name>/experiment.log` and the `sandbox_error` in the last run's `sandbox.json`. |
| Host mode: `PREFLIGHT FAIL: port ... is in use` | Something listens on a contract port. Stop it for the duration of the batch. |
| Host mode: `PREFLIGHT FAIL: plugins are installed` / `CLAUDE.md exists` / `skills is not empty` | Host agent configuration would leak into the agent. Move it aside. A `synced/` subdirectory means account skill sync is on. Set `syncClaudeAiSkills` to false in `~/.claude/settings.json` and delete it. |
| Host mode: `PREFLIGHT FAIL: containers from a previous run still exist` | A run was interrupted. Remove only its resources with `COMPOSE_PROJECT_NAME=<aera-...> scripts/cleanup.sh runs/<that run>`. |
| Host mode: `PREFLIGHT FAIL: images from a previous run still exist (aera-*)` | An agent that finds them could build on them. Remove them with `docker image rm $(docker image ls -q 'aera-*')`. |
| `PREFLIGHT FAIL: PyPI is not reachable from inside a container` | Typically a TLS-intercepting network whose certificate the host trusts but containers do not. Wait for the network, or set `AERA_SKIP_NET_CHECK=1` if the task needs no PyPI. |
| `permission denied` on a script | `chmod +x scripts/*.sh scripts/sandbox/*.sh tests/*/*.sh harness/*/launch.sh tasks/*/reference/*.sh` |
| Reference test fails on `prometheus_target_up` only | Prometheus scraped later than `prometheus_wait_seconds`. Raise it in `task.yaml`. |
| Run ends with `subtype: error_max_turns` | The agent hit `max_turns`, counted as needed interaction. Raise the budget only if all conditions hit it. |
| `blueprint_reads: 0` in a B run | The agent ignored the material. Check that the skill exists in the run's workspace. |
| `PAUSE: run N failed to authenticate` | The subscription session of the agent CLI expired. The run is moved to `results/<name>/aborted/` and the batch waits. Log in with the CLI on the host, then `touch results/<name>/login-done`. The same run is repeated. `AERA_LOGIN_FLAG`, `AERA_ABORTED_DIR`, `AERA_LOGIN_POLL` and `AERA_LOGIN_CHECK` change the paths, the poll interval and the login probe (`scripts/experiment.sh`). |
| `EXCLUDED: run N, the agent did not start` / `STOP: the agent did not start twice in a row` | The agent CLI ended before its first turn. The message quotes its `stderr.log`. Such runs get the subtype `launch_failed`, are excluded and repeated once. Typical causes are a CLI version in the image that the account no longer accepts, or files the agent user cannot read. |
| `STOP: run N hit the subscription usage limit` | The account's limit rejected the agent. Such runs are excluded. Restart after the reset, without interactive use of the same account during the batch. |
| Host mode: batch stopped without a `STOP` line, tmux session gone | An agent killed shells by name. The deny list blocks the known commands. Starting the batch under a renamed copy of bash protects it further. |
| Results of two experiments are mixed | Two experiments with the same task and harness ran at the same time in one checkout. The analysis selects runs by task, harness and start time. Run them one after the other, or in separate checkouts. |
