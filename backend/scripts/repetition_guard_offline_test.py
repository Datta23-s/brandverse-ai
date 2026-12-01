"""Amendment 7c's offline guard test (owner, 2026-12-01; decision-log 2.71). No model call.

    uv run python -m scripts.repetition_guard_offline_test <captures_*.json>

PASS only if the guard (`app/llm/repetition_guard.py`, rules committed before this test was run)
(1) catches ALL SIX round-1 loop transcripts and (2) flags NO normal answer. On a failure it
reports and changes nothing: the owner decides before any threshold moves.

* The six loops: every round-1 A3 first try whose streamed capture survived
  (`llm_calls.partial`, evaluation DB, read-only). Round 1 kept only the last 500 characters of
  each, so the guard's rule is applied to those 500 characters (the live guard would see up to its
  2,000-character window of the same loop). Stated in the result.
* Normal answers: the captured A3 first tries that ended with finish reason `stop` (a complete
  answer, valid or not). The live guard is REPLAYED over each full text at every check point it
  would use (every 500 characters from 1,000, window 2,000), so "flags no normal answer" is tested
  as the guard would actually run. Answers shorter than 1,000 characters are never checked live;
  they are counted and also checked whole, for information.
* Captured first tries that did NOT end `stop` (the cap, a timeout, a 503) are reported apart:
  extra loop evidence when they degenerated, never counted as normal.
"""

import json
import sys
from pathlib import Path
from typing import Any

import psycopg

from app.llm import repetition_guard as g

EVALUATION = (
    "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
    "?options=-c%20default_transaction_read_only%3Don"
)
RULES = {
    "LONG_RUN_CHARS": g.LONG_RUN_CHARS,
    "GIANT_TOKEN_CHARS": g.GIANT_TOKEN_CHARS,
    "REPEAT_K": g.REPEAT_K,
    "REPEAT_COVERAGE": g.REPEAT_COVERAGE,
    "WINDOW_CHARS": g.WINDOW_CHARS,
    "CHECK_EVERY_CHARS": g.CHECK_EVERY_CHARS,
    "MIN_CHARS": g.MIN_CHARS,
}


def loops() -> list[dict[str, Any]]:
    with psycopg.connect(EVALUATION) as c:
        rows = c.execute(
            "select l.run_id::text, r.request->>'arm', l.outcome, l.finish_reason, "
            "(l.partial->>'answer_chars')::int, l.partial->>'answer_tail' "
            "from llm_calls l join runs r on r.id = l.run_id where l.agent_id = 'A3' and "
            "l.prompt_id = 'a3_personas' and l.partial is not null order by l.created_at"
        ).fetchall()
    return [
        {"run": r[0][:8], "arm": r[1], "ended": r[2] if r[3] is None else f"{r[2]} ({r[3]})",
         "answer_chars": r[4], "tail": r[5],
         "fires": g.degenerate(r[5]), "coverage": round(g.repeat_coverage(r[5]), 3)}
        for r in rows
    ]  # fmt: skip


LONG = g.MIN_CHARS  # a long answer reaches the guard's first live check
NEED_LONG = 10  # owner, decision-log 2.72
LEGAL_STRING_MAX = 240  # the validator's longest legal field (a persona summary)
LIST_KEYS = ("jobs_to_be_done", "objections", "channels")


def genuine(capture: dict[str, Any]) -> bool:
    """The genuine-answer rule, fixed before test 2's captures (decision-log 2.72), independent of
    the guard: ended `stop`, parses as A3's shape (count limits ignored), no string over 240."""
    if capture["finish_reason"] != "stop":
        return False
    try:
        data = json.loads(capture["answer"])
    except json.JSONDecodeError:
        return False
    personas = data.get("personas") if isinstance(data, dict) else None
    if not isinstance(personas, list) or not personas:
        return False
    for p in personas:
        if not isinstance(p, dict) or not isinstance(p.get("summary"), str):
            return False
        strings = [p["summary"]]
        for key in LIST_KEYS:
            items = p.get(key, [])
            if not isinstance(items, list) or not all(isinstance(x, str) for x in items):
                return False
            strings += items
        if any(len(s) > LEGAL_STRING_MAX for s in strings):
            return False
    return True


