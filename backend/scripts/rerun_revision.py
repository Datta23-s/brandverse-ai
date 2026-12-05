"""Re-run, once, a revise regeneration that an infrastructure failure aborted (owner, 2026-12-05).

    uv run python -m scripts.rerun_revision <label> [<label> ...] [--go]

THE RULING. On 4 December three revise regenerations of the real approval queue (seed 20261202)
were aborted by the circuit breaker on `provider_unavailable` (3 consecutive Gemini 503s): C01-11,
C01-14, C01-15. No registered rule covered an infrastructure failure inside a revision round. The
owner ruled: re-run each once (decision-log 2.80).

WHAT A RE-RUN IS. The SAME run continues from its own graph checkpoint (`recover_pipeline`), so it
is the same campaign answering the same recorded revise decision: nodes that finished are not run
again, the node the breaker stopped is. A new run would start the campaign from nothing and lose
the approver's request, so it would not be a re-run of the regeneration.

WHAT IS KEPT. Before anything changes, the run's failed state (status, failure, completed_at, the
checkpoint's step) is appended to `evaluation/generation/revision_reruns.jsonl` (committed) and to
an `audit_log` row in the same transaction that returns the run to `awaiting_approval`, the status
a revise leaves a run in while it regenerates. The failed attempt's calls stay in the ledger.

REFUSED unless: the run's status is `failed`; its failure is an infrastructure kind; its latest
decision is `revise`; it has not been re-run before (once, per the ruling); the re-run wait
(`RERUN_WAIT_S`, 15 minutes) has passed since it failed. Without `--go` nothing is written.
No approval row is written here: decisions remain the owner's clicks.
"""

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg

from app.evaluation.generation import RERUN_WAIT_S
from scripts.evaluation_generate import REDIS_URL

ROOT = Path(__file__).resolve().parents[2]
ROUTING = ROOT / "evaluation" / "rating" / "approval_20261202.routing.json"
RECORD = ROOT / "evaluation" / "generation" / "revision_reruns.jsonl"
EVAL_URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
ACTION = "evaluation.revision_rerun"
RULING = "owner 2026-12-05: re-run each once (decision-log 2.80)"


def already_rerun(record: Path = RECORD) -> set[str]:
    if not record.exists():
        return set()
    return {json.loads(line)["run_id"] for line in record.read_text("utf-8").splitlines() if line}


def refusal(state: dict[str, Any], done: set[str], now: datetime) -> str | None:
    """Why this run may not be re-run, or None. Pure, so the rules are tested offline."""
    if state["status"] != "failed":
        return f"status is {state['status']}, not failed"
    failure = state["failure"] or {}
    if not failure.get("infrastructure_failure"):
        return "its failure is not an infrastructure kind"
    if state["last_outcome"] != "revise":
        return f"its latest decision is {state['last_outcome']}, not revise"
    if state["run_id"] in done:
        return "already re-run once"
    waited = (now - state["completed_at"]).total_seconds()
    if waited < RERUN_WAIT_S:
        return f"the re-run wait has not passed ({waited:.0f}s of {RERUN_WAIT_S:.0f}s)"
    return None


def read_state(conn: psycopg.Connection[Any], run_id: str) -> dict[str, Any]:
    row = conn.execute(
        "select r.status::text, r.failure, r.completed_at, r.org_id, "
        "(select a.outcome::text from approvals a join campaigns c on c.id = a.campaign_id "
        " where c.run_id = r.id order by a.decided_at desc limit 1), "
        "(select a.approver_id from approvals a join campaigns c on c.id = a.campaign_id "
        " where c.run_id = r.id order by a.decided_at desc limit 1) "
        "from runs r where r.id = %s",
        (run_id,),
    ).fetchone()
    if row is None:
        raise SystemExit(f"run {run_id} not found")
    return {
        "run_id": run_id,
        "status": row[0],
        "failure": row[1],
        "completed_at": row[2],
        "org_id": row[3],
        "last_outcome": row[4],
        "approver_id": row[5],
    }


async def checkpoint_step(run_id: str) -> dict[str, Any]:
    from app.orchestrator.checkpoint import open_checkpointer

    async with open_checkpointer(EVAL_URL) as saver:
        t = await saver.aget_tuple({"configurable": {"thread_id": run_id, "checkpoint_ns": ""}})
    if t is None:
        raise SystemExit(f"run {run_id} has no checkpoint to continue")
    meta = dict(t.metadata or {})
    return {
        "step": meta.get("step"),
        "source": meta.get("source"),
        "writes": sorted((meta.get("writes") or {}).keys()),
    }


def requeue_refusal(
    state: dict[str, Any], record: list[dict[str, Any]], calls_since: int
) -> str | None:
    """A queued re-run that made NO model call did not happen, so it may be queued again; one
    that made any call is the re-run, and the ruling allows one. 5 December: the first queueing
    failed to deserialize in the worker (ARQ's default serializer; the worker reads JSON); the
    second reached a worker whose in-memory circuit breaker still held those runs open from 4
    December, so each failed at once with `ProviderCircuitOpen` before any call."""
    if not any(e["run_id"] == state["run_id"] for e in record):
        return "not recorded as re-run: use --go"
    if calls_since:
        return f"the re-run made {calls_since} model call(s): it has happened"
    if state["last_outcome"] != "revise":
        return f"its latest decision is {state['last_outcome']}, not revise"
    if state["status"] == "awaiting_approval":
        return None
    failure = state["failure"] or {}
    if state["status"] == "failed" and failure.get("kind") == "circuit_breaker":
        return None
    return f"status is {state['status']} ({failure.get('kind')}); not an unstarted re-run"


