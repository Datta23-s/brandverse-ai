"""Capture complete A3 answers for Amendment 7c's offline guard test (owner, 2026-12-01; 2.71).

    uv run python -m scripts.capture_a3_answers [--limit 20]

The kept logs hold no complete A3 answer (the gateway never logs content), so the owner allowed up
to 20 Standard-tier captures OUTSIDE the evaluation database and budget, and no strong-tier call.

* Inputs: round 1's own A3 inputs (brief, product, truth, research findings), read READ-ONLY from
  the graph checkpoints of every evaluation run that made an A3 call, oldest first, up to --limit.
* Calls: A3 exactly as production makes it now (`agents/personas.PersonaAnalyst`: Standard tier,
  cap 4096, thinking level low, 150 s, streamed). One call per run (the run cap is 1, so an
  invalid answer is NOT repaired: the capture wants first tries). The full streamed text is kept by
  a pass-through wrapper around the provider call; the gateway is unchanged.
* Where: the throwaway database `brandverse_a3_capture` (rebuilt from the migrations), in the
  DEVELOPMENT scope (`config/dev_budget.yaml`), never `brandverse_evaluation`.
* Output: `evaluation/drafts/7c_guard_test/captures_<stamp>.json`: per call, the input run, the
  outcome, finish reason, tokens, latency, and the full answer and reasoning text (redacted of
  key-shaped values; A3 writes synthetic personas).
"""

import argparse
import asyncio
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.agents.base import AgentContext
from app.agents.personas import PersonaAnalyst
from app.core.config import get_settings
from app.core.truth import load_product_truth
from app.llm import _litellm
from app.llm.dev_budget import load_dev_budget
from app.llm.gateway import LLMGateway, redact_text
from app.llm.ledger import CallLedger
from app.llm.prompts import library_from
from app.llm.registry import registry_from
from app.orchestrator.checkpoint import open_checkpointer

REPO = Path(__file__).resolve().parents[2]
SERVER = "postgresql://postgres:postgres@127.0.0.1:55432"
EVALUATION = f"{SERVER}/brandverse_evaluation?options=-c%20default_transaction_read_only%3Don"
THROWAWAY = "brandverse_a3_capture"
OUT_DIR = REPO / "evaluation" / "drafts" / "7c_guard_test"
MAX_CAPTURES = 20
MAX_CAPTURES_TEST2 = 30  # owner, decision-log 2.72


def a3_runs(limit: int) -> list[str]:
    with psycopg.connect(EVALUATION) as c:
        rows = c.execute(
            "select r.id::text from runs r where exists (select 1 from llm_calls l where "
            "l.run_id = r.id and l.agent_id = 'A3' and l.prompt_id = 'a3_personas') "
            "order by r.created_at limit %s",
            (limit,),
        ).fetchall()
    return [r[0] for r in rows]


