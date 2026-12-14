from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any


def _normalize_text(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[\u2018\u2019]", "'", text)
    text = re.sub(r"[\u201c\u201d]", '"', text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def verify_quote_against_source(quote: str, source_text: str) -> tuple[bool, float]:
    """
    Deterministically verify whether a model's verbatim quote exists in the raw source text.
    No LLM involved. Returns (is_verified, match_ratio).
    """
    norm_quote = _normalize_text(quote)
    norm_source = _normalize_text(source_text)

    if len(norm_quote) < 12:
        return False, 0.0

    # Exact substring match after whitespace/case normalization
    if norm_quote in norm_source:
        return True, 1.0

    # Strip punctuation for minor hyphenation/LaTeX-formatting tolerance
    alnum_quote = re.sub(r"[^a-z0-9 ]+", " ", norm_quote)
    alnum_quote = re.sub(r"\s+", " ", alnum_quote).strip()
    alnum_source = re.sub(r"[^a-z0-9 ]+", " ", norm_source)
    alnum_source = re.sub(r"\s+", " ", alnum_source).strip()

    if len(alnum_quote) >= 12 and alnum_quote in alnum_source:
        return True, 0.98

    # Sliding token window check to compute best local similarity ratio
    q_tokens = alnum_quote.split()
    s_tokens = alnum_source.split()
    if not q_tokens or not s_tokens:
        return False, 0.0

    win = len(q_tokens)
    best = 0.0
    if len(s_tokens) <= win:
        best = SequenceMatcher(None, alnum_quote, alnum_source).ratio()
    else:
        for i in range(0, len(s_tokens) - win + 1):
            candidate = " ".join(s_tokens[i : i + win])
            ratio = SequenceMatcher(None, alnum_quote, candidate).ratio()
            if ratio > best:
                best = ratio
                if best >= 0.92:
                    break

    return best >= 0.90, round(best, 3)


def verify_verdict_claims(claims: list[dict[str, Any]], title: str, abstract: str) -> tuple[list[dict[str, Any]], float, int]:
    """
    Verify every claim's verbatim quote against the raw stored title + abstract.
    Returns (annotated_claims, verification_rate, unverified_count).
    """
    source_text = f"{title}\n{abstract}"
    verified_claims: list[dict[str, Any]] = []
    verified_count = 0
    unverified_count = 0

    for entry in claims:
        claim_text = str(entry.get("claim", "")).strip()
        quote_text = str(entry.get("verbatim_quote", "")).strip()
        if not claim_text and not quote_text:
            continue
        ok, ratio = verify_quote_against_source(quote_text, source_text)
        if ok:
            verified_count += 1
        else:
            unverified_count += 1
        verified_claims.append(
            {
                "claim": claim_text,
                "verbatim_quote": quote_text,
                "verified": ok,
                "match_ratio": ratio,
            }
        )

    total = verified_count + unverified_count
    rate = round(verified_count / total, 3) if total > 0 else 0.0
    return verified_claims, rate, unverified_count


def compute_disagreement(item_id: str, verdicts: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Compute inter-juror disagreement metrics.
    High disagreement is a PRIMARY SIGNAL — it prevents single-model steering or omission.
    """
    if not verdicts:
        raise ValueError(f"Cannot compute disagreement for item {item_id} with 0 verdicts.")

    juror_count = len(verdicts)
    families = {v["model_family"] for v in verdicts}
    rel_scores = [float(v["robotics_relevance_score"]) for v in verdicts]
    trans_scores = [float(v["transfer_potential_score"]) for v in verdicts]
    nov_scores = [float(v["novelty_score"]) for v in verdicts]

    mean_rel = round(sum(rel_scores) / juror_count, 2)
    mean_trans = round(sum(trans_scores) / juror_count, 2)
    mean_nov = round(sum(nov_scores) / juror_count, 2)

    rel_spread = max(rel_scores) - min(rel_scores)
    trans_spread = max(trans_scores) - min(trans_scores)
    nov_spread = max(nov_scores) - min(nov_scores)
    max_spread = round(max(rel_spread, trans_spread, nov_spread), 2)

    # Pairwise Jaccard disagreement on bottleneck classification
    b_sets = [set(v.get("bottleneck_ids", [])) for v in verdicts]
    jaccard_disagreements: list[float] = []
    for i in range(juror_count):
        for j in range(i + 1, juror_count):
            union = b_sets[i] | b_sets[j]
            if not union:
                jaccard_disagreements.append(0.0)
            else:
                jaccard_disagreements.append(1.0 - (len(b_sets[i] & b_sets[j]) / len(union)))
    avg_jaccard_disagreement = (
        round(sum(jaccard_disagreements) / len(jaccard_disagreements), 3)
        if jaccard_disagreements
        else 0.0
    )

    transfer_flags = {bool(v["is_cross_domain_transfer"]) for v in verdicts}
    transfer_split = len(transfer_flags) > 1

    has_unverified = any(int(v.get("unverified_quote_count", 0)) > 0 for v in verdicts)

    reasons: list[str] = []
    if juror_count == 1:
        reasons.append("Single juror only — run additional model families for blind cross-check.")
    else:
        if rel_spread >= 2.5:
            reasons.append(f"Robotics relevance spread of {rel_spread:.1f} pts ({min(rel_scores):.1f} vs {max(rel_scores):.1f})")
        if trans_spread >= 2.5:
            reasons.append(f"Cross-domain transfer spread of {trans_spread:.1f} pts ({min(trans_scores):.1f} vs {max(trans_scores):.1f})")
        if nov_spread >= 2.5:
            reasons.append(f"Novelty spread of {nov_spread:.1f} pts ({min(nov_scores):.1f} vs {max(nov_scores):.1f})")
        if transfer_split:
            reasons.append("Jurors disagree on whether this is a cross-domain transfer candidate")
        if avg_jaccard_disagreement >= 0.5:
            reasons.append(f"Jurors map paper to different bottlenecks (Jaccard disagreement {avg_jaccard_disagreement:.2f})")
    if has_unverified:
        reasons.append("At least one juror produced an unverified quote against the raw source text")

    # Composite disagreement score on 0..10 scale
    if juror_count == 1:
        disagreement_score = 1.5 if has_unverified else 0.0
    else:
        raw_score = (
            max_spread * 0.70
            + avg_jaccard_disagreement * 2.5
            + (1.5 if transfer_split else 0.0)
            + (1.0 if has_unverified else 0.0)
        )
        disagreement_score = round(min(10.0, raw_score), 2)

    return {
        "item_id": item_id,
        "juror_count": juror_count,
        "family_count": len(families),
        "mean_relevance": mean_rel,
        "mean_transfer": mean_trans,
        "mean_novelty": mean_nov,
        "max_score_spread": max_spread,
        "bottleneck_jaccard_disagreement": avg_jaccard_disagreement,
        "disagreement_score": disagreement_score,
        "has_unverified_quotes": has_unverified,
        "disagreement_reasons": reasons,
    }
