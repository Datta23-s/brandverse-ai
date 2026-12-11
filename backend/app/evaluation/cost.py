"""Cost per approved campaign, per arm, by tier (`PRD.md` §7.1; `docs/evaluation-plan.md` §4).

The rubric's cost-efficiency figure is **tokens per approved campaign (primary), with list-price USD
per approved campaign alongside, labelled list-price-derived, not money paid** (`PRD.md` §7.1).
Every cost figure in this project says so: the models run on the Gemini free tier and NOTHING was
paid (`Rules.md` C0, `config/models.yaml`). The USD here is the paid-tier LIST price of the same
tokens, kept only for comparison.

WHAT IS COUNTED.
  - **Approved campaigns only.** A campaign counts when the latest approval decision on it is
    `approve` (the approval queue writes a new row per decision; `supabase/migrations/0009`,
    `0041`). A campaign that was revised, rejected, undecided or never decided is NOT an approved
    campaign and its tokens are not in the denominator or the numerator.
  - **Work tokens, not spend.** The tokens are the LAST attempt of each (step, revision round,
    agent), never a resume duplicate, an orphaned row or a provider-5xx retry — the same WORK
    definition as the headline figures (`app/evaluation/llm_attempts.totals`, `metrics.py`). A
    resumed run spent twice and worked once, and cost-per-campaign is a statement about work.
  - **By tier.** Each call carries its tier (`llm_calls.tier`: free, standard, strong). The strong
    tier is touched only by the regulated brand's claim extraction, in every arm
    (`app/evaluation/strong_tier.py`), so a per-tier split shows where the tokens of an approved
    campaign actually go.

PARAMETERIZED OVER WHATEVER APPROVALS EXIST. The pure functions take the approved campaigns and the
work calls as data; the DB read assembles them. With no approvals yet the report says so rather than
dividing by zero — round 1's approvals are the owner's registered next step and are the dissertation
data, never fabricated here.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from psycopg import AsyncConnection

from app.evaluation.llm_attempts import NOT_WORK, llm_calls_by_attempt

TIER_ORDER: tuple[str, ...] = ("free", "standard", "strong")


@dataclass(frozen=True, slots=True)
class CostCall:
    """One WORK call of a run, with its tier and the list-price-equivalent USD of its tokens."""

    run_id: UUID
    arm: str
    tier: str
    input_tokens: int
    output_tokens: int
    list_price_usd: float

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True, slots=True)
class ApprovedCampaign:
    """A campaign whose latest approval decision is `approve`, with its run and arm."""

    campaign_id: UUID
    run_id: UUID
    arm: str


@dataclass(frozen=True, slots=True)
class TierCost:
    tier: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    list_price_usd: float = 0.0

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True, slots=True)
class ArmCost:
    arm: str
    approved_campaigns: int
    by_tier: Mapping[str, TierCost]

    @property
    def total_tokens(self) -> int:
        return sum(t.tokens for t in self.by_tier.values())

    @property
    def total_list_price_usd(self) -> float:
        return round(sum(t.list_price_usd for t in self.by_tier.values()), 6)

    def _per_campaign(self, value: float) -> float | None:
        return None if self.approved_campaigns == 0 else value / self.approved_campaigns

    @property
    def tokens_per_approved_campaign(self) -> float | None:
        return self._per_campaign(self.total_tokens)

    @property
    def usd_per_approved_campaign(self) -> float | None:
        return self._per_campaign(self.total_list_price_usd)

    def lines(self) -> list[str]:
        if self.approved_campaigns == 0:
            return [f"  {self.arm}: no approved campaigns yet (nothing to average over)"]
        tpc = self.tokens_per_approved_campaign
        upc = self.usd_per_approved_campaign
        out = [
            f"  {self.arm}: {self.approved_campaigns} approved campaign(s); "
            f"{tpc:.1f} tokens/approved campaign (PRIMARY), "
            f"list-price-equivalent ${upc:.6f}/approved campaign (no money was paid)"
        ]
        for tier in [*TIER_ORDER, *sorted(set(self.by_tier) - set(TIER_ORDER))]:
            t = self.by_tier.get(tier)
            if t is None or t.calls == 0:
                continue
            out.append(
                f"      {tier:8} {t.tokens / self.approved_campaigns:8.1f} tokens/campaign "
                f"({t.input_tokens} in + {t.output_tokens} out over {t.calls} work call(s); "
                f"list-price-equivalent ${t.list_price_usd:.6f})"
            )
        return out


@dataclass(frozen=True, slots=True)
class CostReport:
    arms: Sequence[ArmCost]
    unapproved_note: str = (
        "Cost efficiency is tokens per approved campaign (PRD.md section 7.1): a campaign counts "
        "only when its latest approval decision is `approve`. USD is the paid-tier LIST price of "
        "the same tokens, not money paid (Rules.md C0)."
    )
    extra: Sequence[str] = field(default_factory=tuple)

    def lines(self) -> list[str]:
        out = [
            "COST PER APPROVED CAMPAIGN, by arm and tier (PRD.md section 7.1 cost efficiency)",
            f"  {self.unapproved_note}",
        ]
        if not any(a.approved_campaigns for a in self.arms):
            out.append(
                "  NO APPROVED CAMPAIGNS YET: round 1's approvals are the owner's next step."
            )
        for arm in self.arms:
            out += arm.lines()
        out += [f"  {x}" for x in self.extra]
        return out


def latest_approved(
    rows: Iterable[tuple[UUID, UUID, str, str]],
) -> dict[UUID, tuple[UUID, str]]:
    """From approval rows (campaign_id, run_id, arm, outcome) in DECISION ORDER, the campaigns whose
    LATEST decision is `approve`, mapped to (run_id, arm). A later revise/reject un-approves a
    campaign that an earlier row approved (one decision per round; migration 0041)."""
    latest: dict[UUID, tuple[UUID, str, str]] = {}
    for campaign_id, run_id, arm, outcome in rows:
        latest[campaign_id] = (run_id, arm, outcome)
    return {
        cid: (run_id, arm) for cid, (run_id, arm, outcome) in latest.items() if outcome == "approve"
    }


def cost_per_approved_campaign(
    approved: Sequence[ApprovedCampaign],
    calls: Iterable[CostCall],
    *,
    arms: Sequence[str] | None = None,
) -> list[ArmCost]:
    """Tokens and list-price USD per approved campaign, per arm, split by tier. Only calls whose run
    is an approved campaign's run are counted (the cost OF the approved campaigns), and only arms
    with at least one approved campaign unless `arms` names the arms to report."""
    approved_runs: dict[UUID, str] = {a.run_id: a.arm for a in approved}
    count_by_arm: dict[str, int] = {}
    for a in approved:
        count_by_arm[a.arm] = count_by_arm.get(a.arm, 0) + 1
    acc: dict[str, dict[str, TierCost]] = {}
    for call in calls:
        if call.run_id not in approved_runs:
            continue
        arm = approved_runs[call.run_id]
        tier_acc = acc.setdefault(arm, {})
        prev = tier_acc.get(call.tier, TierCost(call.tier))
        tier_acc[call.tier] = TierCost(
            tier=call.tier,
            calls=prev.calls + 1,
            input_tokens=prev.input_tokens + call.input_tokens,
            output_tokens=prev.output_tokens + call.output_tokens,
            list_price_usd=round(prev.list_price_usd + call.list_price_usd, 6),
        )
    report_arms = list(arms) if arms is not None else sorted(count_by_arm)
    return [
        ArmCost(arm=arm, approved_campaigns=count_by_arm.get(arm, 0), by_tier=acc.get(arm, {}))
        for arm in report_arms
    ]


# ── the read ──────────────────────────────────────────────────────────────────────────────────

# Evaluation approvals only (not calibration, not tuning), evaluation organisations only, the same
# filters as app/evaluation/approvals.py. Joined to the campaign's run and arm.
APPROVED_CAMPAIGNS_SQL = """
select a.campaign_id, c.run_id, r.arm, a.outcome
from approvals a
join organisations o on o.id = a.org_id
join campaigns c on c.id = a.campaign_id and c.org_id = a.org_id
join runs r on r.id = c.run_id and r.org_id = c.org_id
where a.org_id = any(%(org_ids)s)
  and not a.is_calibration
  and a.kind = 'evaluation'
  and not o.is_practice
  and not o.is_test
