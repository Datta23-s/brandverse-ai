"""Amendment 7's 2-call smoke test (docs/evaluation-plan.md, Amendment 7 item 8).

    uv run python -m scripts.amendment7_smoke [--extraction-only]

`--extraction-only` is Amendment 7a's retest: the strong claim extraction alone, one attempt. A
call passes only if it ends `stop`, under the cap and under the long call sites' 150 s timeout.
Each run's strong calls count against the envelope through a corrections.jsonl entry of kind
`envelope_spend_outside_evaluation_db` naming the record this script writes.

Before round 1 resumes, ONE strong-tier claim extraction and ONE A3 call must each end with finish
reason `stop` under the new 4096-token cap, with the reasoning tokens the provider reports recorded.
Both replay the inputs that hit the old 2048 cap in round 1 (owner, 29 November 2026):

* the extraction re-reads the LAST draft of `10659afa` (R19 Baseline A, B07, regulated: so the
  extraction's own tier rule chooses the strong tier, no override), from its graph checkpoint;
* A3 re-reads the state `7d2bf797` (R13 Proposed) rendered its prompt from: brief, product, the
  research findings and the truth, from its graph checkpoint.

Where the calls go (owner, 29 November 2026): a THROWAWAY database (`brandverse_smoke_a7`, created
from the real migrations), so no evaluation data is created; its calls fall under a TEMPORARY
evaluation budget of 2 (config/evaluation_budget.yaml is never written and is checked unchanged).
The strong call COUNTS against the evaluation's 54-call envelope, by hand: the driver's guard reads
only `brandverse_evaluation`, so the result is recorded in evaluation/generation/corrections.jsonl.

Bounds: each call has its OWN run with a call cap of 1, so a truncated or invalid answer is not
repaired (the repair is refused before admission, and a refused row is not a call) and the test is
at most 2 provider calls; provider-unavailable retries are off. `brandverse_evaluation` is opened
READ-ONLY. Before any call the script refuses unless the envelope and the strong tier's daily quota
both have room. The record (every ledger row, verdict, inputs' hashes) is written to
evaluation/generation/.
"""

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import yaml
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.agents.base import AgentContext
from app.agents.personas import A3_PERSONAS, PersonaAnalyst
from app.core.call_budget import (
    LONG_CALL_MAX_OUTPUT_TOKENS,
    LONG_CALL_REASONING_EFFORT,
    LONG_CALL_TIMEOUT_S,
)
from app.core.claim_classifier import CLAIM_EXTRACT, classifier_tier, extract_statements
from app.core.config import get_settings
from app.core.truth import ProductTruth, load_product_truth
from app.evaluation.strong_tier import STRONG_ENVELOPE_CALLS, out_of_db_strong_calls
from app.llm.evaluation_budget import load_evaluation_budget
from app.llm.gateway import LLMGateway
from app.llm.ledger import CallContext, CallLedger, reset_zone
from app.llm.prompts import library_from
from app.llm.registry import Tier, registry_from
from app.orchestrator.checkpoint import open_checkpointer

REPO = Path(__file__).resolve().parents[2]
REAL_BUDGET = REPO / "config" / "evaluation_budget.yaml"
OUT_DIR = REPO / "evaluation" / "generation"
SERVER = "postgresql://postgres:postgres@127.0.0.1:55432"
EVALUATION_DB = "brandverse_evaluation"
THROWAWAY = "brandverse_smoke_a7"
READ_ONLY = "?options=-c%20default_transaction_read_only%3Don"
EXTRACTION_RUN = UUID("10659afa-cd7e-4527-aeb6-081ff953a2f5")
A3_RUN = UUID("7d2bf797-389e-4917-997b-855db7a3a8bc")
STRONG_WORST_CASE = 1  # this test's own: one strong call, its repair refused by the run cap
SMOKE_CEILING = 2
SCRATCH = Path(tempfile.gettempdir())  # the temporary budget file; never in the repository


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


async def read_inputs() -> dict[str, Any]:
    """Both replayed inputs, from the evaluation database opened read-only."""
    url = f"{SERVER}/{EVALUATION_DB}{READ_ONLY}"
    out: dict[str, Any] = {}
    async with open_checkpointer(url) as saver:
        for run in (EXTRACTION_RUN, A3_RUN):
            saved = await saver.aget_tuple(
                {"configurable": {"thread_id": str(run), "checkpoint_ns": ""}}
            )
            if saved is None:
                raise RuntimeError(f"no checkpoint for {run}")
            out[str(run)] = saved.checkpoint["channel_values"]
    async with await AsyncConnection.connect(url) as conn:
        for run in (EXTRACTION_RUN, A3_RUN):
            values = out[str(run)]
            truth = await load_product_truth(
                conn, UUID(values["org_id"]), UUID(values["product_id"])
            )
            if truth is None:
                raise RuntimeError(f"no truth for {run}")
            out[f"truth:{run}"] = truth
    return out


