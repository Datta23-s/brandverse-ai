"""A3's streaming repetition guard (Amendment 7c, conditionally approved 2026-12-01; decision-log 2.71).

Round 1 showed A3 first tries degenerating as they streamed: exact loops (`,"channels0"` repeated),
thesaurus walks that never repeat exactly ("...reliably dependably securely safely properly..."),
and junk tokens ("dfqsdfqsdfqs..."). This module decides, from the answer text received so far,
whether the call has degenerated. It is a pure function of the text; the gateway (once 7c is
registered) checks it while the answer streams and, when it fires, aborts the call into the normal
repair path instead of letting it run to the cap or the 150 s timeout.

THE RULES WERE FIXED BEFORE THE OFFLINE TEST (owner: test first, report a failure before changing
any threshold, no tuning until it passes). They come from A3's own schema, not from the loops:

* LONG_RUN: a run of plain words (letters, digits, apostrophes and spaces only) longer than
  LONG_RUN_CHARS. Every A3 string is bounded by the validator, the longest being a summary of at
  most 240 characters (`agents/personas._RawPersona`), so a punctuation-free run longer than 260
  cannot be a legal field: it is a walk. Catches thesaurus walks, which exact-repeat tests miss.
* GIANT_TOKEN: one token without whitespace of at least GIANT_TOKEN_CHARS. A3's phrases are words.
* REPEATS: the share of the window covered by substrings of REPEAT_K characters that occur at least
  twice in it reaches REPEAT_COVERAGE. JSON keys repeat across personas, but each key is followed by
  different content, so a legal answer's coverage stays well below the threshold; a loop's is near 1.

Live use (gateway): the guard looks at the last WINDOW_CHARS of the answer, every CHECK_EVERY_CHARS
received, and never before MIN_CHARS (a short answer has nothing to degenerate into).
"""

import re
from collections import defaultdict

LONG_RUN_CHARS = 260
GIANT_TOKEN_CHARS = 60
REPEAT_K = 24
REPEAT_COVERAGE = 0.60
WINDOW_CHARS = 2000
CHECK_EVERY_CHARS = 500
MIN_CHARS = 1000

_PLAIN_RUN = re.compile(r"[A-Za-z0-9' ]+")
_TOKEN = re.compile(r"\S+")


def repeat_coverage(text: str, k: int = REPEAT_K) -> float:
    """Share of `text` covered by length-k substrings that occur at least twice in it."""
    if len(text) < 2 * k:
        return 0.0
    starts: dict[str, list[int]] = defaultdict(list)
    for i in range(len(text) - k + 1):
        starts[text[i : i + k]].append(i)
    covered = bytearray(len(text))
    for positions in starts.values():
        if len(positions) > 1:
            for i in positions:
                covered[i : i + k] = b"\x01" * k
    return sum(covered) / len(text)


def degenerate(window: str) -> str | None:
    """Why `window` (the latest answer text) has degenerated, or None. The first rule that fires."""
    longest_run = max((len(m.group(0).strip()) for m in _PLAIN_RUN.finditer(window)), default=0)
    if longest_run > LONG_RUN_CHARS:
        return f"long_run: {longest_run} chars of plain words (a legal field is at most 240)"
    longest_token = max((len(m.group(0)) for m in _TOKEN.finditer(window)), default=0)
    if longest_token >= GIANT_TOKEN_CHARS:
        return f"giant_token: {longest_token} chars without whitespace"
    coverage = repeat_coverage(window)
    if coverage >= REPEAT_COVERAGE:
        return f"repeats: {coverage:.0%} of the window in {REPEAT_K}-char substrings seen twice"
    return None


def check_points(length: int) -> list[int]:
    """The answer lengths at which the live guard checks, for an answer that reached `length`."""
    return list(range(MIN_CHARS, length + 1, CHECK_EVERY_CHARS))


def first_fire(text: str) -> tuple[int, str] | None:
    """Replays the live guard over a complete text: (answer length at the cut, reason) at the first
    check point that fires, else None."""
    for n in check_points(len(text)):
        if (why := degenerate(text[max(0, n - WINDOW_CHARS) : n])) is not None:
            return n, why
    return None
