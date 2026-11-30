"""Read the subscription's usage windows from a run's transcript and decide whether to pause a batch.

Claude Code's stream-json output carries `rate_limit_event`s with the account-wide utilisation of
the five-hour and seven-day windows and their reset times. The event is not part of the documented
output format, so every missing or unexpected field degrades to "no information", which lets the
batch continue exactly as before.
"""

from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from aera.analysis.extract import _events

logger = logging.getLogger(__name__)
DEFAULT_PAUSE_AT = 0.8
DEFAULT_MARGIN_S = 120


@dataclass(frozen=True)
class Window:
    utilization: float
    resets_at: int


@dataclass(frozen=True)
class Usage:
    five_hour: Window | None
    seven_day: Window | None


@dataclass(frozen=True)
class Decision:
    action: Literal["run", "wait", "stop"]
    until: int | None
    reason: str


def _window(raw: Any) -> Window | None:
    if not isinstance(raw, dict):
        return None
    try:
        return Window(float(raw["utilization"]), int(raw["resetsAt"]))
    except (KeyError, TypeError, ValueError):
        return None


def _usage(info: dict[str, Any]) -> Usage | None:
    windows = info.get("unifiedWindows")
    if isinstance(windows, dict):
        parsed = Usage(_window(windows.get("five_hour")), _window(windows.get("seven_day")))
    elif info.get("rateLimitType") in ("five_hour", "seven_day"):
        # Older events report only the window that is closest to its limit, at the top level.
        window = _window(info)
        parsed = Usage(window, None) if info["rateLimitType"] == "five_hour" else Usage(None, window)
    else:
        return None
    return parsed if parsed.five_hour or parsed.seven_day else None


def last_usage(transcript: Path) -> Usage | None:
    """Usage windows reported by the last rate_limit_event of a transcript, or None."""
    latest: Usage | None = None
    for event in _events(transcript):
        if event.get("type") != "rate_limit_event":
            continue
        info = event.get("rate_limit_info")
        parsed = _usage(info) if isinstance(info, dict) else None
        latest = parsed or latest
    return latest


def decide(usage: Usage | None, pause_at: float, now: int, margin_s: int = DEFAULT_MARGIN_S) -> Decision:
    """Stop at a full seven-day window, wait for a full five-hour window to reset, else run."""
    if usage is None:
        return Decision("run", None, "no usage information")
    week = usage.seven_day
    if week and week.utilization >= pause_at and week.resets_at > now:
        return Decision("stop", None, f"seven_day utilization {week.utilization:.2f} >= {pause_at:.2f}")
    five = usage.five_hour
    if five and five.utilization >= pause_at and five.resets_at > now:
        reason = f"five_hour utilization {five.utilization:.2f} >= {pause_at:.2f}"
        return Decision("wait", five.resets_at + margin_s, reason)
    return Decision("run", None, "below threshold or window reset")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print run | wait <epoch> | stop for the next run of a batch.")
    parser.add_argument("run_dir", type=Path, help="run directory whose transcript.jsonl is read")
    parser.add_argument("--pause-at", type=float, default=DEFAULT_PAUSE_AT)
    parser.add_argument("--margin", type=int, default=DEFAULT_MARGIN_S, help="seconds added to the reset time")
    parser.add_argument("--now", type=int, default=None, help="epoch seconds (tests)")
    args = parser.parse_args(argv)
    now = args.now if args.now is not None else int(time.time())
    decision = decide(last_usage(args.run_dir / "transcript.jsonl"), args.pause_at, now, args.margin)
    until = f" {decision.until}" if decision.until is not None else ""
    print(f"{decision.action}{until} {decision.reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
