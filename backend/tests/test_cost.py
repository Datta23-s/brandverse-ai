"""Cost per approved campaign, per arm, by tier (`PRD.md` §7.1, `app/evaluation/cost.py`).

The pure aggregation is driven with synthetic approved campaigns and work calls; it never reads a
real approval (those are the dissertation data, the owner's registered next step). The figure is
tokens per approved campaign with list-price-equivalent USD alongside, labelled not-money-paid.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from app.evaluation.cost import (
    ApprovedCampaign,
    CostCall,
    CostReport,
    cost_per_approved_campaign,
    latest_approved,
)


def test_latest_approved_keeps_only_campaigns_whose_last_decision_is_approve() -> None:
    c1, c2, c3 = uuid4(), uuid4(), uuid4()
    r1, r2, r3 = uuid4(), uuid4(), uuid4()
    rows = [
        (c1, r1, "proposed", "revise"),  # later approved
        (c1, r1, "proposed", "approve"),
        (c2, r2, "baseline_b", "approve"),  # later rejected -> not approved
        (c2, r2, "baseline_b", "reject"),
        (c3, r3, "baseline_a", "approve"),
    ]
    chosen = latest_approved(rows)
    assert set(chosen) == {c1, c3}
    assert chosen[c1] == (r1, "proposed")


def _call(run_id: UUID, arm: str, tier: str, tin: int, tout: int, usd: float) -> CostCall:
    return CostCall(run_id, arm, tier, tin, tout, usd)


def test_tokens_and_usd_per_approved_campaign_by_arm_and_tier() -> None:
    rp1, rp2 = uuid4(), uuid4()  # two approved proposed campaigns
    rb1 = uuid4()  # one approved baseline_b campaign
    rother = uuid4()  # a run that is NOT an approved campaign: never counted
    approved = [
        ApprovedCampaign(uuid4(), rp1, "proposed"),
        ApprovedCampaign(uuid4(), rp2, "proposed"),
        ApprovedCampaign(uuid4(), rb1, "baseline_b"),
    ]
    calls = [
        _call(rp1, "proposed", "standard", 100, 50, 0.001),
        _call(rp1, "proposed", "strong", 200, 20, 0.004),
        _call(rp2, "proposed", "standard", 80, 40, 0.0008),
        _call(rb1, "baseline_b", "standard", 300, 100, 0.003),
        _call(rother, "proposed", "standard", 999, 999, 9.9),  # unapproved run, excluded
    ]
    by_arm = {a.arm: a for a in cost_per_approved_campaign(approved, calls)}

    proposed = by_arm["proposed"]
    assert proposed.approved_campaigns == 2
    # standard: (100+50)+(80+40)=270 tokens over 2 campaigns = 135/campaign
    assert proposed.by_tier["standard"].tokens == 270
    assert proposed.by_tier["standard"].calls == 2
    # strong: 200+20 = 220 tokens, one call
    assert proposed.by_tier["strong"].tokens == 220
    assert proposed.total_tokens == 490
    assert proposed.tokens_per_approved_campaign == 245.0
    assert proposed.total_list_price_usd == 0.0058
    assert proposed.usd_per_approved_campaign == 0.0029

    baseline_b = by_arm["baseline_b"]
    assert baseline_b.approved_campaigns == 1
    assert baseline_b.total_tokens == 400
    assert baseline_b.tokens_per_approved_campaign == 400.0


def test_an_unapproved_run_contributes_nothing() -> None:
    r_ok, r_bad = uuid4(), uuid4()
    approved = [ApprovedCampaign(uuid4(), r_ok, "proposed")]
    calls = [
        _call(r_ok, "proposed", "standard", 10, 10, 0.001),
        _call(r_bad, "proposed", "standard", 500, 500, 0.5),
    ]
    (arm,) = cost_per_approved_campaign(approved, calls)
    assert arm.total_tokens == 20
    assert arm.total_list_price_usd == 0.001


def test_no_approvals_yet_averages_over_nothing_without_dividing_by_zero() -> None:
    arms = cost_per_approved_campaign([], [], arms=["proposed", "baseline_b", "baseline_a"])
    assert [a.arm for a in arms] == ["proposed", "baseline_b", "baseline_a"]
    for a in arms:
        assert a.approved_campaigns == 0
        assert a.tokens_per_approved_campaign is None
        assert a.usd_per_approved_campaign is None
        assert "no approved campaigns yet" in a.lines()[0]


def test_report_lines_are_ascii_and_label_the_usd_as_not_money_paid() -> None:
    r1 = uuid4()
    approved = [ApprovedCampaign(uuid4(), r1, "proposed")]
    calls = [_call(r1, "proposed", "standard", 100, 50, 0.002)]
    report = CostReport(arms=cost_per_approved_campaign(approved, calls))
    text = "\n".join(report.lines())
    assert text.isascii()
    assert "no money was paid" in text
    assert "list-price-equivalent" in text
    assert "tokens/approved campaign" in text


def test_empty_report_declares_approvals_are_the_owners_next_step() -> None:
    report = CostReport(arms=cost_per_approved_campaign([], [], arms=["proposed"]))
    text = "\n".join(report.lines())
    assert "NO APPROVED CAMPAIGNS YET" in text
