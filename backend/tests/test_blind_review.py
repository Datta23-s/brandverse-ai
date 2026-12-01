"""The blind review tool's rules (owner, dry-run review and ruling B, 2026-12-01)."""

import pytest

from scripts.blind_review import CANT_TELL, KEY_SUFFIX, _read, check_choice, form_html

OK = {"decision": "reject", "failed_gate": "T1.3", "reason": "restricted claim", "arm": CANT_TELL}


def test_a_complete_choice_passes() -> None:
    why, c = check_choice(OK)
    assert why is None and c["arm"] == CANT_TELL


def test_the_arm_must_be_chosen_deliberately() -> None:
    assert check_choice({**OK, "arm": ""})[0] is not None  # "— choose —" is not an answer
    assert check_choice({**OK, "arm": "nonsense"})[0] is not None
    for arm in (CANT_TELL, "Baseline A", "Baseline B", "Proposed"):
        assert check_choice({**OK, "arm": arm})[0] is None
    html = form_html("C01-01")
    assert '<option value="" selected>— choose —</option>' in html and "required" in html


@pytest.mark.parametrize("decision", ["revise", "reject"])
def test_revise_or_reject_needs_a_real_gate_and_a_reason(decision: str) -> None:
    assert check_choice({**OK, "decision": decision, "failed_gate": ""})[0] is not None
    assert check_choice({**OK, "decision": decision, "failed_gate": "none"})[0] is not None
    assert check_choice({**OK, "decision": decision, "reason": " "})[0] is not None


def test_an_approval_needs_no_gate_and_drops_one_given() -> None:
    why, c = check_choice({**OK, "decision": "approve", "failed_gate": "T1.3", "reason": ""})
    assert why is None and c["failed_gate"] == ""


def test_the_review_page_is_served_on_a_selector_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """The 1 December 500 (decision-log 2.78): uvicorn.run gave a Proactor loop on Windows and the
    API's database pool refused it at the first submit. The server must run on a Selector loop."""
    import asyncio

    import uvicorn

    from scripts import blind_review

    seen: list[type] = []

    async def fake_serve(self: object, sockets: object = None) -> None:
        seen.append(type(asyncio.get_running_loop()))

    monkeypatch.setattr(uvicorn.Server, "serve", fake_serve)
    blind_review.run_server(object(), 0)
    assert seen and issubclass(seen[0], asyncio.SelectorEventLoop)


def test_the_tool_never_reads_the_unblinding_key(tmp_path) -> None:  # type: ignore[no-untyped-def]
    key = tmp_path / f"approval_1{KEY_SUFFIX}"
    key.write_text("{}", encoding="utf-8")
    with pytest.raises(PermissionError):
        _read(key)
