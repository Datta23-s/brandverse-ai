"""The report driver prints sections 5, 6 and 7.1 after the section 4 figures
(`scripts/evaluation_metrics.py`).

The assembling is a pure helper so it is tested with no database: it takes the already-built paired
requests and cost report and returns the lines. These tests check that every registered section
appears, that the kappa and cost sections print their PENDING state when there are no raters and no
approvals, and that the output stays ASCII (the evaluation console is cp1252; `metrics.py`).
"""

from __future__ import annotations

from uuid import uuid4

from app.evaluation.cost import ApprovedCampaign, CostCall, CostReport, cost_per_approved_campaign
from app.evaluation.metrics import PairedRequest
from scripts.evaluation_metrics import extra_section_lines
from tests.test_evaluation_metrics import run


def _paired() -> list[PairedRequest]:
    """Three paired requests (B01's R01/R02/R03) with all three arms present."""
    out: list[PairedRequest] = []
    for i, rid in enumerate(("R01", "R02", "R03")):
        arms = {
            "proposed": run(rid, "proposed", calls=6 + i),
            "baseline_a": run(rid, "baseline_a", calls=3 + i),
            "baseline_b": run(rid, "baseline_b", calls=10 + i),
        }
        meta = arms["proposed"]
        out.append(PairedRequest(rid, meta.position, meta.brand_id, arms))
    return out


def _empty_cost() -> CostReport:
    return CostReport(arms=cost_per_approved_campaign([], [], arms=["proposed", "baseline_a"]))


def test_all_three_sections_appear_after_section_four() -> None:
    lines = extra_section_lines(_paired(), _empty_cost())
    text = "\n".join(lines)
    assert "SECTION 5 STATISTICS" in text
    assert "COHEN'S KAPPA" in text
    assert "COST PER APPROVED CAMPAIGN" in text


def test_output_is_ascii() -> None:
    lines = extra_section_lines(_paired(), _empty_cost())
    assert "\n".join(lines).isascii()


def test_pending_states_are_printed_when_there_are_no_raters_or_approvals() -> None:
    text = "\n".join(extra_section_lines(_paired(), _empty_cost()))
    # section 6: no raters yet
    assert "threat V21" in text
    assert "no scored campaigns yet" in text
    # cost: no approvals yet
    assert "NO APPROVED CAMPAIGNS YET" in text


def test_section_five_reports_both_p_values_and_selects_neither() -> None:
    text = "\n".join(extra_section_lines(_paired(), _empty_cost()))
    assert "paired-t p=" in text
    assert "wilcoxon p=" in text
    assert "OWNER DECISION PENDING" in text


def test_kappa_section_uses_real_labels_when_given() -> None:
    ratings = {"product_relevance": [(1, 1), (1, 2), (2, 2), (2, 2)]}
    text = "\n".join(extra_section_lines(_paired(), _empty_cost(), ratings_by_dimension=ratings))
    assert "product_relevance: n=4 kappa=" in text


def test_cost_section_shows_an_approved_campaign_when_one_exists() -> None:
    paired = _paired()
    approved_run = paired[0].arms["proposed"].run_id
    cost = CostReport(
        arms=cost_per_approved_campaign(
            [ApprovedCampaign(uuid4(), approved_run, "proposed")],
            [CostCall(approved_run, "proposed", "standard", 100, 50, 0.002)],
        )
    )
    text = "\n".join(extra_section_lines(paired, cost))
    assert "tokens/approved campaign" in text
    assert "no money was paid" in text
