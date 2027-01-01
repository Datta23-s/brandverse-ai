"""Runs: the fake-run trigger and the SSE run-progress stream (Architecture.md §10).

`GET /api/v1/runs/{id}/stream` is the endpoint the real pipeline will stream through from Phase 6;
only `POST /api/v1/runs/fake` is specific to Phase 1.

Both require a signed-in caller (a verified Supabase access token). A run belongs to the
organisation recorded in its first event (`run.queued.org_id`, written by this API). Streaming it
needs membership of that organisation, decided by migration 0003's app.member_org_ids() under the
caller's identity; starting one needs owner or editor (app.has_role), as `runs_insert` requires.
A caller who is not a member gets the same 404 as for a run that does not exist: a run's
existence is not disclosed across organisations.

From Phase 3 a run is admitted first (app/core/admission.py): a product with no active verified
claim, a brand whose sector the registry does not cover, or a brief asking for a restricted claim
is refused with 409, and the refusal is appended to audit_log. Nothing is queued.
"""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.api.deps import IdentityDep, ResourcesDep, require_db
from app.core.admission import decide_admission, load_admission, record_block, summarise
from app.core.budgeted_run import fail_run, link_supersession
from app.core.db import as_user
from app.core.logging import bind_run_id
from app.core.run_events import STREAM_START, at_or_before, parse_entry_id
from app.core.tenancy import has_role, is_member
from app.errors import JobNotEnqueued
from app.models.campaigns import PipelineRunJob
from app.models.runs import (
    BlockReasonOut,
    FakeRunJob,
    FakeRunRequest,
    RunAccepted,
    RunBlocked,
    RunFailed,
    RunQueued,
    RunRequest,
)
from app.workers.jobs import RUN_FAKE_PIPELINE, RUN_PIPELINE, fake_run_job_id, pipeline_run_job_id

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/runs", tags=["runs"])
# Mounted only when `fake_runs_enabled` (never in production: Settings refuses it).
fake_router = APIRouter(prefix="/api/v1/runs", tags=["runs"])

# Browser reconnect delay after a dropped connection (milliseconds), sent with the first event.
_RETRY_MS = 2000

RUN_NOT_FOUND = "no such run, or its events have expired"
ORG_NOT_FOUND = "no such organisation"


def stream_path(run_id: UUID) -> str:
    return f"/api/v1/runs/{run_id}/stream"


async def _admit(
    resources: ResourcesDep,
    identity: IdentityDep,
    *,
    org_id: UUID,
    product_id: UUID,
    brief: str | None,
    mode: str,
) -> None:
    """Membership, role and run admission (steps 2 and 3, `app/core/admission.py`). Returns when
    the run may be queued; raises 404, 403 or 409 (every reason, audit-logged) otherwise."""
    pool = require_db(resources)
    async with as_user(pool, identity) as conn:
        if not await is_member(conn, org_id):
            raise HTTPException(status.HTTP_404_NOT_FOUND, ORG_NOT_FOUND)
        if not await has_role(conn, org_id, ["owner", "editor"]):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "starting a run needs owner or editor")
        inputs = await load_admission(conn, org_id, product_id)
    if inputs is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such product")
    decision = decide_admission(inputs, brief, datetime.now(UTC).date())
    if not decision.blocked:
        return
    log.warning(
        "run blocked at admission",
        extra={
            "org": str(org_id),
            "product": str(product_id),
            "user": str(identity.user_id),
            "reasons": [r.code for r in decision.reasons],
        },
    )
    try:
        await record_block(
            pool,
            org_id=org_id,
            product_id=product_id,
            user_id=identity.user_id,
            mode=mode,
            decision=decision,
        )
    except Exception:
        # The run stays blocked; a lost audit row is an error to see, never a reason to admit.
        log.exception("run block could not be written to audit_log")
    body = RunBlocked(
        message=summarise(decision.reasons),
        reasons=[
            BlockReasonOut(code=r.code, message=r.message, refs=list(r.refs))
            for r in decision.reasons
        ],
    )
    raise HTTPException(status.HTTP_409_CONFLICT, body.model_dump(mode="json"))


