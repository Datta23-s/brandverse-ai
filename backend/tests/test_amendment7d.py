"""Amendment 7d (DRAFT; owner 2026-12-05, decision-log 2.81): PRD step 9's strategy fields.

The defect: a list field with a default leaves the provider schema's `required`, the model omits
it, and the default fills it, so the reply validates with nothing in it (persona `channels`, 23 of
23 empty in round 1). Under 7d the step-9 fields are required with at least one item, behind a
switch that is off for round 1.
"""

import json

import pytest
from pydantic import ValidationError

from app.agents.personas import _RawPersonas, _RawPersonas7d
from app.agents.product_brand import ProductBrandAnalyst, _RawStrategy7d
from app.evaluation.review_packet import NOT_PRODUCED, SECTIONS, build_packet, render_html
from app.llm.schema import provider_schema
from tests.llm_fakes import FakeCompletion, prompt_library, reply
from tests.test_copywriter import D1, R1, V1, agent_ctx, gateway, sent
from tests.test_orchestrator_graph import truth_with

PERSONA = {"summary": "Commuters, 25-35, discover through search", "jobs_to_be_done": ["x"]}


def test_the_round_1_schema_is_the_defect_it_asks_only_for_the_summary() -> None:
    item = provider_schema(_RawPersonas)["properties"]["personas"]["items"]
    assert item["required"] == ["summary"]
    assert _RawPersonas.model_validate({"personas": [PERSONA]}).personas[0].channels == []


def test_under_7d_persona_channels_are_required_with_at_least_one() -> None:
    item = provider_schema(_RawPersonas7d)["properties"]["personas"]["items"]
    assert "channels" in item["required"]
    for bad in (PERSONA, {**PERSONA, "channels": []}):
        with pytest.raises(ValidationError):
            _RawPersonas7d.model_validate({"personas": [bad]})
    ok = _RawPersonas7d.model_validate({"personas": [{**PERSONA, "channels": ["search ads"]}]})
    assert ok.personas[0].channels == ["search ads"]


def test_under_7d_the_strategy_requires_channels_and_pillars() -> None:
    assert {"channels", "messaging_pillars"} <= set(provider_schema(_RawStrategy7d)["required"])
    base = {"positioning": "For commuters", "differentiators": []}
    for missing in ({}, {"channels": ["x"]}, {"messaging_pillars": ["y"]}):
        with pytest.raises(ValidationError):
            _RawStrategy7d.model_validate({**base, **missing})
    with pytest.raises(ValidationError):
        _RawStrategy7d.model_validate({**base, "channels": [], "messaging_pillars": ["y"]})


def _a1_reply(**extra: object) -> object:
    return reply(json.dumps({"positioning": "For commuters", "differentiators": [], **extra}))


@pytest.mark.anyio
async def test_a1_without_the_switch_is_round_1s_a1() -> None:
    completion = FakeCompletion(_a1_reply())
    gw, _ = gateway(completion)
    out = await ProductBrandAnalyst(gw, prompt_library()).run(
        {}, agent_ctx(truth_with(V1, D1, R1), step=7)
    )
    assert "messaging_pillars" not in sent(completion)  # prompt v2
    assert out.channels == [] and out.messaging_pillars == []


@pytest.mark.anyio
async def test_a1_with_the_switch_returns_channels_and_pillars_in_the_same_call() -> None:
    completion = FakeCompletion(
        _a1_reply(channels=["search  ads"], messaging_pillars=["All-day battery"])
    )
    gw, ledger = gateway(completion)
    out = await ProductBrandAnalyst(gw, prompt_library(), amendment_7d=True).run(
        {}, agent_ctx(truth_with(V1, D1, R1), step=7)
    )
    assert "messaging_pillars" in sent(completion)  # prompt v3
    assert len(ledger.rows) == 1  # no call added
    assert out.channels == ["search ads"] and out.messaging_pillars == ["All-day battery"]


def _packet(layout: str, strategy: dict[str, object]) -> object:
    return build_packet(
        "C01-01", product="p", audience="a", objective="o", creative={"copy": {"h": "x"}},
        strategy=strategy, validation=None, personas=None, claims=[], gaps=None, layout=layout,
    )  # fmt: skip


def test_round_1s_layout_is_unchanged_and_7ds_has_its_own_section() -> None:
    strategy = {"positioning": "x", "channels": ["search ads"], "messaging_pillars": ["Battery"]}
    v1 = _packet("v1", strategy)
    assert tuple(v1.sections) == tuple(k for k, _ in SECTIONS)  # type: ignore[attr-defined]
    v2 = _packet("v2", strategy)
    assert v2.sections["strategy_plan"] == [  # type: ignore[attr-defined]
        "Channel: search ads",
        "Messaging pillar: Battery",
    ]
    assert "4. Channels and messaging pillars" in render_html(v2)  # type: ignore[arg-type]
    none = _packet("v2", {"positioning": "x"})
    assert none.sections["strategy_plan"] == NOT_PRODUCED  # type: ignore[attr-defined]