def preflight(made_here: int) -> dict[str, Any]:
    """The envelope and today's strong quota, counted as the driver's guard counts them: the
    evaluation database's rows PLUS the evaluation's strong calls logged outside it (earlier smoke
    tests, read from their committed records through corrections.jsonl). Refuses if either has no
    room for this test's one strong call."""
    settings = get_settings()
    registry = registry_from(settings.models_config_path)
    model = registry.model(Tier.STRONG)
    zone = reset_zone(registry)
    outside = out_of_db_strong_calls()
    with psycopg.connect(f"{SERVER}/{EVALUATION_DB}{READ_ONLY}") as c:
        row = c.execute(
            "select count(*) filter (where true), count(*) filter (where created_at >= "
            "date_trunc('day', now() at time zone %(z)s) at time zone %(z)s) "
            "from public.llm_calls where tier = 'strong' and outcome <> 'refused'",
            {"z": zone},
        ).fetchone()
        out_row = c.execute(
            "select count(*) from unnest(%(at)s::timestamptz[]) as t(at) where t.at >= "
            "date_trunc('day', now() at time zone %(z)s) at time zone %(z)s",
            {"at": outside, "z": zone},
        ).fetchone()
    in_db, in_db_today = (int(row[0]), int(row[1])) if row else (0, 0)
    out_today = int(out_row[0]) if out_row else 0
    spent = in_db + len(outside)
    today = in_db_today + out_today
    state = {
        "envelope": STRONG_ENVELOPE_CALLS,
        "envelope_spent_in_evaluation_db": in_db,
        "envelope_spent_outside_db": len(outside),
        "envelope_spent_before": spent,
        "strong_today_in_evaluation_db": in_db_today,
        "strong_today_outside_db": out_today,
        "strong_today_in_throwaway": made_here,
        "strong_rpd": model.rate_limits.rpd,
    }
    if spent + STRONG_WORST_CASE > STRONG_ENVELOPE_CALLS:
        raise SystemExit(f"REFUSED: envelope has no room: {state}")
    if today + made_here + STRONG_WORST_CASE > model.rate_limits.rpd:
        raise SystemExit(f"REFUSED: strong daily quota has no room: {state}")
    return state


def prepare_throwaway() -> str:
    from scripts.e2e_prepare_db import main as prepare_database

    url = prepare_database(f"{SERVER}/postgres", THROWAWAY)
    with psycopg.connect(url) as c:
        name = c.execute("select current_database()").fetchone()
    if name != (THROWAWAY,):
        raise SystemExit(f"REFUSED: target is {name}, not {THROWAWAY}")
    return url


def _id(row: tuple[Any, ...] | None) -> Any:
    if row is None:
        raise RuntimeError("insert returned no id")
    return row[0]


def make_run(url: str, label: str) -> tuple[UUID, UUID]:
    with psycopg.connect(url, autocommit=True) as c:
        org = _id(
            c.execute(
                "insert into organisations (name) values (%s) returning id",
                (f"A7 smoke {label}",),
            ).fetchone()
        )
        brand = _id(
            c.execute(
                "insert into brands (org_id, name) values (%s, 'smoke') returning id", (org,)
            ).fetchone()
        )
        product = _id(
            c.execute(
                "insert into products (org_id, brand_id, name) values (%s, %s, 'smoke') "
                "returning id",
                (org, brand),
            ).fetchone()
        )
        run = _id(
            c.execute(
                "insert into runs (org_id, product_id, request) values (%s, %s, %s) returning id",
                (org, product, json.dumps({"smoke": "amendment7", "call": label})),
            ).fetchone()
        )
    return UUID(str(org)), UUID(str(run))


def write_temp_budget(path: Path) -> None:
    real = yaml.safe_load(REAL_BUDGET.read_text(encoding="utf-8"))
    real.update(
        ceiling_calls=SMOKE_CEILING,
        base_calls=SMOKE_CEILING,
        rerun_allowance_calls=0,
        report_to_owner_at_calls=1,
        databases=[THROWAWAY],
    )
    path.write_text(
        "# TEMPORARY budget for the Amendment 7 smoke test only. Never committed.\n"
        + yaml.safe_dump(real),
        encoding="utf-8",
    )


