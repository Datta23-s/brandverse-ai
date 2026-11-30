"""Streaming for the long call sites, so a call that is CUT OFF leaves evidence (owner, 2026-11-30).

Amendment 7's ledger could say THAT a call was truncated (`finish_reason = length`) or timed out
(`client_timeout`), never WHAT it had produced: the provider reports usage only for an answer that
completes, and nothing kept the text. Round 1's truncations and the Amendment 7a retest (a 150 s
timeout with no answer) left no text to check for repetition, padding or a runaway. A streamed
call keeps what has ARRIVED, so on a cut-off the gateway records it (`llm_calls.partial`, 0050):

* `answer_chars` / `reasoning_chars`: characters received on each channel, exact;
* `answer_tokens_est` / `reasoning_tokens_est`: the same text counted by LiteLLM's token counter,
  an ESTIMATE (the provider's own count exists only for a completed answer, in `output_tokens` and
  `reasoning_tokens`);
* `answer_tail` / `reasoning_tail`: the last TAIL_CHARS characters of each channel, REDACTED of
  key-shaped values like an error's text.

What the reasoning channel holds, stated: with `includeThoughts` (which LiteLLM sets for Gemini 3
when a thinking level is passed), Gemini streams THOUGHT SUMMARIES, not the raw reasoning. So the
reasoning tail and its estimate describe the summaries; the provider's `reasoning_tokens` remains
the measure of reasoning spent, when it is reported. `reasoning_channel` says this in the record.

The deadline: with `stream=True` the HTTP client's timeout bounds each wait BETWEEN chunks, not the
call, so a slow but steady stream would never time out. The gateway therefore bounds the WHOLE call
by the same timeout (`asyncio.timeout`), keeping the meaning Amendment 7 registered (150 s total).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

TAIL_CHARS = 500
REDACT_MARGIN = 200
REASONING_CHANNEL = "thought summaries as streamed (not the raw reasoning)"


@dataclass
class StreamCapture:
    """What a streamed call has delivered so far, chunk by chunk."""

    answer: list[str] = field(default_factory=list)
    reasoning: list[str] = field(default_factory=list)
    finish_reason: str | None = None
    usage: Any = None
    chunks: int = 0

    def add(self, chunk: Any) -> None:
        self.chunks += 1
        if (usage := getattr(chunk, "usage", None)) is not None:
            self.usage = usage
        choices = getattr(chunk, "choices", None) or []
        if not choices:
            return
        choice = choices[0]
        delta = getattr(choice, "delta", None)
        if isinstance(text := getattr(delta, "content", None), str):
            self.answer.append(text)
        if isinstance(thought := getattr(delta, "reasoning_content", None), str):
            self.reasoning.append(thought)
        if (finish := getattr(choice, "finish_reason", None)) is not None:
            self.finish_reason = str(finish)

    @property
    def answer_text(self) -> str:
        return "".join(self.answer)

    @property
    def reasoning_text(self) -> str:
        return "".join(self.reasoning)

    def as_response(self) -> Any:
        """The completed stream in the shape the gateway reads from a non-streamed response."""
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=self.answer_text),
                    finish_reason=self.finish_reason,
                )
            ],
            usage=self.usage,
        )

    def partial(
        self, *, redact: Callable[[str], str], count_tokens: Callable[[str], int]
    ) -> dict[str, Any]:
        """The record of a cut-off call: counts exact, tokens estimated, tails redacted."""
        answer, reasoning = self.answer_text, self.reasoning_text
        return {
            "chunks": self.chunks,
            "answer_chars": len(answer),
            "reasoning_chars": len(reasoning),
            "answer_tokens_est": count_tokens(answer) if answer else 0,
            "reasoning_tokens_est": count_tokens(reasoning) if reasoning else 0,
            # Redacted over a wider window, then cut: a key split by the cut is still caught.
            # Whitespace is KEPT (padding is one of the things a tail is read for).
            "answer_tail": redact(answer[-(TAIL_CHARS + REDACT_MARGIN) :])[-TAIL_CHARS:],
            "reasoning_tail": redact(reasoning[-(TAIL_CHARS + REDACT_MARGIN) :])[-TAIL_CHARS:],
            "reasoning_channel": REASONING_CHANNEL,
        }