order by a.decided_at, a.id
"""

# The tier of each call, read alongside the attempt-aware list so WORK rows keep the validated
# attempt logic (llm_attempts) and only gain their tier.
CALL_TIERS_SQL = """
select l.id, l.tier
from public.llm_calls l
join public.organisations o on o.id = l.org_id
where l.org_id = any(%(org_ids)s)
  and not o.is_practice
  and not o.is_test
"""


async def approved_campaigns(
    conn: AsyncConnection, org_ids: Collection[UUID]
) -> list[ApprovedCampaign]:
    cur = await conn.execute(APPROVED_CAMPAIGNS_SQL, {"org_ids": list(org_ids)})
    rows = [(cid, run_id, arm, outcome) for cid, run_id, arm, outcome in await cur.fetchall()]
    chosen = latest_approved(rows)
    return [ApprovedCampaign(cid, run_id, arm) for cid, (run_id, arm) in chosen.items()]


async def work_cost_calls(
    conn: AsyncConnection, org_ids: Collection[UUID], arm_of_run: Mapping[UUID, str]
) -> list[CostCall]:
    """The WORK calls (last attempt; not orphaned, provider-unavailable or refused) with their tier.
    `arm_of_run` maps a run id to its arm (from the run records); a call whose run is not in it is
    skipped, so only evaluation runs the caller recognises contribute."""
    rows = await llm_calls_by_attempt(conn, list(org_ids))
    cur = await conn.execute(CALL_TIERS_SQL, {"org_ids": list(org_ids)})
    tier_of = {int(cid): str(tier) for cid, tier in await cur.fetchall()}
    out: list[CostCall] = []
    for row in rows:
        if not row.last_attempt or row.outcome in NOT_WORK or row.outcome == "refused":
            continue
        arm = arm_of_run.get(row.run_id)
        if arm is None:
            continue
        out.append(
            CostCall(
                run_id=row.run_id,
                arm=arm,
                tier=tier_of.get(row.id, "unknown"),
                input_tokens=row.input_tokens or 0,
                output_tokens=row.output_tokens or 0,
                list_price_usd=round(row.cost_usd or 0.0, 6),
            )
        )
    return out


async def build_cost_report(
    conn: AsyncConnection,
    org_ids: Collection[UUID],
    arm_of_run: Mapping[UUID, str],
    *,
    arms: Sequence[str] | None = None,
) -> CostReport:
    approved = await approved_campaigns(conn, org_ids)
    calls = await work_cost_calls(conn, org_ids, arm_of_run)
    return CostReport(arms=cost_per_approved_campaign(approved, calls, arms=arms))
