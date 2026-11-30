"""Amendment 7b (2026-11-30; the owner delegated this decision): in the evaluation, step 11's claim
extraction runs on the Standard tier for every arm, regulated sector included. The product rule
(Rules.md T4) is unchanged, and the departure cannot reach a non-evaluation worker."""

import json
from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.agents.base import AgentContext
from app.core.config import Settings
from app.llm.registry import Tier
from app.orchestrator.adapters import AMENDMENT_7B_REASON, classifier_extractor
from tests.llm_fakes import FakeCompletion, prompt_library, reply
from tests.test_claim_classifier import WHEY, gateway

pytestmark = pytest.mark.anyio
EXTRACTED = json.dumps({"statements": []})


def ctx_for() -> AgentContext:
    return AgentContext(
        run_id=uuid4(), org_id=uuid4(), truth=WHEY, on=date(2026, 11, 30), step=11,
        revision_round=0, execution_id=uuid4(),
    )  # fmt: skip


async def tier_used(standard_only: bool) -> tuple[str, str]:
    completion = FakeCompletion(reply(EXTRACTED))
    gw, ledger = gateway(completion)
    extract = classifier_extractor(gw, prompt_library(), standard_only=standard_only)
    await extract(ctx_for(), {"headline": "Whey protein"})
    (row,) = ledger.rows.values()
    return row["tier"].value if isinstance(row["tier"], Tier) else row["tier"], row["route_reason"]


async def test_the_product_rule_keeps_regulated_extraction_on_the_strong_tier() -> None:
    tier, _ = await tier_used(standard_only=False)
    assert tier == Tier.STRONG.value


async def test_amendment_7b_puts_every_extraction_on_the_standard_tier_and_says_why() -> None:
    tier, reason = await tier_used(standard_only=True)
    assert tier == Tier.STANDARD.value and reason == AMENDMENT_7B_REASON


def test_the_departure_is_refused_outside_an_evaluation_worker() -> None:
    with pytest.raises(ValidationError, match="Amendment 7b"):
        Settings(claim_extraction_tier="standard", evaluation_run=False)  # type: ignore[call-arg]
    assert Settings().claim_extraction_tier == "by_rule"  # type: ignore[call-arg]


def test_the_evaluation_worker_uses_it_and_closes_the_strong_tier() -> None:
    from scripts.evaluation_generate import CLAIM_EXTRACTION_TIER, worker_env

    env = worker_env("postgresql://x@127.0.0.1:55432/brandverse_evaluation")
    assert CLAIM_EXTRACTION_TIER == "standard"
    assert env["CLAIM_EXTRACTION_TIER"] == "standard" and env["EVALUATION_RUN"] == "true"
    assert env["LLM_ALLOW_STRONG_TIER"] == "false"