def calls_since(conn: psycopg.Connection[Any], run_id: str, record: list[dict[str, Any]]) -> int:
    first = min(e["at"] for e in record if e["run_id"] == run_id)
    row = conn.execute(
        "select count(*) from llm_calls where run_id = %s and created_at >= %s", (run_id, first)
    ).fetchone()
    return int(row[0]) if row else 0


def read_record(record: Path = RECORD) -> list[dict[str, Any]]:
    if not record.exists():
        return []
    return [json.loads(line) for line in record.read_text("utf-8").splitlines() if line]


async def enqueue(run_id: str, tag: str) -> None:
    from arq import create_pool
    from arq.connections import RedisSettings

    from app.core.redis import json_deserializer, json_serializer
    from app.workers.jobs import RECOVER_PIPELINE, recover_job_id

    redis = await create_pool(
        RedisSettings.from_dsn(REDIS_URL),
        job_serializer=json_serializer,  # the worker reads JSON (app/core/redis.py)
        job_deserializer=json_deserializer,
    )
    try:
        job = await redis.enqueue_job(
            RECOVER_PIPELINE, {"run_id": run_id}, _job_id=recover_job_id(run_id, tag)
        )
        if job is None:
            raise SystemExit(f"run {run_id}: a recovery job with this id already exists")
    finally:
        await redis.aclose()


def main() -> int:
    args = sys.argv[1:]
    go = "--go" in args
    requeue = "--requeue" in args
    labels = [a for a in args if a not in ("--go", "--requeue")]
    routing = json.loads(ROUTING.read_text("utf-8"))
    done = already_rerun()
    now = datetime.now(UTC)
    with psycopg.connect(EVAL_URL) as conn:
        for label in labels:
            run_id = routing[label]
            state = read_state(conn, run_id)
            if requeue:
                record = read_record()
                n = calls_since(conn, run_id, record) if record else 0
                why = requeue_refusal(state, record, n)
                if why is not None:
                    print(f"{label}: REFUSED: {why}")
                    return 2
                tag = f"rerun-2.80-{now:%H%M%S}"
                entry = {
                    "label": label,
                    "run_id": run_id,
                    "at": now.isoformat(),
                    "event": "requeue",
                    "ruling": RULING,
                    "calls_since_first_entry": n,
                    "previous": {
                        "status": state["status"],
                        "failure": state["failure"],
                        "completed_at": state["completed_at"],
                    },
                    "job_tag": tag,
                }
                with conn.transaction():
                    if state["status"] == "failed":
                        conn.execute(
                            "update runs set status = 'awaiting_approval', failure = null, "
                            "completed_at = null where id = %s and status = 'failed'",
                            (run_id,),
                        )
                    conn.execute(
                        "insert into audit_log (org_id, actor_type, actor_id, action, "
                        "entity_type, entity_id, details) values (%s, 'service', %s, %s, 'run', "
                        "%s, %s)",
                        (
                            state["org_id"],
                            str(state["approver_id"]),
                            ACTION,
                            run_id,
                            json.dumps(entry, default=str),
                        ),
                    )
                    with RECORD.open("a", encoding="utf-8", newline="\n") as f:
                        f.write(json.dumps(entry, default=str) + "\n")
                asyncio.run(enqueue(run_id, tag), loop_factory=asyncio.SelectorEventLoop)
                print(f"{label}: requeued ({tag}; no call made before)")
                continue
            why = refusal(state, done, now)
            if why is not None:
                print(f"{label}: REFUSED: {why}")
                return 2
            step = asyncio.run(checkpoint_step(run_id), loop_factory=asyncio.SelectorEventLoop)
            print(
                f"{label}: eligible; failure {state['failure'].get('kind')} / "
                f"{state['failure'].get('infrastructure_failure')} at {state['completed_at']}; "
                f"checkpoint {step}"
            )
            if not go:
                continue
            entry = {
                "label": label,
                "run_id": run_id,
                "at": now.isoformat(),
                "ruling": RULING,
                "previous": {
                    "status": state["status"],
                    "failure": state["failure"],
                    "completed_at": state["completed_at"].isoformat(),
                },
                "checkpoint": step,
            }
            with conn.transaction():
                cur = conn.execute(
                    "update runs set status = 'awaiting_approval', failure = null, "
                    "completed_at = null where id = %s and status = 'failed'",
                    (run_id,),
                )
                if cur.rowcount != 1:
                    raise SystemExit(f"{label}: the run changed under us; nothing done")
                conn.execute(
                    "insert into audit_log (org_id, actor_type, actor_id, action, entity_type, "
                    "entity_id, details) values (%s, 'service', %s, %s, 'run', %s, %s)",
                    (
                        state["org_id"],
                        str(state["approver_id"]),
                        ACTION,
                        run_id,
                        json.dumps(entry, default=str),
                    ),
                )
                RECORD.parent.mkdir(parents=True, exist_ok=True)
                with RECORD.open("a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(entry, default=str) + "\n")
            asyncio.run(enqueue(run_id, "rerun-2.80"), loop_factory=asyncio.SelectorEventLoop)
            print(f"{label}: re-run queued (recover_pipeline)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
