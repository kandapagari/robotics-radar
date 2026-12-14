from __future__ import annotations

from typing import Any

from robotics_radar.config import RadarConfig
from robotics_radar.db import RadarDB, utc_now_iso
from robotics_radar.ingest.arxiv import fetch_arxiv
from robotics_radar.ingest.conferences import fetch_conferences
from robotics_radar.ingest.github_labs import fetch_github_and_labs
from robotics_radar.ingest.hf_papers import fetch_hf_daily


ALL_SOURCES = ("arxiv", "hf", "conferences", "github_labs")


def run_ingestion(
    cfg: RadarConfig,
    db: RadarDB,
    sources: list[str] | None = None,
    max_per_source: int | None = None,
) -> list[dict[str, Any]]:
    selected = sources or list(ALL_SOURCES)
    unknown = [s for s in selected if s not in ALL_SOURCES]
    if unknown:
        raise ValueError(f"Unknown source(s): {unknown}. Valid sources: {list(ALL_SOURCES)}")

    summary: list[dict[str, Any]] = []

    fetchers = {
        "arxiv": lambda: fetch_arxiv(cfg.sources.get("arxiv", {}), max_override=max_per_source),
        "hf": lambda: fetch_hf_daily(cfg.sources.get("huggingface_daily", {}), max_override=max_per_source),
        "conferences": lambda: fetch_conferences(cfg.sources.get("conferences", {}), max_override=max_per_source),
        "github_labs": lambda: fetch_github_and_labs(cfg.sources.get("github_labs", {}), max_override=max_per_source),
    }

    for src in selected:
        started = utc_now_iso()
        try:
            items = fetchers[src]()
            inserted = 0
            for item in items:
                if db.upsert_item(item):
                    inserted += 1
            db.record_ingestion_run(
                source=src,
                started_at=started,
                fetched_count=len(items),
                inserted_count=inserted,
                status="ok",
            )
            summary.append(
                {
                    "source": src,
                    "status": "ok",
                    "fetched": len(items),
                    "inserted": inserted,
                    "error": None,
                }
            )
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            db.record_ingestion_run(
                source=src,
                started_at=started,
                fetched_count=0,
                inserted_count=0,
                status="error",
                error_message=err,
            )
            summary.append(
                {
                    "source": src,
                    "status": "error",
                    "fetched": 0,
                    "inserted": 0,
                    "error": err,
                }
            )

    return summary
