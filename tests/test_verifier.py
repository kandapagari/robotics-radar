from robotics_radar.verifier import (
    compute_disagreement,
    verify_quote_against_source,
    verify_verdict_claims,
)


def test_verify_quote_exact_and_fabricated():
    title = "Schrodinger Bridge Matching for Multimodal Distributions"
    abstract = (
        "We derive an iterative optimal transport formulation based on the Fokker-Planck equation "
        "that converges in 4 sampling steps with 38% lower Wasserstein distance."
    )
    ok, ratio = verify_quote_against_source(
        "converges in 4 sampling steps with 38% lower Wasserstein distance",
        f"{title}\n{abstract}",
    )
    assert ok is True
    assert ratio >= 0.98

    bad_ok, bad_ratio = verify_quote_against_source(
        "achieves 99.4% real-world bimanual manipulation success on Franka arms",
        f"{title}\n{abstract}",
    )
    assert bad_ok is False
    assert bad_ratio < 0.7


def test_verify_verdict_claims_counts_unverified():
    claims = [
        {
            "claim": "Fast convergence",
            "verbatim_quote": "converges in 4 sampling steps with 38% lower Wasserstein distance",
        },
        {
            "claim": "Hallucinated claim",
            "verbatim_quote": "beats every human benchmark by 10x on real robots",
        },
    ]
    verified, rate, unverified_cnt = verify_verdict_claims(
        claims,
        title="Schrodinger Bridge Matching",
        abstract="We derive an iterative method that converges in 4 sampling steps with 38% lower Wasserstein distance.",
    )
    assert len(verified) == 2
    assert verified[0]["verified"] is True
    assert verified[1]["verified"] is False
    assert rate == 0.5
    assert unverified_cnt == 1


def test_disagreement_surfaces_model_divergence():
    verdicts = [
        {
            "juror_id": "juror_kimi_k3",
            "model_family": "moonshot-kimi",
            "robotics_relevance_score": 8.5,
            "transfer_potential_score": 9.0,
            "novelty_score": 8.0,
            "is_cross_domain_transfer": True,
            "bottleneck_ids": ["multimodal_action_gen"],
            "unverified_quote_count": 0,
        },
        {
            "juror_id": "juror_qwen4_35b",
            "model_family": "alibaba-qwen",
            "robotics_relevance_score": 3.5,
            "transfer_potential_score": 4.0,
            "novelty_score": 5.0,
            "is_cross_domain_transfer": False,
            "bottleneck_ids": ["world_models_4d_dynamics"],
            "unverified_quote_count": 1,
        },
    ]
    dis = compute_disagreement("arxiv:2612.99999", verdicts)
    assert dis["juror_count"] == 2
    assert dis["family_count"] == 2
    assert dis["max_score_spread"] == 5.0
    assert dis["bottleneck_jaccard_disagreement"] == 1.0
    assert dis["has_unverified_quotes"] is True
    assert dis["disagreement_score"] >= 7.0
    assert len(dis["disagreement_reasons"]) >= 3
