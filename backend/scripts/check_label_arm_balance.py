"""Are the blind labels free of the arm? (owner's dry-run review, 2026-12-01). Reads the key file.

    uv run python -m scripts.check_label_arm_balance [<key file: approval_<seed>.order.json>]

The owner asked for proof, by a script and not by them, that label suffixes are shuffled per brief
so that no label position matches an arm. The owner is also the APPROVER, so this script prints
only AGGREGATES and verdicts: never a label beside an arm, and nothing that narrows one label to
one arm. (The review tool itself never reads this file; this check is separate on purpose.)

Checks:
1. Per brief: the order of its three arms by label (sitting, then number). An arm that took the same
   place (first, second or third) in EVERY brief would be readable from the labels. Printed: the
   3 x 3 table of arm x place summed over the briefs.
2. Label numbers by arm: mean suffix and the odd/even split per arm; no arm confined to a band.
3. Arms per sitting (counts only).
4. The registered adjacency rule: no brand's campaigns N and N+1 adjacent (the key's own record).
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ARMS = ("baseline_a", "baseline_b", "proposed")
DEFAULT = Path(__file__).resolve().parents[2] / "evaluation/rating/approval_20261201.order.json"


PARITY_CUE = 7  # an arm with this many of its 8 labels on one parity is a readable cue (2.77)


def main() -> int:
    """`--sealed <file>`: print ONLY the verdict and write the full report to that file (owner,
    2026-12-01, decision-log 2.77: no distribution, parity, position or count by arm is shown to
    the approver until all 24 decisions are in)."""
    args = sys.argv[1:]
    sealed = None
    if "--sealed" in args:
        i = args.index("--sealed")
        sealed = Path(args[i + 1])
        del args[i : i + 2]
    lines: list[str] = []
    rc = report(Path(args[0]) if args else DEFAULT, lines)
    if sealed is None:
        print("\n".join(lines))
    else:
        sealed.parent.mkdir(parents=True, exist_ok=True)
        sealed.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"VERDICT {'PASS' if rc == 0 else 'FAIL'}")
    return rc


def report(path: Path, lines: list[str]) -> int:
    def print(text: str = "") -> None:  # noqa: A001 (collects the report instead of printing)
        lines.append(text)

    key = json.loads(path.read_text(encoding="utf-8"))
    mapping: dict[str, str] = key["unblinding_key"]  # label -> "<request>:<arm>"
    briefs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for label, item in mapping.items():
        request, arm = item.split(":")
        briefs[request].append((label, arm))
    places: Counter[tuple[str, int]] = Counter()
    orders = set()
    for items in briefs.values():
        ordered = [arm for _, arm in sorted(items)]  # label order: sitting, then number
        orders.add(tuple(ordered))
        for place, arm in enumerate(ordered, start=1):
            places[(arm, place)] += 1
    n_briefs = len(briefs)
    fixed = [a for a in ARMS for p in (1, 2, 3) if places[(a, p)] == n_briefs]
    suffix = defaultdict(list)
    sittings: Counter[tuple[int, str]] = Counter()
    for label, item in mapping.items():
        arm = item.split(":")[1]
        suffix[arm].append(int(label.split("-")[1]))
        sittings[(int(label[1:3]), arm)] += 1
    banded = [a for a in ARMS if suffix[a] and (max(suffix[a]) - min(suffix[a])) < 5]
    parity = [
        a
        for a in ARMS
        if suffix[a]
        and max(sum(1 for x in suffix[a] if x % 2), sum(1 for x in suffix[a] if not x % 2))
        >= PARITY_CUE
    ]

    print(f"key file: {path.name}; {len(mapping)} labels, {n_briefs} briefs, "
          f"{len(key['batches'])} sittings")  # fmt: skip
    print("\n1. Place of each arm among its brief's three labels (summed over briefs):")
    print(f"   {'arm':<11} first second third")
    for a in ARMS:
        print(f"   {a:<11} {places[(a, 1)]:>5} {places[(a, 2)]:>6} {places[(a, 3)]:>5}")
    print(f"   distinct arm orders across briefs: {len(orders)} of {n_briefs} briefs")
    print("\n2. Label numbers by arm:")
    for a in ARMS:
        nums = suffix[a]
        odd = sum(1 for x in nums if x % 2)
        print(f"   {a:<11} mean {sum(nums) / len(nums):5.2f}, range {min(nums)}-{max(nums)}, "
              f"odd {odd} / even {len(nums) - odd}")  # fmt: skip
    print("\n3. Arms per sitting (counts):")
    for s in sorted({s for s, _ in sittings}):
        print(f"   sitting {s}: " + ", ".join(f"{a} {sittings[(s, a)]}" for a in ARMS))
    print(f"\n4. Registered adjacency violations in the key's record: {len(key['violations'])}")
    ok = not fixed and not banded and not parity and len(orders) > 1 and not key["violations"]
    print(f"\nVERDICT {'PASS' if ok else 'FAIL'}: "
          f"arm fixed to a place in every brief: {fixed or 'none'}; "
          f"arm confined to a narrow label band: {banded or 'none'}; "
          f"arm with {PARITY_CUE}+ labels on one parity: {parity or 'none'}")  # fmt: skip
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
