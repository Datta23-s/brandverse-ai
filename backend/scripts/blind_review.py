"""The blind review tool for the approval sittings (owner's ruling, 1 December 2026; 2.74).

    uv run python -m scripts.blind_review build  --seed 20261201 [--database-url URL]
    uv run python -m scripts.blind_review serve  --seed 20261201 [--database-url URL]
    uv run python -m scripts.blind_review dryrun                      # throwaway DB, 2 dummies

* `build` shuffles every campaign ready for a decision with the seed (`app/evaluation/blind.py`:
  batches of at most 15, a brand's consecutive campaigns never adjacent) and writes, to
  `evaluation/rating/`: `approval_<seed>.review.json` (the packets: blind label and sections,
  nothing
  else), `approval_<seed>.routing.json` (label -> run id, so a decision reaches the right run; no
  arm) and `approval_<seed>.order.json` (seed, order, the UNBLINDING KEY). The tool never opens
  `.order.json` (`KEY_SUFFIX` is refused by `_read`).
* `serve` shows one packet per page at http://127.0.0.1:8765, timed from the moment the page is
  opened. The approver chooses approve / revise / reject, the failed gate, a reason (required to
  revise or reject) and the arm they inferred, if any; a CONFIRM page repeats the choice; only its
  button submits, one campaign at a time, through the REAL API (`POST /api/v1/runs/{run}/<outcome>`)
  as the approver member of that campaign's organisation. There is no bulk action. The assistant
  never submits a decision: the tool is run by the approver and every submit is their click.
* `dryrun` builds a throwaway database from the migrations with two dummy campaigns (one with a
  full strategy, one like Baseline A with none) and builds their packets; `serve --database-url`
  on it then lets the approver try the whole flow, with no write to the evaluation database.
"""

import argparse
import asyncio
import json
import sys
import time
from html import escape
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg

from app.evaluation.review_packet import Packet, build_packet, render_html

REPO = Path(__file__).resolve().parents[2]
OUT_DIR = REPO / "evaluation" / "rating"
EVALUATION_URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
DRY_DB = "brandverse_review_dry"
DRY_REDIS = "redis://127.0.0.1:6379/14"  # never the evaluation worker's queue
KEY_SUFFIX = ".order.json"
GATES = ("T1.1", "T1.2", "T1.3", "T1.4", "T1.5", "S2.1", "S2.2", "S2.3", "S2.4", "S2.5",
         "C3.1", "C3.2", "C3.3", "C3.4", "U4.1", "U4.2", "U4.3")  # fmt: skip
ARMS = ("Baseline A", "Baseline B", "Proposed")


def _read(path: Path) -> Any:
    if path.name.endswith(KEY_SUFFIX):
        raise PermissionError("the blind review tool never reads the unblinding key")
    return json.loads(path.read_text(encoding="utf-8"))


# ── build ─────────────────────────────────────────────────────────────────────────────────────


