"""Amendment 7 (owner, 2026-11-29; docs/evaluation-plan.md), the parts that need no database.

The long call sites get 4096 tokens, thinking level "low" (Amendment 7a) and a 150 s timeout, and
no other call site does; the gateway records how every call ended; the gateway's own timeout is
`client_timeout`, never `network_error`; an error's text never carries a key; and an invalidation's
message is derived from its kind, for every kind, so the two cannot disagree again (the 7d2bf797
message named the provider for a `schema_exhausted` run).
"""

from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.core.call_budget import (
    LONG_CALL_MAX_OUTPUT_TOKENS,
    LONG_CALL_REASONING_EFFORT,
    LONG_CALL_TIMEOUT_S,
)
from app.core.claim_classifier import STANDARD_EXTRACTION_MAX_OUTPUT_TOKENS, extraction_limits
from app.core.infrastructure import (
    INFRASTRUCTURE_FAILURES,
    RULING_ONLY_KINDS,
    classify_infrastructure_failure,
)
from app.errors import ClientTimeout, LLMCallFailed
from app.llm import _litellm
from app.llm.gateway import ERROR_TEXT_MAX_CHARS, is_client_timeout, redact_error_text
from app.llm.registry import Tier
from app.orchestrator.runner import INVALIDATION_REASON
from tests.llm_fakes import FakeCompletion, judge, reply
from tests.test_provider_unavailable import OK, Verdict, gateway, new_ctx, outcomes

pytestmark = pytest.mark.anyio


def answer(content: str, *, finish: str | None, reasoning: int | None, out: int = 40) -> Any:
    details = None if reasoning is None else SimpleNamespace(reasoning_tokens=reasoning)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish)],
        usage=SimpleNamespace(
            prompt_tokens=120, completion_tokens=out, completion_tokens_details=details
        ),
    )


def client_timeout_error() -> Exception:
    return _litellm.Timeout(
        message="Request timed out.", model="gemini/test", llm_provider="gemini"
    )


async def long_call(gw: Any) -> Verdict:
    return await gw.structured(  # type: ignore[no-any-return]
        Verdict,
        tier=Tier.CHEAP,
        prompt=judge(),
        ctx=new_ctx(),
        route_reason="test",
        max_output_tokens=LONG_CALL_MAX_OUTPUT_TOKENS,
        timeout_s=LONG_CALL_TIMEOUT_S,
        reasoning_effort=LONG_CALL_REASONING_EFFORT,
    )


# ── 1 and 2: the cap, the thinking level and the timeout, on two call sites only ───────────────


def test_the_strong_extraction_is_a_long_call_site_and_the_standard_one_is_not() -> None:
    strong, standard = extraction_limits(Tier.STRONG), extraction_limits(Tier.STANDARD)
    assert (strong.max_output_tokens, strong.timeout_s, strong.reasoning_effort) == (
        4096, 150.0, "low",
    )  # fmt: skip
    assert (standard.max_output_tokens, standard.timeout_s, standard.reasoning_effort) == (
        STANDARD_EXTRACTION_MAX_OUTPUT_TOKENS, None, None,
    )  # fmt: skip
    assert STANDARD_EXTRACTION_MAX_OUTPUT_TOKENS == 2048


@pytest.mark.parametrize("tier", [Tier.STRONG, Tier.STANDARD])
def test_litellm_sends_thinking_level_low_to_the_real_models(tier: Tier) -> None:
    """AMENDMENT 7a. LiteLLM's OWN parameter mapping, for the registered model ids of both long
    call sites' tiers, offline: `reasoning_effort="low"` reaches Gemini as `thinkingLevel: low`.
    The second half is the defect that Amendment 7's smoke test found by spending a strong call:
    a `thinking.budget_tokens` is DROPPED for these models, so a budget can never be what bounds
    them. If a LiteLLM upgrade changes either mapping, this fails before any call is spent."""
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
        VertexGeminiConfig,
    )

    from app.core.config import get_settings
    from app.llm.registry import registry_from

    model = registry_from(get_settings().models_config_path).model(tier).id
    sent = VertexGeminiConfig().map_openai_params(
        non_default_params={"reasoning_effort": LONG_CALL_REASONING_EFFORT},
        optional_params={},
        model=model,
        drop_params=False,
    )
    assert sent["thinkingConfig"]["thinkingLevel"] == "low"
    budget = VertexGeminiConfig().map_openai_params(
        non_default_params={"thinking": {"type": "enabled", "budget_tokens": 1024}},
        optional_params={},
        model=model,
        drop_params=False,
    )
    assert "thinkingBudget" not in budget.get("thinkingConfig", {})


async def test_a_default_call_sends_the_gateways_timeout_and_no_thinking_level() -> None:
    completion = FakeCompletion(reply(OK))
    gw, _, _ = gateway(completion)
    await gw.structured(
        Verdict, tier=Tier.CHEAP, prompt=judge(), ctx=new_ctx(), route_reason="t",
        max_output_tokens=256,
    )  # fmt: skip
    sent = completion.calls[0]
    assert sent["timeout"] == 30 and sent["max_tokens"] == 256
    assert "thinking" not in sent and "reasoning_effort" not in sent


async def test_a_long_call_and_its_repair_both_send_the_long_limits() -> None:
    completion = FakeCompletion(reply("not json"), reply(OK))
    gw, ledger, _ = gateway(completion)
    await long_call(gw)
    assert outcomes(ledger) == ["invalid_output", "ok"]
    for sent in completion.calls:  # the call AND its repair
        assert sent["timeout"] == 150.0 and sent["max_tokens"] == 4096
        assert sent["reasoning_effort"] == "low" and "thinking" not in sent


