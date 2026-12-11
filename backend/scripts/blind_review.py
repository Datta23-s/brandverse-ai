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

from app.evaluation.review_packet import Packet, build_packet, layout_of, render_html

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


def build(seed: int, url: str, name: str | None = None, layout: str = "v1") -> str:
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
                layout=layout,  # v1 for round 1; v2 (Amendment 7d's strategy section) after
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


CANT_TELL = "I could not tell"  # chosen deliberately, never a default (owner, dry-run review)


NO_ROUNDS = "No revision rounds remain for this campaign: approve or reject (rubric section 4)."
REVISED_LINE = "This is a revised draft."


def check_choice(
    f: dict[str, str], *, rounds_left: bool = True
) -> tuple[str | None, dict[str, str]]:
    """The approver's choice, checked (owner's dry-run review, 2026-12-01). Returns (why it is
    refused, or None; the choice). Used by the confirm page AND the submit, so posting straight
    to submit cannot skip a rule. With no revision round left, a revise is refused here instead
    of failing at the API with a 409 (1 December, C01-04; rubric section 4: reject)."""
    c = {k: f.get(k, "").strip() for k in ("decision", "failed_gate", "reason", "arm", "arm_note")}
    if c["decision"] not in ("approve", "revise", "reject"):
        return "Choose approve, revise or reject.", c
    if c["decision"] == "revise" and not rounds_left:
        return NO_ROUNDS, c
    if c["decision"] != "approve" and not c["reason"]:
        return "A reason is required to revise or reject.", c
    if c["decision"] != "approve" and c["failed_gate"] not in GATES:
        return "Revise or reject needs the failed gate (a rubric id, not 'none').", c
    if c["decision"] == "approve":
        c["failed_gate"] = ""  # an approval rests on no failed gate
    if c["arm"] not in (CANT_TELL, *ARMS):
        return f"Choose the arm you inferred, or '{CANT_TELL}'.", c
    return None, c


