-- 0049: llm_calls records how each call ended (AMENDMENT 7, owner, 29 November 2026).
--
-- Round 1 truncated every strong-tier claim extraction (8 of 8) and every failed A3 call (4 of 4)
-- within 17 tokens of a 2048 cap, and two calls ended after about 60 s as `network_error`. Neither
-- could be PROVEN from the ledger: it kept no finish reason, no reasoning tokens and no error text.
-- Amendment 7 (docs/evaluation-plan.md) requires all three, for every call, and gives the gateway's
-- own HTTP timeout an outcome of its own so it is never read as a network failure again.
--
-- * `finish_reason`: why the provider says the answer ended, as LiteLLM normalises it (`stop`,
--   `length`, ...). A `length` row is reported as TRUNCATED by arm, agent and prompt
--   (app/evaluation/metrics.py). Null when the provider does not say, and on every older row.
-- * `reasoning_tokens`: the reasoning ("thinking") tokens the provider reports. Null when none are
--   reported.
-- * `error_text`: a failed call's `Type: message`, REDACTED of API keys and `key=` parameters by the
--   gateway before it is written (app/llm/gateway.py, redact_error_text), at most 1000 characters.
--   The bound is in the database too, so an unredacted dump cannot be stored at any length.
-- * outcome `client_timeout`: the gateway's own HTTP timeout ended the call. It counts toward SPEND
--   and toward WORK exactly as `error` does (the call was made once and is not retried).
--
-- Columns are added nullable and every existing row satisfies every new constraint, so nothing is
-- back-filled and no history is rewritten. The outcome constraint is replaced, not edited in place
-- (Rules.md section 3.3): the new list is the old one plus 'client_timeout'.
-- Down: alter table llm_calls drop constraint llm_calls_outcome_check, add constraint
--   llm_calls_outcome_check check (outcome in ('pending','ok','invalid_output','error',
--   'rate_limited','refused','orphaned','provider_unavailable'));  (only once no row is
--   'client_timeout'); alter table llm_calls drop column error_text, drop column reasoning_tokens,
--   drop column finish_reason;
alter table llm_calls
  add column finish_reason text
    constraint llm_calls_finish_reason_check
    check (finish_reason is null or length(finish_reason) between 1 and 64),
  add column reasoning_tokens integer
    constraint llm_calls_reasoning_tokens_check
    check (reasoning_tokens is null or reasoning_tokens >= 0),
  add column error_text text
    constraint llm_calls_error_text_check
    check (error_text is null or length(error_text) <= 1000);

alter table llm_calls drop constraint llm_calls_outcome_check;
alter table llm_calls add constraint llm_calls_outcome_check
  check (outcome in ('pending', 'ok', 'invalid_output', 'error', 'rate_limited', 'refused',
                     'orphaned', 'provider_unavailable', 'client_timeout'));
