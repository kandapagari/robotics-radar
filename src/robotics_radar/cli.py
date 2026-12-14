from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import uvicorn

from robotics_radar.config import RadarConfig, load_config
from robotics_radar.council import run_item_council, run_strategy_council
from robotics_radar.db import RadarDB
from robotics_radar.ingest import ALL_SOURCES, run_ingestion
from robotics_radar.ingest.x_signals import import_x_signals_file
from robotics_radar.jury import (
    check_juror_models,
    evaluate_items_with_jury,
    export_cursor_batch,
    import_verdicts_file,
)
from robotics_radar.matching import match_items_to_bottlenecks
from robotics_radar.strategy import generate_strategic_briefs


def _select_unevaluated_candidates(
    cfg: RadarConfig,
    db: RadarDB,
    *,
    limit: int,
    track: str | None = None,
    bridges_only: bool = False,
) -> list[dict]:
    if limit <= 0:
        return []
    candidates = db.query_radar_items(
        track=track,
        only_bridges=bridges_only,
        sort_by="match",
        limit=limit * 3,
    )
    enabled_ids = {j.id for j in cfg.enabled_jurors()}
    to_eval: list[dict] = []
    for item in candidates:
        existing_ids = {v["juror_id"] for v in db.get_verdicts_for_item(item["id"])}
        if not enabled_ids.issubset(existing_ids):
            to_eval.append(item)
        if len(to_eval) >= limit:
            break
    return to_eval


