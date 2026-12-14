from __future__ import annotations

import hashlib
import os
import re
import sys
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

GITHUB_SEARCH_API = "https://api.github.com/search/repositories"
HTML_STYLE_SCRIPT_RE = re.compile(r"<(?:style|script)[^>]*>.*?</(?:style|script)>", flags=re.S | re.I)
HTML_TAG_RE = re.compile(r"<[^>]+>")
MAX_RSS_ABSTRACT_CHARS = 2500


def _strip_html(raw: str | None) -> str:
    txt = HTML_STYLE_SCRIPT_RE.sub(" ", raw or "")
    txt = HTML_TAG_RE.sub(" ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > MAX_RSS_ABSTRACT_CHARS:
        txt = txt[:MAX_RSS_ABSTRACT_CHARS].rsplit(" ", 1)[0] + "..."
    return txt


def _parse_rss_date(raw: str | None) -> str:
    if not raw:
        return ""
    raw = raw.strip()
    try:
        dt = parsedate_to_datetime(raw)
        return dt.replace(microsecond=0).isoformat()
    except Exception:
        return raw


def parse_rss_or_atom(xml_text: str, feed_name: str, track: str, max_items: int = 12) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []

    # RSS 2.0
    channel = root.find("channel")
    if channel is not None:
        for entry in channel.findall("item")[:max_items]:
            title = _strip_html(entry.findtext("title"))
            link = (entry.findtext("link") or "").strip()
            desc = _strip_html(entry.findtext("description"))
            pub = _parse_rss_date(entry.findtext("pubDate"))
            if not title or not link:
                continue
            slug = hashlib.sha256(link.encode("utf-8")).hexdigest()[:16]
            items.append(
                {
                    "id": f"rss:{slug}",
                    "source": "rss",
                    "track": track,
                    "title": title,
                    "authors": [feed_name],
                    "published_at": pub,
                    "url": link,
                    "pdf_url": None,
                    "code_url": None,
                    "categories": [feed_name],
                    "abstract": desc or title,
                    "raw_metadata": {"feed_name": feed_name},
                }
            )
        return items

    # Atom
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("a:entry", ns)[:max_items]:
        title = _strip_html(entry.findtext("a:title", default="", namespaces=ns))
        link_el = entry.find("a:link", ns)
        link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        summary = _strip_html(
            entry.findtext("a:summary", default="", namespaces=ns)
            or entry.findtext("a:content", default="", namespaces=ns)
        )
        pub = (
            entry.findtext("a:published", default="", namespaces=ns)
            or entry.findtext("a:updated", default="", namespaces=ns)
        ).strip()
        if not title or not link:
            continue
        slug = hashlib.sha256(link.encode("utf-8")).hexdigest()[:16]
        items.append(
            {
                "id": f"rss:{slug}",
                "source": "rss",
                "track": track,
                "title": title,
                "authors": [feed_name],
                "published_at": pub,
                "url": link,
                "pdf_url": None,
                "code_url": None,
                "categories": [feed_name],
                "abstract": summary or title,
                "raw_metadata": {"feed_name": feed_name},
            }
        )
    return items


def fetch_github_and_labs(cfg: dict[str, Any], max_override: int | None = None) -> list[dict[str, Any]]:
    if not cfg.get("enabled", True):
        return []

    items: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    gh_headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "robotics-radar/0.1",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        gh_headers["Authorization"] = f"Bearer {token}"

    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        for qcfg in cfg.get("github_queries", []):
            per_page = max_override or int(qcfg.get("max_results", 15))
            try:
                resp = client.get(
                    GITHUB_SEARCH_API,
                    headers=gh_headers,
                    params={
                        "q": qcfg["query"],
                        "sort": "updated",
                        "order": "desc",
                        "per_page": min(per_page, 30),
                    },
                )
                resp.raise_for_status()
                for repo in resp.json().get("items", []):
                    full_name = repo.get("full_name")
                    if not full_name:
                        continue
                    desc = (repo.get("description") or "").strip()
                    topics = repo.get("topics") or []
                    abstract = desc
                    if topics:
                        abstract = f"{desc} Topics: {', '.join(topics)}.".strip()
                    iid = f"github:{full_name}"
                    items[iid] = {
                        "id": iid,
                        "source": "github",
                        "track": qcfg.get("track", "direct"),
                        "title": f"{full_name} ({repo.get('stargazers_count', 0)}★)",
                        "authors": [repo.get("owner", {}).get("login", "unknown")],
                        "published_at": repo.get("pushed_at") or repo.get("updated_at") or "",
                        "url": repo.get("html_url", ""),
                        "pdf_url": None,
                        "code_url": repo.get("html_url", ""),
                        "categories": ["github", *topics[:5]],
                        "abstract": abstract or full_name,
                        "raw_metadata": {
                            "stars": repo.get("stargazers_count", 0),
                            "language": repo.get("language"),
                            "topics": topics,
                        },
                    }
            except Exception as exc:
                errors.append(f"GitHub query '{qcfg['query']}': {type(exc).__name__}: {exc}")

        rss_max = max_override or 10
        for feed in cfg.get("rss_feeds", []):
            try:
                resp = client.get(
                    feed["url"],
                    headers={"User-Agent": "robotics-radar/0.1"},
                )
                resp.raise_for_status()
                parsed = parse_rss_or_atom(
                    resp.text,
                    feed_name=feed["name"],
                    track=feed.get("track", "cross_domain"),
                    max_items=rss_max,
                )
                for it in parsed:
                    items[it["id"]] = it
            except Exception as exc:
                errors.append(f"RSS '{feed['name']}': {type(exc).__name__}: {exc}")

    if not items and errors:
        raise RuntimeError("GitHub/Labs fetch failed completely: " + "; ".join(errors))
    if errors:
        print(f"[ingest warning] github_labs partial errors: {'; '.join(errors)}", file=sys.stderr)
    return list(items.values())
