from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from robotics_radar.config import load_config, resolve_config_path
from robotics_radar.db import RadarDB
from robotics_radar.ingest.x_signals import import_x_signals
from robotics_radar.jobs import ConcurrencyLimitError, JobManager
from robotics_radar.matching import match_items_to_bottlenecks

MAX_PROFILE_BYTES = 64 * 1024
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _validate_http_url(raw: str, field_name: str) -> str:
    cleaned = raw.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid '{field_name}': must be an http:// or https:// URL.")
    return cleaned


def _is_allowed_origin(origin: str, host: str | None) -> bool:
    cleaned = origin.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if parsed.hostname in _LOOPBACK_HOSTS:
        return True
    if host and parsed.netloc.lower() == host.strip().lower():
        return True
    allowed_env = os.environ.get("RADAR_ALLOWED_ORIGINS", "")
    if allowed_env:
        allowed_origins = {
            entry.strip().rstrip("/").lower()
            for entry in allowed_env.split(",")
            if entry.strip()
        }
        if cleaned.lower() in allowed_origins:
            return True
    return False


class JobStartIn(BaseModel):
    action: str
    params: dict[str, Any] = Field(default_factory=dict)


class XSignalIn(BaseModel):
    url: str
    author: str
    text: str
    title: str | None = None
    track: str | None = None
    code_url: str | None = None


class ProfileUpdateIn(BaseModel):
    yaml_text: str


