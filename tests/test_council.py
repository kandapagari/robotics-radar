from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from robotics_radar.config import load_config
from robotics_radar.council import (
    aggregate_peer_rankings,
    anonymize_candidates,
    sanitize_calibrated_scores,
)
from robotics_radar.db import RadarDB
from robotics_radar.web import create_app


def test_anonymize_and_aggregate_peer_rankings():
    candidates = [
        {"juror_id": "m1", "juror_name": "Kimi", "model_family": "moonshot-kimi"},
        {"juror_id": "m2", "juror_name": "Qwen", "model_family": "alibaba-qwen"},
        {"juror_id": "m3", "juror_name": "Inkling", "model_family": "inkling"},
    ]
    labeled, label_map = anonymize_candidates(
        candidates, id_key="juror_id", name_key="juror_name", family_key="model_family", seed=42
    )
    assert [lbl for lbl, _ in labeled] == ["Response A", "Response B", "Response C"]
    assert len(label_map) == 3

    # Reviewer 1 & 2 rank Response B first, Reviewer 3 ranks Response B second
    peer_reviews = [
        {"ranking": ["Response B", "Response A", "Response C"]},
        {"ranking": ["Response B", "Response C", "Response A"]},
        {"ranking": ["Response A", "Response B", "Response C"]},
    ]
    board = aggregate_peer_rankings(label_map, peer_reviews)
    assert board[0]["label"] == "Response B"
    assert board[0]["position"] == 1
    assert board[0]["avg_rank"] == 1.33
    assert board[0]["borda_points"] == 8
    assert board[-1]["label"] == "Response C"


def test_council_persistence_leaderboard_and_api(tmp_path: Path, monkeypatch):
    project_root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("RADAR_DB_PATH", str(tmp_path / "council_test.db"))

    cfg = load_config(project_root)
    db = RadarDB(cfg.db_path)
    db.init_schema()

    label_map = {
        "Response A": {"juror_id": "juror_kimi_k3", "juror_name": "Kimi K3.1 Pro", "model_family": "moonshot-kimi"},
        "Response B": {"juror_id": "juror_qwen4_35b", "juror_name": "Qwen4 35B", "model_family": "alibaba-qwen"},
    }
    peer_reviews = [
        {
            "reviewer_juror_id": "juror_kimi_k3",
            "reviewer_name": "Kimi K3.1 Pro",
            "reviewer_family": "moonshot-kimi",
            "ranking": ["Response B", "Response A"],
            "reviews": {"Response A": {"strengths": "Clear", "blind_spots_or_errors": "Missed sim-to-real"}},
            "rationale": "Response B was more skeptical.",
            "self_ranked_first": False,
            "raw_response": "{}",
        },
        {
            "reviewer_juror_id": "juror_qwen4_35b",
            "reviewer_name": "Qwen4 35B",
            "reviewer_family": "alibaba-qwen",
            "ranking": ["Response B", "Response A"],
            "reviews": {"Response B": {"strengths": "Grounded", "blind_spots_or_errors": "Brief"}},
            "rationale": "Response B cited exact numbers.",
            "self_ranked_first": True,
            "raw_response": "{}",
        },
    ]
    peer_ranking = aggregate_peer_rankings(label_map, peer_reviews)
    db.save_council_session(
        session_id="council_strategy_test",
        target_type="strategy",
        target_id="2026-W51",
        title="Test Strategy Council",
        label_map=label_map,
        peer_ranking=peer_ranking,
        peer_reviews=peer_reviews,
        syntheses=[
            {
                "chairman_juror_id": "juror_qwen4_35b",
                "chairman_name": "Qwen4 35B",
                "chairman_family": "alibaba-qwen",
                "synthesis": {"council_thesis": "Focus on tactile + sim-to-real.", "adjudicated_bets": []},
                "verification_rate": 1.0,
                "unverified_count": 0,
                "raw_response": "{}",
            }
        ],
    )

    client = TestClient(create_app(project_root))
    resp = client.get("/api/council")
    assert resp.status_code == 200
    payload = resp.json()
    assert len(payload["sessions"]) == 1
    assert payload["leaderboard"][0]["juror_id"] == "juror_qwen4_35b"
    assert payload["leaderboard"][0]["avg_peer_rank"] == 1.0
    assert payload["leaderboard"][0]["self_preference_rate"] == 1.0
    assert payload["leaderboard"][1]["self_preference_rate"] == 0.0


def test_sanitize_calibrated_scores_clamps_and_rejects_xss():
    cleaned = sanitize_calibrated_scores(
        {
            "robotics_relevance": 14.5,
            "transfer_potential": -3.2,
            "novelty": "7.25",
            "actionability": 8,
            "ignored_extra": "<script>alert(1)</script>",
        }
    )
    assert cleaned == {
        "robotics_relevance": 10.0,
        "transfer_potential": 0.0,
        "novelty": 7.25,
        "actionability": 8.0,
    }
    assert sanitize_calibrated_scores(None) == {}

    with pytest.raises(ValueError):
        sanitize_calibrated_scores({"robotics_relevance": "<img src=x onerror=alert(1)>"})

    with pytest.raises(ValueError):
        sanitize_calibrated_scores(["not", "a", "dict"])
