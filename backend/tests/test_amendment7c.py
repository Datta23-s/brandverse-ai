"""Amendment 7c (owner, 2026-12-01; docs/evaluation-plan.md): the structured-output repair states
the broken limit, never re-sends a loop in full, and maxItems never reaches the provider."""

import json
from typing import Any

import pytest

from app.agents.personas import _RawPersonas
from app.core.config import get_settings
from app.llm.gateway import REPAIR_ECHO_CHARS, REPAIR_PROMPT, _parse
from app.llm.prompts import PromptRef, library_from
from app.llm.registry import Tier
from app.llm.schema import provider_schema
from tests.llm_fakes import FakeCompletion, judge, reply
from tests.test_provider_unavailable import OK, Verdict, gateway, new_ctx

pytestmark = pytest.mark.anyio


def persona(objections: int) -> dict[str, Any]:
    return {
        "summary": "Frequent shavers",
        "jobs_to_be_done": ["quick shave"],
        "objections": [f"objection {i}" for i in range(objections)],
        "channels": [],
    }


def test_the_repair_prompt_is_v2_and_its_release_is_locked() -> None:
    assert REPAIR_PROMPT == ("structured_repair", "v2")
    library = library_from(get_settings().prompts_dir)  # verifies every file against versions.lock
    assert PromptRef("structured_repair", "v1") in library.refs()  # the old release is kept
    text = library.get(*REPAIR_PROMPT).render(errors="E").user
    assert "keep within it" in text and "E" in text


def test_the_repair_names_the_broken_count_limit() -> None:
    _, errors = _parse(_RawPersonas, json.dumps({"personas": [persona(7)]}))
    assert "personas.0.objections allows at most 3 items; you returned 7" in errors
    assert "List should have at most 3 items" in errors  # the validator's own message is kept


def test_the_repair_names_a_broken_length_and_persona_count() -> None:
    too_long = {"personas": [{**persona(1), "summary": "x" * 300}]}
    _, errors = _parse(_RawPersonas, json.dumps(too_long))
    assert "personas.0.summary allows at most 240 characters; you returned 300" in errors
    _, errors = _parse(_RawPersonas, json.dumps({"personas": [persona(1)] * 4}))
    assert "personas allows at most 3 items; you returned 4" in errors


def test_an_error_without_a_limit_keeps_the_validator_message_alone() -> None:
    _, errors = _parse(_RawPersonas, '{"personas": [{"summary": ""')
    assert "allows at most" not in errors and errors


async def test_the_repair_resends_only_the_first_4000_characters_and_logs_v2() -> None:
    loop = '{"supported": "' + "perhaps maybe " * 3000  # an invalid, looping reply
    completion = FakeCompletion(reply(loop), reply(OK))
    gw, ledger, _ = gateway(completion)
    await gw.structured(Verdict, tier=Tier.CHEAP, prompt=judge(), ctx=new_ctx(), route_reason="t")
    echoed = completion.calls[1]["messages"][-2]
    assert echoed["role"] == "assistant"
    assert echoed["content"] == loop[:REPAIR_ECHO_CHARS] and REPAIR_ECHO_CHARS == 4000
    repair_row = ledger.rows[max(ledger.rows)]
    assert repair_row["prompt"] == PromptRef("structured_repair", "v2")


def test_maxitems_is_never_sent_to_the_provider_and_the_validator_stays_strict() -> None:
    sent = json.dumps(provider_schema(_RawPersonas))
    assert "maxItems" not in sent and "minItems" not in sent
    _, errors = _parse(_RawPersonas, json.dumps({"personas": [persona(4)]}))
    assert errors  # four objections are still refused, never cut to three
