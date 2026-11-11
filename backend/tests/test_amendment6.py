"""Amendment 6 and the strong-tier bound (owner, 11 November 2026).

1. A repair-exhausted failure INSIDE the claim gate is a RESULT (a blocked copy), not an
   invalidation; an infrastructure failure there is NOT a blocked copy (it invalidates).
2. The blocked-copy share is reported per arm, and a blocked campaign is excluded from the rating
   sample rather than shown to a rater.
3. The evaluation's strong-tier use is bounded before a run starts, in code.
4. The invalidation message names the kind; Baseline A's null pages are a structural zero.
"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.core.infrastructure import INFRASTRUCTURE_FAILURES
from app.errors import ProviderUnavailable, QuotaExhausted, StructuredOutputInvalid
from app.evaluation.generation import Checkpoint, GenerationStopped, generate
from app.evaluation.metrics import PairedRequest, arm_totals, blocked_copy_lines
from app.evaluation.strong_tier import (
    preflight_refusal,
    strong_guard,
    worst_case_strong_calls_per_run,
)
from app.orchestrator.runner import INVALIDATION_REASON
from tests.generation_fakes import FileRunner, round_one_items
from tests.test_evaluation_metrics import run
from tests.test_orchestrator_graph import Harness

pytestmark = pytest.mark.anyio


# ── step 11: what is a result and what is not ─────────────────────────────────────────────────


def raising(exc: Exception) -> Any:
    async def extract(ctx: Any, copy: Any) -> Any:
        raise exc

    return extract


async def test_a_repair_exhausted_extraction_stands_as_a_block_not_an_invalidation() -> None:
    """The ruling: A7 reads what the ARM produced, so invalidating would remove the cases where an
    arm's copy was hardest to parse. The run parks with the block, as before Amendment 4."""
    h = Harness(extractor=raising(StructuredOutputInvalid("invalid after repair")))
    h.max_revisions = 0
    h.deps.max_revisions = 0
    out = await h.start()
    assert out.status == "suspended"  # parked, not invalidated
    assert [f["kind"] for f in out.state["validation"]["findings"]] == ["gate_error"]
    assert out.state["validation"]["outcome"] == "block"
    assert not out.state.get("invalidated")
    assert not any(e.get("infrastructure") for e in out.state.get("errors", []))


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (QuotaExhausted("strong tier: 20 of 20 used"), "quota_exhausted"),
        (ProviderUnavailable("503 on every attempt"), "provider_unavailable"),
    ],
)
async def test_an_infrastructure_failure_in_the_claim_gate_is_not_a_blocked_copy(
    exc: Exception, kind: str
) -> None:
    """An exhausted daily quota or an outage at step 11 used to become a `gate_error` BLOCK, which
    would have put the provider's quota into the blocked-copy rate. It invalidates, like every
    other agent's infrastructure gap, before any human sees it."""
    h = Harness(extractor=raising(exc))
    out = await h.start()
    assert out.status == "invalidated"
    assert out.state["invalidated"]["infrastructure_failure"] == kind
    assert not any(c[0] == "suspend" for c in h.ledger.calls)
    assert h.blocked_seen == [] and h.memory_calls == []
    failure = h.ledger.failures[0]
    assert failure is not None and failure["gaps"][0]["agent"] == "A7"
    # and the words say what happened, not "the provider was unavailable" for every kind
    assert INVALIDATION_REASON[kind] in failure["message"]


async def test_a_repair_exhausted_a7_risk_read_stands_as_a_declared_gap_not_an_invalidation() -> (
    None
):
    """Owner, 2026-11-11: the advisory reads the arm's copy too, and only two arms have one."""
    from app.agents.mock import mock_agents
    from tests.test_orchestrator_graph import Failing

    agents = {**mock_agents(), "A7": Failing("A7", StructuredOutputInvalid("invalid after repair"))}
    h = Harness(agents=agents)
    out = await h.start()
    assert out.status == "suspended" and not out.state.get("invalidated")
    gap = next(e for e in out.state["errors"] if e["agent"] == "A7")
    assert gap["error"] == "StructuredOutputInvalid" and gap["infrastructure"] is None


async def test_an_outage_in_the_a7_risk_read_still_invalidates() -> None:
    from app.agents.mock import mock_agents
    from tests.test_orchestrator_graph import Failing

    agents = {**mock_agents(), "A7": Failing("A7", ProviderUnavailable("503 on the advisory"))}
    out = await Harness(agents=agents).start()
    assert out.status == "invalidated"


async def test_an_a3_repair_failure_is_still_invalidated_by_amendment_4() -> None:
    """Amendment 6 narrows Amendment 4 for the gate and the advisory only."""
    from app.agents.mock import mock_agents
    from tests.test_orchestrator_graph import Failing

    agents = {**mock_agents(), "A3": Failing("A3", StructuredOutputInvalid("invalid after repair"))}
    out = await Harness(agents=agents).start()
    assert out.status == "invalidated"
    assert out.state["invalidated"]["infrastructure_failure"] == "schema_exhausted"


