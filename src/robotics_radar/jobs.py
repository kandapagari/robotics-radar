from __future__ import annotations

import os
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from robotics_radar.db import RadarDB, utc_now_iso
from robotics_radar.ingest import ALL_SOURCES

VALID_TRACKS = ("all", "direct", "cross_domain")
MAX_OUTPUT_CHARS = 200_000
MAX_RETAINED_JOBS = 50
MAX_CONCURRENT_JOBS = 2


class ConcurrencyLimitError(RuntimeError):
    """Raised when attempting to start a job while at maximum concurrent job capacity."""


@dataclass(frozen=True)
class JobSpec:
    action: str
    label: str
    command_display: str
    steps: list[tuple[str, list[str]]]


@dataclass
class JobRecord:
    id: str
    seq: int
    action: str
    label: str
    command_display: str
    status: str  # running | completed | failed | cancelled
    started_at: str
    finished_at: str | None = None
    exit_code: int | None = None
    output: str = ""
    cancel_requested: bool = False
    _proc: subprocess.Popen[str] | None = field(default=None, repr=False)

    def to_summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "action": self.action,
            "label": self.label,
            "command_display": self.command_display,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "exit_code": self.exit_code,
            "output_length": len(self.output),
        }

    def to_detail(self) -> dict[str, Any]:
        data = self.to_summary()
        data["output"] = self.output
        return data


def _require_no_unknown_params(params: dict[str, Any], allowed: set[str], action: str) -> None:
    unknown = set(params.keys()) - allowed
    if unknown:
        raise ValueError(f"Unknown parameter(s) for action '{action}': {sorted(unknown)}")


def _parse_int(params: dict[str, Any], key: str, default: int, min_val: int, max_val: int) -> int:
    if key not in params or params[key] is None:
        return default
    val = params[key]
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Parameter '{key}' must be an integer between {min_val} and {max_val}.")
    if val < min_val or val > max_val:
        raise ValueError(f"Parameter '{key}' must be between {min_val} and {max_val} (got {val}).")
    return val


def _parse_bool(params: dict[str, Any], key: str, default: bool) -> bool:
    if key not in params or params[key] is None:
        return default
    val = params[key]
    if not isinstance(val, bool):
        raise ValueError(f"Parameter '{key}' must be a boolean.")
    return val


def _parse_sources(params: dict[str, Any]) -> list[str] | None:
    if "sources" not in params or params["sources"] is None:
        return None
    raw = params["sources"]
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"Parameter 'sources' must be a non-empty list from {list(ALL_SOURCES)}.")
    cleaned: list[str] = []
    for item in raw:
        if not isinstance(item, str) or item not in ALL_SOURCES:
            raise ValueError(f"Invalid source '{item}'. Allowed sources: {list(ALL_SOURCES)}.")
        if item not in cleaned:
            cleaned.append(item)
    return cleaned


def _ingest_args(params: dict[str, Any]) -> tuple[list[str], str]:
    max_per_source: int | None = None
    if "max_per_source" in params and params["max_per_source"] is not None:
        max_per_source = _parse_int(params, "max_per_source", 10, 1, 50)
    sources = _parse_sources(params)

    cli_args = ["ingest"]
    if sources is not None:
        cli_args.extend(["--sources", ",".join(sources)])
    if max_per_source is not None:
        cli_args.extend(["--max-per-source", str(max_per_source)])
    return cli_args, "uv run radar " + " ".join(cli_args)


