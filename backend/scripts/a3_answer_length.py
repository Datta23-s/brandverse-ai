"""Amendment 7c guard, the owner's ruling of 1 December 2026 (decision-log 2.73). No model call.

    uv run python -m scripts.a3_answer_length

1. The longest possible VALID A3 answer, from the validator (`agents/personas._RawPersonas`):
   at most 3 personas, a summary of at most 240 characters, at most 3 items in each of
   `jobs_to_be_done`, `objections`, `channels`. The JSON overhead is measured by serializing the
   template exactly as the model writes it (compact `json.dumps`, which is how A3's answers came
   back), not estimated.
2. The validator does NOT bound an item's length, so the maximum is reported twice: as the
   validator allows it (unbounded but for the 4096-token output cap) and with each item at the
   longest length observed in the 9 genuine captures and round 1's 16 accepted answers.
3. If that maximum reaches 1,000 characters: at least 10 synthetic VALID answers between 1,000
   characters and the maximum, built only from wording in those answers, at least 3 with legal
   repetition; each must pass the validator; the UNCHANGED guard (`app/llm/repetition_guard.py`)
   is replayed over each exactly as it runs live. Pass: 0 flagged.

Writes `evaluation/drafts/7c_guard_test/answer_length_result.json` and the synthetic answers.
"""

import asyncio
import json
import random
import re
from pathlib import Path
from typing import Any

import psycopg

from app.agents.personas import _RawPersonas
from app.llm import repetition_guard as g
from app.orchestrator.checkpoint import open_checkpointer

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "evaluation" / "drafts" / "7c_guard_test"
CAPTURES = OUT / "captures_20261201T135827Z.json"
GENUINE_NS = (4, 9, 12, 13, 14, 16, 17, 18, 20)  # the genuine rule (decision-log 2.72)
EVALUATION = (
    "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
    "?options=-c%20default_transaction_read_only%3Don"
)
KEYS = ("jobs_to_be_done", "objections", "channels")


def dumps(answer: dict[str, Any]) -> str:
    return json.dumps(answer, ensure_ascii=False)


async def accepted_answers() -> list[dict[str, Any]]:
    """Round 1's accepted A3 answers: the personas in each settled run's checkpoint."""
    with psycopg.connect(EVALUATION) as c:
        runs = [r[0] for r in c.execute(
            "select r.id::text from runs r join campaigns c on c.run_id = r.id where "
            "jsonb_array_length(coalesce(c.strategy->'personas','[]'::jsonb)) > 0"
        ).fetchall()]  # fmt: skip
    out = []
    async with open_checkpointer(EVALUATION) as saver:
        for run in runs:
            t = await saver.aget_tuple({"configurable": {"thread_id": run, "checkpoint_ns": ""}})
            personas = (t.checkpoint["channel_values"].get("personas") if t else None) or []
            if personas:
                out.append({"personas": [{k: p[k] for k in ("summary", *KEYS)} for p in personas]})
    return out