def test_every_infrastructure_kind_has_its_own_words() -> None:
    assert set(INVALIDATION_REASON) == set(INFRASTRUCTURE_FAILURES)
    assert len(set(INVALIDATION_REASON.values())) == len(INVALIDATION_REASON)
    assert "provider" not in INVALIDATION_REASON["schema_exhausted"]


# ── the blocked-copy rate ─────────────────────────────────────────────────────────────────────


def with_outcome(record: Any, outcome: str | None) -> Any:
    from dataclasses import replace

    return replace(record, validation_outcome=outcome)


def test_the_blocked_copy_share_is_reported_per_arm_with_zero_included() -> None:
    a = with_outcome(run("R19", "baseline_a", searches=0, pages=None, depth="D0"), "block")
    b = with_outcome(run("R19", "baseline_b"), "pass")
    p = with_outcome(run("R19", "proposed"), "pass")
    a2 = with_outcome(run("R20", "baseline_a", searches=0, pages=None, depth="D0"), "pass")
    b2 = with_outcome(run("R20", "baseline_b"), "pass")
    p2 = with_outcome(run("R20", "proposed"), "pass")
    paired = [
        PairedRequest("R19", 1, "B07", {"baseline_a": a, "baseline_b": b, "proposed": p}),
        PairedRequest("R20", 2, "B07", {"baseline_a": a2, "baseline_b": b2, "proposed": p2}),
    ]
    text = "\n".join(blocked_copy_lines(paired))
    assert "baseline_a  1 of 2 blocked = 50%" in text
    assert "baseline_b  0 of 2 blocked = 0%" in text  # zero is printed, not omitted
    assert "proposed    0 of 2 blocked = 0%" in text
    assert "R19" in text and "usable output 1 of 2" in text


def test_with_no_pairs_the_section_still_says_so() -> None:
    assert "no paired requests" in blocked_copy_lines([])[0]


# ── Baseline A's null pages are a structural zero ─────────────────────────────────────────────


def test_baseline_a_null_pages_are_not_an_unknown_but_another_arms_are() -> None:
    a = run("R19", "baseline_a", searches=0, pages=None, depth="D0")
    assert arm_totals([a]).pages_unknown == 0 and arm_totals([a]).pages_fetched == 0
    b = run("R19", "baseline_b", pages=None)
    assert arm_totals([b]).pages_unknown == 1  # a researching arm with no figure IS missing one


# ── the strong-tier bound ─────────────────────────────────────────────────────────────────────


def test_the_worst_case_per_run_is_the_call_and_its_repair_for_every_draft() -> None:
    assert worst_case_strong_calls_per_run(2) == 6  # what the first B07 run spent
    assert worst_case_strong_calls_per_run(0) == 2


def test_the_preflight_needs_headroom_for_the_whole_worst_case() -> None:
    assert preflight_refusal(made_today=14, rpd=20, worst_case=6) is None
    why = preflight_refusal(
        made_today=15, rpd=20, worst_case=6, resets_at=datetime(2026, 11, 12, 8, tzinfo=UTC)
    )
    assert why is not None and "5 remain" in why and "2026-11-12" in why


def test_nine_regulated_runs_need_at_least_three_days_at_the_worst_case() -> None:
    """The plan's worst case, stated and asserted so it cannot be silent (decision-log 2.39: the
    worst case is ABOVE the daily cap, a scheduling requirement)."""
    per_run, per_day, runs = worst_case_strong_calls_per_run(2), 20, 9
    assert per_run * runs == 54
    assert per_day // per_run == 3  # runs startable on one day with guaranteed headroom
    assert -(-runs // (per_day // per_run)) == 3


async def test_a_guarded_request_is_refused_before_its_attempt_is_begun(tmp_path: Path) -> None:
    items = round_one_items()
    refused_request = items[0].request_id
    calls: list[str] = []

    async def used() -> int:
        return 19

    guard = strong_guard(
        touches_strong=lambda rid: rid == refused_request,
        made_today=used,
        rpd=20,
        worst_case=6,
    )

    async def spy(request_id: str) -> str | None:
        calls.append(request_id)
        return await guard(request_id)

    ckpt = Checkpoint(tmp_path / "c.jsonl")
    runner = FileRunner(tmp_path / "db.json")
    with pytest.raises(GenerationStopped, match="STRONG-TIER HEADROOM"):
        await generate(items, runner, ckpt, "round:1", stop_after=1, guard=spy)
    assert runner.started == []  # nothing was started
    assert ckpt.events() == []  # and no `intent` was written: no half-begun attempt to reconcile
    assert calls == [refused_request]


async def test_a_request_that_does_not_touch_the_strong_tier_is_never_refused(
    tmp_path: Path,
) -> None:
    async def used() -> int:
        return 20

    guard = strong_guard(touches_strong=lambda rid: False, made_today=used, rpd=20, worst_case=6)
    runner = FileRunner(tmp_path / "db.json")
    report = await generate(
        round_one_items(), runner, Checkpoint(tmp_path / "c.jsonl"), "round:1",
        stop_after=1, guard=guard,
    )  # fmt: skip
    assert len(report.started) == 1
