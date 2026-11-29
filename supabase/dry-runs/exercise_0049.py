"""Checks run INSIDE the rolled-back dry-run transaction of 0049. Nothing here persists."""

import psycopg

OLD_OUTCOMES = (
    "pending",
    "ok",
    "invalid_output",
    "error",
    "rate_limited",
    "refused",
    "orphaned",
    "provider_unavailable",
)
NEW_COLUMNS = {"finish_reason": "text", "reasoning_tokens": "integer", "error_text": "text"}


def exercise(cur: psycopg.Cursor) -> None:
    defn = cur.execute(
        "select pg_get_constraintdef(oid) from pg_constraint "
        "where conrelid = 'public.llm_calls'::regclass and conname = 'llm_calls_outcome_check'"
    ).fetchone()
    print("llm_calls_outcome_check:", defn)
    assert defn is not None and "'client_timeout'" in defn[0]
    for old in OLD_OUTCOMES:
        assert f"'{old}'" in defn[0], old  # every earlier outcome is still allowed

    cols = dict(
        cur.execute(
            "select column_name, data_type from information_schema.columns "
            "where table_schema = 'public' and table_name = 'llm_calls' "
            "and column_name = any(%s)",
            (list(NEW_COLUMNS),),
        ).fetchall()
    )
    print("new columns:", cols)
    assert cols == NEW_COLUMNS
    nullable = cur.execute(
        "select count(*) from information_schema.columns "
        "where table_schema = 'public' and table_name = 'llm_calls' "
        "and column_name = any(%s) and is_nullable = 'YES'",
        (list(NEW_COLUMNS),),
    ).fetchone()
    assert nullable == (3,)  # added nullable: nothing is back-filled

    for name in (
        "llm_calls_finish_reason_check",
        "llm_calls_reasoning_tokens_check",
        "llm_calls_error_text_check",
    ):
        row = cur.execute(
            "select pg_get_constraintdef(oid) from pg_constraint "
            "where conrelid = 'public.llm_calls'::regclass and conname = %s",
            (name,),
        ).fetchone()
        print(f"{name}:", row)
        assert row is not None, name
    error_text = cur.execute(
        "select pg_get_constraintdef(oid) from pg_constraint "
        "where conrelid = 'public.llm_calls'::regclass and conname = 'llm_calls_error_text_check'"
    ).fetchone()
    assert error_text is not None and "1000" in error_text[0]

    rows = cur.execute("select count(*) from public.llm_calls").fetchone()
    print("existing rows:", rows)
    touched = cur.execute(
        "select count(*) from public.llm_calls where finish_reason is not null "
        "or reasoning_tokens is not null or error_text is not null "
        "or outcome = 'client_timeout'"
    ).fetchone()
    print("existing rows with any new value (must be 0):", touched)
    assert touched == (0,)
