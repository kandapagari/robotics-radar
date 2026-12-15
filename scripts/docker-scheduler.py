#!/usr/bin/env python3
"""Minimal daily scheduler for the Robotics Radar Docker Compose deployment."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

RADAR_BIN = "/app/.venv/bin/radar"
LOG_PATH = Path("/app/data/daily.log")


def parse_schedule_time(raw: str) -> tuple[int, int]:
    parts = raw.strip().split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise ValueError(f"Invalid DAILY_SCHEDULE_TIME '{raw}': expected HH:MM (24-hour).")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Invalid DAILY_SCHEDULE_TIME '{raw}': hour must be 00-23, minute 00-59.")
    return hour, minute


def next_run_datetime(now: datetime, hour: int, minute: int, tz: ZoneInfo) -> datetime:
    local_now = now.astimezone(tz)
    candidate = datetime(local_now.year, local_now.month, local_now.day, hour, minute, tzinfo=tz)
    if candidate <= local_now:
        next_day = local_now.date() + timedelta(days=1)
        candidate = datetime(next_day.year, next_day.month, next_day.day, hour, minute, tzinfo=tz)
    return candidate


def _emit(log_file, line: str) -> None:
    sys.stdout.write(line)
    sys.stdout.flush()
    log_file.write(line)
    log_file.flush()


def run_daily(stop_event: threading.Event) -> int:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as log_file:
        start_ts = datetime.now().astimezone().isoformat(timespec="seconds")
        _emit(log_file, f"============================================================\n")
        _emit(log_file, f"[{start_ts}] Starting robotics-radar daily pipeline\n")

        proc = subprocess.Popen(
            [RADAR_BIN, "daily"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            _emit(log_file, line)
            if stop_event.is_set() and proc.poll() is None:
                proc.terminate()
        rc = proc.wait()

        end_ts = datetime.now().astimezone().isoformat(timespec="seconds")
        status = "OK" if rc == 0 else f"ERROR (exit_code={rc})"
        _emit(log_file, f"[{end_ts}] Finished robotics-radar daily pipeline: {status}\n")
        return rc


def main() -> int:
    schedule_raw = os.environ.get("DAILY_SCHEDULE_TIME", "07:30")
    tz_name = os.environ.get("TZ", "Europe/Berlin")
    hour, minute = parse_schedule_time(schedule_raw)
    tz = ZoneInfo(tz_name)

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        print(f"[scheduler] Received signal {signum}, shutting down.", flush=True)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    while not stop_event.is_set():
        now = datetime.now(tz)
        target = next_run_datetime(now, hour, minute, tz)
        wait_seconds = max(0.0, (target - now).total_seconds())
        print(
            f"[scheduler] Next daily run at {target.isoformat(timespec='seconds')} "
            f"(TZ={tz_name}, in {int(wait_seconds)}s)",
            flush=True,
        )
        if stop_event.wait(timeout=wait_seconds):
            break
        rc = run_daily(stop_event)
        if rc != 0:
            print(f"[scheduler] Daily pipeline exited with non-zero status: {rc}", file=sys.stderr, flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
