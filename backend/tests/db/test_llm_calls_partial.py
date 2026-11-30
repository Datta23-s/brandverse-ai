"""A cut-off call records what it had produced (owner, 30 November 2026; migration 0050).

The REAL ledger writes `partial` for a cut-off call and leaves it null otherwise; the database
refuses a non-object, an oversized object and a tail over 500 characters, whatever writes it.
"""

import json
from collections.abc import AsyncIterator

import psycopg
import pytest
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.llm.streaming import StreamCapture
from tests.db.conftest import Seed
from tests.db.test_graph_checkpoints import new_run
from tests.db.test_llm_calls_how_a_call_ended import admitted, ctx_for, ledger
from tests.llm_fakes import stream_chunk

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


def partial_of(db_url: str, call_id: int) -> object:
    with psycopg.connect(db_url, autocommit=True) as c:
        found = c.execute("select partial from llm_calls where id = %s", (call_id,)).fetchone()
    assert found is not None
    return found[0]


async def test_a_cut_off_call_records_its_partial_and_others_do_not(
    pool: AsyncConnectionPool[AsyncConnection], db_url: str, seed: Seed
) -> None:
    led = ledger(pool)
    capture = StreamCapture()
    for chunk in (stream_chunk(reasoning="thinking " * 80), stream_chunk(content='{"a": "aaa')):
        capture.add(chunk)
    partial = capture.partial(redact=lambda t: t, count_tokens=len)
    cut = await admitted(led, ctx_for(seed, new_run(db_url, seed)))
    await led.finish(
        cut, outcome="client_timeout", input_tokens=None, output_tokens=None, cost_usd=None,
        latency_ms=None, rate_limit_wait_ms=0, error_text="TimeoutError: ", partial=partial,
    )  # fmt: skip
    stored = partial_of(db_url, cut)
    assert stored == json.loads(json.dumps(partial))
    assert stored["answer_tail"] == '{"a": "aaa' and len(stored["reasoning_tail"]) == 500  # type: ignore[index]

    whole = await admitted(led, ctx_for(seed, new_run(db_url, seed)))
    await led.finish(
        whole, outcome="ok", input_tokens=10, output_tokens=5, cost_usd=0.0001, latency_ms=12,
        rate_limit_wait_ms=0,
    )  # fmt: skip
    assert partial_of(db_url, whole) is None


async def test_the_database_bounds_partial(db_url: str, seed: Seed) -> None:
    run_id = new_run(db_url, seed)
    insert = (
        "insert into llm_calls (org_id, run_id, model, tier, route_reason, prompt_id, "
        "prompt_version, outcome, partial) values (%s, %s, 'm', 'cheap', 'r', 'p', 'v1', 'error', "
        "%s::jsonb)"
    )
    with psycopg.connect(db_url, autocommit=True) as c:
        # at the bounds: accepted
        c.execute(insert, (seed.org_a, run_id, json.dumps({"answer_tail": "x" * 500})))
        for bad in (
            json.dumps(["not", "an", "object"]),
            json.dumps({"answer_tail": "x" * 501}),
            json.dumps({"reasoning_tail": "x" * 501}),
            json.dumps({"padding": "x" * 5000}),  # over 4096 bytes
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(insert, (seed.org_a, run_id, bad))