async def call(label: str, body: Any) -> dict[str, Any]:
    try:
        result = await body()
        return {"call": label, "raised": None, "result": result}
    except Exception as e:  # reported, never retried
        return {"call": label, "raised": f"{type(e).__name__}: {e}"[:500], "result": None}


async def run_calls(
    url: str, inputs: dict[str, Any], budget: Path, *, extraction_only: bool
) -> list[dict[str, Any]]:
    settings = get_settings()
    if settings.google_api_key is None:
        raise SystemExit("GOOGLE_API_KEY is not set in .env")
    registry = registry_from(settings.models_config_path)
    prompts = library_from(settings.prompts_dir)
    pool: AsyncConnectionPool[AsyncConnection] = AsyncConnectionPool(
        url, min_size=0, max_size=2, open=False
    )
    await pool.open()
    try:
        ledger = CallLedger(
            pool,
            registry,
            max_calls_per_run=1,
            max_cost_per_run_usd=0.50,
            pending_expiry_s=settings.llm_pending_expiry_s,
            evaluation_budget=load_evaluation_budget(budget),
        )
        gateway = LLMGateway(
            registry,
            ledger,
            prompts,
            api_key=settings.google_api_key.get_secret_value(),
            timeout_s=settings.llm_call_timeout_s,
            max_rate_limit_waits=1,
            max_rate_limit_wait_s=30,
            allow_strong_tier=True,
            unavailable_retries=0,
        )
        ext = inputs[str(EXTRACTION_RUN)]
        ext_truth: ProductTruth = inputs[f"truth:{EXTRACTION_RUN}"]
        org1, run1 = make_run(url, "strong claim extraction")
        ctx1 = CallContext(org1, run1, "A7", 11, int(ext.get("revision_round", 0)), uuid4())
        results = [
            await call(
                "strong_claim_extraction",
                lambda: extract_statements(
                    gateway, prompts, ctx1, ext["creative"]["copy"], ext_truth
                ),
            )
        ]
        results[0]["run_id"] = str(run1)
        if extraction_only:  # Amendment 7a's retest: A3 already passed
            return results
        a3 = inputs[str(A3_RUN)]
        org2, run2 = make_run(url, "A3")
        ctx2 = AgentContext(
            run_id=run2,
            org_id=org2,
            truth=inputs[f"truth:{A3_RUN}"],
            on=date.today(),
            step=7,
            revision_round=0,
            execution_id=uuid4(),
        )
        results.append(
            await call("a3_personas", lambda: PersonaAnalyst(gateway, prompts).run(a3, ctx2))
        )
        results[1]["run_id"] = str(run2)
    finally:
        await pool.close()
    return results


def ledger_rows(url: str, run: str) -> list[dict[str, Any]]:
    with psycopg.connect(url) as c:
        cur = c.execute(
            "select model, tier, agent_id, prompt_id, prompt_version, outcome, finish_reason, "
            "input_tokens, output_tokens, reasoning_tokens, latency_ms, error_text, partial, "
            "created_at, finished_at "
            "from public.llm_calls where run_id = %s order by created_at, id",
            (run,),
        )
        names = [d.name for d in cur.description or ()]
        return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


def verdict(rows: list[dict[str, Any]]) -> tuple[bool, str]:
    made = [r for r in rows if r["outcome"] != "refused"]
    if len(made) != 1:
        return False, f"{len(made)} calls made, expected 1"
    r = made[0]
    # Amendment 7a's pass rule: STOP, under the cap, and under the long call sites' timeout.
    ok = (
        r["outcome"] == "ok"
        and r["finish_reason"] == "stop"
        and r["output_tokens"] is not None
        and r["output_tokens"] < LONG_CALL_MAX_OUTPUT_TOKENS
        and r["latency_ms"] is not None
        and r["latency_ms"] < LONG_CALL_TIMEOUT_S * 1000
    )
    wall = (
        (r["finished_at"] - r["created_at"]).total_seconds()
        if r.get("finished_at") and r.get("created_at")
        else None
    )
    why = (
        f"outcome {r['outcome']}, finish_reason {r['finish_reason']}, output {r['output_tokens']}"
        f" (cap {LONG_CALL_MAX_OUTPUT_TOKENS}), reasoning {r['reasoning_tokens']}, "
        f"duration {r['latency_ms']} ms provider / {wall} s wall "
        f"(limit {LONG_CALL_TIMEOUT_S:.0f} s)"
    )
    if (p := r.get("partial")) is not None:
        why += (
            f"; PARTIAL: {p['chunks']} chunks, answer {p['answer_chars']} chars "
            f"(~{p['answer_tokens_est']} tokens), reasoning summaries {p['reasoning_chars']} chars "
            f"(~{p['reasoning_tokens_est']} tokens); answer tail {p['answer_tail']!r}; "
            f"reasoning tail {p['reasoning_tail']!r}"
        )
    return ok, why


