import json
from pathlib import Path

SETTINGS = Path("harness/claude-code/settings.json")
# Tools that act only after the agent's turn has ended. In headless `claude -p` the process
# exits with the turn, so an agent that schedules a wake-up ends its run unfinished.
DEFERRED_TOOLS = {"ScheduleWakeup", "CronCreate", "CronDelete", "CronList", "RemoteTrigger", "Monitor",
                  "PushNotification"}


def test_deferred_tools_are_denied() -> None:
    deny = set(json.loads(SETTINGS.read_text())["permissions"]["deny"])
    assert DEFERRED_TOOLS <= deny


def test_bash_itself_stays_allowed() -> None:
    deny = json.loads(SETTINGS.read_text())["permissions"]["deny"]
    assert "Bash" not in deny and "Bash(*)" not in deny


# `killall bash` by an agent also kills the non-interactive shell running experiment.sh and ends
# the batch.
HOST_KILLERS = {"Bash(killall *)", "Bash(pkill *)", "Bash(kill -1*)", "Bash(kill -9 -1*)", "Bash(tmux *)",
                "Bash(systemctl *)", "Bash(shutdown *)", "Bash(reboot *)"}


def test_commands_that_kill_foreign_processes_are_denied() -> None:
    deny = set(json.loads(SETTINGS.read_text())["permissions"]["deny"])
    assert HOST_KILLERS <= deny


def test_killing_an_own_process_by_pid_stays_allowed() -> None:
    deny = json.loads(SETTINGS.read_text())["permissions"]["deny"]
    assert "Bash(kill *)" not in deny


OPENCODE = Path("harness/opencode/opencode.json")


def test_opencode_denies_every_bash_rule_of_claude_code() -> None:
    import re

    claude = json.loads(SETTINGS.read_text())["permissions"]["deny"]
    bash_rules = {m.group(1) for r in claude if (m := re.fullmatch(r"Bash\((.*)\)", r))}
    opencode = json.loads(OPENCODE.read_text())["permission"]["bash"]
    assert {k for k, v in opencode.items() if v == "deny"} == bash_rules
    # The last matching rule wins in OpenCode: the catch-all allow must come before the denies.
    assert next(iter(opencode)) == "*" and opencode["*"] == "allow"


def test_opencode_config_shares_nothing_and_names_no_host() -> None:
    cfg = json.loads(OPENCODE.read_text())
    assert cfg["share"] == "disabled" and cfg["autoupdate"] is False
    text = OPENCODE.read_text()
    assert "http://" not in text and "https://opencode.ai/config.json" in text  # hosts come from {env:...}


def test_both_harnesses_append_the_same_note() -> None:
    assert Path("harness/opencode/prompt_suffix.md").read_text() == Path("harness/claude-code/prompt_suffix.md").read_text()


# A deploy cycle of the blueprint takes 4-5 minutes; with the default 2-minute Bash timeout an agent
# polls it in several turns and can hit the turn budget.
def test_bash_tool_timeout_is_ten_minutes() -> None:
    env = json.loads(SETTINGS.read_text())["env"]
    assert env["BASH_DEFAULT_TIMEOUT_MS"] == "600000" and env["BASH_MAX_TIMEOUT_MS"] == "600000"


# The agent runs as the same Unix user as the harness, so the provider keys (~/.config/aera/) are
# readable in principle. These rules block the obvious paths; the transcript shows any attempt.
def test_credential_paths_are_denied_in_both_harnesses() -> None:
    claude = set(json.loads(SETTINGS.read_text())["permissions"]["deny"])
    assert "Bash(*/.config/aera/*)" in claude
    assert "Read(//home/*/.config/aera/**)" in claude
    opencode = json.loads(OPENCODE.read_text())["permission"]["bash"]
    assert opencode.get("*/.config/aera/*") == "deny"


def test_cleanup_removes_only_resources_of_the_run_project() -> None:
    """Unlabelled containers on a shared host may belong to other users."""
    text = Path("scripts/cleanup.sh").read_text()
    assert "if not ours(kind, ident):" in text and "no compose label (not attributable to the run)" in text
    # An unlabelled container counts as the run's only when it runs one of the run's own images.
    assert "d.image_ref_belongs_to_project" in text
