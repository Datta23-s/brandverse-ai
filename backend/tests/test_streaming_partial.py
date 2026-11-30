"""The long call sites stream, and a call CUT OFF records what had arrived (owner, 2026-11-30).

A cut-off is the gateway's whole-call deadline, a stream broken mid-answer, or the cap (finish
reason `length`). Each records `partial`: exact character counts per channel (answer, reasoning),
estimated tokens, and the last 500 characters of each, redacted with whitespace kept. A call that
completes normally records none, and a call that is not streamed sends no streaming parameters.
"""

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.call_budget import LONG_CALL_STREAM
from app.core.claim_classifier import extraction_limits
from app.errors import ClientTimeout, LLMCallFailed
from app.llm.gateway import LLMGateway
from app.llm.registry import Tier
from app.llm.streaming import REASONING_CHANNEL, TAIL_CHARS, StreamCapture
from tests.llm_fakes import FakeCompletion, FakeStream, judge, reply, stream_chunk
from tests.test_provider_unavailable import OK, Verdict, gateway, new_ctx, outcomes, unavailable

pytestmark = pytest.mark.anyio


def usage(out: int, reasoning: int | None = None) -> Any:
    details = None if reasoning is None else SimpleNamespace(reasoning_tokens=reasoning)
    return SimpleNamespace(
        prompt_tokens=100, completion_tokens=out, completion_tokens_details=details
    )


async def streamed(gw: LLMGateway, *, timeout_s: float = 30.0) -> Verdict:
    return await gw.structured(  # type: ignore[no-any-return]
        Verdict, tier=Tier.CHEAP, prompt=judge(), ctx=new_ctx(), route_reason="t",
        max_output_tokens=4096, timeout_s=timeout_s, stream=True,
    )  # fmt: skip


def only_row(ledger: Any) -> dict[str, Any]:
    (row,) = ledger.rows.values()
    return row  # type: ignore[no-any-return]


def test_the_long_call_sites_stream_and_the_standard_extraction_does_not() -> None:
    assert LONG_CALL_STREAM is True
    assert extraction_limits(Tier.STRONG).stream is True
    assert extraction_limits(Tier.STANDARD).stream is False


async def test_a_streamed_call_that_completes_is_read_like_any_answer_and_has_no_partial() -> None:
    completion = FakeCompletion(
        FakeStream(
            stream_chunk(reasoning="weighing the claim"),
            stream_chunk(content=OK[:10]),
            stream_chunk(content=OK[10:], finish="stop", usage=usage(30, 12)),
        )
    )
    gw, ledger, _ = gateway(completion)
    assert await streamed(gw) == Verdict(supported=True, confidence=0.9)
    sent = completion.calls[0]
    assert sent["stream"] is True and sent["stream_options"] == {"include_usage": True}
    row = only_row(ledger)
    ended = (row["outcome"], row["finish_reason"], row["output_tokens"], row["reasoning_tokens"])
    assert ended == ("ok", "stop", 30, 12)
    assert row["partial"] is None


async def test_a_call_cut_off_by_the_cap_records_what_it_produced() -> None:
    answer = '{"supported": true, "confid'
    completion = FakeCompletion(
        FakeStream(
            stream_chunk(reasoning="r" * 900),
            stream_chunk(content=answer, finish="length", usage=usage(4082, 3929)),
        ),
        # the repair inherits `stream`, so it is a streamed answer too
        FakeStream(stream_chunk(content=OK, finish="stop", usage=usage(9))),
    )
    gw, ledger, _ = gateway(completion)
    await streamed(gw)
    first = ledger.rows[min(ledger.rows)]
    assert first["finish_reason"] == "length" and first["outcome"] == "invalid_output"
    p = first["partial"]
    assert p["answer_chars"] == len(answer) and p["reasoning_chars"] == 900
    assert p["answer_tail"] == answer and p["reasoning_tail"] == "r" * TAIL_CHARS
    assert p["answer_tokens_est"] > 0 and p["reasoning_tokens_est"] > 0
    assert p["reasoning_channel"] == REASONING_CHANNEL
    assert ledger.rows[max(ledger.rows)]["partial"] is None  # the repair completed
    assert all(call["stream"] is True for call in completion.calls)  # the repair streams too


