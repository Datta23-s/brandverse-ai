-- 0050: llm_calls records what a CUT-OFF call had produced (owner, 30 November 2026).
--
-- Amendment 7's ledger (0049) can say THAT a call was truncated (`finish_reason = 'length'`) or
-- timed out (`client_timeout`), never WHAT it had produced: the provider reports usage only for an
-- answer that completes, and no output text was kept anywhere. The Amendment 7a retest ended in a
-- 150 s client timeout with no answer at all, so neither its length nor any repetition could be
-- seen. The long call sites now STREAM (app/llm/streaming.py), and a call cut off by the timeout, a
-- failure mid-answer or the cap records what had arrived:
--
-- * `partial` (jsonb object, null for every other call and every older row):
--   `chunks`, `answer_chars`, `reasoning_chars` (exact); `answer_tokens_est`,
--   `reasoning_tokens_est` (LiteLLM's token counter on the received text: ESTIMATES); `answer_tail`,
--   `reasoning_tail` (the last 500 characters of each channel, REDACTED of key-shaped values by the
--   gateway, whitespace kept); `reasoning_channel` (what the reasoning channel holds: Gemini's
--   thought summaries, not the raw reasoning).
-- * The bounds are in the database too, so an unredacted or unbounded dump cannot be stored: an
--   object, at most 4096 bytes, each tail at most 500 characters.
--
-- The column is added nullable; every existing row satisfies the constraint; nothing is back-filled.
-- Down: alter table llm_calls drop column partial;
alter table llm_calls
  add column partial jsonb
    constraint llm_calls_partial_check
    check (
      partial is null
      or (
        jsonb_typeof(partial) = 'object'
        and pg_column_size(partial) <= 4096
        and coalesce(length(partial ->> 'answer_tail'), 0) <= 500
        and coalesce(length(partial ->> 'reasoning_tail'), 0) <= 500
      )
    );
