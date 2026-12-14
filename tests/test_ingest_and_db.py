import json
from pathlib import Path

from fastapi.testclient import TestClient

from robotics_radar.config import load_config
from robotics_radar.db import RadarDB
from robotics_radar.ingest.arxiv import parse_arxiv_atom
from robotics_radar.ingest.github_labs import parse_rss_or_atom
from robotics_radar.ingest.hf_papers import parse_hf_daily_payload
from robotics_radar.ingest.x_signals import import_x_signals
from robotics_radar.jury import export_cursor_batch, import_verdicts_file
from robotics_radar.matching import match_items_to_bottlenecks
from robotics_radar.web import create_app


SAMPLE_ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2612.11111v1</id>
    <published>2026-12-13T18:00:00Z</published>
    <title>Fast Differentiable Complementarity Physics for Cloth and Contact</title>
    <summary>We introduce a differentiable physics engine using a nonsmooth complementarity problem solver. Code at https://github.com/example/diff-contact.</summary>
    <author><name>Ada Lovelace</name></author>
    <category term="physics.comp-ph"/>
  </entry>
</feed>
"""

SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>Lab Blog</title>
  <item>
    <title>Scaling Dexterous Hand Control</title>
    <link>https://lab.example/dexterous</link>
    <description>New tactile manipulation benchmark and sim-to-real results.</description>
    <pubDate>Sun, 13 Dec 2026 10:00:00 GMT</pubDate>
  </item>
</channel></rss>
"""


