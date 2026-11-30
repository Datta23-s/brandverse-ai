"""Owner rulings in the driver's checkpoint (Amendment 7, corrections.jsonl seq 4).

Two events, and only these, let an owner's ruling change what the driver does with an item:
`allowance` (attempts beyond the re-run cap, for one item) and `reclassify` (a result turned into
an invalidation, with a kind only a ruling may set). Each must name its ruling.
"""

import json
from pathlib import Path

import pytest

from app.evaluation.generation import Checkpoint
from app.evaluation.reruns import next_action

RULING = "Amendment 7 (corrections.jsonl seq 4)"


def checkpoint(tmp_path: Path, *events: dict[str, object]) -> Checkpoint:
    path = tmp_path / "cp.jsonl"
    path.write_text("".join(json.dumps({"at": "t", **e}) + "\n" for e in events), "utf-8")
    return Checkpoint(path)


def attempt(item: str, n: int, outcome: str, kind: str | None = None) -> list[dict[str, object]]:
    return [
        {"event": "intent", "item": item, "attempt": n},
        {"event": "start", "item": item, "attempt": n, "run_id": f"run{n}"},
        {"event": "end", "item": item, "attempt": n, "run_id": f"run{n}", "outcome": outcome,
         "infrastructure_failure": kind},
    ]  # fmt: skip


def test_a_reclassified_result_is_invalidated_and_re_run(tmp_path: Path) -> None:
    cp = checkpoint(
        tmp_path,
        *attempt("R19:baseline_a", 1, "parked"),
        {"event": "reclassify", "item": "R19:baseline_a", "attempt": 1,
         "infrastructure_failure": "instrument_defect", "ruling": RULING},
    )  # fmt: skip
    st = cp.state()["R19:baseline_a"]
    assert not st.done
    assert [(a.outcome, a.infrastructure_failure) for a in st.attempts] == [
        ("invalidated", "instrument_defect")
    ]
    assert next_action(st.counted(), st.extra_attempts) == "rerun"


@pytest.mark.parametrize(
    ("event", "why"),
    [
        ({"infrastructure_failure": "instrument_defect"}, "no ruling"),
        ({"infrastructure_failure": "network_error", "ruling": RULING}, "ruling-only kind"),
        ({"infrastructure_failure": "schema_exhausted", "ruling": RULING}, "ruling-only kind"),
    ],
)
def test_a_reclassify_needs_a_ruling_and_a_ruling_only_kind(
    tmp_path: Path, event: dict[str, object], why: str
) -> None:
    cp = checkpoint(
        tmp_path,
        *attempt("R19:baseline_a", 1, "parked"),
        {"event": "reclassify", "item": "R19:baseline_a", "attempt": 1, **event},
    )
    with pytest.raises(ValueError, match=why):
        cp.state()


def test_only_a_result_can_be_reclassified(tmp_path: Path) -> None:
    cp = checkpoint(
        tmp_path,
        *attempt("R19:baseline_b", 1, "invalidated", "provider_unavailable"),
        {"event": "reclassify", "item": "R19:baseline_b", "attempt": 1,
         "infrastructure_failure": "instrument_defect", "ruling": RULING},
    )  # fmt: skip
    with pytest.raises(ValueError, match="only a result"):
        cp.state()


def test_an_allowance_widens_the_cap_of_its_item_once(tmp_path: Path) -> None:
    events = [
        *attempt("R19:baseline_b", 1, "invalidated", "provider_unavailable"),
        *attempt("R19:baseline_b", 2, "invalidated", "network_error"),
        *attempt("R19:baseline_b", 3, "invalidated", "network_error"),
    ]
    st = checkpoint(tmp_path, *events).state()["R19:baseline_b"]
    assert next_action(st.counted(), st.extra_attempts) == "escalate"
    allowed = [
        *events,
        {"event": "allowance", "item": "R19:baseline_b", "extra_attempts": 1, "ruling": RULING},
    ]
    st = checkpoint(tmp_path, *allowed).state()["R19:baseline_b"]
    assert next_action(st.counted(), st.extra_attempts) == "rerun"
    exhausted = [*allowed, *attempt("R19:baseline_b", 4, "invalidated", "network_error")]
    st = checkpoint(tmp_path, *exhausted).state()["R19:baseline_b"]
    assert next_action(st.counted(), st.extra_attempts) == "escalate"


def test_an_allowance_without_a_ruling_is_refused(tmp_path: Path) -> None:
    cp = checkpoint(
        tmp_path,
        *attempt("R19:baseline_b", 1, "invalidated", "provider_unavailable"),
        {"event": "allowance", "item": "R19:baseline_b", "extra_attempts": 1},
    )
    with pytest.raises(ValueError, match="no ruling"):
        cp.state()
