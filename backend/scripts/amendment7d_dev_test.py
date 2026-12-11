"""Amendment 7d's test before registration (owner, 2026-12-05; decision-log 2.81 item 5).

    uv run python -m scripts.amendment7d_dev_test

5 dev runs on the tuning brands' sectors, OUTSIDE the evaluation database and budget, Standard tier
only, with the 7d switch on. Pass: 5 of 5 strategies have at least 1 channel and at least 1
messaging pillar, AND every persona in those runs has non-empty channels. A failure is reported and
nothing changes.

What a "run" is here, stated: the two agents 7d changes, A1 (strategy: positioning, channels,
messaging pillars) and A3 (personas), called exactly as the pipeline calls them
(`ProductBrandAnalyst` / `PersonaAnalyst` with `amendment_7d=True`; Standard tier, the production
caps, one repair each), each pair under its own run row. Not the whole pipeline: the tuning brands
have no researched products and a full run needs live research, so A3 is shown no evidence titles.
How the strategy STORES the fields is the node's code, proven offline (tests/test_amendment7d.py).

The products are SYNTHETIC test fixtures with pseudonymous names, one per tuning-brand sector (the
tuning set's own products are not yet researched, evaluation/tuning_brands.yaml); the test checks
the shape of the answer, not the truth of the claims. Where: the throwaway database
`brandverse_7d_test` (rebuilt from the migrations), in the DEVELOPMENT budget scope; never
`brandverse_evaluation`. Record: `evaluation/drafts/7d_test/result_<stamp>.json`.
"""

import asyncio
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

from app.agents.base import AgentContext
from app.agents.personas import PersonaAnalyst
from app.agents.product_brand import ProductBrandAnalyst
from app.core.config import get_settings
from app.core.truth import Claim, ProductTruth, Sector
from app.llm.dev_budget import load_dev_budget
from app.llm.gateway import LLMGateway
from app.llm.ledger import CallLedger
from app.llm.prompts import library_from
from app.llm.registry import registry_from

REPO = Path(__file__).resolve().parents[2]
SERVER = "postgresql://postgres:postgres@127.0.0.1:55432"
THROWAWAY = "brandverse_7d_test"
OUT_DIR = REPO / "evaluation" / "drafts" / "7d_test"
CALLS_PER_RUN = 4  # A1 + one repair, A3 + one repair
CALL_FIELDS = ("agent", "tier", "outcome", "finish_reason", "prompt")


def _c(i: str, text: str, kind: str = "verified") -> Claim:
    url = None if kind == "deduced" else "https://example.test/spec"
    return Claim(i, text, kind, url, False)  # type: ignore[arg-type]


# One synthetic product per tuning-brand sector (T01, T03, T05, T07 regulated, T09).
PRODUCTS: tuple[dict[str, Any], ...] = (
    {"tuning": "T01", "category": "wireless speaker", "sector": ("consumer_electronics", False),
     "brief": "Launch campaign for young renters who host friends at home; drive online sales.",
     "claims": (_c("c1", "Battery lasts 12 hours"), _c("c2", "Pairs over Bluetooth 5.3"),
                _c("c3", "Splash resistant to IPX5"), _c("d1", "Suits small rooms", "deduced"))},
    {"tuning": "T03", "category": "daypack", "sector": ("travel_goods", False),
     "brief": "Monsoon campaign for college students who commute by bus; build awareness.",
     "claims": (_c("c1", "Holds 28 litres"), _c("c2", "Has a padded laptop sleeve for 15-inch"),
                _c("c3", "Comes with a rain cover"), _c("d1", "Suits daily commutes", "deduced"))},
    {"tuning": "T05", "category": "face wash", "sector": ("personal_care", False),
     "brief": "Campaign for first-time skincare buyers aged 18-24; drive trial packs.",
     "claims": (_c("c1", "Contains 2% niacinamide"), _c("c2", "Free of added fragrance"),
                _c("c3", "Comes in a 100 ml tube"), _c("d1", "Suits a daily routine", "deduced"))},
    {"tuning": "T07", "category": "whey protein", "sector": ("health_supplements", True),
     "brief": "Campaign for gym beginners in their twenties; grow repeat purchases.",
     "claims": (_c("c1", "Contains 24 g of protein per serving"),
                _c("c2", "Comes in a 1 kg pack"), _c("c3", "Available in chocolate flavour"),
                _c("d1", "Fits a post-workout routine", "deduced"))},
    {"tuning": "T09", "category": "memory foam pillow", "sector": ("home_furnishing", False),
     "brief": "Campaign for working professionals who sleep poorly; drive website sales.",
     "claims": (_c("c1", "Made with memory foam"), _c("c2", "Has a removable washable cover"),
                _c("c3", "Comes with a 100-night trial"),
                _c("d1", "Suits side sleepers", "deduced"))},
)  # fmt: skip


def make_run(url: str, label: str) -> tuple[UUID, UUID]:
    with psycopg.connect(url, autocommit=True) as c:
        org = c.execute("insert into organisations (name) values (%s) returning id", (label,))
        org_id = org.fetchone()[0]  # type: ignore[index]
        brand = c.execute(
            "insert into brands (org_id, name) values (%s, 'synthetic') returning id", (org_id,)
        ).fetchone()[0]  # type: ignore[index]
        product = c.execute(
            "insert into products (org_id, brand_id, name) values (%s, %s, %s) returning id",
            (org_id, brand, label),
        ).fetchone()[0]  # type: ignore[index]
        run = c.execute(
            "insert into runs (org_id, product_id, request) values (%s, %s, %s) returning id",
            (org_id, product, json.dumps({"test": "7d", "label": label})),
        ).fetchone()[0]  # type: ignore[index]
    return UUID(str(org_id)), UUID(str(run))


