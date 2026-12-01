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


def main() -> int:
    captures = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    loop_rows = loops()
    normal, other = [], []
    for c in captures:
        text = c["answer"]
        replay = g.first_fire(text)
        row = {
            "n": c["n"], "input_run": c["input_run"][:8], "outcome": c["outcome"],
            "finish": c["finish_reason"], "chars": len(text), "tokens": c["output_tokens"],
            "checked_live": len(text) >= g.MIN_CHARS,
            "live_fires": None if replay is None else {"at_chars": replay[0], "why": replay[1]},
            "whole_text_fires": g.degenerate(text[-g.WINDOW_CHARS :]),
            "max_coverage": round(
                max([g.repeat_coverage(text[max(0, n - g.WINDOW_CHARS) : n])
                     for n in g.check_points(len(text))] or [g.repeat_coverage(text)]), 3),
        }  # fmt: skip
        (normal if c["finish_reason"] == "stop" else other).append(row)
    caught = sum(1 for r in loop_rows if r["fires"])
    false_flags = [r for r in normal if r["live_fires"]]
    verdict = "PASS" if len(loop_rows) == 6 and caught == 6 and not false_flags else "FAIL"
    result = {
        "verdict": verdict,
        "rules": RULES,
        "loops": {"count": len(loop_rows), "caught": caught, "rows": loop_rows,
                  "limit": "round 1 kept 500 characters of each loop; the rule is applied to them"},
        "normal": {"count": len(normal), "flagged_live": len(false_flags),
                   "checked_live": sum(1 for r in normal if r["checked_live"]), "rows": normal},
        "other_captures": other,
        "captures_file": sys.argv[1],
    }  # fmt: skip
    out = Path(sys.argv[1]).with_name("guard_test_result.json")
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(f"VERDICT {verdict}")
    print(f"loops: {caught} of {len(loop_rows)} caught")
    for r in loop_rows:
        print(f"  {r['run']} {r['arm']} {r['ended']}: {r['fires'] or 'NOT CAUGHT'}")
    live = result["normal"]["checked_live"]
    print(f"normal answers (finish stop): {len(normal)}, checked live {live}")
    print(f"  flagged {len(false_flags)}")
    for r in normal:
        flag = r["live_fires"] or "-"
        print(f"  {r['n']} {r['input_run']} {r['chars']} chars cov {r['max_coverage']}: {flag}")
    print(f"other captures (not stop): {len(other)}")
    for r in other:
        print(f"  {r['n']} {r['outcome']} {r['finish']} {r['chars']} chars: {r['live_fires']}")
    print(f"result: {out}")
    return 0 if verdict == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
