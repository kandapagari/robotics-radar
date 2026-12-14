from __future__ import annotations

from typing import Any

import httpx

HF_DAILY_API = "https://huggingface.co/api/daily_papers"


def parse_hf_daily_payload(payload: list[dict[str, Any]], max_results: int = 40) -> list[dict[str, Any]]:
    ranked = sorted(
        payload,
        key=lambda e: (
            int((e.get("paper") or {}).get("upvotes") or 0),
            str(e.get("publishedAt") or (e.get("paper") or {}).get("publishedAt") or ""),
        ),
        reverse=True,
    )
    items: list[dict[str, Any]] = []
    for entry in ranked[:max_results]:
        paper = entry.get("paper") or {}
        paper_id = str(paper.get("id") or "").strip()
        title = str(entry.get("title") or paper.get("title") or "").strip()
        summary = str(entry.get("summary") or paper.get("summary") or "").strip()
        if not paper_id or not title:
            continue

        authors = [
            str(a.get("name", "")).strip()
            for a in paper.get("authors", [])
            if isinstance(a, dict) and a.get("name")
        ]
        published_at = str(entry.get("publishedAt") or paper.get("publishedAt") or "").strip()
        upvotes = int(paper.get("upvotes") or 0)
        github_repo = paper.get("githubRepo")

        text_lower = f"{title} {summary}".lower()
        is_direct = any(
            kw in text_lower
            for kw in ("robot", "manipulation", "humanoid", "locomotion", "embodied", "vla", "dexterous")
        )

        # Canonical arXiv ID if HF paper ID matches arXiv format so duplicates merge cleanly
        canonical_id = f"arxiv:{paper_id}" if "." in paper_id else f"hf:{paper_id}"

        items.append(
            {
                "id": canonical_id,
                "source": "hf_daily",
                "track": "direct" if is_direct else "cross_domain",
                "title": title,
                "authors": authors,
                "published_at": published_at,
                "url": f"https://huggingface.co/papers/{paper_id}",
                "pdf_url": f"https://arxiv.org/pdf/{paper_id}.pdf" if "." in paper_id else None,
                "code_url": github_repo,
                "categories": ["hf-daily"],
                "abstract": summary,
                "raw_metadata": {"hf_upvotes": upvotes, "hf_id": paper_id},
            }
        )
    return items


def fetch_hf_daily(cfg: dict[str, Any], max_override: int | None = None) -> list[dict[str, Any]]:
    if not cfg.get("enabled", True):
        return []
    max_results = max_override or int(cfg.get("max_results", 40))
    headers = {"User-Agent": "robotics-radar/0.1"}
    with httpx.Client(timeout=25.0, headers=headers, follow_redirects=True) as client:
        resp = client.get(HF_DAILY_API)
        resp.raise_for_status()
        data = resp.json()
    if not isinstance(data, list):
        raise ValueError(f"Unexpected HuggingFace Daily Papers response type: {type(data).__name__}")
    return parse_hf_daily_payload(data, max_results=max_results)