def verdict(records: list[dict[str, Any]]) -> dict[str, Any]:
    strategies = sum(bool(r["channels"]) and bool(r["messaging_pillars"]) for r in records)
    personas = [p for r in records for p in r["personas"]]
    with_channels = sum(bool(p["channels"]) for p in personas)
    ok = strategies == len(PRODUCTS) == len(records) and personas and with_channels == len(personas)
    return {
        "strategies_with_channel_and_pillar": f"{strategies} of {len(PRODUCTS)}",
        "personas_with_channels": f"{with_channels} of {len(personas)}",
        "verdict": "PASS" if ok else "FAIL",
    }


async def run_test() -> Path:
    from scripts.e2e_prepare_db import main as prepare_database

    settings = get_settings()
    if settings.google_api_key is None:
        raise SystemExit("GOOGLE_API_KEY is not set")
    url = prepare_database(f"{SERVER}/postgres", THROWAWAY)
    with psycopg.connect(url) as c:
        if c.execute("select current_database()").fetchone() != (THROWAWAY,):
            raise SystemExit("REFUSED: not the throwaway database")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"result_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    registry = registry_from(settings.models_config_path)
    prompts = library_from(settings.prompts_dir)
    pool: AsyncConnectionPool[AsyncConnection] = AsyncConnectionPool(
        url, min_size=0, max_size=2, open=False
    )
    await pool.open()
    records: list[dict[str, Any]] = []
    try:
        ledger = CallLedger(
            pool, registry, max_calls_per_run=CALLS_PER_RUN, max_cost_per_run_usd=0.50,
            pending_expiry_s=settings.llm_pending_expiry_s, dev_budget=load_dev_budget(),
        )  # fmt: skip
        gateway = LLMGateway(
            registry, ledger, prompts, api_key=settings.google_api_key.get_secret_value(),
            timeout_s=settings.llm_call_timeout_s, max_rate_limit_waits=1,
            max_rate_limit_wait_s=30, allow_strong_tier=False,
        )  # fmt: skip
        a1 = ProductBrandAnalyst(gateway, prompts, amendment_7d=True)
        a3 = PersonaAnalyst(gateway, prompts, amendment_7d=True)
        for n, p in enumerate(PRODUCTS, start=1):
            org, run = make_run(url, f"7d test {p['tuning']}")
            truth = ProductTruth(Sector(*p["sector"]), p["claims"], ())
            state = {
                "brief": p["brief"],
                "product": {"category": p["category"]},
                "truth": {"sector": p["sector"][0]},
                "findings": [],
            }
            rec: dict[str, Any] = {"n": n, "tuning": p["tuning"], "run": str(run)}
            for step, agent, key in ((7, a1, "a1"), (8, a3, "a3")):
                ctx = AgentContext(
                    run_id=run, org_id=org, truth=truth, on=date.today(), step=step,
                    revision_round=0, execution_id=uuid4(),
                )  # fmt: skip
                try:
                    rec[key] = (await agent.run(state, ctx)).model_dump()  # type: ignore[attr-defined]
                except Exception as e:  # recorded, never retried
                    rec[key] = {"raised": f"{type(e).__name__}: {e}"[:400]}
            rec["channels"] = rec["a1"].get("channels") or []
            rec["messaging_pillars"] = rec["a1"].get("messaging_pillars") or []
            rec["positioning"] = rec["a1"].get("positioning")
            rec["personas"] = rec["a3"].get("personas") or []
            with psycopg.connect(url) as c:
                rec["calls"] = [
                    dict(zip(CALL_FIELDS, row, strict=True))
                    for row in c.execute(
                        "select agent_id, tier, outcome, finish_reason, "
                        "prompt_id || '@' || prompt_version from llm_calls where run_id = %s "
                        "and outcome <> 'refused' order by created_at",
                        (run,),
                    ).fetchall()
                ]  # fmt: skip
            records.append(rec)
            out.write_text(json.dumps({"runs": records}, indent=1) + "\n", encoding="utf-8")
            print(
                f"  {p['tuning']}: channels={len(rec['channels'])} "
                f"pillars={len(rec['messaging_pillars'])} personas={len(rec['personas'])} "
                f"with_channels={sum(bool(x['channels']) for x in rec['personas'])} "
                f"calls={len(rec['calls'])}",
                flush=True,
            )
    finally:
        await pool.close()
    if any(c["tier"] != "standard" for r in records for c in r["calls"]):
        raise SystemExit("REFUSED: a call was not on the Standard tier")
    result = {"runs": records, **verdict(records)}
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return out


def main() -> int:
    out = asyncio.run(run_test(), loop_factory=asyncio.SelectorEventLoop)
    result = json.loads(out.read_text(encoding="utf-8"))
    print(f"{result['strategies_with_channel_and_pillar']} strategies; "
          f"{result['personas_with_channels']} personas with channels")  # fmt: skip
    print(f"VERDICT {result['verdict']}  (record {out})")
    return 0 if result["verdict"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
