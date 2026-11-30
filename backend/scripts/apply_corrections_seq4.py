"""Apply corrections.jsonl seq 4 (Amendment 7, owner, 2026-11-29) to the driver and the database.

    uv run python -m scripts.apply_corrections_seq4            # dry run: prints what it would do
    uv run python -m scripts.apply_corrections_seq4 --apply

Seq 4 ruled, and recorded as NOT yet applied:
* R19 Baseline A, `10659afa`: invalidated as `instrument_defect` and re-run. The driver's checkpoint
  says `parked` (done) and `runs` says `awaiting_approval`, so without this the driver skips it
  and the rating sheet would show its copy.
* R19 Baseline B: one attempt beyond the re-run cap. Without an `allowance` event the driver
  escalates it again.
* R13 Proposed: no re-run (nothing to apply).

What it writes, each step only if not already done (so a second run, or a run after a power cut
between the steps, changes nothing more):
1. checkpoint: a `reclassify` event for R19:baseline_a attempt 1 and an `allowance` event (1) for
   R19:baseline_b, each naming the ruling (`app/evaluation/generation.py` refuses them otherwise);
2. `runs` row of `10659afa`: status `failed`, `failure` stating the ruling, the kind and the
   PREVIOUS status, in one transaction guarded on the row still being `awaiting_approval` with no
   failure. Nothing is deleted; the campaign, its copy and its ledger rows stay as they are.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import psycopg

from app.evaluation.generation import Checkpoint
from app.orchestrator.runner import INVALIDATION_REASON

CHECKPOINT = Path("C:/BrandverseData/evaluation-runs/generation-checkpoint.jsonl")
URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
RULING = "Amendment 7 (docs/evaluation-plan.md), corrections.jsonl seq 4"
RUN_A = "10659afa-cd7e-4527-aeb6-081ff953a2f5"
ITEM_A, ITEM_B = "R19:baseline_a", "R19:baseline_b"
KIND = "instrument_defect"
APPLIED_RECORD = "evaluation/generation/corrections.jsonl seq 7"


def planned_events(cp: Checkpoint) -> list[dict[str, Any]]:
    events = cp.events()
    state = cp.state()
    out: list[dict[str, Any]] = []
    a = state[ITEM_A].attempts
    if not any(e["event"] == "reclassify" and e["item"] == ITEM_A for e in events):
        if len(a) != 1 or a[0].run_id != RUN_A or a[0].outcome != "parked":
            raise SystemExit(f"REFUSED: {ITEM_A} is not the single parked attempt of {RUN_A}: {a}")
        out.append(
            {"event": "reclassify", "item": ITEM_A, "attempt": 1, "run_id": RUN_A,
             "infrastructure_failure": KIND, "ruling": RULING}
        )  # fmt: skip
    if not any(e["event"] == "allowance" and e["item"] == ITEM_B for e in events):
        out.append({"event": "allowance", "item": ITEM_B, "extra_attempts": 1, "ruling": RULING})
    return out


def runs_failure() -> dict[str, Any]:
    return {
        "kind": "owner_ruling",
        "invalidated": True,
        "infrastructure_failure": KIND,
        "message": f"invalidated: {INVALIDATION_REASON[KIND]}",
        "ruling": RULING,
        "reason": "every strong-tier claim extraction in the run (6 of 6) stopped at 2034 tokens "
        "against the old 2048 cap",
        "previous_status": "awaiting_approval",
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    apply = p.parse_args().apply
    cp = Checkpoint(CHECKPOINT)
    events = planned_events(cp)
    with psycopg.connect(URL) as c:
        name = c.execute("select current_database()").fetchone()
        if name != ("brandverse_evaluation",):
            raise SystemExit(f"REFUSED: target is {name}")
        row = c.execute("select status, failure from runs where id = %s", (RUN_A,)).fetchone()
        print(f"runs {RUN_A[:8]} now: {row}")
        update_needed = row is not None and row[0] == "awaiting_approval" and row[1] is None
        already = row is not None and row[0] == "failed" and (row[1] or {}).get("ruling") == RULING
        if not update_needed and not already:
            raise SystemExit(f"REFUSED: {RUN_A[:8]} is in an unexpected state: {row}")
        print("checkpoint events to append:", json.dumps(events) if events else "none")
        print("runs update:", json.dumps(runs_failure()) if update_needed else "none (applied)")
        if not apply:
            print("DRY RUN: nothing written (pass --apply)")
            return 0
        for e in events:
            cp.write(e)
        if update_needed:
            cur = c.execute(
                "update runs set status = 'failed', failure = %s::jsonb "
                "where id = %s and status = 'awaiting_approval' and failure is null",
                (json.dumps(runs_failure()), RUN_A),
            )
            if cur.rowcount != 1:
                raise SystemExit("REFUSED: the guarded update matched no row; nothing changed")
        # WHEN and WHERE it was applied, on the row itself (owner's question, 2026-11-30): the
        # `runs` table has no updated_at, so `failure` carries the time of the checkpoint's own
        # reclassify event (the moment of application, not the time of this run) and the record
        # of application. Added only if absent; nothing already in `failure` is overwritten.
        stamp = next(
            e["at"] for e in Checkpoint(CHECKPOINT).events()
            if e["event"] == "reclassify" and e["item"] == ITEM_A
        )  # fmt: skip
        provenance = {"applied_at": stamp, "applied_record": APPLIED_RECORD}
        cur = c.execute(
            "update runs set failure = %s::jsonb || failure where id = %s and status = 'failed' "
            "and failure ->> 'ruling' = %s and not failure ? 'applied_at'",
            (json.dumps(provenance), RUN_A, RULING),
        )
        print("runs provenance:", json.dumps(provenance) if cur.rowcount else "none (present)")
        c.commit()
    st = Checkpoint(CHECKPOINT).state()
    print(f"{ITEM_A}: done={st[ITEM_A].done} attempts={[a.outcome for a in st[ITEM_A].attempts]}")
    print(f"{ITEM_B}: extra_attempts={st[ITEM_B].extra_attempts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
