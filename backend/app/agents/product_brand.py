"""A1, product and brand intelligence (Phases.md Phase 6 chunk B; prompt `a1_positioning@v2`).

The model proposes a one-line positioning and up to five differentiators, and nothing else:

- **The brief is for intent, not for product facts (v2, threat V11).** v1 said the positioning
  was "built only from the listed claims and the brief", which let a property that only the
  brief carried ("lightweight") into the positioning, then the headline. v2 reads the brief for
  the objective and the audience and forbids taking product properties from it.
- **It is shown only what it may use.** The product's active verified and deduced claims
  (`truth_context`), never a restricted or a retired one (Rules.md T2), the category, the sector
  and the brief. It is told to add no product fact.
- **Each differentiator names the claims it rests on, and the names are checked.** A differentiator
  citing a claim that was not in front of the model, or none, is dropped and counted
  (`dropped_unattributed`): an unattributed differentiator is an assertion about the product with no
  source.
- **The claim inventory is not the model's.** It is the product's active verified claim ids, taken
  from the truth by code, so a model can neither add a claim to the inventory nor leave one out.
- **No claims, no call.** With nothing it may use there is nothing to position; the output is empty
  and the run's copy is written from the brief alone.

What it does NOT do: the brand-voice vector (Architecture.md section 7 lists it for A1) is not built
here; the brand-voice gate's similarity score is a separate item, not yet scheduled in a chunk.
Positioning is model prose that A6 is shown; it is a proposal, and the gates at step 11 judge the
copy, not the positioning. Standard tier. A budget refusal propagates and ends the run partial.
"""

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.agents.base import AgentContext
from app.agents.outputs import Differentiator, ProductBrandOutput
from app.core.claim_classifier import claims_block, truth_context
from app.llm.gateway import LLMGateway
from app.llm.prompts import PromptLibrary
from app.llm.registry import Tier

A1_POSITIONING = ("a1_positioning", "v2")
# Amendment 7d (draft; decision-log 2.81): PRD step 9 asks the strategy for positioning, channels
# and messaging pillars. The same single A1 call returns all three; no call is added to any arm.
A1_POSITIONING_7D = ("a1_positioning", "v3")
MAX_DIFFERENTIATORS = 5


class _RawPositioning(BaseModel):
    model_config = ConfigDict(extra="forbid")

    positioning: str = Field(min_length=1, max_length=200)
    differentiators: list[Differentiator] = Field(default_factory=list, max_length=8)


class _RawStrategy7d(_RawPositioning):
    """No default on either list: a field with a default leaves the provider schema's `required`,
    and the model then omits it (the persona `channels` defect, decision-log 2.81)."""

    channels: list[str] = Field(min_length=1, max_length=3)
    messaging_pillars: list[str] = Field(min_length=1, max_length=3)


# By the 7d switch (module level, so tests/test_llm_request_body.py checks both schemas).
_SCHEMAS: dict[bool, type[_RawPositioning]] = {False: _RawPositioning, True: _RawStrategy7d}


class ProductBrandAnalyst:
    id = "A1"

    def __init__(
        self, gateway: LLMGateway, prompts: PromptLibrary, *, amendment_7d: bool = False
    ) -> None:
        self._gateway, self._prompts = gateway, prompts
        self._7d = amendment_7d

    async def run(self, state: Mapping[str, Any], ctx: AgentContext) -> ProductBrandOutput:
        inventory = [c.id for c in ctx.truth.active("verified")]
        shown = truth_context(ctx.truth)
        if not shown:
            return ProductBrandOutput(claim_inventory=inventory)
        product = state.get("product") or {}
        truth = state.get("truth") or {}
        raw = await self._gateway.structured(
            _SCHEMAS[self._7d],
            tier=Tier.STANDARD,
            prompt=self._prompts.get(*(A1_POSITIONING_7D if self._7d else A1_POSITIONING)).render(
                claims=claims_block(shown),
                category=product.get("category") or "(not given)",
                sector=(truth.get("sector") or "(not given)").replace("_", " "),
                brief=state.get("brief") or "(none given)",
            ),
            ctx=ctx.call_context(self.id),
            route_reason="A1 positioning: default tier",
            max_output_tokens=1024,
        )
        allowed = {c.id for c in shown}
        kept = [d for d in raw.differentiators if set(d.claim_ids) <= allowed]
        return ProductBrandOutput(
            positioning=" ".join(raw.positioning.split()),
            differentiators=kept[:MAX_DIFFERENTIATORS],
            claim_inventory=inventory,
            dropped_unattributed=len(raw.differentiators) - len(kept),
            channels=[" ".join(c.split()) for c in getattr(raw, "channels", [])],
            messaging_pillars=[" ".join(p.split()) for p in getattr(raw, "messaging_pillars", [])],
        )
