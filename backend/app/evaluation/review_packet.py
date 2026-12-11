"""The blind review packet: what the approver sees of one campaign (owner, 2026-12-01).

The approver rubric (`docs/approval-rubric.md`) needs more than the copy: Gate 1 checks the copy's
claims against the product's verified and restricted claims, Gate 2 the sector's disclaimer, Gate 3
the strategy, the evidence pack and the declared gaps. The app's review screen shows only the copy
and the gate findings, and reaching it names the organisation ("EVAL B05 proposed"), which tells
the approver the arm. This module builds the packet the blind review tool shows instead.

THE OWNER'S RULES, each enforced here:

* **Same layout for every packet.** `SECTIONS` is the fixed list, in a fixed order. A section an
  arm did not produce shows `NOT_PRODUCED`, the same line for every arm.
* **Nothing that identifies the arm.** Named fields only are copied (nothing is passed through
  whole); no organisation name, "EVAL", run or campaign id, timestamp, tier, call/token/page count,
  cost, model or agent name. Free text that is metadata (gate messages, gap descriptions) goes
  through `scrub`. The copy, the personas and the evidence are the content under review and are
  shown as written.
* **A7's advisory is never shown** (ruled 2026-10-29, as in the app's `CampaignView`).

Leaks that cannot be removed without hiding what the gates need are recorded in the decision log
(2.74), not hidden here: chiefly, a Baseline A campaign has no strategy, personas or evidence, so
its packet shows `NOT_PRODUCED` in those sections. The approver's "arm inferred" field measures
how far such leaks worked.
"""

import re
from dataclasses import dataclass
from html import escape
from typing import Any

NOT_PRODUCED = "Not produced for this campaign."
NONE_DECLARED = "None declared."

SECTIONS: tuple[tuple[str, str], ...] = (
    ("brief", "1. The brief"),
    ("copy", "2. The copy"),
    ("positioning", "3. Positioning"),
    ("personas", "4. Customer personas"),
    ("insights", "5. Market insights used for the copy"),
    ("competitors", "6. Competitor messages"),
    ("evidence", "7. Evidence sources"),
    ("claims", "8. The product's claims (for Gate 1)"),
    ("gates", "9. Automated gate results"),
    ("gaps", "10. Declared gaps"),
)
# AMENDMENT 7d (draft; decision-log 2.81), item (c): the strategy's channels and messaging pillars
# in their own section. A queue uses ONE layout for every packet: round 1 keeps `SECTIONS` (its
# remaining 10 look as the other 28 did); a round-2 queue built under 7d uses this one.
SECTIONS_V2: tuple[tuple[str, str], ...] = (
    ("brief", "1. The brief"),
    ("copy", "2. The copy"),
    ("positioning", "3. Positioning"),
    ("strategy_plan", "4. Channels and messaging pillars"),
    ("personas", "5. Customer personas"),
    ("insights", "6. Market insights used for the copy"),
    ("competitors", "7. Competitor messages"),
    ("evidence", "8. Evidence sources"),
    ("claims", "9. The product's claims (for Gate 1)"),
    ("gates", "10. Automated gate results"),
    ("gaps", "11. Declared gaps"),
)
LAYOUTS = {"v1": SECTIONS, "v2": SECTIONS_V2}


def layout_of(sections: dict[str, Any]) -> str:
    """Which layout a stored packet was built with (a queue's packets all share one)."""
    return "v2" if "strategy_plan" in sections else "v1"


# The pipeline stage each agent stands for, so a gap is described without naming the agent.
_STAGE = {
    "A1": "positioning",
    "A2": "market research",
    "A3": "customer personas",
    "A6": "copy writing",
    "A7": "claim and risk check",
    "BASELINE_A": "copy writing",
}
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_TIMESTAMP = re.compile(
    r"\b\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?)?"
)
_IDENTIFYING = re.compile(
    r"\bEVAL\b|\bbaseline[ _-]?[ab]\b|\bproposed arm\b|\barm\b|\bgemini[-\w.]*|"
    r"\b(strong|standard|cheap) tier\b|\bA[1-9]\b|\bBASELINE_A\b",
    re.I,
)


def scrub(text: str) -> str:
    """Metadata text with ids, timestamps, arm, tier, model and agent names removed."""
    text = _UUID.sub("[id]", text)
    text = _TIMESTAMP.sub("[date]", text)
    return _IDENTIFYING.sub("[removed]", text)


@dataclass(frozen=True, slots=True)
class Packet:
    label: str
    sections: dict[str, Any]  # key -> list of lines, or NOT_PRODUCED / NONE_DECLARED

    def keys(self) -> list[str]:
        return list(self.sections)


