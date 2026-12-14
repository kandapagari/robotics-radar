from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    track TEXT NOT NULL CHECK(track IN ('direct', 'cross_domain')),
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    published_at TEXT NOT NULL,
    url TEXT NOT NULL,
    pdf_url TEXT,
    code_url TEXT,
    categories TEXT NOT NULL,
    abstract TEXT NOT NULL,
    raw_metadata TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_source_track ON items(source, track);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    item_id UNINDEXED,
    title,
    abstract,
    categories,
    tokenize='porter unicode61'
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    fetched_count INTEGER NOT NULL,
    inserted_count INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('ok', 'error')),
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS bottleneck_matches (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    bottleneck_id TEXT NOT NULL,
    score REAL NOT NULL,
    is_cross_domain_bridge INTEGER NOT NULL,
    matched_robotics_terms TEXT NOT NULL,
    matched_primitives TEXT NOT NULL,
    method TEXT NOT NULL,
    computed_at TEXT NOT NULL,
    PRIMARY KEY (item_id, bottleneck_id)
);

CREATE INDEX IF NOT EXISTS idx_bm_score ON bottleneck_matches(score DESC);
CREATE INDEX IF NOT EXISTS idx_bm_bottleneck ON bottleneck_matches(bottleneck_id, score DESC);

CREATE TABLE IF NOT EXISTS juror_verdicts (
    item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    juror_id TEXT NOT NULL,
    juror_name TEXT NOT NULL,
    model_family TEXT NOT NULL,
    model_name TEXT NOT NULL,
    origin TEXT NOT NULL,
    evaluated_at TEXT NOT NULL,
    robotics_relevance_score REAL NOT NULL,
    novelty_score REAL NOT NULL,
    transfer_potential_score REAL NOT NULL,
    actionability_score REAL NOT NULL,
    is_cross_domain_transfer INTEGER NOT NULL,
    summary TEXT NOT NULL,
    core_primitive TEXT NOT NULL,
    bridge_hypothesis TEXT NOT NULL,
    embodiment_and_hardware TEXT NOT NULL,
    compute_and_data TEXT NOT NULL,
    claims_json TEXT NOT NULL,
    limitations_json TEXT NOT NULL,
    skeptic_flags_json TEXT NOT NULL,
    bottleneck_ids_json TEXT NOT NULL,
    quote_verification_rate REAL NOT NULL,
    unverified_quote_count INTEGER NOT NULL,
    raw_response TEXT NOT NULL,
    PRIMARY KEY (item_id, juror_id)
);

CREATE INDEX IF NOT EXISTS idx_verdicts_item ON juror_verdicts(item_id);

