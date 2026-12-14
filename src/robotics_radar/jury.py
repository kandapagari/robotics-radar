from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import httpx

from robotics_radar.config import Bottleneck, JurorConfig, RadarConfig
from robotics_radar.db import RadarDB, utc_now_iso
from robotics_radar.verifier import compute_disagreement, verify_verdict_claims


VERDICT_SCHEMA_DESCRIPTION = """Return ONLY valid JSON (no markdown fences, no commentary) matching this exact structure:
{
  "robotics_relevance_score": 0.0,
  "novelty_score": 0.0,
  "transfer_potential_score": 0.0,
  "actionability_score": 0.0,
  "is_cross_domain_transfer": false,
  "bottleneck_ids": ["bottleneck_id_1"],
  "summary": "2-3 concise sentences summarizing what the work actually does.",
  "core_primitive": "The domain-independent mathematical, algorithmic, physical, or systems primitive.",
  "bridge_hypothesis": "If non-robotics (or adjacent), explain concretely how this primitive transfers to robotics and what bridge is missing. If already robotics, describe the next extension.",
  "embodiment_and_hardware": "Specific robot/hardware/sim mentioned, or 'Not specified in abstract'.",
  "compute_and_data": "Training data/compute scale mentioned, or 'Not specified in abstract'.",
  "claims": [
    {
      "claim": "Specific technical claim or empirical result.",
      "verbatim_quote": "EXACT character-for-character substring copied verbatim from the provided Title or Abstract (at least 15 characters)."
    }
  ],
  "limitations": ["Explicit limitation, missing evaluation, or scaling bottleneck."],
  "skeptic_flags": ["Potential hype, sim-only caveat, unclear baseline, or reason to be cautious."]
}

Scoring guide (0.0 to 10.0):
- robotics_relevance_score: Direct importance to advancing robotics right now.
- transfer_potential_score: Even if the paper NEVER mentions robotics, how strongly could its core primitive unlock a robotics bottleneck (like physics diffusion -> robot action generation)?
- novelty_score: Genuine algorithmic/conceptual/hardware step-change vs incremental tweak.
- actionability_score: Could a focused R&D team build on this within 3-12 months?

CRITICAL VERIFICATION RULE:
Every entry in "claims" MUST include a "verbatim_quote" copied EXACTLY from the provided Title or Abstract. Do NOT paraphrase quotes—an automated verifier checks every quote character-for-character."""


def build_juror_prompt(item: dict[str, Any], bottlenecks: list[Bottleneck]) -> tuple[str, str]:
    bn_lines = "\n".join(f"- {b.id}: {b.name} — {b.description}" for b in bottlenecks)
    system_prompt = (
        "You are an independent, skeptical robotics & AI research juror. "
        "You evaluate each paper strictly on evidence present in the provided source text. "
        "You are running BLIND—no other model sees your evaluation. "
        "Be rigorous, flag limitations honestly, and pay special attention to cross-domain ideas "
        "(from physics, math, control, vision, ML, neuroscience, systems) whose underlying primitive "
        "could unlock a robotics bottleneck even when the paper does not mention robotics."
    )
    abstract_for_prompt = item["abstract"]
    if len(abstract_for_prompt) > 4000:
        abstract_for_prompt = abstract_for_prompt[:4000].rsplit(" ", 1)[0]

    user_prompt = (
        f"Available robotics bottleneck IDs (use only IDs from this list):\n{bn_lines}\n\n"
        f"--- RAW SOURCE ITEM ---\n"
        f"ID: {item['id']}\n"
        f"Source: {item['source']} (track={item['track']})\n"
        f"Categories: {', '.join(item.get('categories', []))}\n"
        f"Published: {item.get('published_at', '')}\n"
        f"Code URL: {item.get('code_url') or 'None'}\n"
        f"Title: {item['title']}\n"
        f"Abstract:\n{abstract_for_prompt}\n"
        f"--- END SOURCE ITEM ---\n\n"
        f"{VERDICT_SCHEMA_DESCRIPTION}"
    )
    return system_prompt, user_prompt


def extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    # Strip markdown code fences if a model wrapped JSON despite instructions
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object from juror, got {type(parsed).__name__}")
    return parsed


def _clamp_score(val: Any) -> float:
    num = float(val)
    return round(max(0.0, min(10.0, num)), 2)