def build_job_spec(action: str, params: dict[str, Any], db: RadarDB) -> JobSpec:
    if not isinstance(params, dict):
        raise ValueError("Job 'params' must be a JSON object.")

    if action == "ingest":
        _require_no_unknown_params(params, {"max_per_source", "sources"}, action)
        cli_args, display = _ingest_args(params)
        return JobSpec(
            action=action,
            label="Ingest Research Sources",
            command_display=display,
            steps=[(display, cli_args)],
        )

    if action == "match":
        _require_no_unknown_params(params, set(), action)
        return JobSpec(
            action=action,
            label="Run Primitive Match",
            command_display="uv run radar match",
            steps=[("uv run radar match", ["match"])],
        )

    if action == "ingest_and_match":
        _require_no_unknown_params(params, {"max_per_source", "sources"}, action)
        ing_args, ing_display = _ingest_args(params)
        return JobSpec(
            action=action,
            label="Ingest & Match",
            command_display=f"{ing_display} && uv run radar match",
            steps=[
                (ing_display, ing_args),
                ("uv run radar match", ["match"]),
            ],
        )

    if action == "jury":
        _require_no_unknown_params(params, {"limit", "track", "bridges_only"}, action)
        limit = _parse_int(params, "limit", default=6, min_val=1, max_val=30)
        track = params.get("track", "all")
        if track is None:
            track = "all"
        if not isinstance(track, str) or track not in VALID_TRACKS:
            raise ValueError(f"Parameter 'track' must be one of {list(VALID_TRACKS)}.")
        bridges_only = _parse_bool(params, "bridges_only", default=False)

        cli_args = ["jury", "--limit", str(limit), "--track", track]
        if bridges_only:
            cli_args.append("--bridges-only")
        display = "uv run radar " + " ".join(cli_args)
        return JobSpec(
            action=action,
            label=f"Run Blind Jury (limit {limit})",
            command_display=display,
            steps=[(display, cli_args)],
        )

    if action == "strategy":
        _require_no_unknown_params(params, {"days"}, action)
        days = _parse_int(params, "days", default=14, min_val=1, max_val=90)
        cli_args = ["strategy", "--days", str(days)]
        display = "uv run radar " + " ".join(cli_args)
        return JobSpec(
            action=action,
            label=f"Generate Blind Strategy Briefs ({days}d)",
            command_display=display,
            steps=[(display, cli_args)],
        )

    if action == "council_item":
        _require_no_unknown_params(params, {"item_id", "chairmen"}, action)
        item_id = params.get("item_id")
        if not isinstance(item_id, str) or not item_id.strip():
            raise ValueError("Parameter 'item_id' must be a non-empty string.")
        item_id = item_id.strip()
        if db.get_item(item_id) is None:
            raise ValueError(f"Item not found in database: {item_id}")
        chairmen = _parse_int(params, "chairmen", default=2, min_val=1, max_val=3)
        cli_args = ["council", "--item", item_id, "--chairmen", str(chairmen)]
        display = "uv run radar " + " ".join(cli_args)
        return JobSpec(
            action=action,
            label=f"3-Stage Council ({item_id})",
            command_display=display,
            steps=[(display, cli_args)],
        )

    if action == "council_top":
        _require_no_unknown_params(params, {"top_disagreed", "chairmen"}, action)
        top_disagreed = _parse_int(params, "top_disagreed", default=1, min_val=1, max_val=5)
        chairmen = _parse_int(params, "chairmen", default=2, min_val=1, max_val=3)
        cli_args = ["council", "--top-disagreed", str(top_disagreed), "--chairmen", str(chairmen)]
        display = "uv run radar " + " ".join(cli_args)
        return JobSpec(
            action=action,
            label=f"Paper Council (Top {top_disagreed}, {chairmen} Chairmen)",
            command_display=display,
            steps=[(display, cli_args)],
        )

    if action == "council_strategy":
        _require_no_unknown_params(params, {"chairmen"}, action)
        chairmen = _parse_int(params, "chairmen", default=2, min_val=1, max_val=3)
        cli_args = ["council-strategy", "--chairmen", str(chairmen)]
        display = "uv run radar " + " ".join(cli_args)
        return JobSpec(
            action=action,
            label=f"Strategy Council ({chairmen} Chairmen)",
            command_display=display,
            steps=[(display, cli_args)],
        )

    if action == "export_cursor_batch":
        _require_no_unknown_params(params, {"limit"}, action)
        limit = _parse_int(params, "limit", default=15, min_val=1, max_val=50)
        cli_args = ["export-cursor-batch", "--limit", str(limit)]
        display = "uv run radar " + " ".join(cli_args)
        return JobSpec(
            action=action,
            label=f"Export Cursor Batch (limit {limit})",
            command_display=display,
            steps=[(display, cli_args)],
        )

    if action == "check_models":
        _require_no_unknown_params(params, set(), action)
        return JobSpec(
            action=action,
            label="Check Juror Models",
            command_display="uv run radar check-models",
            steps=[("uv run radar check-models", ["check-models"])],
        )

    if action == "daily":
        _require_no_unknown_params(
            params,
            {
                "max_per_source",
                "jury_limit",
                "bridge_jury_limit",
                "council_top",
                "strategy_days",
                "skip_strategy",
            },
            action,
        )
        max_per_source = _parse_int(params, "max_per_source", default=30, min_val=1, max_val=50)
        jury_limit = _parse_int(params, "jury_limit", default=8, min_val=0, max_val=30)
        bridge_jury_limit = _parse_int(params, "bridge_jury_limit", default=6, min_val=0, max_val=30)
        council_top = _parse_int(params, "council_top", default=2, min_val=0, max_val=5)
        strategy_days = _parse_int(params, "strategy_days", default=14, min_val=1, max_val=90)
        skip_strategy = _parse_bool(params, "skip_strategy", default=False)

        cli_args = [
            "daily",
            "--max-per-source",
            str(max_per_source),
            "--jury-limit",
            str(jury_limit),
            "--bridge-jury-limit",
            str(bridge_jury_limit),
            "--council-top",
            str(council_top),
            "--strategy-days",
            str(strategy_days),
        ]
        if skip_strategy:
            cli_args.append("--skip-strategy")
        display = "uv run radar " + " ".join(cli_args)
        return JobSpec(
            action=action,
            label="Run Daily Morning Briefing",
            command_display=display,
            steps=[(display, cli_args)],
        )

    raise ValueError(f"Unsupported action: '{action}'")


