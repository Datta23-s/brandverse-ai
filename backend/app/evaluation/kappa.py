"""Cohen's kappa per rubric dimension (`docs/evaluation-plan.md` §6, decision D2 §8).

Two human raters who did not build the agents score the rating subset (45 campaigns, all three arms
of 15 requests; `app/evaluation/rating_subset.py`) blind to arm, and Cohen's kappa is reported PER
RUBRIC DIMENSION (`PRD.md` §7.1), never a single blended agreement number. Pure stdlib, the same
choice as `app/evaluation/echo.py`: the dependency rule needs the owner's approval to declare a new
runtime dependency, and this arithmetic needs none.

**THIS IS THE COMPUTATION ONLY. No kappa can be reported yet** — the second rater does not exist
(threat V21, `docs/decision-log.md` §8: recruitment first) and no campaign in the subset has been
scored, so there are no labels to agree or disagree on. The functions take the two raters' labels
per dimension and return the figure; `tests/test_kappa.py` pins the arithmetic against textbook
examples with |d| < 1e-12. When the raters have scored the 45, their labels drive these same
functions unchanged.

Cohen's kappa = (p_o - p_e) / (1 - p_e):
  - p_o  the OBSERVED agreement: the fraction of items the two raters gave the same label.
  - p_e  the agreement EXPECTED BY CHANCE from each rater's own marginal label frequencies.
kappa is 1 at perfect agreement, 0 at chance and negative below it. It is UNDEFINED when p_e == 1
(a rater used only one label, so chance agreement is already total); that is reported as a note, not
as a 0 or a crash — one rater who never varies is a fact about the rating, not an agreement figure.
"""

from __future__ import annotations

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass

# The rubric dimensions a HUMAN RATER scores (`PRD.md` §7.1). Evidence quality (automated, fraction
# of claims with live sources) and cost efficiency (tokens per approved campaign) are not rater
# judgements, so no inter-rater kappa is defined for them; brand consistency is human-rated only
# until the brand-voice check exists (`docs/decision-log.md` 3.5). Kept here for the report's
# ordering; the functions below are parameterized and never assume this exact set.
HUMAN_RATED_DIMENSIONS: tuple[str, ...] = (
    "product_relevance",
    "customer_relevance",
    "brand_consistency",
    "trustworthiness",
    "originality",
    "feasibility",
)

LabelPair = tuple[Hashable, Hashable]  # (rater A's label, rater B's label) for one campaign


def category_order(pairs: Sequence[LabelPair]) -> list[Hashable]:
    """Every label either rater used, sorted when the labels are mutually comparable (an ordinal
    score scale), else in first-seen order. The order only fixes the confusion matrix's axes; kappa
    itself does not depend on it."""
    seen: list[Hashable] = []
    for a, b in pairs:
        for label in (a, b):
            if label not in seen:
                seen.append(label)
    try:
        return sorted(seen)  # type: ignore[type-var]
    except TypeError:
        return seen


def confusion_matrix(pairs: Sequence[LabelPair], categories: Sequence[Hashable]) -> list[list[int]]:
    """The square count table: row = rater A's label, column = rater B's label. A pair whose label
    is not in `categories` is refused, not dropped — a stray label means the scale is wrong, and a
    silently dropped disagreement would inflate kappa."""
    index = {c: i for i, c in enumerate(categories)}
    k = len(categories)
    matrix = [[0] * k for _ in range(k)]
    for a, b in pairs:
        if a not in index or b not in index:
            raise ValueError(f"label pair {(a, b)!r} uses a label outside {list(categories)!r}")
        matrix[index[a]][index[b]] += 1
    return matrix


def _p_o_p_e(matrix: Sequence[Sequence[int]]) -> tuple[int, float, float]:
    n = sum(sum(row) for row in matrix)
    if n == 0:
        raise ValueError("no rated pairs: kappa is undefined on an empty sample")
    k = len(matrix)
    observed_agreements = sum(matrix[i][i] for i in range(k))
    row_tot = [sum(matrix[i]) for i in range(k)]
    col_tot = [sum(matrix[i][j] for i in range(k)) for j in range(k)]
    p_o = observed_agreements / n
    p_e = sum(row_tot[i] * col_tot[i] for i in range(k)) / (n * n)
    return n, p_o, p_e


@dataclass(frozen=True, slots=True)
class DimensionKappa:
    dimension: str
    n: int
    categories: tuple[Hashable, ...]
    p_o: float
    p_e: float
    kappa: float | None
    note: str | None = None

    def line(self) -> str:
        if self.kappa is None:
            return f"  {self.dimension}: n={self.n} kappa=undefined ({self.note})"
        return (
            f"  {self.dimension}: n={self.n} kappa={self.kappa:.4f} "
            f"(p_o={self.p_o:.4f}, p_e={self.p_e:.4f})"
        )


def kappa_for_dimension(
    dimension: str,
    pairs: Sequence[LabelPair],
    categories: Sequence[Hashable] | None = None,
) -> DimensionKappa:
    """Cohen's kappa for one dimension from the two raters' label pairs. `categories` defaults to
    every label seen; pass it to fix the scale (so an unused score still has a row and column)."""
    if not pairs:
        return DimensionKappa(dimension, 0, (), 0.0, 0.0, None, note="no scored campaigns yet")
    cats = list(categories) if categories is not None else category_order(pairs)
    matrix = confusion_matrix(pairs, cats)
    n, p_o, p_e = _p_o_p_e(matrix)
    if p_e >= 1.0:
        return DimensionKappa(
            dimension,
            n,
            tuple(cats),
            p_o,
            p_e,
            None,
            note="chance agreement is total (a rater used a single label)",
        )
    return DimensionKappa(dimension, n, tuple(cats), p_o, p_e, (p_o - p_e) / (1.0 - p_e))


def per_dimension_kappa(
    ratings_by_dimension: Mapping[str, Sequence[LabelPair]],
    *,
    categories: Mapping[str, Sequence[Hashable]] | None = None,
    dimensions: Sequence[str] = HUMAN_RATED_DIMENSIONS,
) -> list[DimensionKappa]:
    """Kappa for each rubric dimension, in `dimensions` order. A dimension with no pairs is reported
    as 'no scored campaigns yet' rather than omitted, so the report shows the whole rubric and makes
    the unrated state visible instead of silent."""
    out: list[DimensionKappa] = []
    for dim in dimensions:
        pairs = ratings_by_dimension.get(dim, ())
        cats = categories.get(dim) if categories is not None else None
        out.append(kappa_for_dimension(dim, pairs, cats))
    return out


def kappa_lines(results: Sequence[DimensionKappa]) -> list[str]:
    """ASCII only, like the rest of the evaluation report (metrics.py: the console is cp1252)."""
    out = [
        "COHEN'S KAPPA per rubric dimension (two human raters, blind to arm; section 6, D2)",
        "  (computation only until the second rater exists and the 45 are scored: threat V21)",
    ]
    out += [r.line() for r in results]
    return out