def test_parsers_and_end_to_end_pipeline(tmp_path: Path, monkeypatch):
    project_root = Path(__file__).resolve().parents[1]
    db_path = tmp_path / "test_radar.db"
    monkeypatch.setenv("RADAR_DB_PATH", str(db_path))

    cfg = load_config(project_root)
    db = RadarDB(cfg.db_path)
    db.init_schema()

    arxiv_items = parse_arxiv_atom(SAMPLE_ARXIV_XML, track="cross_domain")
    assert len(arxiv_items) == 1
    assert arxiv_items[0]["id"] == "arxiv:2612.11111"
    assert arxiv_items[0]["code_url"] == "https://github.com/example/diff-contact"

    hf_items = parse_hf_daily_payload(
        [
            {
                "title": "Fast Differentiable Complementarity Physics for Cloth and Contact",
                "publishedAt": "2026-12-13T18:00:00Z",
                "paper": {
                    "id": "2612.11111",
                    "summary": "We introduce a differentiable physics engine.",
                    "authors": [{"name": "Ada Lovelace"}],
                    "upvotes": 42,
                },
            }
        ]
    )
    assert hf_items[0]["id"] == "arxiv:2612.11111"

    rss_items = parse_rss_or_atom(SAMPLE_RSS_XML, feed_name="Lab Blog", track="direct")
    assert len(rss_items) == 1

    for it in [*arxiv_items, *hf_items, *rss_items]:
        db.upsert_item(it)

    import_x_signals(
        db,
        [
            {
                "url": "https://x.com/robotlab/status/12345",
                "author": "@robotlab",
                "text": "Open-sourcing our new flow matching visuomotor policy weights today!",
            }
        ],
    )

    items = db.get_all_items()
    # arxiv + hf share canonical ID arxiv:2612.11111 -> 3 total items
    assert len(items) == 3

    matches = match_items_to_bottlenecks(items, cfg.bottlenecks)
    db.replace_bottleneck_matches(matches)

    # Export Cursor batch & import 2 blind juror files
    batch_file = tmp_path / "batch.json"
    exp = export_cursor_batch(cfg, db, batch_file, limit=5)
    assert exp["item_count"] == 3

    v1_file = tmp_path / "verdicts_gpt.json"
    v1_file.write_text(
        json.dumps(
            {
                "juror_id": "cursor_gpt",
                "juror_name": "GPT (Cursor)",
                "model_family": "openai-gpt",
                "model_name": "gpt-6.3",
                "verdicts": [
                    {
                        "item_id": "arxiv:2612.11111",
                        "robotics_relevance_score": 8.5,
                        "novelty_score": 8.0,
                        "transfer_potential_score": 9.0,
                        "actionability_score": 7.5,
                        "is_cross_domain_transfer": True,
                        "bottleneck_ids": ["contact_rich_deformable_physics"],
                        "summary": "Differentiable complementarity contact solver.",
                        "core_primitive": "Nonsmooth complementarity solver",
                        "bridge_hypothesis": "Drop into manipulation trajectory optimization.",
                        "embodiment_and_hardware": "Not specified",
                        "compute_and_data": "Not specified",
                        "claims": [
                            {
                                "claim": "Uses nonsmooth complementarity solver",
                                "verbatim_quote": "differentiable physics engine using a nonsmooth complementarity problem solver",
                            }
                        ],
                        "limitations": ["No real-robot validation yet"],
                        "skeptic_flags": ["Sim-only"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    v2_file = tmp_path / "verdicts_gemini.json"
    v2_file.write_text(
        json.dumps(
            {
                "juror_id": "cursor_gemini",
                "juror_name": "Gemini (Cursor)",
                "model_family": "google-gemini",
                "model_name": "gemini-4",
                "verdicts": [
                    {
                        "item_id": "arxiv:2612.11111",
                        "robotics_relevance_score": 4.0,
                        "novelty_score": 5.0,
                        "transfer_potential_score": 5.0,
                        "actionability_score": 4.0,
                        "is_cross_domain_transfer": False,
                        "bottleneck_ids": ["world_models_4d_dynamics"],
                        "summary": "Cloth solver.",
                        "core_primitive": "Complementarity",
                        "bridge_hypothesis": "Unclear speed at 1000Hz.",
                        "embodiment_and_hardware": "Not specified",
                        "compute_and_data": "Not specified",
                        "claims": [
                            {
                                "claim": "Fabricated speed claim",
                                "verbatim_quote": "runs at 10,000 FPS on a single Raspberry Pi",
                            }
                        ],
                        "limitations": ["Slow"],
                        "skeptic_flags": ["Unverified speed"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    r1 = import_verdicts_file(cfg, db, v1_file)
    r2 = import_verdicts_file(cfg, db, v2_file)
    assert r1["unverified_quotes"] == 0
    assert r2["unverified_quotes"] == 1

    # Smoke test FastAPI app endpoints
    app = create_app(project_root)
    client = TestClient(app)
    assert client.get("/").status_code == 200
    assert client.get("/api/stats").json()["stats"]["high_disagreement_items"] == 1
    assert len(client.get("/api/disagreements").json()["items"]) == 1
    assert len(client.get("/api/bridges").json()["bottlenecks"]) > 0
    assert client.get("/api/items/arxiv:2612.11111").status_code == 200
    assert client.get("/api/trends").status_code == 200
    assert client.get("/api/strategy").status_code == 200


def test_fts5_quote_escaping_and_upsert_refresh(tmp_path: Path, monkeypatch):
    project_root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("RADAR_DB_PATH", str(tmp_path / "fts_test.db"))
    cfg = load_config(project_root)
    db = RadarDB(cfg.db_path)
    db.init_schema()

    item = parse_arxiv_atom(SAMPLE_ARXIV_XML, track="cross_domain")[0]
    db.upsert_item(item)

    # Empty-quote and internal-quote queries must never throw FTS5 syntax errors (500)
    client = TestClient(create_app(project_root))
    assert client.get('/api/items?q=""').status_code == 200
    assert client.get('/api/items?q=foo"bar').status_code == 200
    assert len(client.get('/api/items?q=""').json()["items"]) == 1

    # Updating abstract on upsert must refresh items_fts so new terms are searchable
    updated = dict(item)
    updated["abstract"] = item["abstract"] + " Now with symplectic integrator acceleration."
    assert db.upsert_item(updated) is False
    hits = db.query_radar_items(q="symplectic")
    assert len(hits) == 1
    assert hits[0]["id"] == item["id"]


def test_x_signal_validation_origin_check_and_profile_limit(tmp_path: Path, monkeypatch):
    project_root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("RADAR_DB_PATH", str(tmp_path / "sec_test.db"))
    client = TestClient(create_app(project_root))

    # Reject javascript:/data: URLs with 400
    r_bad_url = client.post(
        "/api/x-signals",
        json={"url": "javascript:alert(1)", "author": "@evil", "text": "payload"},
    )
    assert r_bad_url.status_code == 400

    r_bad_code = client.post(
        "/api/x-signals",
        json={
            "url": "https://x.com/lab/status/999",
            "author": "@lab",
            "text": "valid text",
            "code_url": "javascript:alert(2)",
        },
    )
    assert r_bad_code.status_code == 400

    # Reject empty text with 400 (ValueError caught cleanly)
    r_empty_text = client.post(
        "/api/x-signals",
        json={"url": "https://x.com/lab/status/999", "author": "@lab", "text": "   "},
    )
    assert r_empty_text.status_code == 400

    # Valid http/https signal succeeds even when optional code_url is blank string
    r_ok = client.post(
        "/api/x-signals",
        json={
            "url": "https://x.com/lab/status/1000",
            "author": "@lab",
            "text": "Released tactile benchmark.",
            "code_url": "",
        },
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["inserted"] == 1

    # Reject non-loopback Origin header on POST with 403
    r_csrf = client.post(
        "/api/x-signals",
        json={"url": "https://x.com/lab/status/1001", "author": "@lab", "text": "hello"},
        headers={"Origin": "https://evil.example"},
    )
    assert r_csrf.status_code == 403

    # Reject oversized resource profile (> 64 KB) with 413
    r_big = client.post(
        "/api/strategy/profile",
        json={"yaml_text": "note: " + ("a" * 70_000)},
    )
    assert r_big.status_code == 413


def test_load_config_prefers_local_overrides(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("RADAR_PROJECT_ROOT", raising=False)
    monkeypatch.setenv("RADAR_DB_PATH", str(tmp_path / "cfg_test.db"))
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "sources.yaml").write_text("arxiv: {}\n", encoding="utf-8")
    (cfg_dir / "bottlenecks.yaml").write_text("bottlenecks: []\n", encoding="utf-8")
    (cfg_dir / "resource_profile.yaml").write_text('organization: "Public Team"\n', encoding="utf-8")
    (cfg_dir / "jurors.yaml").write_text(
        """jurors:
  - id: public_juror
    display_name: "Public Model"
    family: "public"
    provider: "openai_compatible"
    base_url_env: "LLM_BASE_URL"
    default_base_url: "https://example.com/v1"
    api_key_env: "LLM_API_KEY"
    model: "public/model"
    enabled: true
""",
        encoding="utf-8",
    )

    cfg_default = load_config(tmp_path)
    assert [j.id for j in cfg_default.jurors] == ["public_juror"]
    assert cfg_default.resource_profile["organization"] == "Public Team"

    # Adding .local.yaml overrides takes precedence automatically
    (cfg_dir / "jurors.local.yaml").write_text(
        """jurors:
  - id: local_juror
    display_name: "Local Model"
    family: "local"
    provider: "openai_compatible"
    base_url_env: "LOCAL_BASE_URL"
    default_base_url: "http://127.0.0.1:8000/v1"
    api_key_env: "LOCAL_API_KEY"
    model: "local/model"
    enabled: true
""",
        encoding="utf-8",
    )
    (cfg_dir / "resource_profile.local.yaml").write_text('organization: "Local Override"\n', encoding="utf-8")

    cfg_local = load_config(tmp_path)
    assert [j.id for j in cfg_local.jurors] == ["local_juror"]
    assert cfg_local.resource_profile["organization"] == "Local Override"
