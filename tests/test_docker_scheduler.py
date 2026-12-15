from __future__ import annotations

import importlib.util
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

_SCHEDULER_PATH = Path(__file__).resolve().parents[1] / "scripts" / "docker-scheduler.py"
_SPEC = importlib.util.spec_from_file_location("docker_scheduler", _SCHEDULER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
docker_scheduler = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(docker_scheduler)


def test_parse_schedule_time_valid() -> None:
    assert docker_scheduler.parse_schedule_time("07:30") == (7, 30)
    assert docker_scheduler.parse_schedule_time("00:00") == (0, 0)
    assert docker_scheduler.parse_schedule_time("23:59") == (23, 59)


@pytest.mark.parametrize("bad", ["", "7:30:00", "24:00", "12:60", "abc", "-1:00"])
def test_parse_schedule_time_invalid(bad: str) -> None:
    with pytest.raises(ValueError):
        docker_scheduler.parse_schedule_time(bad)


def test_next_run_datetime_same_day_and_next_day() -> None:
    tz = ZoneInfo("Europe/Berlin")

    before = datetime(2026, 12, 15, 6, 15, tzinfo=tz)
    assert docker_scheduler.next_run_datetime(before, 7, 30, tz) == datetime(2026, 12, 15, 7, 30, tzinfo=tz)

    exact = datetime(2026, 12, 15, 7, 30, tzinfo=tz)
    assert docker_scheduler.next_run_datetime(exact, 7, 30, tz) == datetime(2026, 12, 16, 7, 30, tzinfo=tz)

    after = datetime(2026, 12, 15, 10, 0, tzinfo=tz)
    assert docker_scheduler.next_run_datetime(after, 7, 30, tz) == datetime(2026, 12, 16, 7, 30, tzinfo=tz)


def test_next_run_datetime_dst_spring_forward() -> None:
    tz = ZoneInfo("Europe/Berlin")
    # 2026-03-29 is DST spring-forward day in Europe/Berlin (CET +01:00 -> CEST +02:00)
    before_dst = datetime(2026, 3, 28, 12, 0, tzinfo=tz)
    nxt = docker_scheduler.next_run_datetime(before_dst, 7, 30, tz)
    assert (nxt.year, nxt.month, nxt.day, nxt.hour, nxt.minute) == (2026, 3, 29, 7, 30)
    assert nxt.utcoffset().total_seconds() == 7200