def build_packet(
    label: str,
    *,
    product: str,
    audience: str,
    objective: str,
    creative: dict[str, Any] | None,
    strategy: dict[str, Any] | None,
    validation: dict[str, Any] | None,
    personas: list[dict[str, Any]] | None,
    claims: list[tuple[str, str]],
    gaps: list[dict[str, Any]] | None,
    layout: str = "v1",
) -> Packet:
    """`claims` is (claim_type, text) for the product's live claims. Every other input is the row
    as stored; only the named fields below are read from it."""
    strategy = strategy or {}
    market = strategy.get("market") or {}
    copy = (creative or {}).get("copy") or {}
    out: dict[str, Any] = {}
    out["brief"] = [f"Product: {product}", f"Audience: {audience}", f"Objective: {objective}"]
    out["copy"] = [f"{k}: {v}" for k, v in copy.items()] or NOT_PRODUCED
    pos = strategy.get("positioning")
    out["positioning"] = [str(pos)] if pos else NOT_PRODUCED
    if layout == "v2":
        plan = [f"Channel: {c}" for c in strategy.get("channels") or []] + [
            f"Messaging pillar: {p}" for p in strategy.get("messaging_pillars") or []
        ]
        out["strategy_plan"] = plan or NOT_PRODUCED
    out["personas"] = [
        " | ".join(
            [f"Summary: {p.get('summary', '')}"]
            + [
                f"{name}: {'; '.join(p.get(key) or []) or '-'}"
                for key, name in (
                    ("jobs_to_be_done", "Jobs"),
                    ("objections", "Objections"),
                    ("channels", "Channels"),
                )
            ]
        )  # fmt: skip
        for p in (personas or [])
    ] or NOT_PRODUCED
    insights = [str(x) for x in market.get("for_copy") or []] + [
        str(w.get("text")) for w in market.get("whitespace") or [] if w.get("text")
    ] + [str(x) for x in market.get("category_conventions") or []]  # fmt: skip
    out["insights"] = list(dict.fromkeys(insights)) or NOT_PRODUCED
    out["competitors"] = [
        f'{m.get("text", "")} (quoted: "{m.get("quote", "")}")'
        for m in market.get("competitor_messages") or []
    ] or NOT_PRODUCED
    urls = [str(f.get("source_url")) for f in market.get("memory_facts") or []]
    urls += [str(m.get("source_url")) for m in market.get("competitor_messages") or []]
    urls += [str(u) for w in market.get("whitespace") or [] for u in w.get("basis_urls") or []]
    out["evidence"] = sorted({u for u in urls if u and u != "None"}) or NOT_PRODUCED
    by_type: dict[str, list[str]] = {}
    for kind, text in claims:
        by_type.setdefault(kind, []).append(text)
    out["claims"] = [
        f"{kind.upper()}: {text}" for kind in ("verified", "deduced", "restricted")
        for text in by_type.get(kind, [])
    ] or NOT_PRODUCED  # fmt: skip
    v = validation or {}
    gate_lines = [f"Overall: {v.get('outcome') or 'not checked'}"]
    if v.get("sector"):
        gate_lines.append(f"Sector: {scrub(str(v['sector']))}")
    for f in v.get("findings") or []:
        span = f' [about: "{f["span"]}"]' if f.get("span") else ""
        gate_lines.append(
            f"{f.get('gate', '')} gate, {f.get('outcome', '')}: {scrub(str(f.get('message', '')))}"
            f"{span}"
        )
    out["gates"] = gate_lines
    out["gaps"] = [
        f"The {_STAGE.get(str(g.get('agent')), 'a')} stage did not complete"
        for g in gaps or []
    ] or NONE_DECLARED  # fmt: skip
    keys = [k for k, _ in LAYOUTS[layout]]
    if set(out) != set(keys):  # the same layout, always
        raise RuntimeError("a packet's sections differ from its layout")
    return Packet(label, {k: out[k] for k in keys})


def render_html(packet: Packet) -> str:
    """The packet as an HTML fragment: the label, then every section in order."""
    parts = [f"<h2>{escape(packet.label)}</h2>"]
    for key, title in LAYOUTS[layout_of(packet.sections)]:
        body = packet.sections[key]
        parts.append(f"<h3>{escape(title)}</h3>")
        if isinstance(body, str):
            parts.append(f"<p class='none'>{escape(body)}</p>")
        else:
            parts.append("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in body) + "</ul>")
    return "\n".join(parts)
