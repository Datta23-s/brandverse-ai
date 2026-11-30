"""A3's first tries in a wave, per input: how many were invalid and why (owner, 2026-11-30).

    uv run python -m scripts.a3_first_try_report [--wave round:1]

Read-only. For every item of the wave that has started, each attempt's A3 calls are read from the
evaluation database (`a3_personas` = the first try, A3's `structured_repair` = its repair), and the
reason a first try was invalid is taken from the worker logs (the gateway logs the validation error
with the run id; the ledger keeps no reason for an `invalid_output` row whose repair succeeded). A
first try cut off by the cap also shows what the streamed capture kept (`llm_calls.partial`).

It reports, per input (request): A3 first tries, how many were invalid, each reason, and which
attempts A3 invalidated (`schema_exhausted`), with the owner's two stop signals (decision-log 2.69,
replacing the earlier "last allowed re-run because of A3" rule, now information only):
* (a) an item ENDS MISSING: every allowed attempt invalidated;
* (b) A3 invalidations on two or more NEW inputs after R07 (`--known`).
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import psycopg

from app.evaluation.generation import Checkpoint, wave_items
from app.evaluation.reruns import MAX_RERUNS, next_action
from app.evaluation.schedule import registered_order, test_set_requests

CHECKPOINT = Path("C:/BrandverseData/evaluation-runs/generation-checkpoint.jsonl")
URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
LOG_DIRS = (
    Path("C:/BrandverseData/logs"),
    Path(__import__("tempfile").gettempdir()) / "brandverse_generation",
)


def log_reasons() -> dict[str, list[str]]:
    """run id -> the validation errors the gateway logged for A3's schema, in order."""
    out: dict[str, list[str]] = defaultdict(list)
    seen: set[tuple[str, str, str]] = set()
    for d in LOG_DIRS:
        for path in sorted(d.glob("worker_*.log")) if d.exists() else ():
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if '"_RawPersonas"' not in line or "structured output invalid" not in line:
                    continue
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                key = (e.get("ts", ""), e.get("run_id", ""), e.get("msg", ""))
                if key in seen:  # the same log may sit in both directories
                    continue
                seen.add(key)
                if e.get("msg", "").startswith("structured output invalid;"):
                    out[e["run_id"]].append(str(e.get("errors", ""))[:160])
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--wave", default="round:1")
    # Inputs whose A3 invalidations were reported before the owner's rule of 30 Nov (2.69):
    # the rule counts NEW inputs after R07.
    p.add_argument("--known", default="R13,R10,R07", help="inputs already reported")
    args = p.parse_args()
    known = set(args.known.split(","))
    positions = {r["id"]: r["position"] for r in test_set_requests()}
    items = wave_items(registered_order(), positions, args.wave)
    state = Checkpoint(CHECKPOINT).state()
    reasons = log_reasons()
    per_input: dict[str, dict[str, Any]] = {}
    signals: list[str] = []
    with psycopg.connect(URL + "?options=-c%20default_transaction_read_only%3Don") as c:
        for item in items:
            st = state.get(item.key)
            if st is None or not st.attempts:
                continue
            row = per_input.setdefault(
                item.request_id,
                {"first_tries": 0, "invalid": 0, "reasons": [], "invalidated": []},
            )
            a3_exhausted = 0
            a3_sx: set[int] = set()
            for att in st.attempts:
                if not att.run_id:
                    continue
                calls = c.execute(
                    "select prompt_id, outcome, finish_reason, output_tokens, "
                    "partial ->> 'answer_chars', right(partial ->> 'answer_tail', 60) "
                    "from llm_calls where run_id = %s and agent_id = 'A3' and outcome <> 'refused' "
                    "order by created_at, id",
                    (att.run_id,),
                ).fetchall()
                firsts = [x for x in calls if x[0] == "a3_personas"]
                logged = iter(reasons.get(att.run_id, []))
                for prompt, outcome, finish, out, chars, tail in calls:
                    if prompt != "a3_personas":
                        next(logged, None) if outcome == "invalid_output" else None
                        continue
                    row["first_tries"] += 1
                    if outcome == "invalid_output":
                        row["invalid"] += 1
                        why = next(logged, "(reason not in the kept logs)")
                        if finish == "length":
                            why += f" [cut at {out} tokens, {chars} chars; tail ...{tail!r}]"
                        row["reasons"].append(f"{item.arm} att {att.number}: {why}")
                    elif outcome != "ok":
                        # A first try that never answered (client_timeout, provider_unavailable,
                        # error) failed at first too; the stream may have kept its tail.
                        row["invalid"] += 1
                        kept = f"; {chars} chars kept, tail ...{tail!r}" if chars else ""
                        row["reasons"].append(f"{item.arm} att {att.number}: {outcome}{kept}")
                if att.infrastructure_failure == "schema_exhausted" and firsts:
                    a3_exhausted += 1
                    a3_sx.add(att.number)
                    row["invalidated"].append(f"{item.arm} att {att.number}")
            # Information only since the owner's ruling of 30 Nov (decision-log 2.69): the last
            # allowed attempt started because the one before it was an A3 schema_exhausted.
            last_allowed = MAX_RERUNS + 1 + st.extra_attempts
            if any(a.number == last_allowed for a in st.attempts) and (last_allowed - 1) in a3_sx:
                print(f"(info: {item.key} used its last allowed re-run after an A3 invalidation)")
            # STOP (a): the item ENDS MISSING, every allowed attempt invalidated.
            counted = st.counted()
            if not st.done and counted and next_action(counted, st.extra_attempts) == "escalate":
                signals.append(
                    f"STOP SIGNAL (a): {item.key} ends MISSING: all {len(counted)} allowed "
                    f"attempts invalidated ({a3_exhausted} by A3 schema_exhausted)"
                )
    # STOP (b): A3 invalidations on two or more NEW inputs after R07 (R13, R10, R07 are known).
    new_inputs = sorted(r for r, v in per_input.items() if v["invalidated"] and r not in known)
    if len(new_inputs) >= 2:
        signals.append(
            f"STOP SIGNAL (b): A3 invalidations on {len(new_inputs)} new inputs after R07: "
            f"{new_inputs}"
        )
    for rid, v in per_input.items():
        print(
            f"{rid}: A3 first tries {v['first_tries']}, invalid {v['invalid']}; "
            f"A3 invalidations {v['invalidated'] or 'none'}"
        )
        for r in v["reasons"]:
            print(f"    - {r}")
    print("\n".join(signals) if signals else "no stop signal (new inputs with A3 invalidations: "
          f"{new_inputs or 'none'})")  # fmt: skip
    return 3 if signals else 0


if __name__ == "__main__":
    sys.exit(main())