def run_daily_pipeline(
    cfg: RadarConfig,
    db: RadarDB,
    *,
    max_per_source: int = 30,
    jury_limit: int = 8,
    bridge_jury_limit: int = 6,
    council_top: int = 2,
    strategy_days: int = 14,
    skip_strategy: bool = False,
) -> dict:
    errors: list[dict[str, str]] = []
    digest: dict = {
        "ingest": {},
        "match": {},
        "jury_general": {},
        "jury_bridges": {},
        "council": {},
        "strategy": {},
        "errors": errors,
    }

    # 1. Ingest all enabled sources
    print(f"[1/6] Ingesting all sources (max_per_source={max_per_source})...", flush=True)
    ing_summary = run_ingestion(cfg, db, sources=list(ALL_SOURCES), max_per_source=max_per_source)
    for row in ing_summary:
        if row["status"] == "error":
            errors.append({"step": f"ingest:{row['source']}", "error": str(row["error"])})
    digest["ingest"] = {
        "total_fetched": sum(r["fetched"] for r in ing_summary),
        "total_inserted": sum(r["inserted"] for r in ing_summary),
        "sources": ing_summary,
    }

    # 2. Deterministic primitive & bottleneck matching
    print("[2/6] Running deterministic primitive & bottleneck matching...", flush=True)
    items = db.get_all_items()
    matches = match_items_to_bottlenecks(items, cfg.bottlenecks)
    db.replace_bottleneck_matches(matches)
    bridge_matches = sum(1 for m in matches if m["is_cross_domain_bridge"])
    bridge_items = len({m["item_id"] for m in matches if m["is_cross_domain_bridge"]})
    digest["match"] = {
        "items_scanned": len(items),
        "total_matches": len(matches),
        "cross_domain_bridge_matches": bridge_matches,
        "cross_domain_bridge_items": bridge_items,
    }

    # 3. Blind jury on top unevaluated Track A / general items
    print(f"[3/6] Running blind jury on top unevaluated items (limit={jury_limit})...", flush=True)
    gen_candidates = _select_unevaluated_candidates(cfg, db, limit=jury_limit, track=None, bridges_only=False)
    if not gen_candidates:
        digest["jury_general"] = {"status": "skipped", "candidates": 0, "verdicts_saved": 0}
    else:
        try:
            gen_res = asyncio.run(evaluate_items_with_jury(cfg, db, gen_candidates))
            digest["jury_general"] = {
                "status": "ok" if not gen_res["errors"] else "partial_error",
                "candidates": len(gen_candidates),
                "verdicts_saved": gen_res["verdicts_saved"],
                "unverified_quotes": int(gen_res.get("unverified_quotes", 0)),
                "error_count": len(gen_res["errors"]),
            }
            for e in gen_res["errors"]:
                errors.append({"step": "jury_general", "error": json.dumps(e)})
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            digest["jury_general"] = {"status": "error", "candidates": len(gen_candidates), "verdicts_saved": 0, "error": err}
            errors.append({"step": "jury_general", "error": err})

    # 4. Blind jury on top unevaluated Cross-Domain Bridges
    print(f"[4/6] Running blind jury on top unevaluated bridges (limit={bridge_jury_limit})...", flush=True)
    bridge_candidates = _select_unevaluated_candidates(cfg, db, limit=bridge_jury_limit, track=None, bridges_only=True)
    if not bridge_candidates:
        digest["jury_bridges"] = {"status": "skipped", "candidates": 0, "verdicts_saved": 0}
    else:
        try:
            br_res = asyncio.run(evaluate_items_with_jury(cfg, db, bridge_candidates))
            digest["jury_bridges"] = {
                "status": "ok" if not br_res["errors"] else "partial_error",
                "candidates": len(bridge_candidates),
                "verdicts_saved": br_res["verdicts_saved"],
                "unverified_quotes": int(br_res.get("unverified_quotes", 0)),
                "error_count": len(br_res["errors"]),
            }
            for e in br_res["errors"]:
                errors.append({"step": "jury_bridges", "error": json.dumps(e)})
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            digest["jury_bridges"] = {"status": "error", "candidates": len(bridge_candidates), "verdicts_saved": 0, "error": err}
            errors.append({"step": "jury_bridges", "error": err})

    # 5. 3-stage Council on top disagreed items (only if disagreed items exist)
    print(f"[5/6] Checking for high-disagreement items for 3-stage Council (top={council_top})...", flush=True)
    if council_top <= 0:
        digest["council"] = {"status": "skipped", "reason": "council_top=0", "sessions": []}
    else:
        existing_council_ids = {
            s["target_id"] for s in db.get_council_sessions(limit=200) if s["target_type"] == "item"
        }
        evaluated_by_dis = db.query_radar_items(
            only_evaluated=True, sort_by="disagreement", limit=max(council_top * 5, 20)
        )
        disagreed_targets = [
            it["id"]
            for it in evaluated_by_dis
            if it.get("disagreement")
            and float(it["disagreement"]["disagreement_score"]) >= 3.0
            and it["id"] not in existing_council_ids
        ][:council_top]

        if not disagreed_targets:
            digest["council"] = {
                "status": "skipped",
                "reason": "no new high-disagreement items (>= 3.0)",
                "sessions": [],
            }
        else:
            sessions_out: list[dict] = []
            for tid in disagreed_targets:
                try:
                    c_res = asyncio.run(run_item_council(cfg, db, tid, num_chairmen=2))
                    sessions_out.append(
                        {
                            "item_id": tid,
                            "session_id": c_res["session_id"],
                            "chairmen_completed": c_res["chairmen_completed"],
                            "error_count": len(c_res.get("errors", [])),
                        }
                    )
                    for e in c_res.get("errors", []):
                        errors.append({"step": f"council:{tid}", "error": json.dumps(e)})
                except Exception as exc:
                    err = f"{type(exc).__name__}: {exc}"
                    sessions_out.append({"item_id": tid, "status": "error", "error": err})
                    errors.append({"step": f"council:{tid}", "error": err})
            digest["council"] = {"status": "ok", "sessions": sessions_out}

    # 6. Strategy briefs + Strategy Council (unless --skip-strategy)
    if skip_strategy:
        print("[6/6] Skipping strategy & strategy council (--skip-strategy).", flush=True)
        digest["strategy"] = {"status": "skipped", "reason": "--skip-strategy"}
    else:
        print(f"[6/6] Running blind strategy briefs (days={strategy_days}) + strategy council...", flush=True)
        strat_info: dict = {}
        try:
            s_res = asyncio.run(generate_strategic_briefs(cfg, db, window_days=strategy_days))
            strat_info["briefs_saved"] = len(s_res["saved"])
            strat_info["period_label"] = s_res["period_label"]
            for e in s_res["errors"]:
                errors.append({"step": "strategy", "error": json.dumps(e)})
            if len(s_res["saved"]) >= 2:
                sc_res = asyncio.run(run_strategy_council(cfg, db, num_chairmen=2))
                strat_info["council_session_id"] = sc_res["session_id"]
                strat_info["council_chairmen_completed"] = sc_res["chairmen_completed"]
                for e in sc_res.get("errors", []):
                    errors.append({"step": "council_strategy", "error": json.dumps(e)})
                strat_info["status"] = "ok"
            else:
                msg = f"Only {len(s_res['saved'])} strategic brief(s) saved; need >= 2 for strategy council."
                strat_info["status"] = "error"
                strat_info["error"] = msg
                errors.append({"step": "council_strategy", "error": msg})
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            strat_info["status"] = "error"
            strat_info["error"] = err
            errors.append({"step": "strategy", "error": err})
        digest["strategy"] = strat_info

    return digest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="radar",
        description="Multi-model, provenance-verified AI & cross-domain robotics research radar",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="Initialize the local SQLite database schema")
    sub.add_parser("status", help="Show database stats and recent ingestion runs")
    sub.add_parser("check-models", help="Check OpenAI-compatible juror API connectivity and models")

    p_ing = sub.add_parser("ingest", help="Run deterministic ingestion from configured research sources")
    p_ing.add_argument(
        "--sources",
        default=",".join(ALL_SOURCES),
        help=f"Comma-separated sources from: {', '.join(ALL_SOURCES)}",
    )
    p_ing.add_argument("--max-per-source", type=int, default=None, help="Override max items per source/category")

    sub.add_parser("match", help="Run deterministic non-LLM cross-domain primitive matching against bottlenecks.yaml")

    p_jury = sub.add_parser("jury", help="Run blind parallel evaluation across enabled jurors")
    p_jury.add_argument("--limit", type=int, default=12, help="Number of top candidates to evaluate")
    p_jury.add_argument("--track", choices=["all", "direct", "cross_domain"], default="all")
    p_jury.add_argument("--bridges-only", action="store_true", help="Only evaluate cross-domain bridge candidates")

    p_exp = sub.add_parser("export-cursor-batch", help="Export top items for blind Cursor multi-model subagent jury")
    p_exp.add_argument("--limit", type=int, default=15)
    p_exp.add_argument("--out", default="batches/cursor_batch.json")

    p_imp = sub.add_parser("import-verdicts", help="Import blind verdicts from Cursor subagents and verify quotes")
    p_imp.add_argument("path", help="Path to juror verdicts JSON file")

    p_x = sub.add_parser("import-x", help="Import X/Twitter signals captured via Cursor XSearch")
    p_x.add_argument("path", help="Path to X signals JSON file")

    p_strat = sub.add_parser("strategy", help="Generate blind multi-juror strategic resource allocation briefs")
    p_strat.add_argument("--days", type=int, default=14)

    p_council = sub.add_parser(
        "council",
        help="Run Karpathy-style 3-stage LLM Council (Stage 1 blind -> Stage 2 anonymized peer review -> Stage 3 chairman synthesis)",
    )
    p_council.add_argument("--item", default=None, help="Specific item ID (e.g., arxiv:2612.17736)")
    p_council.add_argument(
        "--top-disagreed",
        type=int,
        default=1,
        help="If --item is not given, run council on top N most-disagreed evaluated items",
    )
    p_council.add_argument(
        "--chairmen",
        type=int,
        default=2,
        help="Number of distinct-family chairmen for Stage 3 (default: 2 to avoid single-chairman bias)",
    )

    p_sc = sub.add_parser(
        "council-strategy",
        help="Run Stage 2 anonymized peer review & Stage 3 chairman adjudication over Stage 1 strategic briefs",
    )
    p_sc.add_argument(
        "--chairmen",
        type=int,
        default=2,
        help="Number of distinct-family chairmen for Stage 3 (default: 2)",
    )

    p_daily = sub.add_parser(
        "daily",
        help="Run the complete morning intelligence pipeline (ingest -> match -> jury -> bridge jury -> council -> strategy)",
    )
    p_daily.add_argument("--max-per-source", type=int, default=30, help="Max items per source/category/venue (default: 30)")
    p_daily.add_argument("--jury-limit", type=int, default=8, help="Unevaluated top general items for blind jury (default: 8)")
    p_daily.add_argument("--bridge-jury-limit", type=int, default=6, help="Unevaluated top cross-domain bridges for blind jury (default: 6)")
    p_daily.add_argument("--council-top", type=int, default=2, help="Top new high-disagreement items for 3-stage Council (default: 2)")
    p_daily.add_argument("--strategy-days", type=int, default=14, help="Lookback window in days for strategic briefs (default: 14)")
    p_daily.add_argument("--skip-strategy", action="store_true", help="Skip Stage 1 strategy briefs and Strategy Council")

    p_serve = sub.add_parser("serve", help="Start the local Web Dashboard")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    cfg = load_config()
    db = RadarDB(cfg.db_path)

    if args.cmd == "init":
        db.init_schema()
        print(f"Initialized database at {cfg.db_path}")
        return

    db.init_schema()

    if args.cmd == "status":
        print(json.dumps(db.get_stats(), indent=2))
        return

    if args.cmd == "check-models":
        res = check_juror_models(cfg)
        print(json.dumps(res, indent=2))
        return

    if args.cmd == "ingest":
        sources = [s.strip() for s in args.sources.split(",") if s.strip()]
        summary = run_ingestion(cfg, db, sources=sources, max_per_source=args.max_per_source)
        print(json.dumps(summary, indent=2))
        if all(r["status"] == "error" for r in summary):
            sys.exit(1)
        return

    if args.cmd == "match":
        items = db.get_all_items()
        matches = match_items_to_bottlenecks(items, cfg.bottlenecks)
        db.replace_bottleneck_matches(matches)
        bridges = sum(1 for m in matches if m["is_cross_domain_bridge"])
        print(
            json.dumps(
                {
                    "items_scanned": len(items),
                    "total_matches": len(matches),
                    "cross_domain_bridges": bridges,
                },
                indent=2,
            )
        )
        return

    if args.cmd == "jury":
        track_filter = None if args.track == "all" else args.track
        to_eval = _select_unevaluated_candidates(
            cfg,
            db,
            limit=args.limit,
            track=track_filter,
            bridges_only=args.bridges_only,
        )
        if not to_eval:
            print("All top candidates already have verdicts from all enabled jurors.")
            return
        res = asyncio.run(evaluate_items_with_jury(cfg, db, to_eval))
        print(json.dumps(res, indent=2))
        if res["verdicts_saved"] == 0 and res["errors"]:
            sys.exit(1)
        return

    if args.cmd == "export-cursor-batch":
        out = Path(args.out)
        if not out.is_absolute():
            out = cfg.root / out
        res = export_cursor_batch(cfg, db, out_path=out, limit=args.limit)
        print(json.dumps(res, indent=2))
        return

    if args.cmd == "import-verdicts":
        res = import_verdicts_file(cfg, db, Path(args.path))
        print(json.dumps(res, indent=2))
        return

    if args.cmd == "import-x":
        total, inserted = import_x_signals_file(db, Path(args.path))
        # Immediately refresh deterministic bottleneck matching
        items = db.get_all_items()
        db.replace_bottleneck_matches(match_items_to_bottlenecks(items, cfg.bottlenecks))
        print(json.dumps({"signals_received": total, "inserted": inserted}, indent=2))
        return

    if args.cmd == "strategy":
        res = asyncio.run(generate_strategic_briefs(cfg, db, window_days=args.days))
        print(json.dumps(res, indent=2))
        if not res["saved"] and res["errors"]:
            sys.exit(1)
        return

    if args.cmd == "council":
        if args.item:
            target_ids = [args.item]
        else:
            disagreed = db.query_radar_items(only_evaluated=True, sort_by="disagreement", limit=args.top_disagreed)
            if not disagreed:
                disagreed = db.query_radar_items(sort_by="match", limit=args.top_disagreed)
            target_ids = [it["id"] for it in disagreed]
        if not target_ids:
            print("No items found in database. Run `radar ingest` first.")
            sys.exit(1)
        results = []
        for tid in target_ids:
            results.append(asyncio.run(run_item_council(cfg, db, tid, num_chairmen=args.chairmen)))
        print(json.dumps(results, indent=2))
        if any(not r.get("chairmen_completed") for r in results):
            sys.exit(1)
        return

    if args.cmd == "council-strategy":
        res = asyncio.run(run_strategy_council(cfg, db, num_chairmen=args.chairmen))
        print(json.dumps(res, indent=2))
        if not res.get("chairmen_completed"):
            sys.exit(1)
        return

    if args.cmd == "daily":
        digest = run_daily_pipeline(
            cfg,
            db,
            max_per_source=args.max_per_source,
            jury_limit=args.jury_limit,
            bridge_jury_limit=args.bridge_jury_limit,
            council_top=args.council_top,
            strategy_days=args.strategy_days,
            skip_strategy=args.skip_strategy,
        )
        print("=== MORNING DIGEST ===")
        print(json.dumps(digest, indent=2))
        if digest["errors"]:
            sys.exit(1)
        return

    if args.cmd == "serve":
        print(f"Robotics Radar dashboard running at http://{args.host}:{args.port}")
        uvicorn.run("robotics_radar.web:app", host=args.host, port=args.port, reload=False)
        return


if __name__ == "__main__":
    main()
