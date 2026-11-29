"""The evaluation's strong-tier bound, in code (owner, 2026-11-11).

THE FACTS, as established from the registered design and the code, not from memory.

* **Where strong calls come from.** In the pipeline exactly one place routes to the strong tier:
  the claim classifier's step-11 extraction (`app/core/claim_classifier.classifier_tier`, Rules.md
  T4), chosen at the START of the call by the product's sector, not by escalating after a
  failure. A7's own risk read, A1 to A6 and both baselines' generators are Standard. The tier is
  therefore touched only by requests whose brand is regulated: in the test set B07, requests
  R19, R20 and R21, in EVERY arm (the extraction is arm-blind).
* **Per run.** Each draft is extracted once, plus at most one repair (`LLMGateway.structured`),
  and a run has `1 + max_revision_rounds` drafts (default 2 rounds: 3 drafts). The worst case in
  LOGICAL strong calls is `2 * (1 + max_revision_rounds)`: 6, which is what the first B07 run
  spent. Provider 5xx retries are rows of their own and count against the provider's quota, so
  they are a further allowance the pre-flight does not try to predict; the gateway's admission
  refusal below is the backstop for them.
* **Per day.** The strong tier's model allows 20 requests a day, reset at 00:00 America/Los_Angeles
  (`config/models.yaml`). One regulated run's worst case is 6, so **at most 3 regulated runs can
  be started on one day with their worst case guaranteed headroom**; the 9 B07 runs need at least
  3 such days in the worst case (54 logical calls) and about 2 in the typical one (3 to 4 each).

THE BOUND HAS TWO LAYERS, and the second is what makes the first a courtesy and not a hope.

1. **Pre-flight (this module).** Before a run of a request that touches the strong tier is
   STARTED, the driver requires headroom for that run's worst case; otherwise the batch STOPS
   with the time of the next reset. Nothing is started that the day's quota could not finish.
2. **Admission (`app/llm/ledger.py`, `QuotaExhausted`).** The gateway refuses any call once the
   model has used its requests since the reset, on every path. What happens to the REFUSED call is
   the part this change fixes: in step 11 it used to be caught as any exception and recorded as a
   `gate_error` BLOCK, which would have put the quota into the blocked-copy rate (a result,
   Amendment 6). It is now an infrastructure failure: a declared gap of kind `quota_exhausted`,
   ending the run invalidated before any human sees it (`Nodes.validate_evidence`).

Pure functions here; the driver supplies the counts (`scripts/evaluation_generate.py`).
"""

from collections.abc import Awaitable, Callable
from datetime import datetime

STRONG_CALLS_PER_RUN_FACTOR = 2  # the call and at most one repair, per draft

# THE ENVELOPE (owner, 2026-11-11: up to 54 strong calls for the evaluation), ENFORCED in code by
# Amendment 7 (owner, 2026-11-29). It counts every strong-tier row of the evaluation database that
# was not refused, provider retries included (the provider was asked). Before a run that touches the
# strong tier is started, `spent + worst case of one run` must fit inside it, the same rule as the
# daily quota's; otherwise the batch STOPS and the owner decides. So the stop can come before 54 is
# literally reached: a run the envelope could not finish is never started.
STRONG_ENVELOPE_CALLS = 54


def envelope_refusal(*, spent: int, envelope: int, worst_case: int) -> str | None:
    """Why the next run that touches the strong tier may not be started, or None when it may."""
    left = envelope - spent
    if left >= worst_case:
        return None
    return (
        f"STRONG-TIER ENVELOPE: {spent} of the evaluation's {envelope} strong calls are spent, "
        f"{left} remain, and one regulated run's worst case is {worst_case}. ESCALATED to the "
        "owner (Amendment 7): the envelope is not exceeded and not raised without a ruling."
    )


def worst_case_strong_calls_per_run(max_revision_rounds: int) -> int:
    """Logical strong calls of one run that touches the tier: the call and its one repair, for
    every draft (`1 + max_revision_rounds` of them). Provider-retry rows are extra, unpredicted."""
    return STRONG_CALLS_PER_RUN_FACTOR * (1 + max_revision_rounds)


def preflight_refusal(
    *, made_today: int, rpd: int, worst_case: int, resets_at: datetime | None = None
) -> str | None:
    """Why a run that touches the strong tier may not be started now, or None when it may."""
    headroom = rpd - made_today
    if headroom >= worst_case:
        return None
    when = f" The quota resets at {resets_at.isoformat()}." if resets_at is not None else ""
    return (
        f"STRONG-TIER HEADROOM: {made_today} of {rpd} requests are used today, {headroom} remain, "
        f"and one regulated run's worst case is {worst_case}. Not starting it: a run the quota "
        f"cannot finish would end invalidated and spend a re-run.{when}"
    )


Guard = Callable[[str], Awaitable[str | None]]
"""Given a request id, why it may not be started now (a reason to STOP the batch), or None."""


def strong_guard(
    *,
    touches_strong: Callable[[str], bool],
    made_today: Callable[[], Awaitable[int]],
    rpd: int,
    worst_case: int,
    resets_at: Callable[[], datetime] | None = None,
    spent_in_evaluation: Callable[[], Awaitable[int]] | None = None,
    envelope: int = STRONG_ENVELOPE_CALLS,
) -> Guard:
    """The guard `generate` calls before it begins an item. A request that does not touch the
    strong tier is never refused by it; the counts are read at the moment of the check, not once at
    start-up, because earlier items of the same batch spend the quota and the envelope. The
    envelope is checked first: when it refuses, waiting for the daily reset would not help."""

    async def check(request_id: str) -> str | None:
        if not touches_strong(request_id):
            return None
        if spent_in_evaluation is not None and (
            why := envelope_refusal(
                spent=await spent_in_evaluation(), envelope=envelope, worst_case=worst_case
            )
        ):
            return why
        return preflight_refusal(
            made_today=await made_today(),
            rpd=rpd,
            worst_case=worst_case,
            resets_at=resets_at() if resets_at is not None else None,
        )

    return check