def form_html(label: str, error: str = "", *, rounds_left: bool = True) -> str:
    gate_opts = "".join(f"<option>{g}</option>" for g in GATES)
    arm_opts = "".join(f"<option>{a}</option>" for a in (CANT_TELL, *ARMS))
    revise = (
        '<label><input type="radio" name="decision" value="revise"> Request a revision</label>'
        if rounds_left
        else f"<p class='none'>{escape(NO_ROUNDS)}</p>"
    )
    return f"""
<form method="post" action="/c/{escape(label)}/confirm">
<fieldset><legend>Decision</legend>
<label><input type="radio" name="decision" value="approve" required> Approve</label>
{revise}
<label><input type="radio" name="decision" value="reject"> Reject</label></fieldset>
<fieldset><legend>Failed gate (required to revise or reject)</legend>
<select name="failed_gate"><option value="">none (approve only)</option>{gate_opts}</select>
</fieldset>
<fieldset><legend>Reason (required to revise or reject)</legend>
<textarea name="reason" rows="3" cols="80"></textarea></fieldset>
<fieldset><legend>Arm inferred (required)</legend>
<select name="arm" required><option value="" selected>— choose —</option>{arm_opts}</select>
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
    # The local audit trail (owner, ruling B): every page open and every submitted decision, in
    # append-only files committed after each sitting. Decisions are signed in the database with the
    # harness's stand-in approver ids; these files say what the human did, label by label.
    opens_log = OUT_DIR / f"{name}.opens.jsonl"
    decisions_log = OUT_DIR / f"{name}.decisions.jsonl"

    def _append(path: Path, row: dict[str, Any]) -> None:
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row) + "\n")

    def open_count(label: str) -> int:
        if not opens_log.exists():
            return 0
        rows = (json.loads(x) for x in opens_log.read_text(encoding="utf-8").splitlines() if x)
        return sum(1 for r in rows if r["label"] == label)

    def utc_now() -> str:
        from datetime import UTC, datetime

        return datetime.now(UTC).isoformat(timespec="seconds")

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

    from app.core.config import get_settings as _settings

    max_rounds = _settings().max_revision_rounds

    async def live(label: str) -> tuple[Packet, bool, bool]:
        """The packet as the campaign stands NOW (1 December: a revised campaign must show its new
        draft, not the one the queue was built from), whether a revision round is left, and
        whether this draft answers the approver's own earlier revise. The brief, label, sitting
        and order stay as drawn (`review`)."""
        run = routing[label]
        with psycopg.connect(url, autocommit=True) as c:
            row = c.execute(
                "select r.org_id, r.product_id, r.declared_gaps, c.creative, c.strategy, "
                "c.validation, c.revision_round, exists (select 1 from approvals a where "
                "a.campaign_id = c.id and a.outcome = 'revise') from campaigns c join runs r "
                "on r.id = c.run_id where r.id = %s",
                (run,),
            ).fetchone()
            if row is None:
                raise HTTPException(404)
            org, product, gaps, creative, strategy, validation, round_, revised = row
            claims = c.execute(
                "select claim_type, claim from product_claims where org_id = %s and "
                "product_id = %s and retired_at is null order by claim_type, created_at",
                (org, product),
            ).fetchall()
        personas = (await personas_for(url, [run])).get(run) or [
            p for p in (strategy or {}).get("personas") or [] if isinstance(p, dict)
        ]
        brief = dict(line.split(": ", 1) for line in review[label]["sections"]["brief"])
        packet = build_packet(
            label, product=brief["Product"], audience=brief["Audience"],
            objective=brief["Objective"], creative=creative, strategy=strategy,
            validation=validation, personas=personas,
            claims=[(str(k), str(t)) for k, t in claims], gaps=gaps,
            layout=layout_of(review[label]["sections"]),  # the queue's own layout
        )  # fmt: skip
        return packet, round_ < max_rounds, bool(revised)

    def page(packet: Packet, revised: bool, label: str, rounds_left: bool, error: str = "") -> str:
        head = f"<p class='none'><b>{escape(REVISED_LINE)}</b></p>" if revised else ""
        return PAGE.format(
            body="<a href='/'>all campaigns</a>" + head + render_html(packet)
            + form_html(label, error, rounds_left=rounds_left)
        )  # fmt: skip

    def approver_of(label: str) -> UUID:
        with psycopg.connect(url, autocommit=True) as c:
            row = c.execute(
                "select m.user_id from org_members m join runs r on r.org_id = m.org_id "
                "where r.id = %s and m.role = 'approver' and m.revoked_at is null "
                "order by m.granted_at, m.user_id limit 1",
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
            n = open_count(label)
            note = f" (opened {n} times)" if n > 1 else ""
            rows.append(f"<li><a href='/c/{escape(label)}'>{escape(label)}</a> "
                        f"{'— decided' if done else ''}{note}</li>")  # fmt: skip
        return PAGE.format(body="<h1>Blind review</h1><ul>" + "".join(rows) + "</ul>")

    @app.get("/c/{label}", response_class=HTMLResponse)
    async def show(label: str) -> str:
        if label not in review:
            raise HTTPException(404)
        if decided(label):
            return PAGE.format(
                body=f"<p>{escape(label)} is already decided.</p><a href='/'>back</a>"
            )
        packet, rounds_left, revised = await live(label)
        opened[label] = time.monotonic()  # the clock starts when the page opens
        _append(opens_log, {"label": label, "at": utc_now()})  # every open is counted
        return page(packet, revised, label, rounds_left)

    @app.post("/c/{label}/confirm", response_class=HTMLResponse)
    async def confirm(label: str, request: Request) -> str:
        if label not in review:
            raise HTTPException(404)
        packet, rounds_left, revised = await live(label)
        why, c = check_choice(await form(request), rounds_left=rounds_left)
        if why is not None:
            return page(packet, revised, label, rounds_left, why)
        hidden = "".join(
            f"<input type='hidden' name='{k}' value='{escape(v)}'>" for k, v in c.items()
        )
        summary = (
            f"<li>Decision: <b>{escape(c['decision'])}</b></li>"
            f"<li>Failed gate: {escape(c['failed_gate'] or 'none')}</li>"
            f"<li>Reason: {escape(c['reason'] or '-')}</li>"
            f"<li>Arm inferred: {escape(c['arm'])} {escape(c['arm_note'])}</li>"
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
        if label not in review or label not in opened:
            raise HTTPException(400, "open the campaign's page first: the clock starts there")
        _, rounds_left, _ = await live(label)
        why, c = check_choice(await form(request), rounds_left=rounds_left)
        if why is not None:  # the same rules as the confirm page: no way around them
            raise HTTPException(400, why)
        seconds = min(int(time.monotonic() - opened[label]), 86_400)
        client = await api_client()
        token = state["issuer"].token(approver_of(label))
        inferred = c["arm"] != CANT_TELL
        body = {
            "seconds_spent": seconds,
            "reason": c["reason"] or None,
            "failed_gate": c["failed_gate"] or None,
            "arm_inferred": inferred,
            "arm_inference_note": f"{c['arm']}. {c['arm_note']}".strip(". ") if inferred else None,
        }
        r = await client.post(
            f"/api/v1/runs/{routing[label]}/{c['decision']}", json=body,
            headers={"Authorization": f"Bearer {token}"},
        )  # fmt: skip
        if r.status_code != 202:
            return PAGE.format(
                body=f"<p class='warn'>Not recorded: {r.status_code} "
                f"{escape(r.text[:300])}</p><a href='/c/{escape(label)}'>back</a>"
            )
        _append(decisions_log, {
            "label": label, "at": utc_now(), "decision": c["decision"],
            "failed_gate": c["failed_gate"] or None, "seconds": seconds,
            "open_count": open_count(label), "recorded": r.json().get("recorded"),
        })  # fmt: skip
        opened.pop(label, None)
        return RedirectResponse("/", status_code=303)

    return app


def start_worker(url: str) -> Any:
    """The evaluation worker, as the driver starts it (`scripts/evaluation_generate.worker_env`):
    an approval queues a continuation job that writes the campaign's memory, which round 2 reads,
    so the worker runs while the sittings run. Its log is kept in C:/BrandverseData/logs."""
    import subprocess
    from datetime import UTC, datetime

    from scripts.evaluation_generate import worker_env

    log = Path("C:/BrandverseData/logs") / f"review_worker_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.log"
    proc = subprocess.Popen(  # noqa: S603 - fixed command
        [sys.executable, "-m", "app.workers"], env=worker_env(url),
        stdout=log.open("w", encoding="utf-8"), stderr=subprocess.STDOUT,
    )  # fmt: skip
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"the worker exited before it was ready; log: {log}")
        if "pipeline ready" in log.read_text(encoding="utf-8", errors="replace"):
            print(f"worker ready (log {log})")
            return proc
        time.sleep(2)
    proc.terminate()
    raise SystemExit(f"the worker did not become ready in 600 s; log: {log}")


def run_server(app: Any, port: int) -> None:
    """Serve on a SELECTOR event loop. `uvicorn.run` picks a Proactor loop on Windows, and the
    in-process API's database pool refuses it (psycopg async; Architecture.md section 11): the
    first submit of the 1 December sitting failed there with a 500 and wrote nothing (decision-log
    2.78). `loop="none"` stops uvicorn from choosing; asyncio.run chooses the Selector loop."""
    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", loop="none")
    asyncio.run(uvicorn.Server(config).serve(), loop_factory=asyncio.SelectorEventLoop)


def serve(name: str, url: str, redis_url: str, port: int, *, worker: bool = False) -> None:
    app = create_review_app(name, url, redis_url)
    proc = start_worker(url) if worker else None
    print(f"blind review: http://127.0.0.1:{port}  (database {url.rsplit('/', 1)[1]})")
    try:
        run_server(app, port)
    finally:
        if proc is not None:
            proc.terminate()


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
    empty_strategy: dict[str, Any] = {"positioning": None, "personas": [], "market": None,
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
    p.add_argument("--worker", action="store_true", help="start the evaluation worker (live)")
    p.add_argument("--layout", choices=("v1", "v2"), default="v1", help="packet layout (7d: v2)")
    a = p.parse_args()
    if a.command == "dryrun":
        url = dryrun()
        build(a.seed, url, name=f"dryrun_{a.seed}")
        print(f"next: uv run python -m scripts.blind_review serve --name dryrun_{a.seed} "
              f"--database-url {url}")  # fmt: skip
        return 0
    if a.command == "build":
        build(a.seed, a.database_url, a.name, layout=a.layout)
        return 0
    from scripts.evaluation_generate import REDIS_URL

    name = a.name or f"approval_{a.seed}"
    dry = a.database_url.rsplit("/", 1)[1] == DRY_DB
    # The dry run's decisions queue on their own Redis database, never the evaluation worker's.
    if a.worker and dry:
        raise SystemExit("REFUSED: the dry run never starts the evaluation worker")
    serve(name, a.database_url, a.redis_url or (DRY_REDIS if dry else REDIS_URL), a.port,
          worker=a.worker)  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
