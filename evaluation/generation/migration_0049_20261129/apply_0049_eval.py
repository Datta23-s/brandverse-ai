"""0049 on brandverse_evaluation (bv-pgtest): rolled-back dry run, or --commit to apply.

The target is fixed and checked; the migration file's sha256 and the commit are printed."""

import hashlib
import importlib.util
import subprocess
import sys

import psycopg

URL = "postgresql://postgres:postgres@127.0.0.1:55432/brandverse_evaluation"
MIG = r"C:\Brandverse\supabase\migrations\0049_llm_calls_how_a_call_ended.sql"
EX = r"C:\Brandverse\supabase\dry-runs\exercise_0049.py"
CATALOG = """
select 'con', conname, pg_get_constraintdef(oid) from pg_constraint
 where conrelid = 'public.llm_calls'::regclass
union all
select 'col', column_name, data_type || ' ' || is_nullable from information_schema.columns
 where table_schema = 'public' and table_name = 'llm_calls'
union all
select 'grant', grantee || ':' || column_name, privilege_type
 from information_schema.column_privileges
 where table_schema = 'public' and table_name = 'llm_calls'
order by 1, 2, 3
"""
COUNTS = (
    "select (select count(*) from public.runs), (select count(*) from public.llm_calls), "
    "(select count(*) from public.llm_calls where tier = 'strong' and outcome <> 'refused')"
)


def main() -> int:
    commit = "--commit" in sys.argv
    sql = open(MIG, encoding="utf-8").read()
    assert not sql.startswith("\ufeff"), "BOM in migration"
    head = subprocess.run(["git", "-C", r"C:\Brandverse", "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    print("mode:", "APPLY (commit)" if commit else "DRY RUN (rollback)")
    print("migration sha256:", hashlib.sha256(sql.encode()).hexdigest())
    print("commit:", head)
    spec = importlib.util.spec_from_file_location("ex", EX)
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    with psycopg.connect(URL) as conn:
        cur = conn.cursor()
        target = cur.execute("select current_database(), inet_server_addr(), "
                             "inet_server_port(), version()").fetchone()
        print("target:", target)
        assert target[0] == "brandverse_evaluation"
        before = cur.execute(CATALOG).fetchall()
        counts = cur.execute(COUNTS).fetchone()
        print("before: runs, llm_calls, strong spent =", counts)
        conn.commit()
        cur.execute(sql)
        after = cur.execute(CATALOG).fetchall()
        print("catalog changes made by 0049:")
        for row in sorted(set(after) - set(before)):
            print("  +", row)
        for row in sorted(set(before) - set(after)):
            print("  -", row)
        ex.exercise(cur)
        print("exercise_0049: passed")
        assert cur.execute(COUNTS).fetchone() == counts
        if commit:
            conn.commit()
            print("COMMITTED")
        else:
            conn.rollback()
            restored = cur.execute(CATALOG).fetchall()
            assert restored == before, "catalog differs after rollback"
            print("rolled back; catalog identical to the snapshot")
        print("after: runs, llm_calls, strong spent =", cur.execute(COUNTS).fetchone())
    return 0


if __name__ == "__main__":
    sys.exit(main())
