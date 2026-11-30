"""Checks run INSIDE the rolled-back dry-run transaction of 0050. Nothing here persists."""

import psycopg


def exercise(cur: psycopg.Cursor) -> None:
    col = cur.execute(
        "select data_type, is_nullable from information_schema.columns "
        "where table_schema = 'public' and table_name = 'llm_calls' and column_name = 'partial'"
    ).fetchone()
    print("partial column:", col)
    assert col == ("jsonb", "YES")  # added nullable: nothing is back-filled

    defn = cur.execute(
        "select pg_get_constraintdef(oid) from pg_constraint "
        "where conrelid = 'public.llm_calls'::regclass and conname = 'llm_calls_partial_check'"
    ).fetchone()
    print("llm_calls_partial_check:", defn)
    assert defn is not None
    for bound in ("jsonb_typeof", "4096", "answer_tail", "reasoning_tail", "500"):
        assert bound in defn[0], bound

    rows = cur.execute("select count(*) from public.llm_calls").fetchone()
    print("existing rows:", rows)
    touched = cur.execute("select count(*) from public.llm_calls where partial is not null").fetchone()
    print("existing rows with a partial (must be 0):", touched)
    assert touched == (0,)
