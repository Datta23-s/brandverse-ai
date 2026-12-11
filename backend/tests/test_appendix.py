"""The raw per-run log appendix (`docs/evaluation-plan.md` §5, `app/evaluation/appendix.py`).

Every run appears, failed and capped included (Rules.md A2); the rows are driven with synthetic
RunRecords via the metrics test's `run` helper.
"""

from __future__ import annotations

from app.evaluation.appendix import appendix_dicts, appendix_lines, per_run_rows
from tests.test_evaluation_metrics import run


def test_every_run_becomes_one_row_including_failed_and_capped() -> None:
    records = [
        run("R01", "proposed", calls=6),
        run("R01", "baseline_b", calls=10),
        run(
            "R02", "proposed", status="failed", failure={"infrastructure_failure": "network_error"}
        ),
        run("R03", "proposed", status="partial"),  # capped (budget)
        run("R03", "baseline_a", status="blocked"),  # gate block
    ]
    rows = per_run_rows(records)
    assert len(rows) == len(records)  # nothing is dropped
    by = {(r.request_id, r.arm): r for r in rows}
    assert by[("R02", "proposed")].ending == "invalidated"
    assert by[("R02", "proposed")].infrastructure_failure == "network_error"
    assert by[("R03", "proposed")].capped is True
    assert by[("R03", "baseline_a")].blocked is True


def test_rows_are_sorted_by_position_request_arm_runid() -> None:
    records = [
        run("R03", "proposed", calls=1),
        run("R01", "baseline_b", calls=2),
        run("R01", "baseline_a", calls=3),
    ]
    rows = per_run_rows(records)
    keys = [(r.position, r.request_id, r.arm) for r in rows]
    assert keys == sorted(keys)


def test_appendix_lines_are_ascii_and_count_failed_and_capped() -> None:
    records = [
        run("R01", "proposed", calls=6),
        run("R02", "proposed", status="failed", failure={"infrastructure_failure": "timeout"}),
        run("R03", "proposed", status="partial"),
    ]
    text = "\n".join(appendix_lines(records))
    assert text.isascii()
    assert "RAW PER-RUN LOG APPENDIX" in text
    assert "1 infrastructure-invalidated" in text
    assert "1 capped (budget)" in text
    assert "no money paid" in text
    assert "INVALIDATED:timeout" in text
    assert "CAPPED" in text


def test_unknown_counts_are_shown_as_question_marks_not_zero() -> None:
    (row_line,) = [
        line
        for line in appendix_lines([run("R01", "proposed", searches=None, pages=None, calls=4)])
        if "R01" in line
    ]
    assert "searches=?" in row_line
    assert "pages=?" in row_line


def test_appendix_dicts_round_trip_the_fields() -> None:
    records = [run("R01", "proposed", calls=6, cost=0.01)]
    (d,) = appendix_dicts(records)
    assert d["request_id"] == "R01"
    assert d["arm"] == "proposed"
    assert d["work_calls"] == 6
    assert d["work_cost_usd"] == 0.01
    assert d["ending"] == "result"
