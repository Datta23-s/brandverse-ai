"""Cohen's kappa per rubric dimension (`docs/evaluation-plan.md` §6, `app/evaluation/kappa.py`).

The arithmetic is pinned against textbook examples computed by hand and cross-checked offline
against the closed form (|d| < 1e-12); it has no scipy/sklearn dependency. The module is COMPUTATION
ONLY until the second rater exists (threat V21) and the 45 campaigns are scored, so these tests
drive the functions with synthetic rater labels, never with any real rating.
"""

from __future__ import annotations

import pytest

from app.evaluation.kappa import (
    HUMAN_RATED_DIMENSIONS,
    confusion_matrix,
    kappa_for_dimension,
    kappa_lines,
    per_dimension_kappa,
)


def _pairs_from_matrix(matrix: list[list[int]], categories: list[int]) -> list[tuple[int, int]]:
    """Expand a confusion matrix back into (rater A, rater B) label pairs."""
    pairs: list[tuple[int, int]] = []
    for i, row in enumerate(matrix):
        for j, count in enumerate(row):
            pairs += [(categories[i], categories[j])] * count
    return pairs


def test_confusion_matrix_counts_and_axes() -> None:
    pairs = [(1, 1), (1, 2), (2, 2), (2, 1), (1, 1)]
    assert confusion_matrix(pairs, [1, 2]) == [[2, 1], [1, 1]]


def test_confusion_matrix_refuses_a_label_outside_the_scale() -> None:
    with pytest.raises(ValueError, match="outside"):
        confusion_matrix([(1, 9)], [1, 2, 3])


def test_kappa_wikipedia_two_by_two_example() -> None:
    """Wikipedia's Cohen's kappa worked example: 50 items, [[20,5],[10,15]], kappa = 0.4 exactly."""
    pairs = _pairs_from_matrix([[20, 5], [10, 15]], ["yes", "no"])
    res = kappa_for_dimension("product_relevance", pairs, ["yes", "no"])
    assert res.n == 50
    assert res.p_o == pytest.approx(0.70)
    assert res.p_e == pytest.approx(0.50)
    assert res.kappa == pytest.approx(0.40, abs=1e-12)


def test_kappa_three_category_example() -> None:
    """A 3x3 ordinal example, value cross-checked against the closed form offline."""
    pairs = _pairs_from_matrix([[10, 2, 1], [1, 12, 2], [0, 3, 9]], [1, 2, 3])
    res = kappa_for_dimension("originality", pairs, [1, 2, 3])
    assert res.n == 40
    assert res.kappa == pytest.approx(0.659735349716, abs=1e-12)


def test_perfect_agreement_is_one() -> None:
    res = kappa_for_dimension("feasibility", [(1, 1), (2, 2), (3, 3), (2, 2)], [1, 2, 3])
    assert res.kappa == pytest.approx(1.0)


def test_chance_level_agreement_is_zero() -> None:
    # Independent raters whose joint counts equal the product of their marginals -> kappa 0.
    pairs = _pairs_from_matrix([[1, 1], [1, 1]], [0, 1])
    res = kappa_for_dimension("customer_relevance", pairs, [0, 1])
    assert res.kappa == pytest.approx(0.0, abs=1e-12)


def test_a_single_label_leaves_kappa_undefined_with_a_note() -> None:
    # Both raters always say "pass": chance agreement is already total (p_e == 1).
    res = kappa_for_dimension("trustworthiness", [("pass", "pass")] * 5, ["pass", "fail"])
    assert res.kappa is None
    assert "single label" in (res.note or "")
    assert "undefined" in res.line()


def test_no_scored_campaigns_yet_is_reported_not_crashed() -> None:
    res = kappa_for_dimension("brand_consistency", [])
    assert res.n == 0
    assert res.kappa is None
    assert "no scored campaigns yet" in (res.note or "")


def test_per_dimension_covers_the_whole_rubric_in_order() -> None:
    # Only two dimensions have (synthetic) labels; the rest must still appear, as unrated.
    ratings = {
        "product_relevance": _pairs_from_matrix([[20, 5], [10, 15]], ["yes", "no"]),
        "feasibility": [(1, 1), (2, 2)],
    }
    results = per_dimension_kappa(ratings)
    assert [r.dimension for r in results] == list(HUMAN_RATED_DIMENSIONS)
    by_dim = {r.dimension: r for r in results}
    assert by_dim["product_relevance"].kappa == pytest.approx(0.40, abs=1e-12)
    assert by_dim["customer_relevance"].kappa is None
    assert "no scored campaigns yet" in (by_dim["customer_relevance"].note or "")


def test_kappa_lines_are_ascii_and_declare_the_pending_state() -> None:
    results = per_dimension_kappa({"product_relevance": [(1, 1), (1, 2), (2, 2)]})
    text = "\n".join(kappa_lines(results))
    assert text.isascii()
    assert "COHEN'S KAPPA" in text
    assert "threat V21" in text
