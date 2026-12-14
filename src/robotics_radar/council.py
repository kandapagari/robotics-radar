from __future__ import annotations

import asyncio
import json
import random
from datetime import datetime, timezone
from typing import Any

import httpx

from robotics_radar.config import JurorConfig, RadarConfig
from robotics_radar.db import RadarDB
from robotics_radar.jury import (
    _clamp_score,
    call_openai_compatible_juror,
    evaluate_items_with_jury,
    extract_json_object,
)
from robotics_radar.verifier import verify_verdict_claims


CALIBRATED_SCORE_KEYS = ("robotics_relevance", "transfer_potential", "novelty", "actionability")


def sanitize_calibrated_scores(raw_scores: Any) -> dict[str, float]:
    """Coerce and clamp Stage 3 calibrated_scores to numeric [0.0, 10.0] floats."""
    if raw_scores is None:
        return {}
    if not isinstance(raw_scores, dict):
        raise ValueError(f"Expected calibrated_scores to be an object, got {type(raw_scores).__name__}.")
    clean: dict[str, float] = {}
    for key in CALIBRATED_SCORE_KEYS:
        if key in raw_scores and raw_scores[key] is not None:
            clean[key] = _clamp_score(raw_scores[key])
    return clean


PEER_REVIEW_SCHEMA = """Return ONLY valid JSON (no markdown fences) matching this exact schema:
{
  "reviews": {
    "Response A": {
      "strengths": "1-2 concise sentences",
      "blind_spots_or_errors": "1-2 concise sentences calling out missing limitations, overclaims, or weak transfer logic"
    }
  },
  "ranking": ["Response B", "Response A", "Response C"],
  "ranking_rationale": "2-3 concise sentences explaining why your #1 ranked response is most trustworthy and rigorous."
}

CRITICAL RULES:
- Include EVERY anonymized response label exactly once in "reviews" and in "ranking" (best first, worst last).
- Judge strictly on evidence grounding in the primary source, technical accuracy, honest limitations, and cross-domain insight.
- Penalize hype, unsupported claims, or unverified quotes."""


ITEM_CHAIRMAN_SCHEMA = """Return ONLY valid JSON (no markdown fences) matching this exact schema:
{
  "consensus_summary": "2-3 concise sentences synthesizing the strongest grounded takeaways.",
  "calibrated_scores": {
    "robotics_relevance": 0.0,
    "transfer_potential": 0.0,
    "novelty": 0.0,
    "actionability": 0.0
  },
  "recommended_action": "deep_read | prototype_bridge | monitor | skip",
  "recommended_next_step": "1-2 concrete sentences telling the researcher what to do next (or why to skip).",
  "adjudicated_disagreements": [
    "Explicitly resolve each major disagreement from Stage 1/2 using source evidence."
  ],
  "unresolved_uncertainties": [
    "What still CANNOT be known from the abstract alone (requires reading full PDF / running code)."
  ],
  "claims": [
    {
      "claim": "Key adjudicated factual claim.",
      "verbatim_quote": "EXACT character-for-character substring from the provided Title or Abstract (>=15 chars)."
    }
  ]
}"""


STRATEGY_CHAIRMAN_SCHEMA = """Return ONLY valid JSON (no markdown fences) matching this exact schema:
{
  "council_thesis": "2-3 crisp sentences synthesizing where to direct R&D resources.",
  "adjudicated_bets": [
    {
      "title": "Top resource-allocation bet (provide exactly 3 bets)",
      "priority": "P0 | P1 | P2",
      "why_council_converged_or_split": "1-2 sentences referencing Stage 1 proposals and Stage 2 critiques.",
      "first_30_day_experiment": "Concrete falsifiable experiment fitting our resource profile.",
      "cited_item_ids": ["arxiv:..."]
    }
  ],
  "highest_leverage_cross_domain_transfer": {
    "primitive": "Non-robotics primitive worth porting early",
    "why_now": "1-2 sentences grounded in evidence",
    "cited_item_ids": ["arxiv:..."]
  },
  "dissenting_views_preserved": [
    "Important minority critique or risk raised in Stage 2 that must NOT be forgotten."
  ],
  "traps_to_avoid": [
    "2-3 concrete resource sinks the council agreed to avoid."
  ]
}

CRITICAL PROVENANCE RULE:
Every item ID in "cited_item_ids" MUST exist verbatim in the Stage 1 briefs / database."""


