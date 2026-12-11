"""The report driver prints section 5 (statistics + raw per-run appendix), section 6 (Cohen's kappa)
and PRD section 7.1 (cost) after the section 4 figures (`scripts/evaluation_metrics.py`).

The assembling is a pure helper so it is tested with no database: it takes the run records, the
already-built paired requests and the cost report, and returns the lines. These tests check that
every registered section appears, that section 5 prints the two REGISTERED comparisons (Proposed vs
Baseline B and Proposed vs Baseline A, not the A-vs-B metrics contrast), that the appendix keeps
failed and capped runs, that kappa and cost print their PENDING state with no raters and no
approvals, and that the output stays ASCII (the evaluation console is cp1252; `metrics.py`).
"""

from __future__ import annotations

from uuid import uuid4

from app.evaluation.cost import ApprovedCampaign, CostCall, CostReport, cost_per_approved_campaign
from app.evaluation.metrics import PairedRequest, RunRecord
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


def _records(paired: list[PairedRequest]) -> list[RunRecord]:
    return [r for p in paired for r in p.arms.values()]


def _empty_cost() -> CostReport:
    return CostReport(arms=cost_per_approved_campaign([], [], arms=["proposed", "baseline_a"]))


def test_all_sections_appear_after_section_four() -> None:
    paired = _paired()
    text = "\n".join(extra_section_lines(_records(paired), paired, _empty_cost()))
    assert "SECTION 5 STATISTICS" in text
    assert "COHEN'S KAPPA" in text
    assert "COST PER APPROVED CAMPAIGN" in text
    assert "RAW PER-RUN LOG APPENDIX" in text


def test_output_is_ascii() -> None:
    paired = _paired()
    assert "\n".join(extra_section_lines(_records(paired), paired, _empty_cost())).isascii()


def test_section_five_prints_the_two_registered_comparisons_not_a_vs_b() -> None:
    paired = _paired()
    text = "\n".join(extra_section_lines(_records(paired), paired, _empty_cost()))
    assert "proposed vs baseline_b" in text
    assert "proposed vs baseline_a" in text
    # The A-vs-B contrast is a section 4 metrics figure, not a section 5 comparison.
    assert "baseline_a vs baseline_b" not in text


def test_pending_states_are_printed_when_there_are_no_raters_or_approvals() -> None:
    paired = _paired()
    text = "\n".join(extra_section_lines(_records(paired), paired, _empty_cost()))
    assert "threat V21" in text  # section 6: no raters yet
    assert "no scored campaigns yet" in text
    assert "NO APPROVED CAMPAIGNS YET" in text  # cost: no approvals yet


def test_section_five_reports_both_p_values_and_selects_neither() -> None:
    paired = _paired()
    text = "\n".join(extra_section_lines(_records(paired), paired, _empty_cost()))
    assert "paired-t p=" in text
    assert "wilcoxon p=" in text
    assert "OWNER DECISION PENDING" in text


def test_appendix_keeps_a_failed_and_a_capped_run() -> None:
    paired = _paired()
    records = _records(paired)
    # Add a failed (infrastructure-invalidated) run and a capped (budget-stopped) run: neither is a
    # primary attempt of a paired request, so the figures never see them, but the appendix must.
    records.append(
        run("R01", "proposed", status="failed", failure={"infrastructure_failure": "network_error"})
    )
    records.append(run("R02", "baseline_b", status="partial"))
    text = "\n".join(extra_section_lines(records, paired, _empty_cost()))
    assert "INVALIDATED:network_error" in text
    assert "CAPPED" in text
    assert "failed and capped included" in text


def test_kappa_section_uses_real_labels_when_given() -> None:
    paired = _paired()
    ratings = {"product_relevance": [(1, 1), (1, 2), (2, 2), (2, 2)]}
    text = "\n".join(
        extra_section_lines(_records(paired), paired, _empty_cost(), ratings_by_dimension=ratings)
    )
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
    text = "\n".join(extra_section_lines(_records(paired), paired, cost))
    assert "tokens/approved campaign" in text
    assert "no money was paid" in text
