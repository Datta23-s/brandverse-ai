"""The once-only re-run of an infrastructure-aborted revise regeneration (decision-log 2.80)."""

from datetime import UTC, datetime, timedelta

from scripts.rerun_revision import already_rerun, refusal

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
OK = {
    "run_id": "r1",
    "status": "failed",
    "failure": {"kind": "circuit_breaker", "infrastructure_failure": "provider_unavailable"},
    "completed_at": NOW - timedelta(hours=1),
    "last_outcome": "revise",
}


def test_an_infrastructure_aborted_revise_is_eligible() -> None:
    assert refusal(OK, set(), NOW) is None


def test_each_rule_refuses() -> None:
    assert refusal({**OK, "status": "awaiting_approval"}, set(), NOW)
    assert refusal({**OK, "failure": {"kind": "step_error"}}, set(), NOW)
    assert refusal({**OK, "failure": None}, set(), NOW)
    assert refusal({**OK, "last_outcome": "reject"}, set(), NOW)
    assert refusal(OK, {"r1"}, NOW)  # once only
    assert refusal({**OK, "completed_at": NOW - timedelta(minutes=5)}, set(), NOW)


def test_a_requeue_is_once_and_only_for_a_recorded_waiting_run() -> None:
    from scripts.rerun_revision import requeue_refusal

    waiting = {**OK, "status": "awaiting_approval"}
    tripped = {**OK, "failure": {"kind": "circuit_breaker"}}
    rec = [{"run_id": "r1"}]
    assert requeue_refusal(waiting, rec, 0) is None
    assert requeue_refusal(tripped, rec, 0) is None  # failed again before any call
    assert requeue_refusal(waiting, [], 0) is not None  # never re-run: use --go
    assert requeue_refusal(waiting, rec, 1) is not None  # a call was made: the re-run happened
    assert requeue_refusal(tripped, rec, 2) is not None
    assert requeue_refusal({**waiting, "status": "completed"}, rec, 0) is not None
    assert requeue_refusal({**OK, "failure": {"kind": "step_error"}}, rec, 0) is not None
    assert requeue_refusal({**waiting, "last_outcome": "approve"}, rec, 0) is not None


def test_the_record_makes_it_once(tmp_path) -> None:  # type: ignore[no-untyped-def]
    record = tmp_path / "reruns.jsonl"
    assert already_rerun(record) == set()
    record.write_text('{"run_id": "r1"}\n', encoding="utf-8")
    assert already_rerun(record) == {"r1"}