async def test_the_deadline_bounds_the_whole_call_not_each_chunk() -> None:
    """Every gap (0.1 s) is far inside the timeout (0.35 s), so an HTTP read timeout would never
    fire; the whole call still ends at the timeout, as `client_timeout`, with what had arrived."""
    completion = FakeCompletion(
        FakeStream(*(stream_chunk(content="  ") for _ in range(10)), gap_s=0.1)
    )
    gw, ledger, _ = gateway(completion)
    with pytest.raises(ClientTimeout):
        await streamed(gw, timeout_s=0.35)
    row = only_row(ledger)
    assert row["outcome"] == "client_timeout"
    p = row["partial"]
    assert 2 <= p["chunks"] <= 4 and p["answer_tail"] == "  " * p["chunks"]  # padding is kept


async def test_a_stream_broken_mid_answer_is_an_error_that_keeps_what_had_arrived() -> None:
    completion = FakeCompletion(
        FakeStream(stream_chunk(content='{"supp'), then=RuntimeError("connection reset"))
    )
    gw, ledger, _ = gateway(completion)
    with pytest.raises(LLMCallFailed):
        await streamed(gw)
    row = only_row(ledger)
    assert row["outcome"] == "error" and row["partial"]["answer_tail"] == '{"supp'


async def test_a_5xx_mid_stream_is_provider_unavailable_and_keeps_what_had_arrived() -> None:
    """Retest 2 (30 November): a 503 arrived mid-stream after 143 s and no partial was kept,
    because only the timeout and error paths recorded one."""
    completion = FakeCompletion(
        FakeStream(stream_chunk(reasoning="weighing"), then=unavailable(503)),
        FakeStream(stream_chunk(content=OK, finish="stop", usage=usage(9))),
    )
    gw, ledger, _ = gateway(completion)
    await streamed(gw)
    first = ledger.rows[min(ledger.rows)]
    assert first["outcome"] == "provider_unavailable"
    assert first["partial"]["reasoning_tail"] == "weighing"


def test_every_ledger_finish_in_the_gateway_passes_partial() -> None:
    """No cut-off path may be missed again: every `self._ledger.finish(` call in the gateway
    passes `partial=` (the normal path passes the attempt's own)."""
    import inspect
    import re

    from app.llm import gateway as gateway_module

    source = inspect.getsource(gateway_module)
    calls = [m.start() for m in re.finditer(r"self\._ledger\.finish\(", source)]
    # ok/invalid_output, rate_limited, provider_unavailable, client_timeout, error
    assert len(calls) == 5
    for start in calls:
        depth, end = 0, start
        for end in range(source.index("(", start), len(source)):
            depth += {"(": 1, ")": -1}.get(source[end], 0)
            if depth == 0:
                break
        assert "partial=" in source[start:end], source[start : start + 120]


async def test_a_call_that_is_not_streamed_sends_no_streaming_parameters() -> None:
    completion = FakeCompletion(reply(OK))
    gw, ledger, _ = gateway(completion)
    await gw.structured(Verdict, tier=Tier.CHEAP, prompt=judge(), ctx=new_ctx(), route_reason="t")
    assert "stream" not in completion.calls[0] and "stream_options" not in completion.calls[0]
    assert outcomes(ledger) == ["ok"] and only_row(ledger).get("partial") is None


def test_a_tail_is_redacted_keeps_whitespace_and_catches_a_key_split_by_the_cut() -> None:
    key = "AIzaSy" + "k" * 33
    capture = StreamCapture()
    # The key straddles the 500-character cut: its first characters fall outside the tail.
    capture.add(stream_chunk(content="x" * 1000 + key + " " * (TAIL_CHARS - 10) + "\n\t end"))
    from app.llm.gateway import redact_text

    p = capture.partial(
        redact=lambda t: redact_text(t, secret="test-key"),  # noqa: S106 (a test value)
        count_tokens=len,
    )
    assert key not in p["answer_tail"] and key[-20:] not in p["answer_tail"]
    assert p["answer_tail"].endswith(" \n\t end") and len(p["answer_tail"]) <= TAIL_CHARS