@fake_router.post(
    "/fake",
    status_code=status.HTTP_202_ACCEPTED,
    responses={status.HTTP_409_CONFLICT: {"model": RunBlocked, "description": "Run blocked"}},
)
async def start_fake_run(
    resources: ResourcesDep, identity: IdentityDep, request: FakeRunRequest
) -> RunAccepted:
    """Start a fake 15-step run: no LLM call, no pipeline. Returns at once; progress is streamed.

    Admitted first, like a real run: a refusal is 409 with every reason, and is audit-logged."""
    await _admit(
        resources,
        identity,
        org_id=request.org_id,
        product_id=request.product_id,
        brief=request.brief,
        mode="fake",
    )
    run_id = uuid4()
    job = FakeRunJob(run_id=run_id, request=request)
    with bind_run_id(str(run_id)):
        # Written before enqueueing, so the stream exists (and can be subscribed to) immediately.
        await resources.events.append(RunQueued(run_id=run_id, mode="fake", org_id=request.org_id))
        try:
            job_id = fake_run_job_id(run_id)
            queued = await resources.redis.enqueue_job(
                RUN_FAKE_PIPELINE, job.model_dump(mode="json"), _job_id=job_id
            )
            if queued is None:
                raise JobNotEnqueued(f"job {job_id} already exists")
        except Exception as e:
            log.exception("fake run could not be enqueued")
            await resources.events.append(
                RunFailed(run_id=run_id, error=f"not enqueued: {type(e).__name__}")
            )
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "run queue unavailable") from e
        log.info(
            "fake run queued",
            extra={"request": job.request.model_dump(mode="json"), "user": str(identity.user_id)},
        )
    return RunAccepted(run_id=run_id, stream_url=stream_path(run_id))


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses={status.HTTP_409_CONFLICT: {"model": RunBlocked, "description": "Run blocked"}},
)
async def start_run(
    resources: ResourcesDep, identity: IdentityDep, request: RunRequest
) -> RunAccepted:
    """Start a real run (`Architecture.md` section 10). Admitted first; the run row is inserted as
    the caller (row-level security and the 0016 trigger decide), then the job is queued. Carries the
    audience, which the fake run's contract does not."""
    await _admit(
        resources,
        identity,
        org_id=request.org_id,
        product_id=request.product_id,
        brief=request.brief,
        mode="pipeline",
    )
    pool = require_db(resources)
    run_id = uuid4()
    async with as_user(pool, identity) as conn:
        await conn.execute(
            "insert into public.runs (id, org_id, product_id, arm, request, proposed_blocked) "
            "values (%s, %s, %s, %s, %s, %s)",
            (run_id, request.org_id, request.product_id, request.arm, request.model_dump_json(), request.proposed_blocked),
        )
    # A re-run after an infrastructure failure links to the run it replaced, here, at run time.
    replaced = await link_supersession(pool, run_id)
    if replaced is not None:
        log.info("run re-runs an infrastructure-failed run", extra={"replaces": str(replaced)})
    job = PipelineRunJob(run_id=run_id, request=request, by=identity.user_id)
    with bind_run_id(str(run_id)):
        await resources.events.append(
            RunQueued(run_id=run_id, mode="pipeline", org_id=request.org_id)
        )
        try:
            job_id = pipeline_run_job_id(run_id)
            queued = await resources.redis.enqueue_job(
                RUN_PIPELINE, job.model_dump(mode="json"), _job_id=job_id
            )
            if queued is None:
                raise JobNotEnqueued(f"job {job_id} already exists")
        except Exception as e:
            log.exception("run could not be enqueued")
            # The row can never be deleted (0010): end it, so it is counted as failed, not queued.
            await fail_run(pool, run_id, None)
            await resources.events.append(
                RunFailed(run_id=run_id, error=f"not enqueued: {type(e).__name__}")
            )
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "run queue unavailable") from e
        log.info("run queued", extra={"user": str(identity.user_id)})
    return RunAccepted(run_id=run_id, stream_url=stream_path(run_id))


@dataclass(frozen=True, slots=True)
class StreamCursor:
    run_id: UUID
    after: str


async def stream_cursor(
    run_id: UUID,
    resources: ResourcesDep,
    identity: IdentityDep,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamCursor:
    """Authorise the caller for this run, then resolve where a (re)connecting client resumes.

    Runs before the response starts, so 401, 404 and 204 are real status codes, not stream
    content. The org check comes before the resume logic: a 204 would confirm that a run exists
    and has finished.
    """
    first = await resources.events.first(run_id)
    last = await resources.events.last(run_id)
    if first is None or last is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, RUN_NOT_FOUND)
    if not isinstance(first.event, RunQueued):
        # The owning org is unknowable (first event missing or trimmed): fail closed.
        log.warning("run stream has no run.queued first event", extra={"run": str(run_id)})
        raise HTTPException(status.HTTP_404_NOT_FOUND, RUN_NOT_FOUND)
    async with as_user(require_db(resources), identity) as conn:
        allowed = await is_member(conn, first.event.org_id)
    if not allowed:
        log.warning(
            "run stream refused: caller is not a member of the run's organisation",
            extra={"run": str(run_id), "user": str(identity.user_id)},
        )
        raise HTTPException(status.HTTP_404_NOT_FOUND, RUN_NOT_FOUND)

    # A malformed Last-Event-ID is not trusted as a position: replay from the start.
    after = STREAM_START
    if last_event_id is not None and parse_entry_id(last_event_id) is not None:
        after = last_event_id
    if last.is_terminal and at_or_before(last.entry_id, after):
        # The client already has the final event. 204 tells the client to stop reconnecting.
        raise HTTPException(status.HTTP_204_NO_CONTENT)
    return StreamCursor(run_id=run_id, after=after)


@router.get(
    "/{run_id}/stream",
    response_class=EventSourceResponse,
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "Run already finished at Last-Event-ID"},
        status.HTTP_401_UNAUTHORIZED: {"description": "No valid access token"},
        status.HTTP_404_NOT_FOUND: {
            "description": "Unknown run, expired events, or not the caller's organisation"
        },
    },
)
async def stream_run(
    resources: ResourcesDep, cursor: Annotated[StreamCursor, Depends(stream_cursor)]
) -> AsyncIterator[ServerSentEvent]:
    """Server-sent events, one per run event, ending after `run.completed` or `run.failed`.

    Each SSE message has `event:` = the event type (`run.queued`, `run.started`, `step`,
    `run.completed`, `run.failed`), `id:` = its stream entry ID (send it back as `Last-Event-ID`
    to resume), and `data:` = the event as JSON. Step events carry `step`, `name` and `status`.
    Authorisation is checked when the stream opens; an open stream runs to the run's end.
    """
    first = True
    async for stored in resources.events.follow(cursor.run_id, after=cursor.after):
        yield ServerSentEvent(
            event=stored.event.type,
            id=stored.entry_id,
            data=stored.event,
            retry=_RETRY_MS if first else None,
        )
        first = False
