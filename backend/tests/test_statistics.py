"""Section 5 statistics (`docs/evaluation-plan.md` §5, `app/evaluation/statistics.py`).

The paired-t, Wilcoxon and incomplete-beta numbers were validated ONCE against scipy, offline, in an
isolated venv (scipy is not a project dependency; the dependency rule needs the owner's approval to
declare one). The EXPECTED values below are scipy's output, hardcoded so this test has NO scipy
dependency; each matched the stdlib implementation to machine precision (|d| < 1e-13). To re-check,
re-run the offline validator and confirm these constants still equal scipy's.

The one open methodology fork -- which normality test gates t-vs-Wilcoxon (Shapiro-Wilk
conventionally needs scipy) -- is the OWNER's, so `gate=None` is the registered default and must
report BOTH p-values and select neither. The last tests pin exactly that.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.evaluation.metrics import PairedRequest, RunRecord
from app.evaluation.statistics import (
    incomplete_beta,
    metric_summaries,
    paired_comparison,
    paired_differences,
    paired_t_test,
    section5_lines,
    statistics_lines,
    student_t_sf_two_sided,
    wilcoxon_signed_rank,
)

# ── the validated fixtures (scipy's output, hardcoded) ──────────────────────────────────────────

# Distinct |d| and n<=30 -> Wilcoxon takes its EXACT path.
A_EXACT = [1.0, -2.0, 3.0, -4.0, 5.0, 6.0, -7.0, 8.0]
# A zero (dropped) and tied |d| -> Wilcoxon takes its normal approximation with tie correction.
B_TIES = [1.0, 1.0, -1.0, 2.0, 2.0, -3.0, 3.0, 0.0, 4.0]
# A realistic small paired sample, distinct |d| -> exact.
C_SMALL = [3.0, 1.0, 4.0, -2.0, 5.0]
# n>30, tied |d| -> normal approximation.
D_LARGE = [float(x) for x in [i - 15 for i in range(32) if i - 15 != 0]][:31]

# scipy.stats.ttest_1samp(v, 0): (t, two-sided p)
PAIRED_T_EXPECTED = {
    "A_EXACT": (0.6759578833, 5.2076669299e-01),
    "B_TIES": (1.4142135624, 1.9501552810e-01),
    "C_SMALL": (1.7728105209, 1.5094405367e-01),
    "D_LARGE": (0.3013686848, 7.6521246694e-01),
}
# scipy.stats.wilcoxon(v, zero_method="wilcox", ...): (W statistic, two-sided p)
WILCOXON_EXPECTED = {
    "A_EXACT": (13.0, 5.4687500000e-01, "exact"),
    "B_TIES": (8.5, 2.0421927029e-01, "approximation"),
    "C_SMALL": (2.0, 1.8750000000e-01, "exact"),
    "D_LARGE": (232.5, 7.6871659379e-01, "approximation"),
}
# scipy.special.betainc(a, b, x)
BETAINC_EXPECTED = {
    (2.5, 0.5, 0.3): 0.018927124072,
    (3.0, 3.0, 0.6): 0.682560000000,
    (10.0, 0.5, 0.95): 0.317151575466,
}

VECTORS = {"A_EXACT": A_EXACT, "B_TIES": B_TIES, "C_SMALL": C_SMALL, "D_LARGE": D_LARGE}


@pytest.mark.parametrize(
    ("a", "b", "x", "expected"), [(*k, v) for k, v in BETAINC_EXPECTED.items()]
)
def test_incomplete_beta_matches_scipy_betainc(
    a: float, b: float, x: float, expected: float
) -> None:
    assert incomplete_beta(a, b, x) == pytest.approx(expected, abs=1e-10)


def test_incomplete_beta_boundaries() -> None:
    assert incomplete_beta(2.0, 3.0, 0.0) == 0.0
    assert incomplete_beta(2.0, 3.0, 1.0) == 1.0


def test_student_t_two_sided_is_symmetric_and_unit_at_zero() -> None:
    assert student_t_sf_two_sided(0.0, 7) == 1.0
    assert student_t_sf_two_sided(2.3, 7) == pytest.approx(student_t_sf_two_sided(-2.3, 7))
    with pytest.raises(ValueError, match="degrees of freedom"):
        student_t_sf_two_sided(1.0, 0)


@pytest.mark.parametrize("name", VECTORS)
def test_paired_t_matches_scipy(name: str) -> None:
    t_expected, p_expected = PAIRED_T_EXPECTED[name]
    res = paired_t_test(VECTORS[name])
    assert res.name == "paired_t"
    assert res.n == len(VECTORS[name])
    assert res.statistic == pytest.approx(t_expected, abs=1e-9)
    assert res.p_value == pytest.approx(p_expected, rel=1e-9, abs=1e-12)


@pytest.mark.parametrize("name", VECTORS)
def test_wilcoxon_matches_scipy(name: str) -> None:
    w_expected, p_expected, method_word = WILCOXON_EXPECTED[name]
    res = wilcoxon_signed_rank(VECTORS[name])
    assert res.name == "wilcoxon"
    assert res.statistic == pytest.approx(w_expected, abs=1e-9)
    assert res.p_value == pytest.approx(p_expected, rel=1e-9, abs=1e-12)
    assert method_word in res.method
    # The zero in B_TIES is dropped before ranking; n counts only nonzero differences.
    assert res.n == len([d for d in VECTORS[name] if d != 0.0])


def test_paired_t_needs_two_pairs() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        paired_t_test([1.0])


def test_paired_t_zero_variance_is_reported_not_crashed() -> None:
    same = paired_t_test([3.0, 3.0, 3.0])
    assert same.p_value == 0.0
    assert same.method.startswith("degenerate")
    allzero = paired_t_test([0.0, 0.0])
    assert allzero.p_value == 1.0


def test_wilcoxon_needs_a_nonzero_difference() -> None:
    with pytest.raises(ValueError, match="nonzero"):
        wilcoxon_signed_rank([0.0, 0.0, 0.0])


# ── end to end over paired requests ─────────────────────────────────────────────────────────────

T0 = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


def _rec(arm: str, *, calls: int) -> RunRecord:
    return RunRecord(
        run_id=uuid4(), arm=arm, request_id="R", position=1, brand_id="B01",
        status="completed", failure=None, created_at=T0, searches=5, pages_fetched=10,
        depth="D2", timings={"research_other_ms": 1000.0}, necessity=None, superseded=False,
        supersedes_run_id=None, provider_retry=False, work_calls=calls, work_cost_usd=0.01,
        model_ms=1000.0,
    )  # fmt: skip


def _paired(baseline_b_calls: list[int], proposed_calls: list[int]) -> list[PairedRequest]:
    out: list[PairedRequest] = []
    for i, (b, p) in enumerate(zip(baseline_b_calls, proposed_calls, strict=True)):
        out.append(
            PairedRequest(
                request_id=f"R{i}",
                position=1,
                brand_id="B01",
                arms={
                    "baseline_b": _rec("baseline_b", calls=b),
                    "proposed": _rec("proposed", calls=p),
                },
            )
        )
    return out


def test_paired_differences_are_baseline_minus_arm() -> None:
    paired = _paired([10, 12, 8], [6, 7, 8])
    assert paired_differences(paired, "proposed", "work_calls") == [4.0, 5.0, 0.0]


def test_metric_summary_mean_and_sd() -> None:
    paired = _paired([10, 12, 8], [6, 7, 8])
    summaries = {
        s.arm: s for s in metric_summaries(paired, arms=("proposed",), metrics=("work_calls",))
    }
    assert summaries["proposed"].n == 3
    assert summaries["proposed"].mean == pytest.approx(7.0)
    assert summaries["proposed"].sd == pytest.approx(1.0)


def test_metric_summary_sd_undefined_for_one_point() -> None:
    (one,) = metric_summaries(_paired([10], [6]), arms=("proposed",), metrics=("work_calls",))
    assert one.n == 1
    assert one.sd is None
    assert "undefined" in one.line()


def test_gate_none_reports_both_p_values_and_selects_neither() -> None:
    """The registered default until the owner fixes the normality check: both reported, none."""
    cmp = paired_comparison(_paired([10, 12, 8, 14], [6, 7, 9, 5]), "proposed", "work_calls")
    assert cmp.selected is None
    assert cmp.paired_t is not None
    assert cmp.wilcoxon is not None
    assert cmp.headline_p is None
    body = "\n".join(cmp.lines())
    assert "paired-t p=" in body
    assert "wilcoxon p=" in body
    assert "OWNER DECISION PENDING" in body


def test_a_gate_callable_selects_the_headline_test() -> None:
    paired = _paired([10, 12, 8, 14], [6, 7, 9, 5])
    chose_t = paired_comparison(paired, "proposed", "work_calls", gate=lambda _d: True)
    assert chose_t.selected == "paired_t"
    assert chose_t.headline_p == chose_t.paired_t.p_value  # type: ignore[union-attr]
    chose_w = paired_comparison(paired, "proposed", "work_calls", gate=lambda _d: False)
    assert chose_w.selected == "wilcoxon"
    assert chose_w.headline_p == chose_w.wilcoxon.p_value  # type: ignore[union-attr]


def test_fewer_than_two_pairs_reports_a_note_not_a_crash() -> None:
    cmp = paired_comparison(_paired([10], [6]), "proposed", "work_calls")
    assert cmp.paired_t is None
    assert "fewer than 2" in (cmp.note or "")


def test_all_zero_differences_report_a_note() -> None:
    cmp = paired_comparison(_paired([8, 8, 8], [8, 8, 8]), "proposed", "work_calls")
    assert cmp.paired_t is None
    assert "every paired difference is zero" in (cmp.note or "")


def test_statistics_lines_are_ascii_and_cover_both_arms() -> None:
    # statistics_lines mirrors metrics.py's layout: arms ("proposed", "baseline_a") are each
    # compared against Baseline B. The §5-registered "Proposed vs Baseline A" comparison is produced
    # directly by the primitive (test below), so the convenience assembler reports proposed-vs-B and
    # baseline_a-vs-B here.
    paired = _paired([10, 12, 8, 14], [6, 7, 9, 5])
    for i, p in enumerate(paired):
        p.arms["baseline_a"] = _rec("baseline_a", calls=20 + i)
    lines = statistics_lines(paired)
    text = "\n".join(lines)
    assert text.isascii()
    assert "SECTION 5 STATISTICS" in text
    assert "proposed vs baseline_b" in text
    assert "baseline_a vs baseline_b" in text


def test_section5_lines_print_exactly_the_two_registered_comparisons() -> None:
    """§5 word for word: Proposed vs Baseline B and Proposed vs Baseline A. Not A-vs-B (that is a
    §4 metrics figure), and both arms appear in the mean/SD block."""
    paired = _paired([10, 12, 8, 14], [6, 7, 9, 5])
    for i, p in enumerate(paired):
        p.arms["baseline_a"] = _rec("baseline_a", calls=9 + i)
    text = "\n".join(section5_lines(paired))
    assert text.isascii()
    assert "SECTION 5 STATISTICS" in text
    assert "proposed vs baseline_b" in text
    assert "proposed vs baseline_a" in text
    assert "baseline_a vs baseline_b" not in text
    assert "proposed work_calls:" in text
    assert "baseline_a work_calls:" in text
    assert "baseline_b work_calls:" in text


def test_proposed_versus_baseline_a_is_available_from_the_primitive() -> None:
    """§5 registers both Proposed vs Baseline B and Proposed vs Baseline A; the second is the
    primitive called with baseline_arm='baseline_a' (difference = baseline_a - proposed)."""
    paired = _paired([10, 12, 8], [6, 7, 8])
    for i, p in enumerate(paired):
        p.arms["baseline_a"] = _rec("baseline_a", calls=9 + i)
    cmp = paired_comparison(paired, "proposed", "work_calls", baseline_arm="baseline_a")
    assert cmp.baseline_arm == "baseline_a"
    assert paired_differences(paired, "proposed", "work_calls", baseline_arm="baseline_a") == [
        3.0,
        3.0,
        3.0,
    ]