async def personas_for(url: str, run_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """A run's A3 personas, from its graph checkpoint (the campaign keeps only their ids)."""
    from app.orchestrator.checkpoint import open_checkpointer

    out: dict[str, list[dict[str, Any]]] = {}
    async with open_checkpointer(url) as saver:
        for run in run_ids:
            t = await saver.aget_tuple({"configurable": {"thread_id": run, "checkpoint_ns": ""}})
            out[run] = list((t.checkpoint["channel_values"].get("personas") if t else None) or [])
    return out


def build(seed: int, url: str, name: str | None = None) -> str:
    from app.evaluation.blind import present
    from scripts.blind_presentation import load_campaigns

    campaigns, skipped = load_campaigns(url, None)
    for line in skipped:
        print(f"  skipped {line}")
    if not campaigns:
        raise SystemExit("nothing ready for a decision")
    presentation = present(campaigns, seed=seed)
    with psycopg.connect(url, autocommit=True) as c:
        runs = {
            cid: c.execute(
                "select r.id::text, r.org_id, r.product_id, r.declared_gaps, c.creative, "
                "c.strategy, c.validation from campaigns c join runs r on r.id = c.run_id "
                "where c.id = %s",
                (cid,),
            ).fetchone()
            for cid in (x.campaign_id for x in campaigns)
        }
        claims = {
            cid: c.execute(
                "select claim_type, claim from product_claims where org_id = %s and "
                "product_id = %s and retired_at is null order by claim_type, created_at",
                (row[1], row[2]),
            ).fetchall()
            for cid, row in runs.items()
            if row
        }
    personas = asyncio.run(
        personas_for(url, [r[0] for r in runs.values() if r]),
        loop_factory=asyncio.SelectorEventLoop,
    )
    review: list[dict[str, Any]] = []
    routing: dict[str, str] = {}
    for batch in presentation.batches:
        for campaign, label in zip(batch.campaigns, batch.labels, strict=True):
            row = runs[campaign.campaign_id]
            if row is None:
                raise SystemExit(f"{label}: its campaign has no run")
            run_id, _org, _prod, gaps, creative, strategy, validation = row
            stored = (strategy or {}).get("personas") or []
            packet = build_packet(
                label,
                product=campaign.product,
                audience=campaign.audience,
                objective=campaign.objective,
                creative=creative,
                strategy=strategy,
                validation=validation,
                # The checkpoint holds the persona text; a dummy may store it in the strategy.
                personas=personas.get(run_id) or [p for p in stored if isinstance(p, dict)],
                claims=[(str(k), str(t)) for k, t in claims[campaign.campaign_id]],
                gaps=gaps,
            )
            review.append({"sitting": batch.number, "label": label, "sections": packet.sections})
            routing[label] = run_id
    name = name or f"approval_{seed}"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{name}.review.json").write_text(json.dumps(review, indent=1) + "\n", "utf-8")
    (OUT_DIR / f"{name}.routing.json").write_text(json.dumps(routing, indent=1) + "\n", "utf-8")
    (OUT_DIR / f"{name}{KEY_SUFFIX}").write_text(
        json.dumps(presentation.record(), indent=1) + "\n", "utf-8"
    )
    print(f"seed {seed}, attempt {presentation.attempt}, {len(review)} campaigns in "
          f"{len(presentation.batches)} sitting(s) of at most "
          f"{presentation.session_cap}")  # fmt: skip
    print(f"written: {OUT_DIR / name}.review.json / .routing.json / {KEY_SUFFIX}")
    print(f"the {KEY_SUFFIX} file holds the UNBLINDING KEY: the approver must not open it")
    return name


# ── serve ─────────────────────────────────────────────────────────────────────────────────────

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Blind review</title><style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:880px;margin:24px auto;padding:0 16px}}
h3{{margin:18px 0 4px}} li{{margin:2px 0}} .none{{color:#666;font-style:italic}}
fieldset{{margin:12px 0}} .warn{{color:#a00}} a{{color:#1a4fd0}}</style></head><body>{body}
</body></html>"""


def form_html(label: str, error: str = "") -> str:
    gate_opts = "".join(f"<option>{g}</option>" for g in GATES)
    arm_opts = "".join(f"<option>{a}</option>" for a in ARMS)
    return f"""
<form method="post" action="/c/{escape(label)}/confirm">
<fieldset><legend>Decision</legend>
<label><input type="radio" name="decision" value="approve" required> Approve</label>
<label><input type="radio" name="decision" value="revise"> Request a revision</label>
<label><input type="radio" name="decision" value="reject"> Reject</label></fieldset>
<fieldset><legend>Failed gate (for revise or reject)</legend>
<select name="failed_gate"><option value="">none</option>{gate_opts}</select></fieldset>
<fieldset><legend>Reason (required to revise or reject)</legend>
<textarea name="reason" rows="3" cols="80"></textarea></fieldset>
<fieldset><legend>Arm inferred</legend>
<select name="arm"><option value="">I could not tell</option>{arm_opts}</select>
<input name="arm_note" size="50" placeholder="what gave it away (optional)"></fieldset>
<p class="warn">{escape(error)}</p>
<button type="submit">Review my choice</button></form>"""


def create_review_app(name: str, url: str, redis_url: str) -> Any:
    from urllib.parse import parse_qs

    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import HTMLResponse, RedirectResponse

    async def form(request: Request) -> dict[str, str]:
        """The posted form, parsed with the standard library (no new dependency)."""
        fields = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
        return {k: v[0] for k, v in fields.items()}

    review = {p["label"]: p for p in _read(OUT_DIR / f"{name}.review.json")}
    routing: dict[str, str] = _read(OUT_DIR / f"{name}.routing.json")
    opened: dict[str, float] = {}
    state: dict[str, Any] = {}
    app = FastAPI()

    async def api_client() -> Any:
        if "client" not in state:
            import httpx
            from pydantic import SecretStr

            from app.api.main import create_app
            from app.core.config import get_settings
            from tests.auth_keys import TestIssuer

            settings = get_settings().model_copy(update={
                "database_url": SecretStr(url), "redis_url": redis_url,
                "environment": "development", "pipeline_agents": "real",
            })  # fmt: skip
            issuer = TestIssuer()
            api = create_app(settings, verifier=issuer.verifier())
            state["lifespan"] = api.router.lifespan_context(api)
            await state["lifespan"].__aenter__()
            state["issuer"] = issuer
            state["client"] = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=api), base_url="http://api", timeout=60
            )
        return state["client"]

    def decided(label: str) -> str | None:
        with psycopg.connect(url, autocommit=True) as c:
            row = c.execute(
                "select a.outcome from approvals a join campaigns c on c.id = a.campaign_id "
                "where c.run_id = %s and a.revision_round = c.revision_round and "
                "a.outcome <> 'undecided' limit 1",
                (routing[label],),
            ).fetchone()
        return row[0] if row else None

    def approver_of(label: str) -> UUID:
        with psycopg.connect(url, autocommit=True) as c:
            row = c.execute(
                "select m.user_id from org_members m join runs r on r.org_id = m.org_id "
                "where r.id = %s and m.role = 'approver' and m.revoked_at is null "
                "order by m.created_at limit 1",
                (routing[label],),
            ).fetchone()
        if row is None:
            raise HTTPException(500, "this campaign's organisation has no approver member")
        return UUID(str(row[0]))

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        rows, sitting = [], None
        for label, p in review.items():
            if p["sitting"] != sitting:
                sitting = p["sitting"]
                rows.append(f"<h3>Sitting {sitting} (at most 15 a sitting)</h3>")
            done = decided(label)
            rows.append(f"<li><a href='/c/{escape(label)}'>{escape(label)}</a> "
                        f"{'— decided' if done else ''}</li>")  # fmt: skip
        return PAGE.format(body="<h1>Blind review</h1><ul>" + "".join(rows) + "</ul>")

    @app.get("/c/{label}", response_class=HTMLResponse)
    def show(label: str) -> str:
        if label not in review:
            raise HTTPException(404)
        if decided(label):
            return PAGE.format(
                body=f"<p>{escape(label)} is already decided.</p><a href='/'>back</a>"
            )
        opened[label] = time.monotonic()  # the clock starts when the page opens
        packet = Packet(label, review[label]["sections"])
        return PAGE.format(
            body="<a href='/'>all campaigns</a>" + render_html(packet) + form_html(label)
        )

    @app.post("/c/{label}/confirm", response_class=HTMLResponse)
    async def confirm(label: str, request: Request) -> str:
        f = await form(request)
        decision, failed_gate, reason = (
            f.get("decision", ""),
            f.get("failed_gate", ""),
            f.get("reason", ""),
        )
        arm, arm_note = f.get("arm", ""), f.get("arm_note", "")
        if label not in review or decision not in ("approve", "revise", "reject"):
            raise HTTPException(400)
        if decision != "approve" and not reason.strip():
            packet = Packet(label, review[label]["sections"])
            return PAGE.format(body=render_html(packet) + form_html(
                label, "A reason is required to revise or reject."))  # fmt: skip
        fields = {"decision": decision, "failed_gate": failed_gate, "reason": reason, "arm": arm,
                  "arm_note": arm_note}  # fmt: skip
        hidden = "".join(
            f"<input type='hidden' name='{k}' value='{escape(v)}'>" for k, v in fields.items()
        )
        summary = (
            f"<li>Decision: <b>{escape(decision)}</b></li>"
            f"<li>Failed gate: {escape(failed_gate or 'none')}</li>"
            f"<li>Reason: {escape(reason or '-')}</li>"
            f"<li>Arm inferred: {escape(arm or 'could not tell')} {escape(arm_note)}</li>"
        )
        return PAGE.format(body=(
            f"<h2>Confirm your decision for {escape(label)}</h2><ul>{summary}</ul>"
            f"<form method='post' action='/c/{escape(label)}/submit'>{hidden}"
            "<button type='submit'>Submit this decision</button></form>"
            f"<p><a href='/c/{escape(label)}'>Go back and change it</a> "
            "(reopening the page restarts the clock)</p>"
        ))  # fmt: skip

    @app.post("/c/{label}/submit", response_class=HTMLResponse)
    async def submit(label: str, request: Request) -> Any:
        f = await form(request)
        decision, failed_gate, reason = (
            f.get("decision", ""),
            f.get("failed_gate", ""),
            f.get("reason", ""),
        )
        arm, arm_note = f.get("arm", ""), f.get("arm_note", "")
        if decision not in ("approve", "revise", "reject"):
            raise HTTPException(400)
        if label not in review or label not in opened:
            raise HTTPException(400, "open the campaign's page first: the clock starts there")
        seconds = int(time.monotonic() - opened[label])
        client = await api_client()
        token = state["issuer"].token(approver_of(label))
        body = {
            "seconds_spent": min(seconds, 86_400),
            "reason": reason.strip() or None,
            "failed_gate": failed_gate or None,
            "arm_inferred": bool(arm),
            "arm_inference_note": f"{arm}. {arm_note}".strip(". ") if arm else None,
        }
        r = await client.post(
            f"/api/v1/runs/{routing[label]}/{decision}", json=body,
            headers={"Authorization": f"Bearer {token}"},
        )  # fmt: skip
        if r.status_code != 202:
            return PAGE.format(
                body=f"<p class='warn'>Not recorded: {r.status_code} "
                f"{escape(r.text[:300])}</p><a href='/c/{escape(label)}'>back</a>"
            )
        opened.pop(label, None)
        return RedirectResponse("/", status_code=303)

    return app


def serve(name: str, url: str, redis_url: str, port: int) -> None:
    import uvicorn

    app = create_review_app(name, url, redis_url)
    print(f"blind review: http://127.0.0.1:{port}  (database {url.rsplit('/', 1)[1]})")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


# ── dry run ───────────────────────────────────────────────────────────────────────────────────


def dryrun() -> str:
    """A throwaway database with two dummy campaigns parked for a decision: one with a full
    strategy (shaped like Baseline B or Proposed) and one with none (shaped like Baseline A)."""
    from scripts.e2e_prepare_db import main as prepare_database

    url = prepare_database("postgresql://postgres:postgres@127.0.0.1:55432/postgres", DRY_DB)
    # The brief must be a registered request's (the packet builder maps a brief to its request).
    from app.evaluation.test_set import request_inputs

    rid, inp = next(iter(sorted(request_inputs().items())))
    full_strategy = {
        "positioning": "For first-time buyers, a dependable choice that is easy to start with.",
        "personas": [{"summary": "First-time buyers, 22-30, discover through short video, "
                      "objection: will it last", "jobs_to_be_done": ["start quickly"],
                      "objections": ["durability"], "channels": []}],  # fmt: skip
        "market": {"for_copy": ["Show it in daily use."],
                   "whitespace": [{"text": "Nobody shows week-two use.",
                                   "basis_urls": ["https://example.org/review"]}],
                   "competitor_messages": [{"text": "A rival leads on price.",
                                            "quote": "Great value",
                                            "source_url": "https://example.org/rival"}]},
        "necessity": {"depth": "D2", "policy": "proposed"},
    }  # fmt: skip
    empty_strategy = {"positioning": None, "personas": [], "market": None,
                      "necessity": {"depth": "D0", "policy": "baseline_a"}}  # fmt: skip
    with psycopg.connect(url, autocommit=True) as c:
        for n, (arm, strategy) in enumerate((("proposed", full_strategy),
                                             ("baseline_a", empty_strategy)), start=1):  # fmt: skip
            org, approver = uuid4(), uuid4()
            c.execute("insert into organisations (id, name) values (%s, %s)",
                      (org, f"EVAL DRY {arm}"))  # fmt: skip
            brand = c.execute("insert into brands (org_id, name) values (%s, 'Dry brand') "
                              "returning id", (org,)).fetchone()[0]  # type: ignore[index]  # fmt: skip
            product = c.execute(
                "insert into products (org_id, brand_id, name) values (%s, %s, %s) returning id",
                (org, brand, inp.product),
            ).fetchone()[0]  # type: ignore[index]
            # A human claim is entered by a signed-in member (the provenance rule): an owner here.
            owner = uuid4()
            c.execute("insert into auth.users (id) values (%s)", (owner,))
            c.execute("insert into org_members (org_id, user_id, role) values (%s, %s, 'owner')",
                      (org, owner))  # fmt: skip
            with c.transaction():
                c.execute(
                    "select set_config('role', 'authenticated', true), "
                    "set_config('request.jwt.claims', %s, true)",
                    (json.dumps({"sub": str(owner), "role": "authenticated"}),),
                )
                c.execute("insert into product_claims (org_id, product_id, claim, claim_type, "
                          "evidence_url, evidence_note, created_by) values (%s, %s, "
                          "'Two-year warranty', 'verified', 'https://example.org/spec', null, "
                          "'human'), (%s, %s, 'Never breaks', 'restricted', null, "
                          "'cannot be substantiated', 'human')",
                          (org, product, org, product))  # fmt: skip
            c.execute("insert into auth.users (id) values (%s)", (approver,))
            c.execute("insert into org_members (org_id, user_id, role) values (%s, %s, "
                      "'approver')", (org, approver))  # fmt: skip
            run = c.execute(
                "insert into runs (org_id, product_id, arm, request, status) values "
                "(%s, %s, %s, %s, 'awaiting_approval') returning id",
                (org, product, arm, json.dumps({"brief": inp.brief, "arm": arm, "dry": n})),
            ).fetchone()[0]  # type: ignore[index]
            c.execute(
                "insert into campaigns (org_id, run_id, strategy, creative, validation, status) "
                "values (%s, %s, %s, %s, %s, 'awaiting_approval')",
                (org, run, json.dumps(strategy),
                 json.dumps({"copy": {"headline": f"Dry headline {n}", "body": "Dry body copy."}}),
                 json.dumps({"outcome": "pass", "findings": [],
                             "advisory": {"flags": ["MUST NOT BE SHOWN"]}})),
            )  # fmt: skip
    print(f"throwaway {DRY_DB}: 2 dummy campaigns for {rid}")
    return url


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("build", "serve", "dryrun"))
    p.add_argument("--seed", type=int, default=20261201)
    p.add_argument("--database-url", default=EVALUATION_URL)
    p.add_argument("--redis-url", default=None)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--name", default=None)
    a = p.parse_args()
    if a.command == "dryrun":
        url = dryrun()
        build(a.seed, url, name=f"dryrun_{a.seed}")
        print(f"next: uv run python -m scripts.blind_review serve --name dryrun_{a.seed} "
              f"--database-url {url}")  # fmt: skip
        return 0
    if a.command == "build":
        build(a.seed, a.database_url, a.name)
        return 0
    from scripts.evaluation_generate import REDIS_URL

    name = a.name or f"approval_{a.seed}"
    dry = a.database_url.rsplit("/", 1)[1] == DRY_DB
    # The dry run's decisions queue on their own Redis database, never the evaluation worker's.
    serve(name, a.database_url, a.redis_url or (DRY_REDIS if dry else REDIS_URL), a.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
