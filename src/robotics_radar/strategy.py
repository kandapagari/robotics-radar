from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

import httpx
import yaml

from robotics_radar.config import JurorConfig, RadarConfig
from robotics_radar.db import RadarDB, utc_now_iso
from robotics_radar.jury import call_openai_compatible_juror, extract_json_object


STRATEGY_SCHEMA = """Return ONLY valid JSON (no markdown fences) matching this schema.
Keep every field crisp (1-2 sentences max) so the full JSON stays compact and strictly valid:
{
  "executive_thesis": "2-3 sentences: where AI + robotics is genuinely moving right now vs noise.",
  "top_opportunities": [
    {
      "title": "Concrete research bet / project direction (provide exactly 3 opportunities)",
      "bottleneck_id": "one of the known bottleneck IDs",
      "why_now": "1-2 sentences citing evidence from recent papers and/or cross-domain breakthroughs.",
      "fit_for_our_resources": "1-2 sentences on why this fits our team/compute/hardware profile.",
      "first_30_day_experiment": "1-2 sentences describing a concrete falsifiable prototype.",
      "cited_item_ids": ["arxiv:...", "github:..."],
      "risks_and_counterarguments": "1-2 sentences on why this bet could fail or be a trap."
    }
  ],
  "cross_domain_watch": [
    {
      "primitive": "Non-robotics method or primitive (provide exactly 3 items)",
      "origin_field": "e.g., physics, control theory, generative modeling, systems",
      "robotics_unlock": "1-2 sentences on what robotics bottleneck it could unlock",
      "cited_item_ids": ["arxiv:..."]
    }
  ],
  "recurring_field_bottlenecks": ["3-4 concise bullets on limitations recurring across papers"],
  "where_not_to_spend_resources": ["3 concise bullets on crowded or low-leverage traps to avoid"]
}

CRITICAL PROVENANCE RULE:
Every item ID in "cited_item_ids" MUST come verbatim from the evidence table provided below. Never invent paper IDs."""


def build_strategy_prompt(cfg: RadarConfig, db: RadarDB, window_days: int = 14) -> tuple[str, str, set[str]]:
    top_items = db.query_radar_items(sort_by="score", limit=14)
    bridges = db.query_radar_items(only_bridges=True, sort_by="match", limit=10)
    trends = db.get_trends()

    merged: dict[str, dict[str, Any]] = {}
    for it in [*top_items, *bridges]:
        merged[it["id"]] = it

    evidence_lines: list[str] = []
    valid_ids: set[str] = set()
    for it in list(merged.values())[:22]:
        valid_ids.add(it["id"])
        bns = [m["bottleneck_id"] for m in it["bottleneck_matches"][:3]]
        prims = [p for m in it["bottleneck_matches"][:2] for p in m["matched_primitives"]][:4]
        dis = it["disagreement"]
        score_str = (
            f"rel={dis['mean_relevance']}, trans={dis['mean_transfer']}, spread={dis['max_score_spread']}"
            if dis
            else f"det_match={it['top_match_score']:.2f}"
        )
        evidence_lines.append(
            f"- [{it['id']}] ({it['source']}/{it['track']}, {it['published_at'][:10]}, {score_str}) "
            f"{it['title']} | bottlenecks={bns} | primitives={prims}\n"
            f"  Snippet: {it['abstract'][:220]}"
        )

    profile_yaml = yaml.safe_dump(cfg.resource_profile, sort_keys=False)
    trend_json = json.dumps(trends["bottleneck_counts"], indent=2)

    system_prompt = (
        "You are an independent robotics R&D strategy advisor running BLIND (no other model sees your output). "
        "Your job is to help a research leader decide where to allocate finite resources to push robotics forward—including "
        "spotting non-robotics breakthroughs early. Be blunt, evidence-backed, and explicitly cite provided item IDs."
    )
    user_prompt = (
        f"=== OUR RESOURCE & CAPABILITY PROFILE ===\n{profile_yaml}\n"
        f"=== DETERMINISTIC BOTTLENECK ACTIVITY (NON-LLM COUNTS) ===\n{trend_json}\n\n"
        f"=== RECENT EVIDENCE ITEMS (last ~{window_days}d window, {len(merged)} top items) ===\n"
        + "\n".join(evidence_lines)
        + f"\n\n{STRATEGY_SCHEMA}"
    )
    return system_prompt, user_prompt, valid_ids


def _verify_citations(brief: dict[str, Any], valid_ids: set[str]) -> float:
    cited: list[str] = []
    for section in ("top_opportunities", "cross_domain_watch"):
        for entry in brief.get(section) or []:
            if isinstance(entry, dict):
                for cid in entry.get("cited_item_ids") or []:
                    if isinstance(cid, str) and cid.strip():
                        cited.append(cid.strip())
    if not cited:
        return 0.0
    ok = sum(1 for c in cited if c in valid_ids)
    return round(ok / len(cited), 3)


async def generate_strategic_briefs(
    cfg: RadarConfig,
    db: RadarDB,
    window_days: int = 14,
    jurors: list[JurorConfig] | None = None,
) -> dict[str, Any]:
    active_jurors = jurors if jurors is not None else cfg.enabled_jurors()
    if not active_jurors:
        raise RuntimeError("No enabled jurors configured in config/jurors.yaml.")
    for j in active_jurors:
        _ = j.api_key

    system_prompt, user_prompt, valid_ids = build_strategy_prompt(cfg, db, window_days=window_days)
    if not valid_ids:
        raise RuntimeError("No items in database yet. Run `radar ingest` and `radar match` first.")

    period_label = datetime.now(timezone.utc).strftime("%Y-W%V (%Y-%m-%d)")
    saved: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    async with httpx.AsyncClient(follow_redirects=True) as client:
        tasks = [
            call_openai_compatible_juror(client, j, system_prompt, user_prompt)
            for j in active_jurors
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    for j, res in zip(active_jurors, results):
        if isinstance(res, Exception):
            errors.append({"juror_id": j.id, "error": f"{type(res).__name__}: {res}"})
            continue
        try:
            parsed = extract_json_object(res)
            cite_rate = _verify_citations(parsed, valid_ids)
            brief_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{j.id}"
            record = {
                "id": brief_id,
                "period_label": period_label,
                "window_days": window_days,
                "juror_id": j.id,
                "juror_name": j.display_name,
                "model_family": j.family,
                "created_at": utc_now_iso(),
                "brief": parsed,
                "verified_citation_rate": cite_rate,
                "raw_response": res,
            }
            db.save_strategic_brief(record)
            saved.append({"id": brief_id, "juror_id": j.id, "verified_citation_rate": cite_rate})
        except Exception as exc:
            errors.append({"juror_id": j.id, "error": f"Parse error ({type(exc).__name__}): {exc}"})

    return {"period_label": period_label, "saved": saved, "errors": errors}