# ── 4: how the call ended ────────────────────────────────────────────────────────────────────


async def test_the_finish_reason_and_reasoning_tokens_are_recorded_as_reported() -> None:
    truncated = answer('{"supported": tr', finish="length", reasoning=1018, out=3070)
    gw, ledger, _ = gateway(FakeCompletion(truncated, answer(OK, finish="stop", reasoning=None)))
    await long_call(gw)
    first, repair = ledger.rows.values()
    assert (first["outcome"], first["finish_reason"], first["reasoning_tokens"]) == (
        "invalid_output", "length", 1018,
    )  # fmt: skip
    assert (repair["outcome"], repair["finish_reason"], repair["reasoning_tokens"]) == (
        "ok", "stop", None,
    )  # fmt: skip


async def test_a_reply_that_reports_nothing_records_nulls_not_guesses() -> None:
    gw, ledger, _ = gateway(FakeCompletion(reply(OK)))
    await long_call(gw)
    (only,) = ledger.rows.values()
    assert only["finish_reason"] is None and only["reasoning_tokens"] is None


# ── 3: a client timeout is its own kind ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "error",
    [client_timeout_error(), httpx.ReadTimeout("read timed out"), TimeoutError("timed out")],
    ids=["litellm-Timeout", "httpx-ReadTimeout", "TimeoutError"],
)
async def test_the_gateways_own_timeout_is_client_timeout_never_network_error(
    error: Exception,
) -> None:
    gw, ledger, sleeps = gateway(FakeCompletion(error))
    with pytest.raises(ClientTimeout) as raised:
        await long_call(gw)
    assert outcomes(ledger) == ["client_timeout"] and sleeps.calls == []  # not retried
    (only,) = ledger.rows.values()
    assert only["error_text"] and only["latency_ms"] is None
    assert classify_infrastructure_failure(raised.value) == "client_timeout"
    assert isinstance(raised.value, LLMCallFailed)  # every LLMCallFailed handler still catches it


async def test_a_transport_failure_that_is_not_a_timeout_is_still_a_network_error() -> None:
    refused = _litellm.APIConnectionError(
        message="Connection refused", llm_provider="gemini", model="gemini/test"
    )
    gw, ledger, _ = gateway(FakeCompletion(refused))
    with pytest.raises(LLMCallFailed) as raised:
        await long_call(gw)
    assert not isinstance(raised.value, ClientTimeout)
    assert outcomes(ledger) == ["error"]
    assert classify_infrastructure_failure(raised.value) == "network_error"


def test_the_timeout_is_found_anywhere_in_the_cause_chain() -> None:
    try:
        try:
            raise httpx.ReadTimeout("deep")
        except httpx.ReadTimeout as inner:
            raise RuntimeError("wrapper") from inner
    except RuntimeError as outer:
        assert is_client_timeout(outer)
    assert not is_client_timeout(RuntimeError("no timeout anywhere"))


# ── 4: the error text, redacted and bounded ──────────────────────────────────────────────────


def test_an_error_text_never_carries_a_key() -> None:
    key = "AIzaSyD" + "x" * 32
    error = RuntimeError(
        f"POST https://generativelanguage.googleapis.com/v1beta/m:gen?key={key}&alt=sse failed; "
        f'headers {{"x-goog-api-key": "{key}", "Authorization": "Bearer abc.def-ghi"}} '
        "api_key=test-key sk-" + "y" * 20
    )
    text = redact_error_text(error, secret="test-key")  # noqa: S106 (a test value, not a secret)
    for secret in (key, "test-key", "abc.def-ghi", "sk-" + "y" * 20):
        assert secret not in text, secret
    assert text.startswith("RuntimeError: ") and "[REDACTED]" in text
    assert "generativelanguage.googleapis.com" in text  # the useful part stays


def test_an_error_text_is_bounded_like_the_column() -> None:
    assert ERROR_TEXT_MAX_CHARS == 1000
    assert len(redact_error_text(RuntimeError("e" * 5000))) == 1000


async def test_every_failed_row_the_gateway_closes_carries_its_redacted_text() -> None:
    bad = _litellm.APIConnectionError(
        message="failed: https://h/x?key=test-key", llm_provider="gemini", model="gemini/test"
    )
    gw, ledger, _ = gateway(FakeCompletion(bad))
    with pytest.raises(LLMCallFailed):
        await long_call(gw)
    (only,) = ledger.rows.values()
    assert only["error_text"] and "test-key" not in only["error_text"]


# ── The kind and the message cannot disagree ─────────────────────────────────────────────────


def test_every_kind_has_its_own_invalidation_wording() -> None:
    assert set(INVALIDATION_REASON) == set(INFRASTRUCTURE_FAILURES)


@pytest.mark.parametrize(
    ("word", "owner"),
    [("provider", "provider_unavailable"), ("network", "network_error"),
     ("timeout", "client_timeout"), ("rate limit", "rate_limited"), ("quota", "quota_exhausted")],
)  # fmt: skip
def test_a_wording_names_a_cause_only_for_the_kind_that_is_that_cause(
    word: str, owner: str
) -> None:
    """7d2bf797 was `schema_exhausted` and its message said "the provider was unavailable". A
    message is derived from the kind; no kind's wording may name another kind's cause."""
    for kind, wording in INVALIDATION_REASON.items():
        if kind != owner:
            assert word not in wording.lower(), (kind, wording)
    assert word in INVALIDATION_REASON[owner].lower()


def test_instrument_defect_is_ruling_only() -> None:
    assert RULING_ONLY_KINDS == {"instrument_defect"}
    assert "instrument_defect" in INFRASTRUCTURE_FAILURES
