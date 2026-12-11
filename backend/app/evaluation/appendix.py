"""The raw per-run log appendix (`docs/evaluation-plan.md` §5: "Raw per-run logs committed as an
appendix. Failed and capped runs included.").

The headline figures are computed over the PRIMARY attempt of each paired request only
(`metrics.py`), but the plan requires the raw log of **every** run to be committed beside them —
including the runs that never reach a figure: failed (infrastructure-invalidated) runs, capped
(budget-stopped `partial`) runs, gate-blocked runs, superseded re-run originals and non-primary
attempts. Dropping them would hide exactly the runs a reader must be able to audit (`Rules.md` A2:
failed and capped runs are reported, not dropped).

Pure over the `RunRecord` list `run_records` already returns (that read covers every evaluation run,
not only the paired ones), so no new database read is added. The numbers are the WORK numbers the
metrics use (last-attempt calls/cost; `llm_attempts`); each row says plainly how its run ended and
whether it was capped, so the appendix and the figures cannot silently disagree.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass

from app.evaluation.metrics import RunRecord


@dataclass(frozen=True, slots=True)
class AppendixRow:
    request_id: str
    position: int
    brand_id: str
    arm: str
    run_id: str
    status: str
    ending: str  # result | invalidated | unfinished (the attempt rule's reading)
    capped: bool  # a budget stop (status 'partial', Rules.md C4)
    blocked: bool  # a gate block (status 'blocked'): a result in its own right
    infrastructure_failure: str | None
    superseded: bool  # another run records this one as the run it replaced (migration 0048)
    provider_retry: bool  # answered after a provider 5xx (Amendment 2)
    work_calls: int
    searches: int | None
    pages_fetched: int | None
    work_cost_usd: float
    model_ms: float
    depth: str | None


def per_run_rows(records: Iterable[RunRecord]) -> list[AppendixRow]:
    """Every run as one appendix row, sorted by (position, request, arm, run id) so the order is
    stable and independent of insertion time. No run is filtered out."""
    rows = [
        AppendixRow(
            request_id=r.request_id,
            position=r.position,
            brand_id=r.brand_id,
            arm=r.arm,
            run_id=str(r.run_id),
            status=r.status,
            ending=r.ending,
            capped=r.status == "partial",
            blocked=r.status == "blocked",
            infrastructure_failure=(r.failure or {}).get("infrastructure_failure"),
            superseded=r.superseded,
            provider_retry=r.provider_retry,
            work_calls=r.work_calls,
            searches=r.searches,
            pages_fetched=r.pages_fetched,
            work_cost_usd=round(r.work_cost_usd, 6),
            model_ms=r.model_ms,
            depth=r.depth,
        )
        for r in records
    ]
    return sorted(rows, key=lambda x: (x.position, x.request_id, x.arm, x.run_id))


def appendix_dicts(records: Iterable[RunRecord]) -> list[dict[str, object]]:
    """The appendix as plain dicts, for the committed `--json` output."""
    return [asdict(row) for row in per_run_rows(records)]


def appendix_lines(records: Iterable[RunRecord]) -> list[str]:
    """ASCII only (the evaluation console is cp1252; `metrics.py`). Failed and capped runs are kept
    and marked, never dropped; a count of each is printed so a reader sees how many are present."""
    rows = per_run_rows(records)
    invalid = sum(1 for r in rows if r.ending == "invalidated")
    capped = sum(1 for r in rows if r.capped)
    blocked = sum(1 for r in rows if r.blocked)
    out = [
        "RAW PER-RUN LOG APPENDIX (section 5): every run, failed and capped included (Rules.md A2)",
        f"  {len(rows)} run(s): {invalid} infrastructure-invalidated, {capped} capped (budget), "
        f"{blocked} gate-blocked; cost is list-price-equivalent USD, no money paid (Rules.md C0)",
    ]
    for r in rows:
        flags = []
        if r.ending == "invalidated":
            flags.append(f"INVALIDATED:{r.infrastructure_failure}")
        if r.capped:
            flags.append("CAPPED")
        if r.blocked:
            flags.append("BLOCKED")
        if r.superseded:
            flags.append("SUPERSEDED")
        if r.provider_retry:
            flags.append("PROVIDER-RETRY")
        if r.ending == "unfinished":
            flags.append("UNFINISHED")
        searches = "?" if r.searches is None else str(r.searches)
        pages = "?" if r.pages_fetched is None else str(r.pages_fetched)
        tail = ("  " + " ".join(flags)) if flags else ""
        out.append(
            f"  pos{r.position} {r.request_id} {r.arm:11} {r.status:16} "
            f"calls={r.work_calls} searches={searches} pages={pages} "
            f"cost=${r.work_cost_usd:.6f} model_ms={r.model_ms:.0f} depth={r.depth or '-'}"
            f"{tail}  ({r.run_id})"
        )
    return out
