"""The driver waits before a re-run (owner's operational rule, 2026-11-30, decision-log 2.70).

After an infrastructure invalidation the item's re-run starts no sooner than 15 minutes after the
invalidated attempt ENDED (read from the checkpoint, so a restarted driver keeps it), and no
sooner than an allowance's `not_before` (R04 Baseline A: 30 minutes after the last 503). Timing
only: nothing the re-run does changes. A first attempt never waits.
"""

import inspect
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.evaluation import generation
from app.evaluation.generation import Checkpoint, ItemState, generate, rerun_wait
from tests.generation_fakes import FileRunner, round_one_items

pytestmark = pytest.mark.anyio
T0 = datetime(2026, 11, 30, 13, 2, 32, tzinfo=UTC)


def test_the_registered_wait_is_15_minutes() -> None:
    # The suite zeroes the constant (tests/conftest.py); the source is what the driver runs.
    assert "RERUN_WAIT_S = 900.0" in inspect.getsource(generation)


def state(*ends: datetime, not_before: datetime | None = None) -> ItemState:
    st = ItemState(not_before=not_before.isoformat() if not_before else None)
    for n, end in enumerate(ends, start=1):
        st.attempts.append(
            generation.Attempted(n, outcome="invalidated", infrastructure_failure="x",
                                 ended_at=end.isoformat())
        )  # fmt: skip
    return st


def test_the_wait_counts_from_the_last_invalidated_end() -> None:
    st = state(T0 - timedelta(minutes=2), T0)
    assert rerun_wait(st, 900, T0 + timedelta(seconds=60)) == 840
    assert rerun_wait(st, 900, T0 + timedelta(minutes=20)) == 0


def test_an_allowance_not_before_wins_when_it_is_later() -> None:
    st = state(T0, not_before=T0 + timedelta(minutes=30))
    assert rerun_wait(st, 900, T0) == 1800
    early = state(T0, not_before=T0 + timedelta(minutes=5))
    assert rerun_wait(early, 900, T0) == 900


def test_nothing_to_wait_for_without_an_invalidation_or_allowance() -> None:
    assert rerun_wait(ItemState(), 900, T0) == 0


async def test_generate_waits_before_a_rerun_and_never_before_a_first_attempt(
    tmp_path: Path,
) -> None:
    items = round_one_items()[:2]
    runner = FileRunner(
        tmp_path / "db.json",
        outcomes={items[0].key: [("invalidated", "provider_unavailable"), ("parked", None)]},
    )
    slept: list[float] = []

    async def sleep(s: float) -> None:
        slept.append(s)

    report = await generate(
        items, runner, Checkpoint(tmp_path / "cp.jsonl"), "round:1",
        rerun_wait_s=900, sleep=sleep,
    )  # fmt: skip
    assert report.reruns == [items[0].key]
    assert len(slept) == 1 and 898 <= slept[0] <= 900  # once: before the re-run only


async def test_a_restarted_driver_honours_an_allowance_not_before(tmp_path: Path) -> None:
    item = round_one_items()[0]
    end = datetime.now(UTC).isoformat(timespec="seconds")
    not_before = (datetime.now(UTC) + timedelta(minutes=30)).isoformat(timespec="seconds")
    events = []
    for n in (1, 2, 3):
        events += [
            {"at": end, "event": "intent", "item": item.key, "attempt": n},
            {"at": end, "event": "start", "item": item.key, "attempt": n, "run_id": f"r{n}"},
            {"at": end, "event": "end", "item": item.key, "attempt": n, "run_id": f"r{n}",
             "outcome": "invalidated", "infrastructure_failure": "provider_unavailable"},
        ]  # fmt: skip
    events.append(
        {"at": end, "event": "allowance", "item": item.key, "extra_attempts": 1,
         "ruling": "decision-log 2.70", "not_before": not_before}
    )  # fmt: skip
    cp = tmp_path / "cp.jsonl"
    cp.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    slept: list[float] = []

    async def sleep(s: float) -> None:
        slept.append(s)

    await generate([item], FileRunner(tmp_path / "db.json"), Checkpoint(cp), "round:1",
                   rerun_wait_s=900, sleep=sleep)  # fmt: skip
    assert len(slept) == 1 and 1790 <= slept[0] <= 1800  # the allowance's 30 minutes, not 15
    assert Checkpoint(cp).state()[item.key].done


def test_an_unreadable_not_before_is_refused(tmp_path: Path) -> None:
    cp = tmp_path / "cp.jsonl"
    cp.write_text(
        json.dumps({"at": "t", "event": "allowance", "item": "R04:baseline_a",
                    "extra_attempts": 1, "ruling": "r", "not_before": "half past one"}) + "\n",
        encoding="utf-8",
    )  # fmt: skip
    with pytest.raises(ValueError):
        Checkpoint(cp).state()