class JobManager:
    def __init__(
        self,
        project_root: Path,
        db: RadarDB,
        *,
        max_concurrent_jobs: int = MAX_CONCURRENT_JOBS,
    ) -> None:
        self.project_root = project_root
        self.db = db
        self.max_concurrent_jobs = max_concurrent_jobs
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}
        self._seq = 0

    def start(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        spec = build_job_spec(action, params or {}, self.db)
        with self._lock:
            running = sum(1 for j in self._jobs.values() if j.status == "running")
            if running >= self.max_concurrent_jobs:
                raise ConcurrencyLimitError(
                    f"Maximum concurrent jobs ({self.max_concurrent_jobs}) already running. "
                    f"Wait for an active job to finish or cancel one first."
                )
            self._seq += 1
            job = JobRecord(
                id=f"job_{uuid.uuid4().hex[:10]}",
                seq=self._seq,
                action=spec.action,
                label=spec.label,
                command_display=spec.command_display,
                status="running",
                started_at=utc_now_iso(),
            )
            self._jobs[job.id] = job
            self._prune_locked()
            summary = job.to_summary()

        worker = threading.Thread(
            target=self._run_job,
            args=(job, spec),
            name=f"radar-{job.id}",
            daemon=True,
        )
        worker.start()
        return summary

    def list_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            ordered = sorted(self._jobs.values(), key=lambda j: j.seq, reverse=True)
            return [j.to_summary() for j in ordered[:limit]]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return job.to_detail() if job is not None else None

    def cancel(self, job_id: str) -> tuple[str, dict[str, Any] | None]:
        """Cancel a running job. Returns (outcome, job_detail) where outcome is 'ok' | 'not_found' | 'not_running'."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return "not_found", None
            if job.status != "running":
                return "not_running", job.to_detail()
            job.cancel_requested = True
            proc = job._proc

        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2.0)

        with self._lock:
            if job.status == "running":
                job.status = "cancelled"
                job.finished_at = utc_now_iso()
                if proc is not None and proc.returncode is not None:
                    job.exit_code = proc.returncode
                self._append_output_locked(job, "\n[Job cancelled by user]\n")
            return "ok", job.to_detail()

    def _prune_locked(self) -> None:
        if len(self._jobs) <= MAX_RETAINED_JOBS:
            return
        finished = sorted(
            (j for j in self._jobs.values() if j.status != "running"),
            key=lambda j: j.seq,
        )
        while len(self._jobs) > MAX_RETAINED_JOBS and finished:
            oldest = finished.pop(0)
            self._jobs.pop(oldest.id, None)

    def _append_output_locked(self, job: JobRecord, chunk: str) -> None:
        combined = job.output + chunk
        if len(combined) > MAX_OUTPUT_CHARS:
            combined = combined[-MAX_OUTPUT_CHARS:]
        job.output = combined

    def _build_env(self) -> dict[str, str]:
        env = os.environ.copy()
        env["RADAR_PROJECT_ROOT"] = str(self.project_root)
        env["RADAR_DB_PATH"] = str(self.db.db_path)
        env["PYTHONUNBUFFERED"] = "1"
        return env

    def _spawn_step(self, cli_args: list[str]) -> subprocess.Popen[str]:
        cmd = [sys.executable, "-m", "robotics_radar.cli", *cli_args]
        return subprocess.Popen(
            cmd,
            cwd=str(self.project_root),
            env=self._build_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

    def _run_job(self, job: JobRecord, spec: JobSpec) -> None:
        last_exit: int | None = None
        multi = len(spec.steps) > 1
        try:
            for idx, (step_display, cli_args) in enumerate(spec.steps, start=1):
                with self._lock:
                    if job.cancel_requested:
                        return
                    if multi:
                        prefix = "\n" if idx > 1 else ""
                        self._append_output_locked(
                            job, f"{prefix}==> Step {idx}/{len(spec.steps)}: {step_display}\n"
                        )

                proc = self._spawn_step(cli_args)
                cancel_now = False
                with self._lock:
                    if job.cancel_requested:
                        cancel_now = True
                    else:
                        job._proc = proc
                if cancel_now:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2.0)
                    return

                if proc.stdout is not None:
                    for line in proc.stdout:
                        with self._lock:
                            self._append_output_locked(job, line)
                    proc.stdout.close()

                last_exit = proc.wait()
                with self._lock:
                    job._proc = None
                    if job.cancel_requested:
                        return

                if last_exit != 0:
                    break

            with self._lock:
                if job.cancel_requested or job.status == "cancelled":
                    if job.finished_at is None:
                        job.finished_at = utc_now_iso()
                    job.exit_code = last_exit
                    return
                job.exit_code = last_exit if last_exit is not None else 1
                job.status = "completed" if job.exit_code == 0 else "failed"
                job.finished_at = utc_now_iso()
        except Exception as exc:
            with self._lock:
                job._proc = None
                if not job.cancel_requested and job.status != "cancelled":
                    self._append_output_locked(job, f"\n[Job runner error: {type(exc).__name__}: {exc}]\n")
                    job.status = "failed"
                    job.exit_code = -1
                    job.finished_at = utc_now_iso()
