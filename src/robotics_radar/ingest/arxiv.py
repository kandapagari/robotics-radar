from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

ARXIV_RSS_BASE = "https://rss.arxiv.org/rss"
DC_NS = {"dc": "http://purl.org/dc/elements/1.1/", "arxiv": "http://arxiv.org/schemas/atom"}
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
GITHUB_URL_RE = re.compile(r"https?://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _clean_ws(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _extract_arxiv_id(raw_id: str) -> str:
    slug = raw_id.rstrip("/").split("/")[-1]
    return re.sub(r"v\d+$", "", slug)


def _parse_rss_date(raw: str | None) -> str:
    if not raw:
        return ""
    try:
        return parsedate_to_datetime(raw.strip()).replace(microsecond=0).isoformat()
    except Exception:
        return raw.strip()


def parse_arxiv_rss(xml_text: str, track: str, max_results: int = 25) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    channel = root.find("channel")
    if channel is None:
        return []

    items: list[dict[str, Any]] = []
    for entry in channel.findall("item"):
        announce_type = _clean_ws(entry.findtext("arxiv:announce_type", default="", namespaces=DC_NS)).lower()
        # Focus on new & cross-listed announcements rather than minor typo replacements
        if announce_type == "replace":
            continue

        link = _clean_ws(entry.findtext("link"))
        title = _clean_ws(entry.findtext("title"))
        raw_desc = entry.findtext("description") or ""
        if not link or not title:
            continue

        arxiv_id = _extract_arxiv_id(link)
        # Strip leading "arXiv:... Announce Type: ... Abstract: " header
        abstract = re.sub(r"^.*?Abstract:\s*", "", raw_desc, flags=re.S | re.I)
        abstract = _clean_ws(abstract)

        creator_raw = _clean_ws(entry.findtext("dc:creator", default="", namespaces=DC_NS))
        authors = [a.strip() for a in creator_raw.split(",") if a.strip()]
        categories = [_clean_ws(c.text) for c in entry.findall("category") if _clean_ws(c.text)]
        published = _parse_rss_date(entry.findtext("pubDate"))

        effective_track = "direct" if ("cs.RO" in categories or track == "direct") else "cross_domain"
        code_match = GITHUB_URL_RE.search(abstract)
        code_url = code_match.group(0).rstrip(".,)") if code_match else None

        items.append(
            {
                "id": f"arxiv:{arxiv_id}",
                "source": "arxiv",
                "track": effective_track,
                "title": title,
                "authors": authors,
                "published_at": published,
                "url": f"https://arxiv.org/abs/{arxiv_id}",
                "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                "code_url": code_url,
                "categories": categories,
                "abstract": abstract,
                "raw_metadata": {"arxiv_id": arxiv_id, "announce_type": announce_type},
            }
        )
        if len(items) >= max_results:
            break

    return items


def parse_arxiv_atom(xml_text: str, track: str) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []

    for entry in root.findall("atom:entry", ATOM_NS):
        raw_id = _clean_ws(entry.findtext("atom:id", default="", namespaces=ATOM_NS))
        if not raw_id:
            continue
        arxiv_id = _extract_arxiv_id(raw_id)
        title = _clean_ws(entry.findtext("atom:title", default="", namespaces=ATOM_NS))
        abstract = _clean_ws(entry.findtext("atom:summary", default="", namespaces=ATOM_NS))
        published = _clean_ws(entry.findtext("atom:published", default="", namespaces=ATOM_NS))
        authors = [
            _clean_ws(a.findtext("atom:name", default="", namespaces=ATOM_NS))
            for a in entry.findall("atom:author", ATOM_NS)
        ]
        categories = [
            c.attrib.get("term", "").strip()
            for c in entry.findall("atom:category", ATOM_NS)
            if c.attrib.get("term")
        ]

        effective_track = "direct" if ("cs.RO" in categories or track == "direct") else "cross_domain"
        comment = _clean_ws(entry.findtext("arxiv:comment", default="", namespaces=ATOM_NS))
        code_match = GITHUB_URL_RE.search(f"{abstract} {comment}")
        code_url = code_match.group(0).rstrip(".,)") if code_match else None

        items.append(
            {
                "id": f"arxiv:{arxiv_id}",
                "source": "arxiv",
                "track": effective_track,
                "title": title,
                "authors": authors,
                "published_at": published,
                "url": f"https://arxiv.org/abs/{arxiv_id}",
                "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                "code_url": code_url,
                "categories": categories,
                "abstract": abstract,
                "raw_metadata": {"arxiv_id": arxiv_id, "comment": comment},
            }
        )

    return items


def fetch_arxiv(cfg: dict[str, Any], max_override: int | None = None) -> list[dict[str, Any]]:
    if not cfg.get("enabled", True):
        return []

    max_per_cat = max_override or int(cfg.get("max_results_per_category", 25))
    tracks_cfg = cfg.get("tracks", {})

    all_items: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    headers = {"User-Agent": "robotics-radar/0.1 (local research intelligence tool)"}

    with httpx.Client(timeout=25.0, headers=headers, follow_redirects=True) as client:
        for track_name in ("direct", "cross_domain"):
            cats = tracks_cfg.get(track_name, {}).get("categories", [])
            for cat in cats:
                url = f"{ARXIV_RSS_BASE}/{cat}"
                try:
                    resp = client.get(url)
                    resp.raise_for_status()
                    parsed = parse_arxiv_rss(resp.text, track=track_name, max_results=max_per_cat)
                    for item in parsed:
                        existing = all_items.get(item["id"])
                        if existing is None or item["track"] == "direct":
                            all_items[item["id"]] = item
                except Exception as exc:
                    errors.append(f"{cat}: {type(exc).__name__}: {exc}")

    if not all_items and errors:
        raise RuntimeError("arXiv RSS fetch failed for all categories: " + "; ".join(errors))
    if errors:
        print(f"[ingest warning] arxiv partial errors: {'; '.join(errors)}", file=sys.stderr)
    return list(all_items.values())
