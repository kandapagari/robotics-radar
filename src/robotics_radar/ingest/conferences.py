from __future__ import annotations

import sys
from datetime import datetime, timezone
from typing import Any

import httpx

OPENALEX_WORKS_API = "https://api.openalex.org/works"


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    if not inverted_index:
        return ""
    pos_to_word: dict[int, str] = {}
    for word, positions in inverted_index.items():
        for p in positions:
            pos_to_word[p] = word
    return " ".join(pos_to_word[i] for i in sorted(pos_to_word))


def fetch_conferences(cfg: dict[str, Any], max_override: int | None = None) -> list[dict[str, Any]]:
    """
    Deterministic conference proceedings ingestion via OpenAlex (CoRL, ICRA, RSS, IROS, ICLR, NeurIPS, CVPR, ICML).
    """
    if not cfg.get("enabled", True):
        return []

    max_per_venue = max_override or int(cfg.get("max_results_per_venue", 15))
    venues = cfg.get("venues", [])
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    headers = {"User-Agent": "robotics-radar/0.1 (mailto:radar@local.invalid)"}

    items: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    with httpx.Client(timeout=25.0, headers=headers, follow_redirects=True) as client:
        for venue in venues:
            source_id = venue["openalex_source_id"]
            label = venue.get("label", source_id)
            track = venue.get("track", "cross_domain")
            from_date = venue.get("from_publication_date")
            sort_by = venue.get("sort", "publication_date:desc")
            min_citations = venue.get("min_citations")

            filters = [
                f"primary_location.source.id:{source_id}",
                "has_abstract:true",
                f"to_publication_date:{today}",
            ]
            if from_date:
                filters.append(f"from_publication_date:{from_date}")
            if min_citations is not None:
                filters.append(f"cited_by_count:>{int(min_citations)}")

            try:
                resp = client.get(
                    OPENALEX_WORKS_API,
                    params={
                        "filter": ",".join(filters),
                        "sort": sort_by,
                        "per-page": min(max_per_venue, 50),
                    },
                )
                resp.raise_for_status()
                for work in resp.json().get("results", []):
                    oa_id = str(work.get("id", "")).rstrip("/").split("/")[-1]
                    title = str(work.get("title") or "").strip()
                    abstract = reconstruct_abstract(work.get("abstract_inverted_index")).strip()
                    if not oa_id or not title or not abstract:
                        continue

                    authors = [
                        str(a.get("author", {}).get("display_name", "")).strip()
                        for a in (work.get("authorships") or [])
                        if a.get("author", {}).get("display_name")
                    ]
                    pub_date = str(work.get("publication_date") or "")
                    primary_loc = work.get("primary_location") or {}
                    landing_url = (
                        primary_loc.get("landing_page_url")
                        or work.get("doi")
                        or work.get("id")
                    )
                    pdf_url = primary_loc.get("pdf_url") or (work.get("open_access") or {}).get("oa_url")

                    iid = f"conf:{oa_id}"
                    items[iid] = {
                        "id": iid,
                        "source": "conferences",
                        "track": track,
                        "title": title,
                        "authors": authors,
                        "published_at": pub_date,
                        "url": str(landing_url),
                        "pdf_url": str(pdf_url) if pdf_url else None,
                        "code_url": None,
                        "categories": [label],
                        "abstract": abstract,
                        "raw_metadata": {
                            "venue_label": label,
                            "openalex_id": oa_id,
                            "cited_by_count": work.get("cited_by_count", 0),
                        },
                    }
            except Exception as exc:
                errors.append(f"{label} ({source_id}): {type(exc).__name__}: {exc}")

    if not items and errors:
        raise RuntimeError("Conference ingestion failed for all venues: " + "; ".join(errors))
    if errors:
        print(f"[ingest warning] conferences partial errors: {'; '.join(errors)}", file=sys.stderr)
    return list(items.values())