def replay_row(c: dict[str, Any], source: str) -> dict[str, Any]:
    text = c["answer"]
    fire = g.first_fire(text)
    return {
        "source": source, "n": c["n"], "input_run": c["input_run"][:8],
        "outcome": c["outcome"], "finish": c["finish_reason"], "chars": len(text),
        "genuine": genuine(c), "long": len(text) >= LONG,
        "live_fires": None if fire is None else {"at_chars": fire[0], "why": fire[1]},
        "whole_text_fires": g.degenerate(text[-g.WINDOW_CHARS :]),
        "max_coverage": round(
            max([g.repeat_coverage(text[max(0, n - g.WINDOW_CHARS) : n])
                 for n in g.check_points(len(text))] or [g.repeat_coverage(text)]), 3),
    }  # fmt: skip


def main() -> int:
    """Test 2 (decision-log 2.72): every capture file given, the guard unchanged."""
    files = sys.argv[1:]
    rows = [
        replay_row(c, Path(f).name)
        for f in files
        for c in json.loads(Path(f).read_text(encoding="utf-8"))
    ]
    round1 = loops()
    genuine_rows = [r for r in rows if r["genuine"]]
    degenerate_stop = [r for r in rows if r["finish"] == "stop" and not r["genuine"]]
    other = [r for r in rows if r["finish"] != "stop"]
    loops_caught = sum(1 for r in round1 if r["fires"]) + sum(
        1 for r in degenerate_stop if r["live_fires"] or r["whole_text_fires"]
    )
    loops_total = len(round1) + len(degenerate_stop)
    flagged = [r for r in genuine_rows if r["live_fires"] or r["whole_text_fires"]]
    long_genuine = [r for r in genuine_rows if r["long"]]
    ok = loops_caught == loops_total and not flagged and len(long_genuine) >= NEED_LONG
    verdict = "PASS" if ok else "FAIL"
    result = {
        "verdict": verdict, "test": 2, "rules": RULES, "files": files,
        "genuine_rule": "finish stop; parses as A3's shape (count limits ignored); no string over "
        f"{LEGAL_STRING_MAX} chars (decision-log 2.72, fixed before the captures)",
        "loops": {"total": loops_total, "caught": loops_caught, "round1": round1,
                  "captured_degenerate_stop": degenerate_stop},
        "genuine": {"count": len(genuine_rows), "long": len(long_genuine),
                    "flagged": len(flagged), "rows": genuine_rows},
        "other_captures": other,
    }  # fmt: skip
    out = Path(files[-1]).with_name("guard_test2_result.json")
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(f"VERDICT {verdict}")
    print(f"loops caught: {loops_caught} of {loops_total} (round 1: {len(round1)}, "
          f"captured degenerate 'stop': {len(degenerate_stop)})")  # fmt: skip
    for r in round1:
        print(f"  r1 {r['run']} {r['arm']} {r['ended']}: {r['fires'] or 'NOT CAUGHT'}")
    for r in degenerate_stop:
        why = r["live_fires"] or r["whole_text_fires"] or "NOT CAUGHT"
        print(f"  {r['source']} #{r['n']} {r['chars']} chars: {why}")
    print(f"genuine answers: {len(genuine_rows)}, long (>= {LONG}): {len(long_genuine)} "
          f"(need {NEED_LONG}), flagged: {len(flagged)}")  # fmt: skip
    for r in genuine_rows:
        flag = r["live_fires"] or r["whole_text_fires"] or "-"
        print(f"  {r['source']} #{r['n']} {r['chars']} chars cov {r['max_coverage']}: {flag}")
    print(f"other captures (not stop): {len(other)}")
    print(f"result: {out}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