async def a3_inputs(run_ids: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    async with open_checkpointer(EVALUATION) as saver:
        for run in run_ids:
            saved = await saver.aget_tuple(
                {"configurable": {"thread_id": run, "checkpoint_ns": ""}}
            )
            if saved is None:
                continue
            values = saved.checkpoint["channel_values"]
            if not values.get("brief") or values.get("findings") is None:
                continue
            out.append({"run": run, "state": values})
    async with await AsyncConnection.connect(EVALUATION) as conn:
        for item in out:
            s = item["state"]
            item["truth"] = await load_product_truth(conn, UUID(s["org_id"]), UUID(s["product_id"]))
    return [i for i in out if i["truth"] is not None]


def make_run(url: str, label: str) -> tuple[UUID, UUID]:
    with psycopg.connect(url, autocommit=True) as c:
        org = c.execute("insert into organisations (name) values (%s) returning id", (label,))
        org_id = org.fetchone()[0]  # type: ignore[index]
        brand = c.execute(
            "insert into brands (org_id, name) values (%s, 'capture') returning id", (org_id,)
        ).fetchone()[0]  # type: ignore[index]
        product = c.execute(
            "insert into products (org_id, brand_id, name) values (%s, %s, 'capture') returning id",
            (org_id, brand),
        ).fetchone()[0]  # type: ignore[index]
        run = c.execute(
            "insert into runs (org_id, product_id, request) values (%s, %s, %s) returning id",
            (org_id, product, json.dumps({"capture": "7c", "label": label})),
        ).fetchone()[0]  # type: ignore[index]
    return UUID(str(org_id)), UUID(str(run))


class Tee:
    """Wraps the provider call: passes every chunk through unchanged and keeps its text."""

    def __init__(self) -> None:
        self.answer: list[str] = []
        self.reasoning: list[str] = []

    def reset(self) -> None:
        self.answer, self.reasoning = [], []

    async def __call__(self, **kwargs: Any) -> Any:
        response = await _litellm.acompletion(**kwargs)
        if not kwargs.get("stream"):
            return response

        async def passthrough() -> Any:
            async for chunk in response:
                for choice in getattr(chunk, "choices", None) or []:
                    delta = getattr(choice, "delta", None)
                    if isinstance(text := getattr(delta, "content", None), str):
                        self.answer.append(text)
                    if isinstance(t := getattr(delta, "reasoning_content", None), str):
                        self.reasoning.append(t)
                yield chunk

        return passthrough()


async def capture(
    limit: int, database: str = THROWAWAY, until_long: int | None = None, prior_long: int = 0
) -> Path:
    """`limit` calls at most. Test 2 (decision-log 2.72): with `until_long`, stop as soon as the
    long genuine answers (prior files' `prior_long` plus these) reach it; inputs repeat in turn."""
    from scripts.e2e_prepare_db import main as prepare_database
    from scripts.repetition_guard_offline_test import LONG, genuine

    settings = get_settings()
    if settings.google_api_key is None:
        raise SystemExit("GOOGLE_API_KEY is not set")
    distinct = await a3_inputs(a3_runs(limit if until_long is None else 1000))
    inputs = [distinct[i % len(distinct)] for i in range(limit)]
    print(f"A3 inputs: {len(distinct)} distinct, up to {limit} calls", flush=True)
    url = prepare_database(f"{SERVER}/postgres", database)
    with psycopg.connect(url) as c:
        if c.execute("select current_database()").fetchone() != (database,):
            raise SystemExit("REFUSED: not the throwaway database")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"captures_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    long_genuine = prior_long
    registry = registry_from(settings.models_config_path)
    prompts = library_from(settings.prompts_dir)
    tee = Tee()
    key = settings.google_api_key.get_secret_value()
    pool: AsyncConnectionPool[AsyncConnection] = AsyncConnectionPool(
        url, min_size=0, max_size=2, open=False
    )
    await pool.open()
    records: list[dict[str, Any]] = []
    try:
        ledger = CallLedger(
            pool,
            registry,
            max_calls_per_run=1,  # first tries only: an invalid answer is not repaired
            max_cost_per_run_usd=0.50,
            pending_expiry_s=settings.llm_pending_expiry_s,
            dev_budget=load_dev_budget(),
        )
        gateway = LLMGateway(
            registry, ledger, prompts, api_key=key, timeout_s=settings.llm_call_timeout_s,
            max_rate_limit_waits=1, max_rate_limit_wait_s=30, allow_strong_tier=False,
            unavailable_retries=0, completion=tee,
        )  # fmt: skip
        for n, item in enumerate(inputs, start=1):
            org, run = make_run(url, f"7c capture {n}")
            ctx = AgentContext(
                run_id=run, org_id=org, truth=item["truth"], on=date.today(), step=7,
                revision_round=0, execution_id=uuid4(),
            )  # fmt: skip
            tee.reset()
            raised = None
            try:
                await PersonaAnalyst(gateway, prompts).run(item["state"], ctx)
            except Exception as e:  # recorded, never retried
                raised = f"{type(e).__name__}: {e}"[:300]
            with psycopg.connect(url) as c:
                row = c.execute(
                    "select tier, outcome, finish_reason, output_tokens, reasoning_tokens, "
                    "latency_ms from llm_calls where run_id = %s and outcome <> 'refused' "
                    "order by created_at limit 1",
                    (run,),
                ).fetchone()
            rec = {
                "n": n,
                "input_run": item["run"],
                "tier": row[0] if row else None,
                "outcome": row[1] if row else None,
                "finish_reason": row[2] if row else None,
                "output_tokens": row[3] if row else None,
                "reasoning_tokens": row[4] if row else None,
                "latency_ms": row[5] if row else None,
                "raised": raised,
                "answer": redact_text("".join(tee.answer), secret=key),
                "reasoning": redact_text("".join(tee.reasoning), secret=key),
            }
            records.append(rec)
            # Written after every call, so a crash never loses a call that was paid for.
            out.write_text(json.dumps(records, indent=1) + "\n", encoding="utf-8")
            is_long = genuine(rec) and len(rec["answer"]) >= LONG
            long_genuine += is_long
            print(
                f"  {n}: {rec['outcome']} finish={rec['finish_reason']} "
                f"out={rec['output_tokens']} chars={len(rec['answer'])} "
                f"genuine={genuine(rec)} long_genuine_total={long_genuine}",
                flush=True,
            )
            if until_long is not None and long_genuine >= until_long:
                print(f"reached {until_long} long genuine answers after {n} calls", flush=True)
                break
    finally:
        await pool.close()
    if any(r["tier"] not in (None, "standard") for r in records):
        raise SystemExit("REFUSED: a capture was not on the Standard tier")
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=MAX_CAPTURES)
    # Test 2 (owner, decision-log 2.72): a NEW throwaway database, at most 30 calls, until 10 long
    # genuine answers exist across all capture files (prior ones counted from --prior files).
    p.add_argument("--database", default=THROWAWAY)
    p.add_argument("--until-long", type=int, default=None)
    p.add_argument("--prior", nargs="*", default=[])
    a = p.parse_args()
    cap = MAX_CAPTURES if a.until_long is None else MAX_CAPTURES_TEST2
    if not 1 <= a.limit <= cap:
        raise SystemExit(f"--limit must be 1..{cap} (owner's bound)")
    if a.until_long is not None and a.database == THROWAWAY:
        raise SystemExit("REFUSED: test 2 needs a new database (rebuilding the first would erase "
                         "its calls from the development budget's count)")  # fmt: skip
    from scripts.repetition_guard_offline_test import LONG, genuine

    prior_long = sum(
        1
        for f in a.prior
        for r in json.loads(Path(f).read_text(encoding="utf-8"))
        if genuine(r) and len(r["answer"]) >= LONG
    )
    print(f"long genuine answers in prior captures: {prior_long}", flush=True)
    out = asyncio.run(
        capture(a.limit, a.database, a.until_long, prior_long),
        loop_factory=asyncio.SelectorEventLoop,
    )
    print(f"captures written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