def head_commit() -> str:
    return subprocess.run(  # noqa: S603 - fixed command
        ["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


async def main_async(extraction_only: bool) -> int:
    real_before = REAL_BUDGET.read_bytes()
    inputs = await read_inputs()
    ext = inputs[str(EXTRACTION_RUN)]
    tier, reason = classifier_tier(inputs[f"truth:{EXTRACTION_RUN}"])
    print(f"extraction input: {EXTRACTION_RUN}, round {ext.get('revision_round')}, tier {tier}")
    if tier is not Tier.STRONG:
        raise SystemExit(f"REFUSED: the replayed extraction would not be strong ({reason})")
    print(f"A3 input: {A3_RUN}, findings {len(inputs[str(A3_RUN)].get('findings') or [])}")
    url = prepare_throwaway()
    print(f"throwaway: {THROWAWAY} (created from the real migrations)")
    state = preflight(made_here=0)
    print(f"preflight: {state}")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    budget = SCRATCH / f"evaluation_budget_amendment7_smoke_{stamp}.yaml"
    write_temp_budget(budget)
    try:
        results = await run_calls(url, inputs, budget, extraction_only=extraction_only)
    finally:
        budget.unlink(missing_ok=True)
    record: dict[str, Any] = {
        "what": (
            "Amendment 7a retest: strong claim extraction only, one attempt"
            if extraction_only
            else "Amendment 7 item 8: 2-call smoke test"
        ),
        "at": stamp,
        "commit": head_commit(),
        "long_call_limits": {
            "max_output_tokens": LONG_CALL_MAX_OUTPUT_TOKENS,
            "reasoning_effort": LONG_CALL_REASONING_EFFORT,
            "timeout_s": LONG_CALL_TIMEOUT_S,
        },
        "database": THROWAWAY,
        "preflight": state,
        "prompts": {"extraction": list(CLAIM_EXTRACT), "a3": list(A3_PERSONAS)},
        "inputs_sha256": {
            "extraction_copy": _sha(ext["creative"]["copy"]),
            "a3_state": _sha(
                {k: inputs[str(A3_RUN)].get(k) for k in ("brief", "product", "truth", "findings")}
            ),
        },
        "calls": [],
    }
    passed = True
    for r in results:
        rows = ledger_rows(url, r["run_id"])
        ok, why = verdict(rows)
        passed = passed and ok
        print(
            f"{r['call']}: {'PASS' if ok else 'FAIL'}: {why}"
            + (f"; raised {r['raised']}" if r["raised"] else "")
        )
        record["calls"].append(
            {"call": r["call"], "pass": ok, "why": why, "raised": r["raised"], "ledger": rows}
        )
    made = sum(1 for c in record["calls"] for row in c["ledger"] if row["outcome"] != "refused")
    strong = sum(
        1
        for c in record["calls"]
        for row in c["ledger"]
        if row["outcome"] != "refused" and row["tier"] == "strong"
    )
    record.update(
        provider_calls_made=made,
        strong_calls_made=strong,
        envelope_spent_after=state["envelope_spent_before"] + strong,
        real_budget_file_unchanged=REAL_BUDGET.read_bytes() == real_before,
        verdict="PASS" if passed else "FAIL",
    )
    out = OUT_DIR / f"amendment7_smoke_{stamp}.json"
    out.write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"calls made {made} (strong {strong}); envelope {record['envelope_spent_after']} of 54")
    print(f"VERDICT {record['verdict']}; record {out}")
    return 0 if passed else 2


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--extraction-only",
        action="store_true",
        help="Amendment 7a's retest: the strong claim extraction alone (1 provider call)",
    )
    args = p.parse_args()
    return asyncio.run(main_async(args.extraction_only), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    sys.exit(main())