def normalize_and_verify_verdict(
    *,
    item: dict[str, Any],
    parsed: dict[str, Any],
    juror_id: str,
    juror_name: str,
    model_family: str,
    model_name: str,
    origin: str,
    valid_bottleneck_ids: set[str],
    raw_response: str,
) -> dict[str, Any]:
    raw_claims = parsed.get("claims") or []
    if not isinstance(raw_claims, list):
        raise ValueError("Juror verdict 'claims' must be a list.")

    verified_claims, verify_rate, unverified_cnt = verify_verdict_claims(
        raw_claims, title=item["title"], abstract=item["abstract"]
    )

    raw_bns = parsed.get("bottleneck_ids") or []
    clean_bns = [b for b in raw_bns if isinstance(b, str) and b in valid_bottleneck_ids]

    return {
        "item_id": item["id"],
        "juror_id": juror_id,
        "juror_name": juror_name,
        "model_family": model_family,
        "model_name": model_name,
        "origin": origin,
        "evaluated_at": utc_now_iso(),
        "robotics_relevance_score": _clamp_score(parsed["robotics_relevance_score"]),
        "novelty_score": _clamp_score(parsed["novelty_score"]),
        "transfer_potential_score": _clamp_score(parsed["transfer_potential_score"]),
        "actionability_score": _clamp_score(parsed["actionability_score"]),
        "is_cross_domain_transfer": bool(parsed.get("is_cross_domain_transfer", False)),
        "summary": str(parsed.get("summary", "")).strip(),
        "core_primitive": str(parsed.get("core_primitive", "")).strip(),
        "bridge_hypothesis": str(parsed.get("bridge_hypothesis", "")).strip(),
        "embodiment_and_hardware": str(parsed.get("embodiment_and_hardware", "")).strip(),
        "compute_and_data": str(parsed.get("compute_and_data", "")).strip(),
        "claims": verified_claims,
        "limitations": [str(x).strip() for x in (parsed.get("limitations") or []) if str(x).strip()],
        "skeptic_flags": [str(x).strip() for x in (parsed.get("skeptic_flags") or []) if str(x).strip()],
        "bottleneck_ids": clean_bns,
        "quote_verification_rate": verify_rate,
        "unverified_quote_count": unverified_cnt,
        "raw_response": raw_response,
    }


async def call_openai_compatible_juror(
    client: httpx.AsyncClient,
    juror: JurorConfig,
    system_prompt: str,
    user_prompt: str,
) -> str:
    url = f"{juror.base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {juror.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": juror.model,
        "temperature": juror.temperature,
        "max_tokens": juror.max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    resp = await client.post(url, headers=headers, json=payload, timeout=juror.timeout_seconds)
    resp.raise_for_status()
    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"Juror '{juror.id}' returned empty choices.")
    choice = choices[0]
    content = choice.get("message", {}).get("content")
    if not content:
        finish_reason = choice.get("finish_reason")
        usage = data.get("usage", {})
        raise RuntimeError(
            f"Juror '{juror.id}' returned empty content (finish_reason={finish_reason}, usage={usage}). "
            f"Increase max_tokens in config/jurors.yaml if reasoning_tokens exhausted completion budget."
        )
    return str(content)


async def evaluate_items_with_jury(
    cfg: RadarConfig,
    db: RadarDB,
    items: list[dict[str, Any]],
    jurors: list[JurorConfig] | None = None,
) -> dict[str, Any]:
    active_jurors = jurors if jurors is not None else cfg.enabled_jurors()
    if not active_jurors:
        raise RuntimeError("No enabled jurors configured in config/jurors.yaml.")

    # Fail fast if any enabled juror's API key is missing
    for j in active_jurors:
        _ = j.api_key

    valid_bns = {b.id for b in cfg.bottlenecks}
    succeeded = 0
    unverified_total = 0
    errors: list[dict[str, str]] = []

    async with httpx.AsyncClient(follow_redirects=True) as client:
        for item in items:
            system_prompt, user_prompt = build_juror_prompt(item, cfg.bottlenecks)

            # Blind parallel dispatch across all active jurors for this item
            tasks = [
                call_openai_compatible_juror(client, j, system_prompt, user_prompt)
                for j in active_jurors
            ]
            raw_results = await asyncio.gather(*tasks, return_exceptions=True)

            any_saved = False
            for j, res in zip(active_jurors, raw_results):
                if isinstance(res, Exception):
                    errors.append(
                        {
                            "item_id": item["id"],
                            "juror_id": j.id,
                            "error": f"{type(res).__name__}: {res}",
                        }
                    )
                    continue
                try:
                    parsed = extract_json_object(res)
                    verdict = normalize_and_verify_verdict(
                        item=item,
                        parsed=parsed,
                        juror_id=j.id,
                        juror_name=j.display_name,
                        model_family=j.family,
                        model_name=j.model,
                        origin="api_juror",
                        valid_bottleneck_ids=valid_bns,
                        raw_response=res,
                    )
                    db.upsert_verdict(verdict)
                    succeeded += 1
                    unverified_total += verdict["unverified_quote_count"]
                    any_saved = True
                except Exception as exc:
                    errors.append(
                        {
                            "item_id": item["id"],
                            "juror_id": j.id,
                            "error": f"Parse/verify error ({type(exc).__name__}): {exc}",
                        }
                    )

            if any_saved:
                verdicts = db.get_verdicts_for_item(item["id"])
                db.upsert_disagreement(compute_disagreement(item["id"], verdicts))

    return {
        "items_attempted": len(items),
        "jurors": [j.id for j in active_jurors],
        "verdicts_saved": succeeded,
        "unverified_quotes": unverified_total,
        "errors": errors,
    }


