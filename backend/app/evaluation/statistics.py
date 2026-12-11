"""Section 5 statistics for the evaluation report (`docs/evaluation-plan.md` section 5).

Pure stdlib, the same choice as `app/evaluation/echo.py`: scipy is only a transitive dependency
(the embeddings group, which `uv sync --locked` has dropped before) and the dependency rule needs
the owner's approval to declare it. See `HANDOVER_phase10_engineering.md`.

The plan registers, word for word (section 5):

  - Mean and SD per metric per arm.
  - Paired comparison per request (Proposed vs Baseline B, Proposed vs Baseline A): paired t-test
    if differences pass a normality check, otherwise Wilcoxon signed-rank. Report p-values.

ONE decision is deliberately NOT made here, because it is the owner's: which normality test gates
the choice of test (Shapiro-Wilk conventionally reaches for scipy -> dependency approval; a stdlib
omnibus is the alternative). Until it is ruled, BOTH p-values are reported and `gate=None` selects
neither. The betai/paired-t and Wilcoxon numbers were validated against scipy ONCE, offline, and the
expected values are hardcoded in `tests/test_statistics.py`, so the committed test has no scipy
dependency.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.evaluation.metrics import ARMS, BASELINE, PairedRequest, RunRecord

METRICS: dict[str, Callable[[RunRecord], float]] = {
    "work_calls": lambda r: float(r.work_calls),
    "searches": lambda r: float(r.searches or 0),
    "work_cost_usd": lambda r: float(r.work_cost_usd),
    "model_ms": lambda r: float(r.model_ms),
}


@dataclass(frozen=True, slots=True)
class MetricSummary:
    arm: str
    metric: str
    n: int
    mean: float
    sd: float | None

    def line(self) -> str:
        sd = "undefined (n<2)" if self.sd is None else f"{self.sd:.4f}"
        return f"  {self.arm} {self.metric}: n={self.n} mean={self.mean:.4f} sd={sd}"


def metric_summaries(
    paired: Sequence[PairedRequest],
    *,
    arms: Sequence[str] = ARMS,
    metrics: Sequence[str] = tuple(METRICS),
) -> list[MetricSummary]:
    out: list[MetricSummary] = []
    for arm in arms:
        for metric in metrics:
            read = METRICS[metric]
            values = [read(p.arms[arm]) for p in paired if arm in p.arms]
            n = len(values)
            mean = statistics.fmean(values) if values else 0.0
            sd = statistics.stdev(values) if n >= 2 else None
            out.append(MetricSummary(arm, metric, n, mean, sd))
    return out


def paired_differences(
    paired: Sequence[PairedRequest],
    arm: str,
    metric: str,
    *,
    baseline_arm: str = BASELINE,
) -> list[float]:
    read = METRICS[metric]
    diffs: list[float] = []
    for p in paired:
        if arm in p.arms and baseline_arm in p.arms:
            diffs.append(read(p.arms[baseline_arm]) - read(p.arms[arm]))
    return diffs


def _betacf(a: float, b: float, x: float) -> float:
    tiny = 1e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1.0 / d
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3.0e-12:
            return h
    raise ValueError("betacf failed to converge (a,b,x too large)")


def incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def student_t_sf_two_sided(t: float, df: float) -> float:
    if df <= 0:
        raise ValueError("degrees of freedom must be positive")
    if t == 0.0:
        return 1.0
    x = df / (df + t * t)
    return incomplete_beta(df / 2.0, 0.5, x)


def _normal_sf(z: float) -> float:
    return statistics.NormalDist().cdf(-z)


@dataclass(frozen=True, slots=True)
class TestResult:
    name: str
    statistic: float
    p_value: float
    method: str
    n: int


def paired_t_test(diffs: Sequence[float]) -> TestResult:
    n = len(diffs)
    if n < 2:
        raise ValueError("paired t-test needs at least 2 pairs")
    mean = statistics.fmean(diffs)
    sd = statistics.stdev(diffs)
    if sd == 0.0:
        return TestResult(
            "paired_t",
            math.inf if mean != 0 else 0.0,
            0.0 if mean != 0 else 1.0,
            "degenerate (zero variance)",
            n,
        )
    t = mean / (sd / math.sqrt(n))
    p = student_t_sf_two_sided(t, n - 1)
    return TestResult("paired_t", t, min(1.0, max(0.0, p)), "t distribution (incomplete beta)", n)


def _average_ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _tie_groups(values: Sequence[float]) -> tuple[list[int], float]:
    seen: dict[float, int] = {}
    for v in values:
        seen[v] = seen.get(v, 0) + 1
    sizes = list(seen.values())
    tie_term = sum(c**3 - c for c in sizes)
    return sizes, float(tie_term)


def _wilcoxon_exact_two_sided(int_ranks: Sequence[int], w_plus: float) -> float:
    total = sum(int_ranks)
    counts = [0] * (total + 1)
    counts[0] = 1
    for r in int_ranks:
        for s in range(total, r - 1, -1):
            counts[s] += counts[s - r]
    denom = float(2 ** len(int_ranks))
    w = int(round(w_plus))
    le = sum(counts[: w + 1]) / denom
    ge = sum(counts[w:]) / denom
    return min(1.0, 2.0 * min(le, ge))


def wilcoxon_signed_rank(diffs: Sequence[float], *, exact_max_n: int = 30) -> TestResult:
    nonzero = [d for d in diffs if d != 0.0]
    n = len(nonzero)
    if n == 0:
        raise ValueError("Wilcoxon needs at least one nonzero difference")
    abs_vals = [abs(d) for d in nonzero]
    ranks = _average_ranks(abs_vals)
    w_plus = sum(r for d, r in zip(nonzero, ranks, strict=True) if d > 0)
    w_minus = sum(r for d, r in zip(nonzero, ranks, strict=True) if d < 0)
    statistic = min(w_plus, w_minus)
    has_ties = len(set(abs_vals)) != len(abs_vals)
    if not has_ties and n <= exact_max_n:
        p = _wilcoxon_exact_two_sided([int(round(r)) for r in ranks], w_plus)
        return TestResult("wilcoxon", statistic, p, f"exact (n={n})", n)
    mean = n * (n + 1) / 4.0
    _, tie_term = _tie_groups(abs_vals)
    var = n * (n + 1) * (2 * n + 1) / 24.0 - tie_term / 48.0
    if var <= 0:
        return TestResult("wilcoxon", statistic, 1.0, "degenerate (zero variance)", n)
    z = (abs(w_plus - mean) - 0.5) / math.sqrt(var)
    p = min(1.0, 2.0 * _normal_sf(z))
    method = "normal approximation" + (
        " with tie correction" if has_ties else f" (n>{exact_max_n})"
    )
    return TestResult("wilcoxon", statistic, p, method, n)


@dataclass(frozen=True, slots=True)
class PairedComparison:
    arm: str
    baseline_arm: str
    metric: str
    n: int
    mean_difference: float
    sd_difference: float | None
    paired_t: TestResult | None
    wilcoxon: TestResult | None
    selected: str | None
    note: str | None = None

    @property
    def headline_p(self) -> float | None:
        if self.selected == "paired_t" and self.paired_t is not None:
            return self.paired_t.p_value
        if self.selected == "wilcoxon" and self.wilcoxon is not None:
            return self.wilcoxon.p_value
        return None

    def lines(self) -> list[str]:
        sd = "undefined (n<2)" if self.sd_difference is None else f"{self.sd_difference:.4f}"
        out = [
            f"  {self.arm} vs {self.baseline_arm}  {self.metric}: "
            f"n={self.n} mean diff (baseline-arm)={self.mean_difference:+.4f} sd={sd}",
        ]
        if self.note is not None:
            out.append(f"      no test: {self.note}")
            return out
        if self.paired_t is not None:
            sel = "  <- selected" if self.selected == "paired_t" else ""
            out.append(
                f"      paired-t p={self.paired_t.p_value:.4g} "
                f"(t={self.paired_t.statistic:.3f}, {self.paired_t.method}){sel}"
            )
        if self.wilcoxon is not None:
            sel = "  <- selected" if self.selected == "wilcoxon" else ""
            out.append(
                f"      wilcoxon p={self.wilcoxon.p_value:.4g} "
                f"(W={self.wilcoxon.statistic:.1f}, {self.wilcoxon.method}){sel}"
            )
        if self.selected is None:
            out.append(
                "      normality gate: OWNER DECISION PENDING -- both p-values reported, none "
                "selected (module docstring; dependency rule)"
            )
        return out


def paired_comparison(
    paired: Sequence[PairedRequest],
    arm: str,
    metric: str,
    *,
    baseline_arm: str = BASELINE,
    gate: Callable[[Sequence[float]], bool] | None = None,
) -> PairedComparison:
    diffs = paired_differences(paired, arm, metric, baseline_arm=baseline_arm)
    n = len(diffs)
    mean = statistics.fmean(diffs) if diffs else 0.0
    sd = statistics.stdev(diffs) if n >= 2 else None
    if n < 2:
        return PairedComparison(
            arm,
            baseline_arm,
            metric,
            n,
            mean,
            sd,
            None,
            None,
            None,
            note="fewer than 2 paired requests",
        )
    if all(d == 0.0 for d in diffs):
        return PairedComparison(
            arm,
            baseline_arm,
            metric,
            n,
            mean,
            sd,
            None,
            None,
            None,
            note="every paired difference is zero",
        )
    t_res = paired_t_test(diffs)
    w_res = wilcoxon_signed_rank(diffs)
    selected: str | None = None
    if gate is not None:
        selected = "paired_t" if gate(diffs) else "wilcoxon"
    return PairedComparison(arm, baseline_arm, metric, n, mean, sd, t_res, w_res, selected)


def statistics_lines(
    paired: Sequence[PairedRequest],
    *,
    arms: Sequence[str] = ("proposed", "baseline_a"),
    baseline_arm: str = BASELINE,
    metrics: Sequence[str] = tuple(METRICS),
    gate: Callable[[Sequence[float]], bool] | None = None,
) -> list[str]:
    out = ["SECTION 5 STATISTICS", "mean and SD per metric per arm:"]
    for s in metric_summaries(paired, arms=(*arms, baseline_arm), metrics=metrics):
        out.append(s.line())
    out.append("paired comparison per request (difference = baseline - arm):")
    for arm in arms:
        for metric in metrics:
            out += paired_comparison(
                paired, arm, metric, baseline_arm=baseline_arm, gate=gate
            ).lines()
    return out


# The two paired comparisons §5 registers, word for word: "Proposed vs Baseline B, Proposed vs
# Baseline A". (The A-vs-B contrast is a §4 metrics figure, not a §5 comparison, so it is NOT here.)
REGISTERED_COMPARISONS: tuple[tuple[str, str], ...] = (
    ("proposed", "baseline_b"),
    ("proposed", "baseline_a"),
)


def section5_lines(
    paired: Sequence[PairedRequest],
    *,
    comparisons: Sequence[tuple[str, str]] = REGISTERED_COMPARISONS,
    metrics: Sequence[str] = tuple(METRICS),
    gate: Callable[[Sequence[float]], bool] | None = None,
) -> list[str]:
    """§5 exactly as registered: mean/SD per metric per arm, then the paired comparison per request
    for each (arm, baseline) §5 names -- Proposed vs Baseline B and Proposed vs Baseline A. Unlike
    the general `statistics_lines`, this prints the two registered comparisons rather than mirroring
    metrics.py's each-arm-vs-Baseline-B layout, so the report matches the plan word for word."""
    arms_seen = list(dict.fromkeys(a for pair in comparisons for a in pair))
    out = ["SECTION 5 STATISTICS", "mean and SD per metric per arm:"]
    for s in metric_summaries(paired, arms=arms_seen, metrics=metrics):
        out.append(s.line())
    out.append("paired comparison per request (difference = baseline - arm):")
    for arm, baseline_arm in comparisons:
        for metric in metrics:
            out += paired_comparison(
                paired, arm, metric, baseline_arm=baseline_arm, gate=gate
            ).lines()
    return out
