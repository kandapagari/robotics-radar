from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from robotics_radar.db import RadarDB, utc_now_iso


def import_x_signals(db: RadarDB, signals: list[dict[str, Any]]) -> tuple[int, int]:
    """
    Import X/Twitter posts & threads gathered via Cursor's built-in XSearch
    (or manually submitted via the dashboard/CLI).

    Each entry requires: `url`, `author`, `text`.
    Optional: `title`, `published_at`, `track` ('direct'|'cross_domain'), `code_url`, `tags`.
    """
    started = utc_now_iso()
    inserted = 0

    for idx, entry in enumerate(signals):
        url = str(entry.get("url", "")).strip()
        author = str(entry.get("author", "")).strip()
        text = str(entry.get("text", "")).strip()
        if not url or not text:
            raise ValueError(f"X signal at index {idx} is missing required 'url' or 'text'.")

        slug = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        title = str(entry.get("title") or f"X post by {author or 'unknown'}: {text[:90]}").strip()
        track = entry.get("track")
        if track not in ("direct", "cross_domain"):
            t_low = f"{title} {text}".lower()
            track = (
                "direct"
                if any(k in t_low for k in ("robot", "humanoid", "manipulation", "vla", "locomotion", "tactile"))
                else "cross_domain"
            )

        item = {
            "id": f"x:{slug}",
            "source": "x",
            "track": track,
            "title": title,
            "authors": [author or "x-user"],
            "published_at": str(entry.get("published_at") or utc_now_iso()),
            "url": url,
            "pdf_url": None,
            "code_url": entry.get("code_url"),
            "categories": ["x", *(entry.get("tags") or [])],
            "abstract": text,
            "raw_metadata": {"origin": "cursor_xsearch", "raw": entry},
        }
        if db.upsert_item(item):
            inserted += 1

    db.record_ingestion_run(
        source="x",
        started_at=started,
        fetched_count=len(signals),
        inserted_count=inserted,
        status="ok",
    )
    return len(signals), inserted


def import_x_signals_file(db: RadarDB, path: Path) -> tuple[int, int]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    signals = raw["signals"] if isinstance(raw, dict) and "signals" in raw else raw
    if not isinstance(signals, list):
        raise ValueError(f"Expected a JSON list (or object with 'signals' list) in {path}.")
    return import_x_signals(db, signals)
