from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

import numpy as np

from robotics_radar.config import Bottleneck

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-/+]{1,}")


def _tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def _phrase_matches(text_lower: str, phrases: list[str]) -> list[str]:
    hits: list[str] = []
    for phrase in phrases:
        p = phrase.lower().strip()
        if not p:
            continue
        # Word-boundary match so short terms don't false-match inside unrelated words
        pattern = r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])"
        if re.search(pattern, text_lower):
            hits.append(phrase)
    return hits


def match_items_to_bottlenecks(
    items: list[dict[str, Any]],
    bottlenecks: list[Bottleneck],
    min_score: float = 0.12,
) -> list[dict[str, Any]]:
    """
    Deterministic, non-LLM cross-domain matcher.
    Combines:
      1. Exact structural primitive phrase hits (domain-independent math/physics/ML/control concepts)
      2. Exact robotics domain term hits
      3. Corpus-weighted TF-IDF cosine similarity between each item and each bottleneck profile

    Crucially, Track B (cross_domain) items can score high purely through `cross_domain_primitives`
    even when they NEVER mention the word "robot".
    """
    if not items or not bottlenecks:
        return []

    # Build corpus IDF over items + bottleneck definitions
    item_docs = [
        _tokenize(f"{it['title']} {it['title']} {it['abstract']}")
        for it in items
    ]
    bn_docs = [
        _tokenize(
            " ".join(
                [
                    b.name,
                    b.description,
                    *b.robotics_terms,
                    *b.cross_domain_primitives,
                    *b.cross_domain_primitives,  # Emphasize domain-independent primitives
                ]
            )
        )
        for b in bottlenecks
    ]

    all_docs = item_docs + bn_docs
    num_docs = len(all_docs)
    df: Counter[str] = Counter()
    for doc in all_docs:
        df.update(set(doc))

    vocab = {tok: idx for idx, tok in enumerate(df.keys())}
    idf = np.array(
        [math.log((1 + num_docs) / (1 + df[tok])) + 1.0 for tok in vocab.keys()],
        dtype=np.float32,
    )

    def _to_unit_tfidf(tokens: list[str]) -> np.ndarray:
        vec = np.zeros(len(vocab), dtype=np.float32)
        if not tokens:
            return vec
        counts = Counter(tokens)
        for tok, cnt in counts.items():
            idx = vocab[tok]
            vec[idx] = (1.0 + math.log(cnt)) * idf[idx]
        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        return vec

    bn_matrix = np.vstack([_to_unit_tfidf(doc) for doc in bn_docs])  # (B, V)

    results: list[dict[str, Any]] = []
    for item, doc_tokens in zip(items, item_docs):
        item_vec = _to_unit_tfidf(doc_tokens)
        cos_scores = bn_matrix @ item_vec  # (B,)
        full_text_lower = f"{item['title']}\n{item['abstract']}".lower()

        for bn_idx, bn in enumerate(bottlenecks):
            robo_hits = _phrase_matches(full_text_lower, bn.robotics_terms)
            prim_hits = _phrase_matches(full_text_lower, bn.cross_domain_primitives)
            cos = float(cos_scores[bn_idx])

            # Phrase hits give strong interpretable signal; TF-IDF adds softer semantic recall
            prim_boost = min(0.55, 0.24 * len(prim_hits))
            robo_boost = min(0.45, 0.20 * len(robo_hits))
            combined = min(1.0, round(cos * 0.85 + prim_boost + robo_boost, 4))

            if combined < min_score and not prim_hits and not robo_hits:
                continue

            # A cross-domain bridge is a non-robotics-track item hitting structural primitives
            is_bridge = item["track"] == "cross_domain" and (len(prim_hits) >= 1 or combined >= 0.20)

            results.append(
                {
                    "item_id": item["id"],
                    "bottleneck_id": bn.id,
                    "score": combined,
                    "is_cross_domain_bridge": is_bridge,
                    "matched_robotics_terms": robo_hits,
                    "matched_primitives": prim_hits,
                    "method": "deterministic_primitive_tfidf",
                }
            )

    return results
