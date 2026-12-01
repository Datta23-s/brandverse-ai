"""The blind review packet (owner, 2026-12-01): one layout for every arm, nothing that names it."""

from html import escape

from app.evaluation.review_packet import (
    NONE_DECLARED,
    NOT_PRODUCED,
    SECTIONS,
    build_packet,
    render_html,
    scrub,
)

RUN = "3d829ece-1234-4abc-9def-0123456789ab"
BASE = {
    "product": "Tri-Edge Razor",
    "audience": "Men aged 20-35",
    "objective": "Launch awareness for the 3-blade razor",
    "claims": [("verified", "3-blade system"), ("restricted", "never irritates skin")],
}
FULL_STRATEGY = {
    "positioning": "For frequent shavers, a smooth 3-blade glide.",
    "necessity": {"depth": "D2", "policy": "proposed"},
    "injection": {"items": ["memory"]},
    "claims": [RUN],
    "market": {
        "for_copy": ["Highlight the pivot head."],
        "whitespace": [{"text": "Nobody shows travel use.", "basis_urls": ["https://a.example"]}],
        "competitor_messages": [
            {
                "text": "Rival stresses price.",
                "quote": "Best value",
                "source_url": "https://b.example",
            }
        ],
        "memory_facts": [{"kind": "insight", "text": "x", "source_url": "https://c.example"}],
        "pages_read": 10,
        "source": "third_party_pages",
    },
}
VALIDATION = {
    "outcome": "pass",
    "sector": "'personal-care' (not regulated)",
    "checked_on": "2026-11-30",
    "advisory": {"source": "model_opinion", "flags": ["SECRET ADVISORY TEXT"]},
    "findings": [
        {"gate": "claim", "outcome": "flag", "refs": [RUN],
         "message": f"claim {RUN} judged on the strong tier by A7 at 2026-11-30T12:00:00Z (EVAL)"}
    ],
}  # fmt: skip


def full(label: str = "C01-01") -> dict[str, object]:
    return {
        **BASE,
        "creative": {"copy": {"headline": "Glide", "body": "Three blades."}},
        "strategy": FULL_STRATEGY,
        "validation": VALIDATION,
        "personas": [
            {
                "summary": "Frequent shavers",
                "jobs_to_be_done": ["quick shave"],
                "objections": ["irritation"],
                "channels": [],
            }
        ],  # fmt: skip
        "gaps": [{"step": 7, "agent": "A3", "error": "StructuredOutputInvalid"}],
    }


def empty() -> dict[str, object]:
    """What a Baseline A campaign stores: copy, no strategy work."""
    return {
        **BASE,
        "creative": {"copy": {"headline": "Glide"}},
        "strategy": {
            "positioning": None,
            "personas": [],
            "market": None,
            "necessity": {"depth": "D0", "policy": "baseline_a"},
        },  # fmt: skip
        "validation": {"outcome": "pass", "findings": []},
        "personas": [],
        "gaps": [],
    }


def test_every_packet_has_the_same_sections_in_the_same_order() -> None:
    a = build_packet("C01-01", **full())  # type: ignore[arg-type]
    b = build_packet("C01-02", **empty())  # type: ignore[arg-type]
    assert a.keys() == b.keys() == [k for k, _ in SECTIONS]
    html_a, html_b = render_html(a), render_html(b)
    for _, title in SECTIONS:
        assert escape(title) in html_a and escape(title) in html_b


def test_a_section_an_arm_did_not_produce_shows_the_same_neutral_line() -> None:
    b = build_packet("C01-02", **empty())  # type: ignore[arg-type]
    for key in ("positioning", "personas", "insights", "competitors", "evidence"):
        assert b.sections[key] == NOT_PRODUCED
    assert b.sections["gaps"] == NONE_DECLARED


def test_nothing_identifies_the_arm_or_the_run() -> None:
    html = render_html(build_packet("C01-01", **full()))  # type: ignore[arg-type]
    for leak in (RUN, "EVAL", "A7", "strong tier", "2026-11-30", "proposed", "D2", "policy",
                 "pages_read", "third_party_pages", "SECRET ADVISORY TEXT", "advisory",
                 "injection", "A3"):  # fmt: skip
        assert leak not in html, leak
    assert "customer personas stage did not complete" in html  # the gap, without the agent


def test_scrub_removes_ids_dates_tiers_agents_and_eval() -> None:
    text = scrub(f"run {RUN} on 2026-12-01T10:00:00Z, gemini-3.8-flash, standard tier, A6, EVAL")
    for leak in (RUN, "2026", "gemini", "standard tier", "A6", "EVAL"):
        assert leak not in text, leak