def create_app(project_root: Path | None = None) -> FastAPI:
    cfg = load_config(project_root)
    db = RadarDB(cfg.db_path)
    db.init_schema()
    job_manager = JobManager(cfg.root, db)

    app = FastAPI(title="Robotics Radar", version="0.1.0")
    app.state.job_manager = job_manager
    web_dir = cfg.root / "web"

    @app.middleware("http")
    async def enforce_same_origin(request: Request, call_next: Any) -> Any:
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("origin")
            if origin is not None and not _is_allowed_origin(origin, request.headers.get("host")):
                return JSONResponse(
                    status_code=403,
                    content={"detail": f"Cross-origin mutation rejected for Origin: {origin}"},
                )
        return await call_next(request)

    @app.get("/api/stats")
    def api_stats() -> dict[str, Any]:
        return {
            "stats": db.get_stats(),
            "bottlenecks": [
                {
                    "id": b.id,
                    "name": b.name,
                    "category": b.category,
                    "description": b.description,
                    "why_it_matters": b.why_it_matters,
                    "primitives_count": len(b.cross_domain_primitives),
                }
                for b in cfg.bottlenecks
            ],
            "jurors": [
                {
                    "id": j.id,
                    "display_name": j.display_name,
                    "family": j.family,
                    "model": j.model,
                    "enabled": j.enabled,
                }
                for j in cfg.jurors
            ],
        }

    @app.get("/api/items")
    def api_items(
        q: str | None = Query(default=None),
        track: str | None = Query(default=None),
        source: str | None = Query(default=None),
        bottleneck_id: str | None = Query(default=None),
        only_bridges: bool = Query(default=False),
        only_evaluated: bool = Query(default=False),
        sort_by: str = Query(default="score"),
        limit: int = Query(default=80, ge=1, le=300),
    ) -> dict[str, Any]:
        items = db.query_radar_items(
            q=q,
            track=track,
            source=source,
            bottleneck_id=bottleneck_id,
            only_bridges=only_bridges,
            only_evaluated=only_evaluated,
            sort_by=sort_by,
            limit=limit,
        )
        return {"items": items}

    @app.get("/api/items/{item_id:path}")
    def api_item_detail(item_id: str) -> dict[str, Any]:
        item = db.get_item_enriched(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail=f"Item not found: {item_id}")
        verdicts = db.get_verdicts_for_item(item_id)
        return {
            "item": item,
            "verdicts": verdicts,
        }

    @app.get("/api/disagreements")
    def api_disagreements(limit: int = Query(default=40, ge=1, le=150)) -> dict[str, Any]:
        items = db.query_radar_items(only_evaluated=True, sort_by="disagreement", limit=limit)
        enriched = []
        for it in items:
            it["verdicts"] = db.get_verdicts_for_item(it["id"])
            enriched.append(it)
        return {"items": enriched}

    @app.get("/api/bridges")
    def api_bridges() -> dict[str, Any]:
        all_bridges = db.query_radar_items(only_bridges=True, sort_by="match", limit=150)
        by_bn: dict[str, list[dict[str, Any]]] = {b.id: [] for b in cfg.bottlenecks}
        for it in all_bridges:
            for m in it["bottleneck_matches"]:
                if m["is_cross_domain_bridge"] and m["bottleneck_id"] in by_bn:
                    by_bn[m["bottleneck_id"]].append(
                        {
                            "item": it,
                            "score": m["score"],
                            "matched_primitives": m["matched_primitives"],
                        }
                    )
        return {
            "bottlenecks": [
                {
                    "id": b.id,
                    "name": b.name,
                    "category": b.category,
                    "description": b.description,
                    "why_it_matters": b.why_it_matters,
                    "bridges": sorted(by_bn[b.id], key=lambda x: x["score"], reverse=True)[:12],
                }
                for b in cfg.bottlenecks
            ]
        }

    @app.get("/api/trends")
    def api_trends() -> dict[str, Any]:
        return {
            "trends": db.get_trends(),
            "recall_audit": db.get_recall_audit(limit=35),
        }

    @app.get("/api/strategy")
    def api_strategy() -> dict[str, Any]:
        profile_path = resolve_config_path(cfg.root, "resource_profile.yaml")
        return {
            "profile_yaml": profile_path.read_text(encoding="utf-8"),
            "briefs": db.get_strategic_briefs(limit=20),
        }

    @app.get("/api/council")
    def api_council(limit: int = Query(default=25, ge=1, le=100)) -> dict[str, Any]:
        sessions = db.get_council_sessions(limit=limit)
        # Attach Stage 1 verdicts for item council sessions so UI can render full 3-stage tabs
        for s in sessions:
            if s["target_type"] == "item":
                s["stage1_verdicts"] = db.get_verdicts_for_item(s["target_id"])
            else:
                s["stage1_verdicts"] = []
        return {
            "leaderboard": db.get_council_leaderboard(),
            "sessions": sessions,
        }

    @app.post("/api/strategy/profile")
    def api_update_profile(body: ProfileUpdateIn) -> dict[str, Any]:
        if len(body.yaml_text.encode("utf-8")) > MAX_PROFILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Resource profile exceeds maximum size of {MAX_PROFILE_BYTES} bytes (64 KB).",
            )
        try:
            parsed = yaml.safe_load(body.yaml_text)
        except yaml.YAMLError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid YAML: {exc}") from exc
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=400, detail="Resource profile must be a YAML mapping.")
        profile_path = resolve_config_path(cfg.root, "resource_profile.yaml")
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(profile_path.parent),
                prefix=".resource_profile.",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp.write(body.yaml_text)
                tmp_path = tmp.name
            os.replace(tmp_path, profile_path)
            tmp_path = None
        finally:
            if tmp_path is not None and os.path.exists(tmp_path):
                os.unlink(tmp_path)
        return {"status": "saved"}

    @app.post("/api/x-signals")
    def api_add_x_signal(signal: XSignalIn) -> dict[str, Any]:
        payload = signal.model_dump()
        try:
            payload["url"] = _validate_http_url(payload["url"], "url")
            raw_code_url = payload.get("code_url")
            if raw_code_url is not None and raw_code_url.strip():
                payload["code_url"] = _validate_http_url(raw_code_url, "code_url")
            else:
                payload["code_url"] = None
            total, inserted = import_x_signals(db, [payload])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        items = db.get_all_items()
        db.replace_bottleneck_matches(match_items_to_bottlenecks(items, cfg.bottlenecks))
        return {"received": total, "inserted": inserted}

    @app.post("/api/jobs", status_code=202)
    def api_start_job(body: JobStartIn) -> dict[str, Any]:
        try:
            return job_manager.start(body.action, body.params)
        except ConcurrencyLimitError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/jobs")
    def api_list_jobs() -> dict[str, Any]:
        return {"jobs": job_manager.list_jobs(limit=20)}

    @app.get("/api/jobs/{job_id}")
    def api_get_job(job_id: str) -> dict[str, Any]:
        job = job_manager.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
        return job

    @app.post("/api/jobs/{job_id}/cancel")
    def api_cancel_job(job_id: str) -> dict[str, Any]:
        outcome, job = job_manager.cancel(job_id)
        if outcome == "not_found":
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
        if outcome == "not_running":
            raise HTTPException(
                status_code=409,
                detail=f"Job '{job_id}' is not running (status: {job['status'] if job else 'unknown'}).",
            )
        assert job is not None
        return job

    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(web_dir / "index.html")

    return app


app = create_app()
