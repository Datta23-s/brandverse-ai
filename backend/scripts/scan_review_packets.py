"""Scan a blind review queue's packets for anything that identifies the arm or the run (2.74, 2.77).

    uv run python -m scripts.scan_review_packets <name> [--sealed <file>]

Reads `evaluation/rating/<name>.review.json` (never the key). FAIL on any hit of: "EVAL", an arm
name, a UUID, an agent id (A1-A9, BASELINE_A), a model name, a tier name, a research depth code
(D0-D3), "policy", "advisory", or an ISO timestamp; word-bounded, so ordinary words such as
"prevalent" do not match. Also FAIL if any packet's sections differ from the others'. With
`--sealed`, only the verdict is printed and the hits go to the file.
"""

import json
import re
import sys
from pathlib import Path

RATING = Path(__file__).resolve().parents[2] / "evaluation" / "rating"
PATTERN = re.compile(
    r"\bEVAL\b|\bbaseline[ _-]?[ab]\b|\bproposed\b|"
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|"
    r"\bA[1-9]\b|\bBASELINE_A\b|\bgemini[-\w.]*|\b(strong|standard|cheap) tier\b|"
    r"\bD[0-3]\b|\bpolicy\b|\badvisory\b|\b20\d\d-\d\d-\d\dT\d\d",
    re.I,
)


def main() -> int:
    args = sys.argv[1:]
    sealed = None
    if "--sealed" in args:
        i = args.index("--sealed")
        sealed = Path(args[i + 1])
        del args[i : i + 2]
    packets = json.loads((RATING / f"{args[0]}.review.json").read_text(encoding="utf-8"))
    hits = [
        f"{p['label']} {section}: {m.group(0)!r}"
        for p in packets
        for section, body in p["sections"].items()
        for line in ([body] if isinstance(body, str) else body)
        for m in PATTERN.finditer(line)
    ]
    same_layout = len({tuple(p["sections"]) for p in packets}) == 1
    ok = not hits and same_layout
    lines = [f"{len(packets)} packets; same sections: {same_layout}; hits: {len(hits)}", *hits]
    if sealed is None:
        print("\n".join(lines))
    else:
        sealed.parent.mkdir(parents=True, exist_ok=True)
        sealed.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"VERDICT {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