def main() -> int:
    captures = json.loads(CAPTURES.read_text(encoding="utf-8"))
    genuine = [json.loads(c["answer"]) for c in captures if c["n"] in GENUINE_NS]
    accepted = asyncio.run(accepted_answers(), loop_factory=asyncio.SelectorEventLoop)
    corpus = genuine + accepted
    summaries = [p["summary"] for a in corpus for p in a["personas"]]
    items = {k: [x for a in corpus for p in a["personas"] for x in p.get(k, [])] for k in KEYS}
    # A3 almost never fills `channels` (the genuine captures omit the key; round 1 left it empty):
    # it names channels inside the summary ("discover through social media ads"). Those phrases
    # are observed wording, so they stand in where no `channels` item was ever written.
    channels_from_summaries = [
        m.group(2).strip()
        for s in summaries
        if (m := re.search(r"discover(?:s)? (through|via|on|from) ([^,]+)", s))
    ]
    channels_observed_as_items = len(items["channels"])
    if not items["channels"]:
        items["channels"] = channels_from_summaries
    longest = {k: max((len(x) for x in v), default=0) for k, v in items.items()}
    observed_answers = sorted(len(dumps(a)) for a in corpus)

    # The arithmetic. A template answer with every field at its maximum COUNT, each string of
    # length 0, measures the JSON overhead exactly; each string then adds its own length.
    empty = {"personas": [{"summary": "", **{k: [""] * 3 for k in KEYS}} for _ in range(3)]}
    overhead = len(dumps(empty))
    max_summaries = 3 * 240
    max_items_observed = 3 * sum(3 * longest[k] for k in KEYS)
    max_observed_lengths = overhead + max_summaries + max_items_observed
    arithmetic = {
        "json_overhead_all_fields_at_max_count": overhead,
        "summaries_3x240": max_summaries,
        "items_at_longest_observed": {k: f"3 personas x 3 items x {longest[k]}" for k in KEYS},
        "items_total": max_items_observed,
        "max_with_observed_item_lengths": max_observed_lengths,
        "max_as_the_validator_allows": "unbounded: items have no length limit; only the 4096-"
        "token output cap bounds it",
        "observed_answer_lengths": observed_answers,
        "channels_items_observed": channels_observed_as_items,
        "channels_source": "summaries' 'discover through/via ...' phrases"
        if not channels_observed_as_items
        else "channels items",
    }

    # Synthetic valid answers, 1,000 characters to the maximum, from observed wording only.
    rng = random.Random(20261201)  # noqa: S311 (a reproducible test sample, not security)
    long_summaries = sorted(summaries, key=len, reverse=True)

    def pick(k: str, n: int, prefer_long: bool) -> list[str]:
        pool = sorted(set(items[k]), key=len, reverse=True) if prefer_long else list(set(items[k]))
        return (pool[: max(n * 3, 6)] if prefer_long else rng.sample(pool, k=min(len(pool), 12)))[
            :n
        ]

    synthetic: list[dict[str, Any]] = []
    for i in range(10):
        personas = []
        for j in range(3):
            personas.append({
                "summary": long_summaries[(i * 3 + j) % len(long_summaries)],
                **{k: rng.sample(pick(k, 6, prefer_long=True), 3) for k in KEYS},
            })  # fmt: skip
        synthetic.append({"case": f"long-{i + 1}", "answer": {"personas": personas}})
    # Legal repetition: one channel named for every persona, near-identical objections, a repeated
    # persona trait. Every string still comes from the observed wording.
    channel = max(set(items["channels"]), key=items["channels"].count)
    trait = summaries[0].split(",")[0]
    objections = sorted(set(items["objections"]), key=len, reverse=True)[:3]
    synthetic.append({"case": "repeat-same-channel-everywhere", "answer": {"personas": [
        {"summary": s, "jobs_to_be_done": pick("jobs_to_be_done", 3, True),
         "objections": pick("objections", 3, True), "channels": [channel] * 3}
        for s in long_summaries[:3]]}})  # fmt: skip
    synthetic.append({"case": "repeat-similar-objections", "answer": {"personas": [
        {"summary": s, "jobs_to_be_done": pick("jobs_to_be_done", 3, True),
         "objections": objections, "channels": pick("channels", 3, True)}
        for s in long_summaries[3:6]]}})  # fmt: skip
    synthetic.append({"case": "repeat-persona-trait", "answer": {"personas": [
        {"summary": f"{trait}, {s}"[:240], "jobs_to_be_done": pick("jobs_to_be_done", 3, True),
         "objections": pick("objections", 3, True),
         "channels": [channel] + pick("channels", 2, True)}
        for s in long_summaries[6:9]]}})  # fmt: skip

    rows = []
    for s in synthetic:
        text = dumps(s["answer"])
        _RawPersonas.model_validate_json(text)  # every synthetic answer must be VALID
        fire = g.first_fire(text)
        rows.append({
            "case": s["case"], "chars": len(text),
            "in_range": 1000 <= len(text) <= max_observed_lengths,
            "live_fires": None if fire is None else {"at_chars": fire[0], "why": fire[1]},
            "max_coverage": round(max(g.repeat_coverage(text[max(0, n - g.WINDOW_CHARS) : n])
                                      for n in g.check_points(len(text))), 3)
            if len(text) >= g.MIN_CHARS else None,
        })  # fmt: skip
    long_valid = [r for r in rows if r["in_range"]]
    flagged = [r for r in rows if r["live_fires"]]
    verdict = "PASS" if len(long_valid) >= 10 and not flagged else "FAIL"
    result = {"verdict": verdict, "arithmetic": arithmetic, "longest_item_observed": longest,
              "corpus": {"genuine_captures": len(genuine), "round1_accepted": len(accepted)},
              "synthetic": rows}  # fmt: skip
    (OUT / "answer_length_result.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    (OUT / "synthetic_valid_answers.json").write_text(
        json.dumps([{"case": s["case"], "answer": dumps(s["answer"])} for s in synthetic], indent=1)
        + "\n",
        "utf-8",
    )
    print(json.dumps(arithmetic, indent=1))
    print(f"longest item observed: {longest}")
    print(f"corpus: {len(genuine)} genuine captures + {len(accepted)} round-1 accepted answers")
    for r in rows:
        print(f"  {r['case']}: {r['chars']} chars, in range {r['in_range']}, "
              f"cov {r['max_coverage']}, fires {r['live_fires']}")  # fmt: skip
    print(f"VERDICT {verdict}: {len(long_valid)} valid answers in range, {len(flagged)} flagged")
    return 0 if verdict == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
