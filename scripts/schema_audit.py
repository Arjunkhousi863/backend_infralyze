"""READ-ONLY schema audit. Runs SELECT queries inside a read-only transaction."""
import os
import sys

import psycopg
from dotenv import load_dotenv

load_dotenv()
url = os.environ["DATABASE_URL"]

# Tolerate the "[YOUR-PASSWORD]" placeholder brackets left in the URL.
_scheme, _rest = url.split("://", 1)
_cred, _host = _rest.rsplit("@", 1)
_user, _, _pw = _cred.partition(":")
if _pw.startswith("[") and _pw.endswith("]"):
    _pw = _pw[1:-1]
from urllib.parse import quote, unquote  # noqa: E402

# Password may already be URL-encoded (%40 etc.): decode first, then encode once.
url = f"{_scheme}://{_user}:{quote(unquote(_pw), safe='')}@{_host}"


def q(cur, title, sql, params=None):
    print(f"\n=== {title} ===")
    cur.execute(sql, params)
    rows = cur.fetchall()
    if not rows:
        print("(none)")
    for r in rows:
        print(" | ".join("" if v is None else str(v) for v in r))


with psycopg.connect(url, autocommit=False) as conn:
    conn.read_only = True
    with conn.cursor() as cur:
        cur.execute("select current_user, version()")
        print(cur.fetchone())

        q(cur, "SCHEMAS (non-system)", """
            select schema_name from information_schema.schemata
            where schema_name not in ('pg_catalog','information_schema','pg_toast')
              and schema_name not like 'pg_temp%' and schema_name not like 'pg_toast_temp%'
            order by 1""")

        q(cur, "TABLES in public (type, rls, est. rows)", """
            select c.relname, case c.relkind when 'r' then 'table' when 'v' then 'view'
                   when 'm' then 'matview' when 'p' then 'partitioned' end,
                   c.relrowsecurity, c.reltuples::bigint
            from pg_class c join pg_namespace n on n.oid=c.relnamespace
            where n.nspname='public' and c.relkind in ('r','v','m','p')
            order by 1""")

        q(cur, "COLUMNS in public", """
            select table_name, ordinal_position, column_name, data_type, udt_name,
                   is_nullable, column_default
            from information_schema.columns where table_schema='public'
            order by table_name, ordinal_position""")

        q(cur, "CONSTRAINTS in public", """
            select conrelid::regclass, conname, contype, pg_get_constraintdef(oid)
            from pg_constraint
            where connamespace='public'::regnamespace
            order by 1::text, contype, conname""")

        q(cur, "INDEXES in public", """
            select tablename, indexname, indexdef from pg_indexes
            where schemaname='public' order by 1,2""")

        q(cur, "RLS POLICIES (public + storage)", """
            select schemaname, tablename, policyname, cmd, roles, qual, with_check
            from pg_policies where schemaname in ('public','storage')
            order by 1,2,3""")

        q(cur, "TRIGGERS (public + auth)", """
            select event_object_schema, event_object_table, trigger_name,
                   event_manipulation, action_timing, action_statement
            from information_schema.triggers
            where event_object_schema in ('public','auth')
            order by 1,2,3""")

        q(cur, "FUNCTIONS in public", """
            select p.proname, pg_get_function_identity_arguments(p.oid), p.prosecdef
            from pg_proc p where p.pronamespace='public'::regnamespace order by 1""")

        q(cur, "ENUMS", """
            select t.typname, string_agg(e.enumlabel, ', ' order by e.enumsortorder)
            from pg_type t join pg_enum e on e.enumtypid=t.oid
            join pg_namespace n on n.oid=t.typnamespace
            where n.nspname='public' group by 1 order by 1""")

        q(cur, "STORAGE BUCKETS", """
            select id, name, public, file_size_limit, allowed_mime_types
            from storage.buckets order by 1""")

        q(cur, "STORAGE OBJECT COUNT per bucket", """
            select bucket_id, count(*) from storage.objects group by 1 order by 1""")

        # auth.users summary - counts only, no emails/phones/hashes
        q(cur, "AUTH USERS: total", "select count(*) from auth.users")
        q(cur, "AUTH IDENTITIES by provider", """
            select provider, count(*) from auth.identities group by 1 order by 1""")
        q(cur, "AUTH USERS: with email / with phone / with both", """
            select count(*) filter (where email is not null),
                   count(*) filter (where phone is not null),
                   count(*) filter (where email is not null and phone is not null)
            from auth.users""")
        q(cur, "AUTH USERS: with >1 identity", """
            select count(*) from (select user_id from auth.identities
              group by 1 having count(*)>1) x""")

        # exact row counts for public tables
        cur.execute("select relname from pg_class c join pg_namespace n on n.oid=c.relnamespace "
                    "where n.nspname='public' and c.relkind in ('r','p') order by 1")
        tables = [r[0] for r in cur.fetchall()]
        print("\n=== EXACT ROW COUNTS ===")
        for t in tables:
            cur.execute(psycopg.sql.SQL("select count(*) from public.{}").format(psycopg.sql.Identifier(t)))
            print(f"{t}: {cur.fetchone()[0]}")
