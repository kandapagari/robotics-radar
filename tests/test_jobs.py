from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from robotics_radar.config import load_config
from robotics_radar.db import RadarDB
from robotics_radar.ingest.arxiv import parse_arxiv_atom
from robotics_radar.jobs import build_job_spec
from robotics_radar.web import create_app


SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2612.22222v1</id>
    <published>2026-12-13T18:00:00Z</published>
    <title>Differentiable Complementarity Contact Dynamics for Dexterous Manipulation</title>
    <summary>We propose a nonsmooth complementarity problem solver for tactile dexterous manipulation.</summary>
    <author><name>Grace Hopper</name></author>
    <category term="physics.comp-ph"/>
  </entry>
</feed>
"""


def _poll_until_done(client: TestClient, job_id: str, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/jobs/{job_id}")
        assert resp.status_code == 200
        job = resp.json()
        if job["status"] != "running":
            return job
        time.sleep(0.1)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s")


def _setup_app(tmp_path: Path, monkeypatch) -> tuple[TestClient, RadarDB, object]:
    project_root = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "jobs_test.db"
    monkeypatch.setenv("RADAR_DB_PATH", str(db_path))

    cfg = load_config(project_root)
    db = RadarDB(cfg.db_path)
    db.init_schema()
    for item in parse_arxiv_atom(SAMPLE_XML, track="cross_domain"):
        db.upsert_item(item)

    app = create_app(project_root)
    return TestClient(app), db, app


def test_invalid_action_and_params_rejected(tmp_path: Path, monkeypatch):
    client, db, _ = _setup_app(tmp_path, monkeypatch)

    # Unknown / unsafe actions
    for bad_action in ["shell", "rm -rf /", "ingest && echo hi", ""]:
        r = client.post("/api/jobs", json={"action": bad_action})
        assert r.status_code == 400

    # Invalid params across allowlisted actions
    bad_payloads = [
        {"action": "match", "params": {"extra": 1}},
        {"action": "ingest", "params": {"max_per_source": 0}},
        {"action": "ingest", "params": {"max_per_source": 51}},
        {"action": "ingest", "params": {"max_per_source": True}},
        {"action": "ingest", "params": {"sources": []}},
        {"action": "ingest", "params": {"sources": ["not_a_source"]}},
        {"action": "jury", "params": {"limit": 31}},
        {"action": "jury", "params": {"track": "invalid"}},
        {"action": "jury", "params": {"bridges_only": "yes"}},
        {"action": "strategy", "params": {"days": 91}},
        {"action": "council_item", "params": {"item_id": "arxiv:does-not-exist"}},
        {"action": "council_top", "params": {"top_disagreed": 6}},
        {"action": "council_strategy", "params": {"chairmen": 4}},
        {"action": "export_cursor_batch", "params": {"limit": 0}},
        {"action": "check_models", "params": {"foo": "bar"}},
        {"action": "daily", "params": {"unknown": 1}},
        {"action": "daily", "params": {"max_per_source": 0}},
        {"action": "daily", "params": {"max_per_source": 51}},
        {"action": "daily", "params": {"jury_limit": -1}},
        {"action": "daily", "params": {"bridge_jury_limit": 31}},
        {"action": "daily", "params": {"council_top": 6}},
        {"action": "daily", "params": {"strategy_days": 0}},
        {"action": "daily", "params": {"skip_strategy": "yes"}},
    ]
    for payload in bad_payloads:
        r = client.post("/api/jobs", json=payload)
        assert r.status_code == 400, f"Expected 400 for {payload}, got {r.status_code}"

    # Verify valid spec construction for council_item against existing DB item
    spec = build_job_spec("council_item", {"item_id": "arxiv:2612.22222", "chairmen": 2}, db)
    assert spec.steps == [
        ("uv run radar council --item arxiv:2612.22222 --chairmen 2", ["council", "--item", "arxiv:2612.22222", "--chairmen", "2"])
    ]

    # Verify valid spec construction for daily job action (defaults and custom flags)
    daily_default = build_job_spec("daily", {}, db)
    assert daily_default.action == "daily"
    assert daily_default.steps == [
        (
            "uv run radar daily --max-per-source 30 --jury-limit 8 --bridge-jury-limit 6 --council-top 2 --strategy-days 14",
            [
                "daily",
                "--max-per-source",
                "30",
                "--jury-limit",
                "8",
                "--bridge-jury-limit",
                "6",
                "--council-top",
                "2",
                "--strategy-days",
                "14",
            ],
        )
    ]

    daily_custom = build_job_spec(
        "daily",
        {
            "max_per_source": 35,
            "jury_limit": 0,
            "bridge_jury_limit": 4,
            "council_top": 1,
            "strategy_days": 7,
            "skip_strategy": True,
        },
        db,
    )
    assert daily_custom.steps[0][1][-1] == "--skip-strategy"
    assert "--max-per-source" in daily_custom.steps[0][1]


def test_match_and_export_jobs_listing_and_detail(tmp_path: Path, monkeypatch):
    client, _, _ = _setup_app(tmp_path, monkeypatch)

    # 1. Run deterministic match job
    r_match = client.post("/api/jobs", json={"action": "match"})
    assert r_match.status_code == 202
    match_job_id = r_match.json()["id"]
    match_done = _poll_until_done(client, match_job_id)
    assert match_done["status"] == "completed"
    assert match_done["exit_code"] == 0
    assert match_done["finished_at"] is not None
    parsed_match = json.loads(match_done["output"])
    assert parsed_match["items_scanned"] == 1
    assert parsed_match["total_matches"] >= 1

    # 2. Run export_cursor_batch job
    r_exp = client.post("/api/jobs", json={"action": "export_cursor_batch", "params": {"limit": 5}})
    assert r_exp.status_code == 202
    exp_job_id = r_exp.json()["id"]
    exp_done = _poll_until_done(client, exp_job_id)
    assert exp_done["status"] == "completed"
    assert exp_done["exit_code"] == 0
    parsed_exp = json.loads(exp_done["output"])
    assert parsed_exp["item_count"] == 1

    # 3. Listing returns newest first
    r_list = client.get("/api/jobs")
    assert r_list.status_code == 200
    jobs = r_list.json()["jobs"]
    assert len(jobs) == 2
    assert jobs[0]["id"] == exp_job_id
    assert jobs[1]["id"] == match_job_id

    # 4. Detail 404 on unknown ID & 409 when cancelling finished job
    assert client.get("/api/jobs/job_nonexistent").status_code == 404
    assert client.post("/api/jobs/job_nonexistent/cancel").status_code == 404
    assert client.post(f"/api/jobs/{match_job_id}/cancel").status_code == 409


def test_job_cancellation(tmp_path: Path, monkeypatch):
    client, _, app = _setup_app(tmp_path, monkeypatch)

    # Spawn a harmless sleeping Python subprocess to test clean SIGTERM cancellation deterministically
    def fake_spawn_step(cli_args: list[str]) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [sys.executable, "-c", "import time; print('job-started', flush=True); time.sleep(30)"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

    monkeypatch.setattr(app.state.job_manager, "_spawn_step", fake_spawn_step)

    r_start = client.post("/api/jobs", json={"action": "match"})
    assert r_start.status_code == 202
    job_id = r_start.json()["id"]

    # Wait briefly until subprocess produces first line
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        detail = client.get(f"/api/jobs/{job_id}").json()
        if "job-started" in detail["output"]:
            break
        time.sleep(0.05)

    r_cancel = client.post(f"/api/jobs/{job_id}/cancel")
    assert r_cancel.status_code == 200
    cancelled = r_cancel.json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["finished_at"] is not None
    assert "cancelled" in cancelled["output"].lower()

    # Confirm final state stays cancelled after worker thread exits
    time.sleep(0.1)
    after = client.get(f"/api/jobs/{job_id}").json()
    assert after["status"] == "cancelled"


def test_run_daily_pipeline_orchestration_and_explicit_errors(tmp_path: Path, monkeypatch):
    from robotics_radar import cli as cli_mod

    project_root = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "daily_test.db"
    monkeypatch.setenv("RADAR_DB_PATH", str(db_path))

    cfg = load_config(project_root)
    db = RadarDB(cfg.db_path)
    db.init_schema()
    for item in parse_arxiv_atom(SAMPLE_XML, track="cross_domain"):
        db.upsert_item(item)

    # Mock external network/LLM calls so test runs deterministically offline
    def fake_ingest(c, d, sources=None, max_per_source=None):
        return [
            {"source": "arxiv", "status": "ok", "fetched": 1, "inserted": 0, "error": None},
            {"source": "hf", "status": "error", "fetched": 0, "inserted": 0, "error": "TimeoutError: boom"},
        ]

    async def fake_jury(c, d, items):
        return {"items_evaluated": len(items), "verdicts_saved": len(items), "unverified_quotes": 0, "errors": []}

    monkeypatch.setattr(cli_mod, "run_ingestion", fake_ingest)
    monkeypatch.setattr(cli_mod, "evaluate_items_with_jury", fake_jury)

    digest = cli_mod.run_daily_pipeline(
        cfg,
        db,
        max_per_source=10,
        jury_limit=2,
        bridge_jury_limit=2,
        council_top=1,
        strategy_days=14,
        skip_strategy=True,
    )

    assert digest["ingest"]["total_fetched"] == 1
    assert digest["match"]["items_scanned"] == 1
    assert digest["match"]["cross_domain_bridge_items"] == 1
    assert digest["jury_general"]["verdicts_saved"] == 1
    assert digest["jury_bridges"]["verdicts_saved"] == 1
    assert digest["council"]["status"] == "skipped"
    assert digest["strategy"]["status"] == "skipped"
    # Explicit ingest error must be surfaced in digest["errors"] (never swallowed)
    assert any(e["step"] == "ingest:hf" and "TimeoutError" in e["error"] for e in digest["errors"])


def test_job_concurrency_limit_returns_409(tmp_path: Path, monkeypatch):
    client, _, app = _setup_app(tmp_path, monkeypatch)

    def fake_spawn_step(cli_args: list[str]) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [sys.executable, "-c", "import time; print('sleeping', flush=True); time.sleep(30)"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

    monkeypatch.setattr(app.state.job_manager, "_spawn_step", fake_spawn_step)

    r1 = client.post("/api/jobs", json={"action": "match"})
    r2 = client.post("/api/jobs", json={"action": "match"})
    assert r1.status_code == 202
    assert r2.status_code == 202

    # 3rd concurrent job must fail explicitly with 409
    r3 = client.post("/api/jobs", json={"action": "match"})
    assert r3.status_code == 409

    # Cleanup running fake jobs
    client.post(f"/api/jobs/{r1.json()['id']}/cancel")
    client.post(f"/api/jobs/{r2.json()['id']}/cancel")


def test_same_origin_lan_and_cross_origin_middleware(tmp_path: Path, monkeypatch):
    client, _, _ = _setup_app(tmp_path, monkeypatch)

    # Same-origin LAN POST is allowed
    r_same = client.post(
        "/api/jobs",
        json={"action": "match"},
        headers={
            "Host": "192.168.1.50:8765",
            "Origin": "http://192.168.1.50:8765",
        },
    )
    assert r_same.status_code == 202
    _poll_until_done(client, r_same.json()["id"])

    # Cross-origin POST is rejected with 403
    r_cross = client.post(
        "/api/jobs",
        json={"action": "match"},
        headers={
            "Host": "192.168.1.50:8765",
            "Origin": "https://evil.example",
        },
    )
    assert r_cross.status_code == 403

    # Explicitly allowlisted origin via RADAR_ALLOWED_ORIGINS is permitted
    monkeypatch.setenv("RADAR_ALLOWED_ORIGINS", "http://radar.lan:8765, https://proxy.internal")
    r_env = client.post(
        "/api/jobs",
        json={"action": "match"},
        headers={
            "Host": "192.168.1.50:8765",
            "Origin": "http://radar.lan:8765",
        },
    )
    assert r_env.status_code == 202
    _poll_until_done(client, r_env.json()["id"])

    # Non-allowlisted cross-origin still rejected
    r_cross2 = client.post(
        "/api/jobs",
        json={"action": "match"},
        headers={
            "Host": "192.168.1.50:8765",
            "Origin": "https://evil.example",
        },
    )
    assert r_cross2.status_code == 403