def export_cursor_batch(
    cfg: RadarConfig,
    db: RadarDB,
    out_path: Path,
    limit: int = 15,
    include_high_disagreement: bool = True,
) -> dict[str, Any]:
    """
    Export a self-contained blind evaluation batch for Cursor multi-model subagents
    (e.g., GPT, Gemini, Claude, Grok running independently in parallel).
    """
    candidates = db.query_radar_items(sort_by="match", limit=limit * 3)
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()

    if include_high_disagreement:
        disagreed = db.query_radar_items(sort_by="disagreement", only_evaluated=True, limit=max(5, limit // 3))
        for it in disagreed:
            if it["disagreement"] and it["disagreement"]["disagreement_score"] >= 2.0:
                selected.append(it)
                seen.add(it["id"])

    # Balance Track A (direct) and Track B (cross-domain bridges)
    bridges = [c for c in candidates if c["is_cross_domain_bridge"] and c["id"] not in seen]
    directs = [c for c in candidates if c["track"] == "direct" and c["id"] not in seen]

    for bucket in (bridges[: limit // 2], directs[: limit // 2], candidates):
        for it in bucket:
            if len(selected) >= limit:
                break
            if it["id"] not in seen:
                selected.append(it)
                seen.add(it["id"])

    batch_payload = {
        "exported_at": utc_now_iso(),
        "instructions": (
            "BLIND MULTI-MODEL JURY PROTOCOL: Run 2-3 independent subagents from DIFFERENT model families "
            "(e.g., GPT + Gemini + Claude/Grok). Each subagent MUST read ONLY this batch file—never another "
            "subagent's verdicts. Each subagent writes a JSON file with structure: "
            "{juror_id, juror_name, model_family, model_name, verdicts: [{item_id, ...verdict fields...}]}. "
            "Then import every file via `uv run radar import-verdicts <file.json>`."
        ),
        "verdict_schema": VERDICT_SCHEMA_DESCRIPTION,
        "bottlenecks": [
            {"id": b.id, "name": b.name, "description": b.description}
            for b in cfg.bottlenecks
        ],
        "items": [
            {
                "id": it["id"],
                "source": it["source"],
                "track": it["track"],
                "title": it["title"],
                "published_at": it["published_at"],
                "url": it["url"],
                "code_url": it["code_url"],
                "categories": it["categories"],
                "abstract": it["abstract"],
                "deterministic_matches": it["bottleneck_matches"],
            }
            for it in selected
        ],
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(batch_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"out_path": str(out_path), "item_count": len(selected)}


def import_verdicts_file(cfg: RadarConfig, db: RadarDB, path: Path) -> dict[str, Any]:
    """
    Import blind verdicts generated by Cursor multi-model subagents (or external models),
    run deterministic verbatim-quote verification against the raw stored items in SQLite,
    and recompute inter-juror disagreement metrics.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "verdicts" not in data:
        raise ValueError(f"Expected JSON object with top-level 'verdicts' list in {path}.")

    juror_id = str(data["juror_id"]).strip()
    juror_name = str(data.get("juror_name") or juror_id).strip()
    model_family = str(data["model_family"]).strip()
    model_name = str(data.get("model_name") or juror_id).strip()
    origin = str(data.get("origin") or "cursor_subagent").strip()

    valid_bns = {b.id for b in cfg.bottlenecks}
    imported = 0
    unverified_total = 0
    missing_items: list[str] = []

    for entry in data["verdicts"]:
        item_id = str(entry["item_id"]).strip()
        item = db.get_item(item_id)
        if item is None:
            missing_items.append(item_id)
            continue

        verdict = normalize_and_verify_verdict(
            item=item,
            parsed=entry,
            juror_id=juror_id,
            juror_name=juror_name,
            model_family=model_family,
            model_name=model_name,
            origin=origin,
            valid_bottleneck_ids=valid_bns,
            raw_response=json.dumps(entry, ensure_ascii=False),
        )
        db.upsert_verdict(verdict)
        verdicts = db.get_verdicts_for_item(item_id)
        db.upsert_disagreement(compute_disagreement(item_id, verdicts))
        imported += 1
        unverified_total += verdict["unverified_quote_count"]

    return {
        "juror_id": juror_id,
        "model_family": model_family,
        "imported": imported,
        "unverified_quotes": unverified_total,
        "missing_items": missing_items,
    }


def check_juror_models(cfg: RadarConfig) -> list[dict[str, Any]]:
    """Verify connectivity and list models exposed by configured OpenAI-compatible endpoints."""
    results: list[dict[str, Any]] = []
    seen_endpoints: set[tuple[str, str]] = set()
    for j in cfg.jurors:
        key = j.api_key  # Raises explicitly if missing
        ep = (j.base_url, j.api_key_env)
        if ep in seen_endpoints:
            continue
        seen_endpoints.add(ep)
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            resp = client.get(
                f"{j.base_url}/models",
                headers={"Authorization": f"Bearer {key}"},
            )
            resp.raise_for_status()
            payload = resp.json()
            model_ids = [m.get("id") for m in payload.get("data", []) if isinstance(m, dict)]
            results.append({"base_url": j.base_url, "models": model_ids})
    return results