def anonymize_candidates(
    candidates: list[dict[str, Any]],
    *,
    id_key: str,
    name_key: str,
    family_key: str,
    seed: int | None = None,
) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, dict[str, str]]]:
    """
    Randomly shuffle candidates and assign anonymous labels (Response A, Response B, ...).
    Returns (labeled_candidates, label_map).
    """
    rng = random.Random(seed)
    shuffled = list(candidates)
    rng.shuffle(shuffled)

    labeled: list[tuple[str, dict[str, Any]]] = []
    label_map: dict[str, dict[str, str]] = {}
    for idx, cand in enumerate(shuffled):
        label = f"Response {chr(ord('A') + idx)}"
        labeled.append((label, cand))
        label_map[label] = {
            "juror_id": str(cand[id_key]),
            "juror_name": str(cand[name_key]),
            "model_family": str(cand[family_key]),
        }
    return labeled, label_map


def aggregate_peer_rankings(
    label_map: dict[str, dict[str, str]],
    peer_reviews: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Compute deterministic average peer rank & Borda score across all Stage 2 peer reviews.
    Lower avg_rank is better (1.0 = unanimously ranked #1).
    """
    valid_labels = list(label_map.keys())
    n_candidates = len(valid_labels)
    rank_totals: dict[str, list[int]] = {lbl: [] for lbl in valid_labels}

    for pr in peer_reviews:
        ranking = pr.get("ranking") or []
        seen: set[str] = set()
        pos = 1
        for lbl in ranking:
            if lbl in rank_totals and lbl not in seen:
                rank_totals[lbl].append(pos)
                seen.add(lbl)
                pos += 1
        # Any omitted label gets worst rank
        for lbl in valid_labels:
            if lbl not in seen:
                rank_totals[lbl].append(n_candidates)

    board: list[dict[str, Any]] = []
    for lbl, meta in label_map.items():
        ranks = rank_totals[lbl]
        avg_rank = round(sum(ranks) / len(ranks), 2) if ranks else float(n_candidates)
        borda = sum((n_candidates - r + 1) for r in ranks)
        board.append(
            {
                "label": lbl,
                "juror_id": meta["juror_id"],
                "juror_name": meta["juror_name"],
                "model_family": meta["model_family"],
                "avg_rank": avg_rank,
                "borda_points": borda,
                "ranks_received": ranks,
            }
        )

    board.sort(key=lambda x: (x["avg_rank"], -x["borda_points"], x["juror_id"]))
    for idx, entry in enumerate(board, start=1):
        entry["position"] = idx
    return board


def _select_chairmen(
    enabled_jurors: list[JurorConfig],
    peer_ranking: list[dict[str, Any]],
    num_chairmen: int = 1,
    explicit_ids: list[str] | None = None,
) -> list[JurorConfig]:
    by_id = {j.id: j for j in enabled_jurors}
    if explicit_ids:
        chosen = [by_id[jid] for jid in explicit_ids if jid in by_id]
        if not chosen:
            raise ValueError(f"None of requested chairmen {explicit_ids} are enabled in config/jurors.yaml.")
        return chosen

    # Default: pick top peer-ranked distinct model families (rotates organically by merit!)
    chosen: list[JurorConfig] = []
    seen_families: set[str] = set()
    for entry in peer_ranking:
        j = by_id.get(entry["juror_id"])
        if j and j.family not in seen_families:
            chosen.append(j)
            seen_families.add(j.family)
        if len(chosen) >= num_chairmen:
            break
    if not chosen:
        chosen = enabled_jurors[:num_chairmen]
    return chosen


def _format_item_verdict_anonymized(label: str, v: dict[str, Any]) -> str:
    compact = {
        "scores": {
            "robotics_relevance": v["robotics_relevance_score"],
            "transfer_potential": v["transfer_potential_score"],
            "novelty": v["novelty_score"],
            "actionability": v["actionability_score"],
        },
        "is_cross_domain_transfer": v["is_cross_domain_transfer"],
        "bottleneck_ids": v["bottleneck_ids"],
        "summary": v["summary"],
        "core_primitive": v["core_primitive"],
        "bridge_hypothesis": v["bridge_hypothesis"],
        "limitations": v["limitations"],
        "skeptic_flags": v["skeptic_flags"],
        "quote_verification_rate": v["quote_verification_rate"],
        "unverified_quote_count": v["unverified_quote_count"],
    }
    return f"### {label}\n{json.dumps(compact, indent=2, ensure_ascii=False)}"


async def run_item_council(
    cfg: RadarConfig,
    db: RadarDB,
    item_id: str,
    *,
    num_chairmen: int = 1,
    chairman_ids: list[str] | None = None,
) -> dict[str, Any]:
    """
    Execute Karpathy's 3-Stage LLM Council on a single research item:
      Stage 1: Blind independent juror verdicts (reuses existing or runs enabled jurors).
      Stage 2: Anonymized peer review & ranking across all enabled jurors.
      Stage 3: Chairman synthesis (1 or 2 chairmen from distinct families) with quote verification.
    """
    item = db.get_item(item_id)
    if item is None:
        raise ValueError(f"Item not found in database: {item_id}")

    active_jurors = cfg.enabled_jurors()
    if len(active_jurors) < 2:
        raise RuntimeError("LLM Council requires at least 2 enabled jurors in config/jurors.yaml.")
    for j in active_jurors:
        _ = j.api_key

    # Stage 1: Ensure we have >= 2 blind verdicts
    verdicts = db.get_verdicts_for_item(item_id)
    if len(verdicts) < 2:
        await evaluate_items_with_jury(cfg, db, [item], jurors=active_jurors)
        verdicts = db.get_verdicts_for_item(item_id)
    if len(verdicts) < 2:
        raise RuntimeError(f"Stage 1 produced fewer than 2 verdicts for {item_id}; cannot run council.")

    # Stage 2: Anonymize & shuffle Stage 1 verdicts
    labeled, label_map = anonymize_candidates(
        verdicts, id_key="juror_id", name_key="juror_name", family_key="model_family"
    )
    juror_to_label = {meta["juror_id"]: lbl for lbl, meta in label_map.items()}

    abstract_snippet = item["abstract"][:3500]
    anon_block = "\n\n".join(_format_item_verdict_anonymized(lbl, v) for lbl, v in labeled)
    stage2_sys = (
        "You are a peer reviewer on a multi-model research council. "
        "All candidate evaluations below have been ANONYMIZED so you do not know which model wrote them. "
        "Critique them brutally against the raw source text and rank them strictly by evidence quality, "
        "intellectual honesty, and robotics/cross-domain insight."
    )
    stage2_user = (
        f"=== PRIMARY SOURCE ===\n"
        f"ID: {item['id']} | Track: {item['track']} | Categories: {', '.join(item['categories'])}\n"
        f"Title: {item['title']}\n"
        f"Abstract:\n{abstract_snippet}\n\n"
        f"=== ANONYMIZED STAGE 1 EVALUATIONS ===\n{anon_block}\n\n"
        f"{PEER_REVIEW_SCHEMA}"
    )

    peer_reviews: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    async with httpx.AsyncClient(follow_redirects=True) as client:
        s2_results = await asyncio.gather(
            *[call_openai_compatible_juror(client, j, stage2_sys, stage2_user) for j in active_jurors],
            return_exceptions=True,
        )

        for j, res in zip(active_jurors, s2_results):
            if isinstance(res, Exception):
                errors.append({"stage": "stage2", "juror_id": j.id, "error": f"{type(res).__name__}: {res}"})
                continue
            try:
                parsed = extract_json_object(res)
                ranking = [str(x).strip() for x in (parsed.get("ranking") or []) if str(x).strip() in label_map]
                if not ranking:
                    raise ValueError("Peer review missing valid ranking labels.")
                own_label = juror_to_label.get(j.id)
                peer_reviews.append(
                    {
                        "reviewer_juror_id": j.id,
                        "reviewer_name": j.display_name,
                        "reviewer_family": j.family,
                        "ranking": ranking,
                        "reviews": parsed.get("reviews") or {},
                        "rationale": str(parsed.get("ranking_rationale", "")).strip(),
                        "self_ranked_first": bool(own_label and ranking[0] == own_label),
                        "raw_response": res,
                    }
                )
            except Exception as exc:
                errors.append({"stage": "stage2", "juror_id": j.id, "error": f"Parse error: {exc}"})

        if not peer_reviews:
            raise RuntimeError(f"All Stage 2 peer reviews failed for {item_id}: {errors}")

        peer_ranking = aggregate_peer_rankings(label_map, peer_reviews)

        # Stage 3: Chairman Synthesis (default = top peer-ranked juror, or 2 chairmen from distinct families)
        chairmen = _select_chairmen(
            active_jurors, peer_ranking, num_chairmen=num_chairmen, explicit_ids=chairman_ids
        )

        peer_summary_block = json.dumps(
            {
                "aggregate_peer_ranking": [
                    {"label": e["label"], "avg_rank": e["avg_rank"], "borda_points": e["borda_points"]}
                    for e in peer_ranking
                ],
                "peer_critiques": [
                    {"ranking": pr["ranking"], "reviews": pr["reviews"], "rationale": pr["rationale"]}
                    for pr in peer_reviews
                ],
            },
            indent=2,
            ensure_ascii=False,
        )

        stage3_sys = (
            "You are the Chairman of a multi-model robotics research council. "
            "Synthesize the primary source, all Stage 1 evaluations, and all Stage 2 anonymized peer critiques "
            "into a definitive, evidence-anchored judgment. Do NOT paper over real disagreements—adjudicate them "
            "explicitly and state what remains uncertain without reading the full paper."
        )
        stage3_user = (
            f"=== PRIMARY SOURCE ===\n"
            f"ID: {item['id']}\nTitle: {item['title']}\nAbstract:\n{abstract_snippet}\n\n"
            f"=== STAGE 1 EVALUATIONS ===\n{anon_block}\n\n"
            f"=== STAGE 2 PEER CRITIQUES & RANKINGS ===\n{peer_summary_block}\n\n"
            f"{ITEM_CHAIRMAN_SCHEMA}"
        )

        s3_results = await asyncio.gather(
            *[call_openai_compatible_juror(client, ch, stage3_sys, stage3_user) for ch in chairmen],
            return_exceptions=True,
        )

    syntheses: list[dict[str, Any]] = []
    for ch, res in zip(chairmen, s3_results):
        if isinstance(res, Exception):
            errors.append({"stage": "stage3", "juror_id": ch.id, "error": f"{type(res).__name__}: {res}"})
            continue
        try:
            parsed = extract_json_object(res)
            parsed["calibrated_scores"] = sanitize_calibrated_scores(parsed.get("calibrated_scores"))
            verified_claims, v_rate, unv_cnt = verify_verdict_claims(
                parsed.get("claims") or [], title=item["title"], abstract=item["abstract"]
            )
            parsed["claims"] = verified_claims
            syntheses.append(
                {
                    "chairman_juror_id": ch.id,
                    "chairman_name": ch.display_name,
                    "chairman_family": ch.family,
                    "synthesis": parsed,
                    "verification_rate": v_rate,
                    "unverified_count": unv_cnt,
                    "raw_response": res,
                }
            )
        except Exception as exc:
            errors.append({"stage": "stage3", "juror_id": ch.id, "error": f"Parse error: {exc}"})

    if not syntheses:
        raise RuntimeError(f"All Stage 3 chairmen failed for {item_id}: {errors}")

    session_id = f"council_item_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{item_id.replace(':', '_')}"
    db.save_council_session(
        session_id=session_id,
        target_type="item",
        target_id=item_id,
        title=item["title"],
        label_map=label_map,
        peer_ranking=peer_ranking,
        peer_reviews=peer_reviews,
        syntheses=syntheses,
    )

    return {
        "session_id": session_id,
        "item_id": item_id,
        "title": item["title"],
        "peer_ranking": [
            {
                "position": e["position"],
                "juror_name": e["juror_name"],
                "model_family": e["model_family"],
                "avg_rank": e["avg_rank"],
            }
            for e in peer_ranking
        ],
        "chairmen_completed": [
            {
                "chairman_id": s["chairman_juror_id"],
                "recommended_action": s["synthesis"].get("recommended_action"),
                "quote_verification_rate": s["verification_rate"],
            }
            for s in syntheses
        ],
        "errors": errors,
    }


async def run_strategy_council(
    cfg: RadarConfig,
    db: RadarDB,
    *,
    num_chairmen: int = 1,
    chairman_ids: list[str] | None = None,
) -> dict[str, Any]:
    """
    Run Karpathy's Stage 2 (Anonymized Peer Review) + Stage 3 (Chairman Adjudication)
    over the latest blind Stage 1 Strategic Resource-Allocation Briefs.
    """
    briefs = db.get_strategic_briefs(limit=20)
    if not briefs:
        raise RuntimeError("No Stage 1 strategic briefs found. Run `uv run radar strategy` first.")

    # Group by latest period_label
    latest_period = briefs[0]["period_label"]
    period_briefs = [b for b in briefs if b["period_label"] == latest_period]
    # Deduplicate by juror_id (keep most recent per juror)
    by_juror: dict[str, dict[str, Any]] = {}
    for b in period_briefs:
        if b["juror_id"] not in by_juror:
            by_juror[b["juror_id"]] = b
    candidates = list(by_juror.values())
    if len(candidates) < 2:
        raise RuntimeError(f"Need at least 2 strategic briefs for {latest_period} to run Strategy Council.")

    active_jurors = cfg.enabled_jurors()
    for j in active_jurors:
        _ = j.api_key

    labeled, label_map = anonymize_candidates(
        candidates, id_key="juror_id", name_key="juror_name", family_key="model_family"
    )
    juror_to_label = {meta["juror_id"]: lbl for lbl, meta in label_map.items()}

    anon_block = "\n\n".join(
        f"### {lbl}\n{json.dumps(cand['brief'], indent=2, ensure_ascii=False)}"
        for lbl, cand in labeled
    )

    stage2_sys = (
        "You are a senior robotics R&D peer reviewer on a multi-model strategy council. "
        "Below are ANONYMIZED strategic resource-allocation briefs. Critique each one ruthlessly "
        "against our resource profile: reward concrete cross-domain leverage, falsifiable 30-day experiments, "
        "and verified citations; penalize compute-moat traps, vague hype, or generic advice."
    )
    stage2_user = (
        f"=== OUR RESOURCE PROFILE ===\n{json.dumps(cfg.resource_profile, indent=2)}\n\n"
        f"=== ANONYMIZED STAGE 1 STRATEGIC BRIEFS ({latest_period}) ===\n{anon_block}\n\n"
        f"{PEER_REVIEW_SCHEMA}"
    )

    peer_reviews: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    async with httpx.AsyncClient(follow_redirects=True) as client:
        s2_results = await asyncio.gather(
            *[call_openai_compatible_juror(client, j, stage2_sys, stage2_user) for j in active_jurors],
            return_exceptions=True,
        )

        for j, res in zip(active_jurors, s2_results):
            if isinstance(res, Exception):
                errors.append({"stage": "stage2", "juror_id": j.id, "error": f"{type(res).__name__}: {res}"})
                continue
            try:
                parsed = extract_json_object(res)
                ranking = [str(x).strip() for x in (parsed.get("ranking") or []) if str(x).strip() in label_map]
                if not ranking:
                    raise ValueError("Strategy peer review missing valid ranking labels.")
                own_label = juror_to_label.get(j.id)
                peer_reviews.append(
                    {
                        "reviewer_juror_id": j.id,
                        "reviewer_name": j.display_name,
                        "reviewer_family": j.family,
                        "ranking": ranking,
                        "reviews": parsed.get("reviews") or {},
                        "rationale": str(parsed.get("ranking_rationale", "")).strip(),
                        "self_ranked_first": bool(own_label and ranking[0] == own_label),
                        "raw_response": res,
                    }
                )
            except Exception as exc:
                errors.append({"stage": "stage2", "juror_id": j.id, "error": f"Parse error: {exc}"})

        if not peer_reviews:
            raise RuntimeError(f"All Strategy Stage 2 peer reviews failed: {errors}")

        peer_ranking = aggregate_peer_rankings(label_map, peer_reviews)
        chairmen = _select_chairmen(
            active_jurors, peer_ranking, num_chairmen=num_chairmen, explicit_ids=chairman_ids
        )

        peer_summary_block = json.dumps(
            {
                "aggregate_peer_ranking": [
                    {"label": e["label"], "avg_rank": e["avg_rank"], "borda_points": e["borda_points"]}
                    for e in peer_ranking
                ],
                "peer_critiques": [
                    {"ranking": pr["ranking"], "reviews": pr["reviews"], "rationale": pr["rationale"]}
                    for pr in peer_reviews
                ],
            },
            indent=2,
            ensure_ascii=False,
        )

        stage3_sys = (
            "You are the Chairman of a multi-model robotics R&D strategy council. "
            "Synthesize the Stage 1 briefs and Stage 2 peer critiques into a sharp, actionable resource-allocation plan. "
            "Preserve serious dissenting risks so no single model can steer leadership blindly."
        )
        stage3_user = (
            f"=== OUR RESOURCE PROFILE ===\n{json.dumps(cfg.resource_profile, indent=2)}\n\n"
            f"=== STAGE 1 STRATEGIC BRIEFS ===\n{anon_block}\n\n"
            f"=== STAGE 2 PEER CRITIQUES & RANKINGS ===\n{peer_summary_block}\n\n"
            f"{STRATEGY_CHAIRMAN_SCHEMA}"
        )

        s3_results = await asyncio.gather(
            *[call_openai_compatible_juror(client, ch, stage3_sys, stage3_user) for ch in chairmen],
            return_exceptions=True,
        )

    # Verify all cited item_ids exist in SQLite
    with db.connect() as conn:
        all_db_ids = {r["id"] for r in conn.execute("SELECT id FROM items").fetchall()}

    syntheses: list[dict[str, Any]] = []
    for ch, res in zip(chairmen, s3_results):
        if isinstance(res, Exception):
            errors.append({"stage": "stage3", "juror_id": ch.id, "error": f"{type(res).__name__}: {res}"})
            continue
        try:
            parsed = extract_json_object(res)
            cited: list[str] = []
            for bet in parsed.get("adjudicated_bets") or []:
                if isinstance(bet, dict):
                    cited.extend(str(c).strip() for c in (bet.get("cited_item_ids") or []) if str(c).strip())
            cd = parsed.get("highest_leverage_cross_domain_transfer")
            if isinstance(cd, dict):
                cited.extend(str(c).strip() for c in (cd.get("cited_item_ids") or []) if str(c).strip())

            verified_cnt = sum(1 for c in cited if c in all_db_ids)
            unverified_cnt = len(cited) - verified_cnt
            v_rate = round(verified_cnt / len(cited), 3) if cited else 0.0

            syntheses.append(
                {
                    "chairman_juror_id": ch.id,
                    "chairman_name": ch.display_name,
                    "chairman_family": ch.family,
                    "synthesis": parsed,
                    "verification_rate": v_rate,
                    "unverified_count": unverified_cnt,
                    "raw_response": res,
                }
            )
        except Exception as exc:
            errors.append({"stage": "stage3", "juror_id": ch.id, "error": f"Parse error: {exc}"})

    if not syntheses:
        raise RuntimeError(f"All Strategy Stage 3 chairmen failed: {errors}")

    session_id = f"council_strategy_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    db.save_council_session(
        session_id=session_id,
        target_type="strategy",
        target_id=latest_period,
        title=f"Resource Allocation Strategy Council — {latest_period}",
        label_map=label_map,
        peer_ranking=peer_ranking,
        peer_reviews=peer_reviews,
        syntheses=syntheses,
    )

    return {
        "session_id": session_id,
        "period_label": latest_period,
        "peer_ranking": [
            {
                "position": e["position"],
                "juror_name": e["juror_name"],
                "model_family": e["model_family"],
                "avg_rank": e["avg_rank"],
            }
            for e in peer_ranking
        ],
        "chairmen_completed": [
            {
                "chairman_id": s["chairman_juror_id"],
                "citation_verification_rate": s["verification_rate"],
                "unverified_citations": s["unverified_count"],
            }
            for s in syntheses
        ],
        "errors": errors,
    }
