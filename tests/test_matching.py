from pathlib import Path

from robotics_radar.config import load_config
from robotics_radar.matching import match_items_to_bottlenecks


def test_cross_domain_physics_paper_matches_without_word_robot():
    cfg = load_config(Path(__file__).resolve().parents[1])
    items = [
        {
            "id": "arxiv:2612.00001",
            "source": "arxiv",
            "track": "cross_domain",
            "title": "Rectified Flow and Fokker-Planck Optimal Transport on Riemannian Manifolds",
            "abstract": (
                "We formulate a deterministic stochastic differential equation solver using "
                "score matching and Wasserstein optimal transport for conditional distribution "
                "sampling on non-Euclidean manifolds."
            ),
            "categories": ["physics.comp-ph", "math.OC"],
        },
        {
            "id": "arxiv:2612.00002",
            "source": "arxiv",
            "track": "direct",
            "title": "Visuotactile Bimanual Manipulation with Force-Torque Feedback",
            "abstract": (
                "We present a compliant contact-rich tactile manipulation policy using "
                "force-torque and proprioception for industrial assembly."
            ),
            "categories": ["cs.RO"],
        },
    ]

    matches = match_items_to_bottlenecks(items, cfg.bottlenecks)
    physics_matches = [m for m in matches if m["item_id"] == "arxiv:2612.00001"]
    assert any(
        m["bottleneck_id"] == "multimodal_action_gen"
        and m["is_cross_domain_bridge"] is True
        and "optimal transport" in m["matched_primitives"]
        for m in physics_matches
    )

    direct_matches = [m for m in matches if m["item_id"] == "arxiv:2612.00002"]
    assert any(
        m["bottleneck_id"] in ("tactile_multimodal_sensing", "contact_rich_deformable_physics")
        and m["is_cross_domain_bridge"] is False
        for m in direct_matches
    )
