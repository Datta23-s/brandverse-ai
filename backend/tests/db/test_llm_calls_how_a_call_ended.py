"""The ledger records how each call ended (Amendment 7, owner, 29 November 2026; migration 0049).

Round 1 could not prove its truncations or its timeouts: the ledger kept no finish reason, no
reasoning tokens and no error text. The REAL ledger writes all three here, the database refuses
values outside their bounds, and the gateway's own timeout has an outcome of its own.
"""

from collections.abc import AsyncIterator
from uuid import uuid4

import psycopg
import pytest
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.evaluation.llm_attempts import llm_calls_by_attempt, totals
from app.llm.ledger import CallContext, CallLedger
from app.llm.prompts import PromptRef
from app.llm.registry import Tier
from tests.db.conftest import Seed
from tests.db.test_graph_checkpoints import new_run
from tests.llm_fakes import make_registry

pytestmark = [pytest.mark.anyio, pytest.mark.db]


@pytest.fixture
async def pool(db_url: str) -> AsyncIterator[AsyncConnectionPool[AsyncConnection]]:
    p: AsyncConnectionPool[AsyncConnection] = AsyncConnectionPool(
        db_url, min_size=0, max_size=4, open=False
    )
    await p.open()
    try:
        yield p
    finally:
        await p.close()


def ledger(pool: AsyncConnectionPool[AsyncConnection]) -> CallLedger:
    return CallLedger(
        pool,
        make_registry(rpm=1000),
        max_calls_per_run=20,
        max_cost_per_run_usd=2.50,
        pending_expiry_s=900,
    )


def ctx_for(seed: Seed, run_id) -> CallContext:  # type: ignore[no-untyped-def]
    return CallContext(
        org_id=seed.org_a, run_id=run_id, agent_id="A7", step=11, revision_round=0,
        execution_id=uuid4(),
    )  # fmt: skip


async def admitted(led: CallLedger, ctx: CallContext) -> int:
    admission = await led.admit(ctx, Tier.CHEAP, PromptRef("p", "v1"), "test", 0.0001)
    assert admission.call_id is not None
    return admission.call_id


def row(db_url: str, call_id: int) -> tuple[str, str | None, int | None, str | None]:
    with psycopg.connect(db_url, autocommit=True) as c:
        found = c.execute(
            "select outcome, finish_reason, reasoning_tokens, error_text from llm_calls "
            "where id = %s",
            (call_id,),
        ).fetchone()
    assert found is not None
    return found  # type: ignore[return-value]


async def test_a_finished_call_records_its_finish_reason_and_reasoning_tokens(
    pool: AsyncConnectionPool[AsyncConnection], db_url: str, seed: Seed
) -> None:
    led = ledger(pool)
    call_id = await admitted(led, ctx_for(seed, new_run(db_url, seed)))
    await led.finish(
        call_id, outcome="invalid_output", input_tokens=855, output_tokens=4090,
        cost_usd=0.01, latency_ms=38312, rate_limit_wait_ms=0, finish_reason="length",
        reasoning_tokens=1020,
    )  # fmt: skip
    assert row(db_url, call_id) == ("invalid_output", "length", 1020, None)


async def test_a_client_timeout_is_its_own_outcome_with_its_text_and_counts_like_an_error(
    pool: AsyncConnectionPool[AsyncConnection], db_url: str, seed: Seed
) -> None:
    run_id = new_run(db_url, seed)
    led = ledger(pool)
    call_id = await admitted(led, ctx_for(seed, run_id))
    text = "Timeout: request timed out after 150 s"
    await led.finish(
        call_id, outcome="client_timeout", input_tokens=None, output_tokens=None, cost_usd=None,
        latency_ms=None, rate_limit_wait_ms=0, error_text=text,
    )  # fmt: skip
    assert row(db_url, call_id) == ("client_timeout", None, None, text)
    async with await psycopg.AsyncConnection.connect(db_url) as conn:
        rows = [r for r in await llm_calls_by_attempt(conn, [seed.org_a]) if r.run_id == run_id]
    t = totals(rows)
    # the call was made once and is not retried: spend AND work, exactly as `error` is
    assert t.spend_calls == 1 and t.work_calls == 1


async def test_an_old_style_finish_leaves_the_new_columns_null(
    pool: AsyncConnectionPool[AsyncConnection], db_url: str, seed: Seed
) -> None:
    led = ledger(pool)
    call_id = await admitted(led, ctx_for(seed, new_run(db_url, seed)))
    await led.finish(
        call_id, outcome="ok", input_tokens=10, output_tokens=5, cost_usd=0.0001, latency_ms=12,
        rate_limit_wait_ms=0,
    )  # fmt: skip
    assert row(db_url, call_id) == ("ok", None, None, None)


async def test_the_database_bounds_each_new_column_and_keeps_every_old_outcome(
    db_url: str, seed: Seed
) -> None:
    run_id = new_run(db_url, seed)
    insert = (
        "insert into llm_calls (org_id, run_id, model, tier, route_reason, prompt_id, "
        "prompt_version, outcome, finish_reason, reasoning_tokens, error_text) "
        "values (%s, %s, 'm', 'cheap', 'r', 'p', 'v1', %s, %s, %s, %s)"
    )
    with psycopg.connect(db_url, autocommit=True) as c:
        definition = c.execute(
            "select pg_get_constraintdef(oid) from pg_constraint "
            "where conrelid = 'public.llm_calls'::regclass and conname = 'llm_calls_outcome_check'"
        ).fetchone()
        assert definition is not None
        for kept in ("pending", "ok", "invalid_output", "error", "rate_limited", "refused",
                     "orphaned", "provider_unavailable", "client_timeout"):  # fmt: skip
            assert f"'{kept}'" in definition[0], kept
        # at the bounds: accepted
        c.execute(insert, (seed.org_a, run_id, "error", "x" * 64, 0, "e" * 1000))
        for bad in (
            ("nonsense", None, None, None),  # an outcome nobody registered
            ("ok", "", None, None),  # an empty finish reason
            ("ok", "x" * 65, None, None),  # a finish reason over 64 characters
            ("ok", None, -1, None),  # negative reasoning tokens
            ("error", None, None, "e" * 1001),  # error text over the 1000-character bound
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(insert, (seed.org_a, run_id, *bad))