CREATE TABLE IF NOT EXISTS item_disagreements (
    item_id TEXT PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    juror_count INTEGER NOT NULL,
    family_count INTEGER NOT NULL,
    mean_relevance REAL NOT NULL,
    mean_transfer REAL NOT NULL,
    mean_novelty REAL NOT NULL,
    max_score_spread REAL NOT NULL,
    bottleneck_jaccard_disagreement REAL NOT NULL,
    disagreement_score REAL NOT NULL,
    has_unverified_quotes INTEGER NOT NULL,
    disagreement_reasons_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_disagreement_score ON item_disagreements(disagreement_score DESC);

CREATE TABLE IF NOT EXISTS strategic_briefs (
    id TEXT PRIMARY KEY,
    period_label TEXT NOT NULL,
    window_days INTEGER NOT NULL,
    juror_id TEXT NOT NULL,
    juror_name TEXT NOT NULL,
    model_family TEXT NOT NULL,
    created_at TEXT NOT NULL,
    brief_json TEXT NOT NULL,
    verified_citation_rate REAL NOT NULL,
    raw_response TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS council_sessions (
    id TEXT PRIMARY KEY,
    target_type TEXT NOT NULL CHECK(target_type IN ('item', 'strategy')),
    target_id TEXT NOT NULL,
    title TEXT NOT NULL,
    label_map_json TEXT NOT NULL,
    peer_ranking_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_council_target ON council_sessions(target_type, target_id);

CREATE TABLE IF NOT EXISTS council_peer_reviews (
    session_id TEXT NOT NULL REFERENCES council_sessions(id) ON DELETE CASCADE,
    reviewer_juror_id TEXT NOT NULL,
    reviewer_name TEXT NOT NULL,
    reviewer_family TEXT NOT NULL,
    ranking_json TEXT NOT NULL,
    reviews_json TEXT NOT NULL,
    rationale TEXT NOT NULL,
    self_ranked_first INTEGER NOT NULL,
    raw_response TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (session_id, reviewer_juror_id)
);

CREATE TABLE IF NOT EXISTS council_syntheses (
    session_id TEXT NOT NULL REFERENCES council_sessions(id) ON DELETE CASCADE,
    chairman_juror_id TEXT NOT NULL,
    chairman_name TEXT NOT NULL,
    chairman_family TEXT NOT NULL,
    synthesis_json TEXT NOT NULL,
    verification_rate REAL NOT NULL,
    unverified_count INTEGER NOT NULL,
    raw_response TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (session_id, chairman_juror_id)
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def compute_content_hash(title: str, abstract: str) -> str:
    payload = f"{title.strip()}\n\n{abstract.strip()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class RadarDB:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def upsert_item(self, item: dict[str, Any]) -> bool:
        """Insert or update an item. Returns True if newly inserted."""
        now = utc_now_iso()
        content_hash = compute_content_hash(item["title"], item["abstract"])
        authors_json = json.dumps(item.get("authors", []), ensure_ascii=False)
        categories_json = json.dumps(item.get("categories", []), ensure_ascii=False)
        raw_meta_json = json.dumps(item.get("raw_metadata", {}), ensure_ascii=False)

        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id, source, track, title, abstract, categories FROM items WHERE id = ?",
                (item["id"],),
            ).fetchone()

            if existing is None:
                conn.execute(
                    """
                    INSERT INTO items (
                        id, source, track, title, authors, published_at, url,
                        pdf_url, code_url, categories, abstract, raw_metadata,
                        content_hash, ingested_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        item["source"],
                        item["track"],
                        item["title"].strip(),
                        authors_json,
                        item["published_at"],
                        item["url"],
                        item.get("pdf_url"),
                        item.get("code_url"),
                        categories_json,
                        item["abstract"].strip(),
                        raw_meta_json,
                        content_hash,
                        now,
                    ),
                )
                conn.execute(
                    "INSERT INTO items_fts (item_id, title, abstract, categories) VALUES (?, ?, ?, ?)",
                    (
                        item["id"],
                        item["title"].strip(),
                        item["abstract"].strip(),
                        " ".join(item.get("categories", [])),
                    ),
                )
                return True

            # Upgrade track to 'direct' if seen in a direct robotics source
            merged_track = "direct" if (existing["track"] == "direct" or item["track"] == "direct") else "cross_domain"
            # Refresh title/abstract if re-ingested from the same source or if the new text is richer
            new_title = item["title"].strip()
            merged_title = (
                new_title
                if (existing["source"] == item["source"] or len(new_title) > len(existing["title"]))
                else existing["title"]
            )
            new_abstract = item["abstract"].strip()
            merged_abstract = (
                new_abstract
                if (existing["source"] == item["source"] or len(new_abstract) > len(existing["abstract"]))
                else existing["abstract"]
            )
            merged_hash = compute_content_hash(merged_title, merged_abstract)
            conn.execute(
                """
                UPDATE items
                SET track = ?,
                    title = ?,
                    abstract = ?,
                    content_hash = ?,
                    code_url = COALESCE(code_url, ?),
                    pdf_url = COALESCE(pdf_url, ?),
                    raw_metadata = ?
                WHERE id = ?
                """,
                (
                    merged_track,
                    merged_title,
                    merged_abstract,
                    merged_hash,
                    item.get("code_url"),
                    item.get("pdf_url"),
                    raw_meta_json,
                    item["id"],
                ),
            )
            if merged_title != existing["title"] or merged_abstract != existing["abstract"]:
                existing_categories = json.loads(existing["categories"])
                conn.execute("DELETE FROM items_fts WHERE item_id = ?", (item["id"],))
                conn.execute(
                    "INSERT INTO items_fts (item_id, title, abstract, categories) VALUES (?, ?, ?, ?)",
                    (
                        item["id"],
                        merged_title,
                        merged_abstract,
                        " ".join(existing_categories),
                    ),
                )
            return False

    def record_ingestion_run(
        self,
        source: str,
        started_at: str,
        fetched_count: int,
        inserted_count: int,
        status: str,
        error_message: str | None = None,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO ingestion_runs (
                    source, started_at, finished_at, fetched_count,
                    inserted_count, status, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source,
                    started_at,
                    utc_now_iso(),
                    fetched_count,
                    inserted_count,
                    status,
                    error_message,
                ),
            )

    def get_all_items(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM items ORDER BY published_at DESC, ingested_at DESC"
            ).fetchall()
        return [self._deserialize_item(r) for r in rows]

    def get_item(self, item_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return self._deserialize_item(row) if row else None

    def get_item_enriched(self, item_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT
                    i.*,
                    COALESCE(bm.max_score, 0.0) AS top_match_score,
                    COALESCE(bm.is_bridge, 0) AS is_cross_domain_bridge,
                    d.juror_count,
                    d.family_count,
                    d.mean_relevance,
                    d.mean_transfer,
                    d.mean_novelty,
                    d.max_score_spread,
                    d.disagreement_score,
                    d.has_unverified_quotes,
                    d.disagreement_reasons_json
                FROM items i
                LEFT JOIN (
                    SELECT item_id, MAX(score) AS max_score, MAX(is_cross_domain_bridge) AS is_bridge
                    FROM bottleneck_matches
                    WHERE item_id = ?
                    GROUP BY item_id
                ) bm ON bm.item_id = i.id
                LEFT JOIN item_disagreements d ON d.item_id = i.id
                WHERE i.id = ?
                """,
                (item_id, item_id),
            ).fetchone()
            if row is None:
                return None
            mrows = conn.execute(
                "SELECT * FROM bottleneck_matches WHERE item_id = ? ORDER BY score DESC",
                (item_id,),
            ).fetchall()

        item = self._deserialize_item(row)
        item["top_match_score"] = float(row["top_match_score"] or 0.0)
        item["is_cross_domain_bridge"] = bool(row["is_cross_domain_bridge"])
        item["bottleneck_matches"] = [
            {
                "bottleneck_id": mr["bottleneck_id"],
                "score": mr["score"],
                "is_cross_domain_bridge": bool(mr["is_cross_domain_bridge"]),
                "matched_robotics_terms": json.loads(mr["matched_robotics_terms"]),
                "matched_primitives": json.loads(mr["matched_primitives"]),
            }
            for mr in mrows
        ]
        item["disagreement"] = (
            {
                "juror_count": row["juror_count"],
                "family_count": row["family_count"],
                "mean_relevance": row["mean_relevance"],
                "mean_transfer": row["mean_transfer"],
                "mean_novelty": row["mean_novelty"],
                "max_score_spread": row["max_score_spread"],
                "disagreement_score": row["disagreement_score"],
                "has_unverified_quotes": bool(row["has_unverified_quotes"]),
                "reasons": json.loads(row["disagreement_reasons_json"] or "[]"),
            }
            if row["juror_count"] is not None
            else None
        )
        return item

    def replace_bottleneck_matches(self, matches: list[dict[str, Any]]) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute("DELETE FROM bottleneck_matches")
            conn.executemany(
                """
                INSERT INTO bottleneck_matches (
                    item_id, bottleneck_id, score, is_cross_domain_bridge,
                    matched_robotics_terms, matched_primitives, method, computed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        m["item_id"],
                        m["bottleneck_id"],
                        float(m["score"]),
                        1 if m["is_cross_domain_bridge"] else 0,
                        json.dumps(m["matched_robotics_terms"], ensure_ascii=False),
                        json.dumps(m["matched_primitives"], ensure_ascii=False),
                        m["method"],
                        now,
                    )
                    for m in matches
                ],
            )

    def upsert_verdict(self, verdict: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO juror_verdicts (
                    item_id, juror_id, juror_name, model_family, model_name,
                    origin, evaluated_at, robotics_relevance_score, novelty_score,
                    transfer_potential_score, actionability_score, is_cross_domain_transfer,
                    summary, core_primitive, bridge_hypothesis, embodiment_and_hardware,
                    compute_and_data, claims_json, limitations_json, skeptic_flags_json,
                    bottleneck_ids_json, quote_verification_rate, unverified_quote_count,
                    raw_response
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id, juror_id) DO UPDATE SET
                    juror_name = excluded.juror_name,
                    model_family = excluded.model_family,
                    model_name = excluded.model_name,
                    origin = excluded.origin,
                    evaluated_at = excluded.evaluated_at,
                    robotics_relevance_score = excluded.robotics_relevance_score,
                    novelty_score = excluded.novelty_score,
                    transfer_potential_score = excluded.transfer_potential_score,
                    actionability_score = excluded.actionability_score,
                    is_cross_domain_transfer = excluded.is_cross_domain_transfer,
                    summary = excluded.summary,
                    core_primitive = excluded.core_primitive,
                    bridge_hypothesis = excluded.bridge_hypothesis,
                    embodiment_and_hardware = excluded.embodiment_and_hardware,
                    compute_and_data = excluded.compute_and_data,
                    claims_json = excluded.claims_json,
                    limitations_json = excluded.limitations_json,
                    skeptic_flags_json = excluded.skeptic_flags_json,
                    bottleneck_ids_json = excluded.bottleneck_ids_json,
                    quote_verification_rate = excluded.quote_verification_rate,
                    unverified_quote_count = excluded.unverified_quote_count,
                    raw_response = excluded.raw_response
                """,
                (
                    verdict["item_id"],
                    verdict["juror_id"],
                    verdict["juror_name"],
                    verdict["model_family"],
                    verdict["model_name"],
                    verdict["origin"],
                    verdict.get("evaluated_at") or utc_now_iso(),
                    float(verdict["robotics_relevance_score"]),
                    float(verdict["novelty_score"]),
                    float(verdict["transfer_potential_score"]),
                    float(verdict["actionability_score"]),
                    1 if verdict["is_cross_domain_transfer"] else 0,
                    verdict["summary"],
                    verdict["core_primitive"],
                    verdict["bridge_hypothesis"],
                    verdict["embodiment_and_hardware"],
                    verdict["compute_and_data"],
                    json.dumps(verdict["claims"], ensure_ascii=False),
                    json.dumps(verdict["limitations"], ensure_ascii=False),
                    json.dumps(verdict["skeptic_flags"], ensure_ascii=False),
                    json.dumps(verdict["bottleneck_ids"], ensure_ascii=False),
                    float(verdict["quote_verification_rate"]),
                    int(verdict["unverified_quote_count"]),
                    verdict["raw_response"],
                ),
            )

    def get_verdicts_for_item(self, item_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM juror_verdicts WHERE item_id = ? ORDER BY juror_id",
                (item_id,),
            ).fetchall()
        return [self._deserialize_verdict(r) for r in rows]

    def upsert_disagreement(self, d: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO item_disagreements (
                    item_id, juror_count, family_count, mean_relevance,
                    mean_transfer, mean_novelty, max_score_spread,
                    bottleneck_jaccard_disagreement, disagreement_score,
                    has_unverified_quotes, disagreement_reasons_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(item_id) DO UPDATE SET
                    juror_count = excluded.juror_count,
                    family_count = excluded.family_count,
                    mean_relevance = excluded.mean_relevance,
                    mean_transfer = excluded.mean_transfer,
                    mean_novelty = excluded.mean_novelty,
                    max_score_spread = excluded.max_score_spread,
                    bottleneck_jaccard_disagreement = excluded.bottleneck_jaccard_disagreement,
                    disagreement_score = excluded.disagreement_score,
                    has_unverified_quotes = excluded.has_unverified_quotes,
                    disagreement_reasons_json = excluded.disagreement_reasons_json,
                    updated_at = excluded.updated_at
                """,
                (
                    d["item_id"],
                    int(d["juror_count"]),
                    int(d["family_count"]),
                    float(d["mean_relevance"]),
                    float(d["mean_transfer"]),
                    float(d["mean_novelty"]),
                    float(d["max_score_spread"]),
                    float(d["bottleneck_jaccard_disagreement"]),
                    float(d["disagreement_score"]),
                    1 if d["has_unverified_quotes"] else 0,
                    json.dumps(d["disagreement_reasons"], ensure_ascii=False),
                    utc_now_iso(),
                ),
            )

    def save_strategic_brief(self, brief: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO strategic_briefs (
                    id, period_label, window_days, juror_id, juror_name,
                    model_family, created_at, brief_json, verified_citation_rate,
                    raw_response
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    brief["id"],
                    brief["period_label"],
                    int(brief["window_days"]),
                    brief["juror_id"],
                    brief["juror_name"],
                    brief["model_family"],
                    brief.get("created_at") or utc_now_iso(),
                    json.dumps(brief["brief"], ensure_ascii=False),
                    float(brief["verified_citation_rate"]),
                    brief["raw_response"],
                ),
            )

    def get_strategic_briefs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM strategic_briefs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["brief"] = json.loads(d.pop("brief_json"))
            out.append(d)
        return out

    def save_council_session(
        self,
        *,
        session_id: str,
        target_type: str,
        target_id: str,
        title: str,
        label_map: dict[str, dict[str, str]],
        peer_ranking: list[dict[str, Any]],
        peer_reviews: list[dict[str, Any]],
        syntheses: list[dict[str, Any]],
    ) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO council_sessions (
                    id, target_type, target_id, title, label_map_json, peer_ranking_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    target_type,
                    target_id,
                    title,
                    json.dumps(label_map, ensure_ascii=False),
                    json.dumps(peer_ranking, ensure_ascii=False),
                    now,
                ),
            )
            for pr in peer_reviews:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO council_peer_reviews (
                        session_id, reviewer_juror_id, reviewer_name, reviewer_family,
                        ranking_json, reviews_json, rationale, self_ranked_first,
                        raw_response, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        pr["reviewer_juror_id"],
                        pr["reviewer_name"],
                        pr["reviewer_family"],
                        json.dumps(pr["ranking"], ensure_ascii=False),
                        json.dumps(pr["reviews"], ensure_ascii=False),
                        pr["rationale"],
                        1 if pr["self_ranked_first"] else 0,
                        pr["raw_response"],
                        now,
                    ),
                )
            for syn in syntheses:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO council_syntheses (
                        session_id, chairman_juror_id, chairman_name, chairman_family,
                        synthesis_json, verification_rate, unverified_count, raw_response, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        syn["chairman_juror_id"],
                        syn["chairman_name"],
                        syn["chairman_family"],
                        json.dumps(syn["synthesis"], ensure_ascii=False),
                        float(syn["verification_rate"]),
                        int(syn["unverified_count"]),
                        syn["raw_response"],
                        now,
                    ),
                )

    def get_council_sessions(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            sessions = conn.execute(
                "SELECT * FROM council_sessions ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for s in sessions:
                sid = s["id"]
                prs = conn.execute(
                    "SELECT * FROM council_peer_reviews WHERE session_id = ? ORDER BY reviewer_juror_id",
                    (sid,),
                ).fetchall()
                syns = conn.execute(
                    "SELECT * FROM council_syntheses WHERE session_id = ? ORDER BY chairman_juror_id",
                    (sid,),
                ).fetchall()
                out.append(
                    {
                        "id": sid,
                        "target_type": s["target_type"],
                        "target_id": s["target_id"],
                        "title": s["title"],
                        "label_map": json.loads(s["label_map_json"]),
                        "peer_ranking": json.loads(s["peer_ranking_json"]),
                        "created_at": s["created_at"],
                        "peer_reviews": [
                            {
                                "reviewer_juror_id": r["reviewer_juror_id"],
                                "reviewer_name": r["reviewer_name"],
                                "reviewer_family": r["reviewer_family"],
                                "ranking": json.loads(r["ranking_json"]),
                                "reviews": json.loads(r["reviews_json"]),
                                "rationale": r["rationale"],
                                "self_ranked_first": bool(r["self_ranked_first"]),
                            }
                            for r in prs
                        ],
                        "syntheses": [
                            {
                                "chairman_juror_id": r["chairman_juror_id"],
                                "chairman_name": r["chairman_name"],
                                "chairman_family": r["chairman_family"],
                                "synthesis": json.loads(r["synthesis_json"]),
                                "verification_rate": r["verification_rate"],
                                "unverified_count": r["unverified_count"],
                            }
                            for r in syns
                        ],
                    }
                )
        return out

    def get_council_leaderboard(self) -> list[dict[str, Any]]:
        """Aggregate anonymized peer-review performance and self-preference bias per model family."""
        sessions = self.get_council_sessions(limit=200)
        stats: dict[str, dict[str, Any]] = {}

        for s in sessions:
            for rank_entry in s["peer_ranking"]:
                jid = rank_entry["juror_id"]
                rec = stats.setdefault(
                    jid,
                    {
                        "juror_id": jid,
                        "juror_name": rank_entry["juror_name"],
                        "model_family": rank_entry["model_family"],
                        "sessions_reviewed": 0,
                        "rank_sum": 0.0,
                        "first_place_wins": 0,
                        "reviews_cast": 0,
                        "self_ranked_first_count": 0,
                    },
                )
                rec["sessions_reviewed"] += 1
                rec["rank_sum"] += float(rank_entry["avg_rank"])
                if rank_entry.get("position") == 1:
                    rec["first_place_wins"] += 1

            for pr in s["peer_reviews"]:
                jid = pr["reviewer_juror_id"]
                rec = stats.setdefault(
                    jid,
                    {
                        "juror_id": jid,
                        "juror_name": pr["reviewer_name"],
                        "model_family": pr["reviewer_family"],
                        "sessions_reviewed": 0,
                        "rank_sum": 0.0,
                        "first_place_wins": 0,
                        "reviews_cast": 0,
                        "self_ranked_first_count": 0,
                    },
                )
                rec["reviews_cast"] += 1
                if pr["self_ranked_first"]:
                    rec["self_ranked_first_count"] += 1

        # Attach average quote verification rate from Stage 1 verdicts
        with self.connect() as conn:
            qvr_map = {
                r["juror_id"]: round(float(r["avg_qvr"]), 3)
                for r in conn.execute(
                    "SELECT juror_id, AVG(quote_verification_rate) AS avg_qvr FROM juror_verdicts GROUP BY juror_id"
                ).fetchall()
            }

        leaderboard = []
        for jid, rec in stats.items():
            n = rec["sessions_reviewed"]
            casts = rec["reviews_cast"]
            leaderboard.append(
                {
                    "juror_id": jid,
                    "juror_name": rec["juror_name"],
                    "model_family": rec["model_family"],
                    "sessions_reviewed": n,
                    "avg_peer_rank": round(rec["rank_sum"] / n, 2) if n else None,
                    "first_place_wins": rec["first_place_wins"],
                    "self_preference_rate": round(rec["self_ranked_first_count"] / casts, 2) if casts else None,
                    "avg_quote_verification_rate": qvr_map.get(jid),
                }
            )
        leaderboard.sort(key=lambda x: (x["avg_peer_rank"] if x["avg_peer_rank"] is not None else 999.0))
        return leaderboard

    def get_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            total_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            direct_items = conn.execute(
                "SELECT COUNT(*) FROM items WHERE track = 'direct'"
            ).fetchone()[0]
            cross_items = conn.execute(
                "SELECT COUNT(*) FROM items WHERE track = 'cross_domain'"
            ).fetchone()[0]
            bridge_items = conn.execute(
                "SELECT COUNT(DISTINCT item_id) FROM bottleneck_matches WHERE is_cross_domain_bridge = 1"
            ).fetchone()[0]
            verdict_count = conn.execute("SELECT COUNT(*) FROM juror_verdicts").fetchone()[0]
            evaluated_items = conn.execute(
                "SELECT COUNT(DISTINCT item_id) FROM juror_verdicts"
            ).fetchone()[0]
            high_disagreement = conn.execute(
                "SELECT COUNT(*) FROM item_disagreements WHERE disagreement_score >= 3.0"
            ).fetchone()[0]
            unverified_items = conn.execute(
                "SELECT COUNT(*) FROM item_disagreements WHERE has_unverified_quotes = 1"
            ).fetchone()[0]
            by_source = {
                r["source"]: r["cnt"]
                for r in conn.execute(
                    "SELECT source, COUNT(*) as cnt FROM items GROUP BY source ORDER BY cnt DESC"
                ).fetchall()
            }
            recent_runs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM ingestion_runs ORDER BY id DESC LIMIT 12"
                ).fetchall()
            ]
        return {
            "total_items": total_items,
            "direct_items": direct_items,
            "cross_domain_items": cross_items,
            "cross_domain_bridges": bridge_items,
            "verdict_count": verdict_count,
            "evaluated_items": evaluated_items,
            "high_disagreement_items": high_disagreement,
            "unverified_quote_items": unverified_items,
            "by_source": by_source,
            "recent_runs": recent_runs,
        }

    def query_radar_items(
        self,
        *,
        q: str | None = None,
        track: str | None = None,
        source: str | None = None,
        bottleneck_id: str | None = None,
        only_bridges: bool = False,
        only_evaluated: bool = False,
        sort_by: str = "score",
        limit: int = 80,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if q and q.strip():
            # Sanitize FTS5 query cleanly: escape internal quotes and skip empty tokens
            tokens: list[str] = []
            for raw_tok in q.strip().split():
                cleaned = raw_tok.strip('"').strip()
                if cleaned:
                    escaped = cleaned.replace('"', '""')
                    tokens.append(f'"{escaped}"')
            if tokens:
                fts_query = " AND ".join(tokens)
                clauses.append("i.id IN (SELECT item_id FROM items_fts WHERE items_fts MATCH ?)")
                params.append(fts_query)
        if track in ("direct", "cross_domain"):
            clauses.append("i.track = ?")
            params.append(track)
        if source:
            clauses.append("i.source = ?")
            params.append(source)
        if bottleneck_id:
            clauses.append(
                "i.id IN (SELECT item_id FROM bottleneck_matches WHERE bottleneck_id = ?)"
            )
            params.append(bottleneck_id)
        if only_bridges:
            clauses.append(
                "i.id IN (SELECT item_id FROM bottleneck_matches WHERE is_cross_domain_bridge = 1)"
            )
        if only_evaluated:
            clauses.append("i.id IN (SELECT DISTINCT item_id FROM juror_verdicts)")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        order_map = {
            "score": "COALESCE(d.mean_relevance, 0) * 0.45 + COALESCE(d.mean_transfer, 0) * 0.35 + COALESCE(bm.max_score, 0) * 10.0 DESC, i.published_at DESC",
            "disagreement": "COALESCE(d.disagreement_score, -1) DESC, COALESCE(d.juror_count, 0) DESC, i.published_at DESC",
            "recent": "i.published_at DESC, i.ingested_at DESC",
            "match": "COALESCE(bm.max_score, 0) DESC, i.published_at DESC",
        }
        order_sql = order_map.get(sort_by, order_map["score"])

        sql = f"""
        SELECT
            i.*,
            COALESCE(bm.max_score, 0.0) AS top_match_score,
            COALESCE(bm.is_bridge, 0) AS is_cross_domain_bridge,
            d.juror_count,
            d.family_count,
            d.mean_relevance,
            d.mean_transfer,
            d.mean_novelty,
            d.max_score_spread,
            d.disagreement_score,
            d.has_unverified_quotes,
            d.disagreement_reasons_json
        FROM items i
        LEFT JOIN (
            SELECT item_id, MAX(score) AS max_score, MAX(is_cross_domain_bridge) AS is_bridge
            FROM bottleneck_matches
            GROUP BY item_id
        ) bm ON bm.item_id = i.id
        LEFT JOIN item_disagreements d ON d.item_id = i.id
        {where_sql}
        ORDER BY {order_sql}
        LIMIT ?
        """
        params.append(limit)

        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            item_ids = [r["id"] for r in rows]
            matches_by_item: dict[str, list[dict[str, Any]]] = {iid: [] for iid in item_ids}
            if item_ids:
                placeholders = ",".join("?" for _ in item_ids)
                mrows = conn.execute(
                    f"""
                    SELECT * FROM bottleneck_matches
                    WHERE item_id IN ({placeholders})
                    ORDER BY score DESC
                    """,
                    item_ids,
                ).fetchall()
                for mr in mrows:
                    matches_by_item[mr["item_id"]].append(
                        {
                            "bottleneck_id": mr["bottleneck_id"],
                            "score": mr["score"],
                            "is_cross_domain_bridge": bool(mr["is_cross_domain_bridge"]),
                            "matched_robotics_terms": json.loads(mr["matched_robotics_terms"]),
                            "matched_primitives": json.loads(mr["matched_primitives"]),
                        }
                    )

        results = []
        for r in rows:
            item = self._deserialize_item(r)
            item["top_match_score"] = float(r["top_match_score"] or 0.0)
            item["is_cross_domain_bridge"] = bool(r["is_cross_domain_bridge"])
            item["bottleneck_matches"] = matches_by_item.get(item["id"], [])
            item["disagreement"] = (
                {
                    "juror_count": r["juror_count"],
                    "family_count": r["family_count"],
                    "mean_relevance": r["mean_relevance"],
                    "mean_transfer": r["mean_transfer"],
                    "mean_novelty": r["mean_novelty"],
                    "max_score_spread": r["max_score_spread"],
                    "disagreement_score": r["disagreement_score"],
                    "has_unverified_quotes": bool(r["has_unverified_quotes"]),
                    "reasons": json.loads(r["disagreement_reasons_json"] or "[]"),
                }
                if r["juror_count"] is not None
                else None
            )
            results.append(item)
        return results

    def get_recall_audit(self, limit: int = 40) -> dict[str, Any]:
        """Return items that models scored low OR deterministic matcher didn't prioritize, so nothing is silently buried."""
        with self.connect() as conn:
            low_scored_rows = conn.execute(
                """
                SELECT i.*, d.mean_relevance, d.mean_transfer, d.disagreement_score, d.juror_count
                FROM items i
                JOIN item_disagreements d ON d.item_id = i.id
                WHERE d.mean_relevance < 5.0 AND d.mean_transfer < 5.0
                ORDER BY d.mean_relevance ASC, i.published_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

            unmatched_rows = conn.execute(
                """
                SELECT i.*
                FROM items i
                LEFT JOIN bottleneck_matches bm ON bm.item_id = i.id
                WHERE bm.item_id IS NULL
                ORDER BY i.published_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        low_scored = []
        for r in low_scored_rows:
            item = self._deserialize_item(r)
            item["mean_relevance"] = r["mean_relevance"]
            item["mean_transfer"] = r["mean_transfer"]
            item["disagreement_score"] = r["disagreement_score"]
            item["juror_count"] = r["juror_count"]
            low_scored.append(item)

        unmatched = [self._deserialize_item(r) for r in unmatched_rows]
        return {"low_scored_by_jury": low_scored, "unmatched_by_primitives": unmatched}

    def get_trends(self) -> dict[str, Any]:
        """Deterministic non-LLM trends across all ingested items (immune to LLM omission)."""
        with self.connect() as conn:
            daily_volume = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT substr(published_at, 1, 10) AS day,
                           SUM(CASE WHEN track = 'direct' THEN 1 ELSE 0 END) AS direct_count,
                           SUM(CASE WHEN track = 'cross_domain' THEN 1 ELSE 0 END) AS cross_domain_count,
                           COUNT(*) AS total
                    FROM items
                    GROUP BY substr(published_at, 1, 10)
                    ORDER BY day DESC
                    LIMIT 30
                    """
                ).fetchall()
            ]
            bottleneck_counts = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT bottleneck_id,
                           COUNT(*) AS match_count,
                           SUM(is_cross_domain_bridge) AS bridge_count,
                           ROUND(AVG(score), 3) AS avg_score
                    FROM bottleneck_matches
                    GROUP BY bottleneck_id
                    ORDER BY match_count DESC
                    """
                ).fetchall()
            ]
            # Recurring limitations surfaced across all juror verdicts
            lim_rows = conn.execute("SELECT limitations_json, bottleneck_ids_json FROM juror_verdicts").fetchall()

        limitation_samples: list[str] = []
        for r in lim_rows:
            for lim in json.loads(r["limitations_json"]):
                if isinstance(lim, str) and lim.strip():
                    limitation_samples.append(lim.strip())

        return {
            "daily_volume": list(reversed(daily_volume)),
            "bottleneck_counts": bottleneck_counts,
            "recent_limitations": limitation_samples[:40],
        }

    @staticmethod
    def _deserialize_item(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "source": row["source"],
            "track": row["track"],
            "title": row["title"],
            "authors": json.loads(row["authors"]),
            "published_at": row["published_at"],
            "url": row["url"],
            "pdf_url": row["pdf_url"],
            "code_url": row["code_url"],
            "categories": json.loads(row["categories"]),
            "abstract": row["abstract"],
            "raw_metadata": json.loads(row["raw_metadata"]),
            "content_hash": row["content_hash"],
            "ingested_at": row["ingested_at"],
        }

    @staticmethod
    def _deserialize_verdict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "item_id": row["item_id"],
            "juror_id": row["juror_id"],
            "juror_name": row["juror_name"],
            "model_family": row["model_family"],
            "model_name": row["model_name"],
            "origin": row["origin"],
            "evaluated_at": row["evaluated_at"],
            "robotics_relevance_score": row["robotics_relevance_score"],
            "novelty_score": row["novelty_score"],
            "transfer_potential_score": row["transfer_potential_score"],
            "actionability_score": row["actionability_score"],
            "is_cross_domain_transfer": bool(row["is_cross_domain_transfer"]),
            "summary": row["summary"],
            "core_primitive": row["core_primitive"],
            "bridge_hypothesis": row["bridge_hypothesis"],
            "embodiment_and_hardware": row["embodiment_and_hardware"],
            "compute_and_data": row["compute_and_data"],
            "claims": json.loads(row["claims_json"]),
            "limitations": json.loads(row["limitations_json"]),
            "skeptic_flags": json.loads(row["skeptic_flags_json"]),
            "bottleneck_ids": json.loads(row["bottleneck_ids_json"]),
            "quote_verification_rate": row["quote_verification_rate"],
            "unverified_quote_count": row["unverified_quote_count"],
        }
