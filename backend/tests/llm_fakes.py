"""Test doubles for the LLM layer. No test calls a real model (Rules.md §6)."""

import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from app.core.config import get_settings
from app.errors import CallRefused
from app.llm import _litellm
from app.llm.ledger import Admission, CallContext
from app.llm.prompts import PromptLibrary, PromptRef, PromptTemplate, RenderedPrompt, library_from
from app.llm.registry import ModelRegistry, Tier


def make_registry(
    *, rpm: int = 15, rpd: int = 500, strong_rpd: int = 20, unique: bool = True
) -> ModelRegistry:
    """A registry with model IDs unique to the test, so usage counts never mix across tests."""
    tag = uuid4().hex[:8] if unique else "fixed"

    def tier(name: str, day: int, price_in: float, price_out: float) -> dict[str, object]:
        return {
            "provider": "gemini",
            "id": f"test-{name}-{tag}",
            "rate_limits": {"rpm": rpm, "tpm": 250000, "rpd": day},
            "price_per_1m_input_usd": price_in,
            "price_per_1m_output_usd": price_out,
        }

    return ModelRegistry.model_validate(
        {
            "verified_at": "2026-10-17",
            "rpd_resets_at": "00:00 America/Los_Angeles",
            "tiers": {
                "cheap": tier("cheap", rpd, 0.25, 1.50),
                "standard": tier("standard", rpd, 0.30, 2.50),
                "strong": tier("strong", strong_rpd, 0.75, 3.75),
                "media": {"provider": None, "id": None},
            },
        }
    )


def reply(content: str | None, prompt_tokens: int = 120, completion_tokens: int = 40) -> Any:
    """A LiteLLM-shaped completion response."""
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


def rate_limit(retry_delay: str | None = "7s") -> Exception:
    info = {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay}
    error: dict[str, object] = {"code": 429, "status": "RESOURCE_EXHAUSTED"}
    if retry_delay:
        error["details"] = [info]
    body = json.dumps({"error": error})  # Google's 429 body shape
    return _litellm.RateLimitError(body, llm_provider="gemini", model="gemini/test")


def stream_chunk(
    *,
    content: str | None = None,
    reasoning: str | None = None,
    finish: str | None = None,
    usage: Any = None,
) -> Any:
    """One streamed chunk in LiteLLM's shape: `choices[0].delta.content` / `.reasoning_content`,
    `choices[0].finish_reason`, and `usage` on the last chunk."""
    from types import SimpleNamespace

    delta = SimpleNamespace(content=content, reasoning_content=reasoning)
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=delta, finish_reason=finish)], usage=usage
    )


class FakeStream:
    """A scripted streamed answer: yields its chunks, sleeping `gap_s` before each (to drive the
    whole-call deadline), and raises `then` after the last one if given (a stream broken
    mid-answer)."""

    def __init__(self, *chunks: Any, gap_s: float = 0.0, then: BaseException | None = None):
        self.chunks, self.gap_s, self.then = list(chunks), gap_s, then

    def __aiter__(self) -> Any:
        return self._gen()

    async def _gen(self) -> Any:
        import asyncio

        for chunk in self.chunks:
            if self.gap_s:
                await asyncio.sleep(self.gap_s)
            yield chunk
        if self.then is not None:
            raise self.then


class FakeCompletion:
    """Scripted provider: each call takes the next item (a response, or an exception to raise)."""

    def __init__(self, *script: Any) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self.script:
            raise AssertionError("the fake model was called more times than scripted")
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if kwargs.get("stream") and not hasattr(item, "__aiter__"):
            # A streamed request for a scripted plain reply: a real provider streams the same
            # answer, so deliver it as one chunk carrying its finish reason and usage.
            choice = item.choices[0]
            return FakeStream(
                stream_chunk(
                    content=choice.message.content,
                    finish=getattr(choice, "finish_reason", None) or "stop",
                    usage=getattr(item, "usage", None),
                )
            )
        return item


@dataclass
class FakeLedger:
    """The ledger's interface in memory: scripted admissions, recorded rows."""

    waits: list[float] = field(default_factory=list)  # wait_s answers before admitting
    refusal: CallRefused | None = None
    rows: dict[int, dict[str, Any]] = field(default_factory=dict)
    refused: list[str] = field(default_factory=list)

    refused_prompts: list[PromptRef] = field(default_factory=list)
    practice_orgs: set[Any] = field(default_factory=set)  # organisations flagged is_practice
    # (organisation, most strong calls it may ever make): the real ledger enforces it in `admit`
    # (tests/db/test_llm_ledger.py); the gateway only requires that it is set for a scope.
    strong_cap: tuple[Any, int] | None = None
    # The development ceiling (config/dev_budget.yaml): the real ledger enforces it in `admit`
    # (tests/db/test_llm_ledger.py); a gateway on the real provider requires that it is set.
    dev_budget: Any = None

    async def organisation_is_practice(self, org_id: Any) -> bool:
        return org_id in self.practice_orgs

    async def admit(
        self,
        ctx: CallContext,
        tier: Tier,
        prompt: PromptRef,
        route_reason: str,
        estimated_cost_usd: float,
    ) -> Admission:
        if self.refusal is not None:
            self.refused.append(str(self.refusal))
            self.refused_prompts.append(prompt)
            raise self.refusal
        if self.waits:
            return Admission(call_id=None, wait_s=self.waits.pop(0))
        call_id = len(self.rows) + 1
        self.rows[call_id] = {
            "tier": tier.value,
            "prompt": prompt,
            "route_reason": route_reason,
            "outcome": "pending",
            "estimate": estimated_cost_usd,
        }
        return Admission(call_id=call_id)

    async def refuse(self, ctx: CallContext, tier: Tier, prompt: PromptRef, reason: str) -> None:
        self.refused.append(reason)
        self.refused_prompts.append(prompt)

    async def finish(self, call_id: int, **values: Any) -> None:
        assert self.rows[call_id]["outcome"] == "pending", "finished twice"
        self.rows[call_id].update(values)


def ctx() -> CallContext:
    return CallContext(org_id=uuid4(), run_id=uuid4(), agent_id="test")


# A test-only template, beside the real ones (the repair template among them).
JUDGE = PromptTemplate(
    id="test_judge",
    version="v1",
    description="Test: judge a claim.",
    variables=("claim",),
    system="Judge the claim.",
    user="Is $claim?",
)


def prompt_library(*extra: PromptTemplate) -> PromptLibrary:
    real = library_from(get_settings().prompts_dir)
    templates = {ref: real.get(ref.prompt_id, ref.prompt_version) for ref in real.refs()}
    templates.update({t.ref: t for t in (JUDGE, *extra)})
    return PromptLibrary(templates)


def judge(claim: str = "water wet") -> RenderedPrompt:
    return JUDGE.render(claim=claim)
