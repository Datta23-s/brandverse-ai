"""What one run can cost in model calls, derived from the registered pipeline and not from a
measurement (decision-log 2.36 item 5, the cap audit).

Three caps bit this project in a week (the per-run call cap, the attempt cap, the A2 page limit) and
each was an unexamined constant. Every cap on the evaluation path now has a derivation here or in
tests/test_cap_audit.py: the registered parameter it bounds, that parameter's worst case, and a
test that the cap exceeds it.

The pipeline's logical model calls (each is one `structured` request; a repair or a retry is an
EXTRA row, counted separately):

- step 3: the brief check, 1 (ADMISSION);
- step 7: A1, A2 and A3, 3 (A2 does not run at D0, so 3 is the worst case);
- steps 10 and 11, per draft: A6 writes, the claim classifier extracts the statements, A7 reads
  the risk, 3; a run has `1 + max_revision_rounds` drafts.
"""

BRIEF_CHECK_CALLS = 1
FAN_OUT_CALLS = 3
CALLS_PER_DRAFT = 3


def logical_calls(max_revision_rounds: int) -> int:
    """The calls a run makes with no repair and no retry, at its most: every revision round used."""
    return BRIEF_CHECK_CALLS + FAN_OUT_CALLS + CALLS_PER_DRAFT * (1 + max_revision_rounds)


def worst_case_calls(max_revision_rounds: int, unavailable_total_cap: int) -> int:
    """Logical calls plus the rows the gateway may spend on provider-unavailable retries. A retry
    is its own row, and the per-run total cap bounds them (the streak alone missed a flaky one)."""
    return logical_calls(max_revision_rounds) + unavailable_total_cap


def sequential_model_calls(max_revision_rounds: int) -> int:
    """Calls that run one after another (the fan-out of A1, A2, A3 runs in parallel, so it counts
    once): the brief check, one fan-out slot, and three per draft."""
    return BRIEF_CHECK_CALLS + 1 + CALLS_PER_DRAFT * (1 + max_revision_rounds)


# AMENDMENT 7 (owner, 2026-11-29; docs/evaluation-plan.md). Two call sites, and only two, produce
# long structured answers: the STRONG-tier claim extraction (`claim_classifier.extract_statements`)
# and A3 (`agents/personas.py`). Round 1 truncated every one of their failures at the old 2048 cap.
# They get a larger cap, a bounded thinking level, and a longer HTTP timeout, chosen by CALL
# SITE and not by tier (A3 is a Standard-tier call). Every other call keeps its own cap and the
# default timeout (`Settings.llm_call_timeout_s`, 60 s).
#
# AMENDMENT 7a (owner, 2026-11-29): the thinking budget of 1024 is replaced by thinking LEVEL
# "low", passed as LiteLLM's `reasoning_effort` (mapped to Gemini's `thinkingLevel`). LiteLLM
# 1.105.1 drops `thinking.budget_tokens` for Gemini 3+ models, so the budget never reached the
# provider: the smoke test's strong extraction spent 3929 of 4082 output tokens reasoning.
LONG_CALL_MAX_OUTPUT_TOKENS = 4096
LONG_CALL_REASONING_EFFORT = "low"
LONG_CALL_TIMEOUT_S = 150.0
# Owner, 2026-11-30: the long call sites STREAM, so a call cut off by the timeout, a failure
# mid-answer or the cap records what had arrived (app/llm/streaming.py, migration 0050). The whole
# call stays bounded by LONG_CALL_TIMEOUT_S.
LONG_CALL_STREAM = True


def long_sequential_calls(max_revision_rounds: int) -> int:
    """Of `sequential_model_calls`, those that may run at `LONG_CALL_TIMEOUT_S` in the worst case
    (a regulated run): A3's fan-out slot, and the claim extraction of every draft. The brief check
    is always Standard (`orchestrator/adapters.brief_checker`), so it is not one."""
    return 1 + (1 + max_revision_rounds)


def sequential_timeout_s(max_revision_rounds: int, default_timeout_s: float) -> float:
    """The longest the sequential model calls of one run can take, each at its own timeout. With
    2 rounds: 4 long calls x 150 s + 7 x 60 s = 1020 s (Amendment 7)."""
    long = long_sequential_calls(max_revision_rounds)
    rest = sequential_model_calls(max_revision_rounds) - long
    return long * max(LONG_CALL_TIMEOUT_S, default_timeout_s) + rest * default_timeout_s
