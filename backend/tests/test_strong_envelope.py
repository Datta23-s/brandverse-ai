"""Amendment 7 item 7: the 54-call strong-tier envelope, enforced, including the strong calls the
evaluation made OUTSIDE its database (owner, 2026-11-29; corrections.jsonl seq 5)."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.evaluation.strong_tier import (
    CORRECTIONS_PATH,
    OUT_OF_DB_KIND,
    REPO_ROOT,
    STRONG_ENVELOPE_CALLS,
    envelope_refusal,
    envelope_status,
    out_of_db_strong_calls,
    strong_guard,
)


def _record(path: Path, rows: list[dict[str, str]]) -> None:
    path.write_text(json.dumps({"calls": [{"call": "x", "ledger": rows}]}), encoding="utf-8")


def _corrections(path: Path, *entries: dict[str, object]) -> None:
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


STRONG_OK = {
    "tier": "strong",
    "outcome": "invalid_output",
    "created_at": "2026-11-29 16:28:00+00:00",
}
STRONG_REFUSED = {"tier": "strong", "outcome": "refused", "created_at": "2026-11-29 16:30:00+00:00"}
STANDARD = {"tier": "standard", "outcome": "ok", "created_at": "2026-11-29 16:30:05+00:00"}


def test_the_envelope_is_54() -> None:
    assert STRONG_ENVELOPE_CALLS == 54


@pytest.mark.parametrize(
    ("spent", "worst", "refused"),
    [(48, 6, False), (49, 6, True), (53, 1, False), (54, 1, True), (12, 6, False)],
)
def test_a_run_starts_only_if_its_worst_case_fits(spent: int, worst: int, refused: bool) -> None:
    why = envelope_refusal(spent=spent, envelope=54, worst_case=worst)
    assert (why is not None) is refused
    if why:
        assert "ESCALATED to the owner" in why


def test_the_envelope_refuses_before_the_daily_quota_is_read() -> None:
    read: list[str] = []

    async def today() -> int:
        read.append("today")
        return 0

    async def spent() -> int:
        return 50

    guard = strong_guard(
        touches_strong=lambda rid: True,
        made_today=today,
        rpd=20,
        worst_case=6,
        spent_in_evaluation=spent,
    )
    why = asyncio.run(guard("R19"))
    assert why is not None and "ENVELOPE" in why and read == []


def test_out_of_db_calls_are_read_from_the_record_strong_and_not_refused(tmp_path: Path) -> None:
    _record(tmp_path / "rec.json", [STRONG_OK, STRONG_REFUSED, STANDARD])
    _corrections(
        tmp_path / "c.jsonl",
        {"seq": 1, "kind": "other"},
        {"seq": 2, "kind": OUT_OF_DB_KIND, "record": "rec.json", "strong_calls": 1},
    )
    calls = out_of_db_strong_calls(tmp_path / "c.jsonl", tmp_path)
    assert calls == [datetime(2026, 11, 29, 16, 28, tzinfo=UTC)]


def test_an_entry_that_disagrees_with_its_record_is_an_error(tmp_path: Path) -> None:
    _record(tmp_path / "rec.json", [STRONG_OK])
    _corrections(
        tmp_path / "c.jsonl",
        {"seq": 1, "kind": OUT_OF_DB_KIND, "record": "rec.json", "strong_calls": 0},
    )
    with pytest.raises(ValueError, match="holds 1"):
        out_of_db_strong_calls(tmp_path / "c.jsonl", tmp_path)


def test_an_entry_without_its_record_is_an_error(tmp_path: Path) -> None:
    _corrections(
        tmp_path / "c.jsonl",
        {"seq": 1, "kind": OUT_OF_DB_KIND, "record": "gone.json", "strong_calls": 1},
    )
    with pytest.raises(ValueError, match="missing"):
        out_of_db_strong_calls(tmp_path / "c.jsonl", tmp_path)


def test_the_real_log_holds_the_first_smoke_tests_one_strong_call() -> None:
    """seq 5: the Amendment 7 smoke test of 29 November, 1 strong call, logged in a throwaway. With
    the 11 in brandverse_evaluation, the guard counts 12 and reports 42 remaining."""
    calls = out_of_db_strong_calls(CORRECTIONS_PATH, REPO_ROOT)
    assert calls[0] == datetime(2026, 11, 29, 16, 30, 24, 152558, tzinfo=UTC)
    assert envelope_status(spent_in_db=11, out_of_db=1).endswith("42 remaining")
