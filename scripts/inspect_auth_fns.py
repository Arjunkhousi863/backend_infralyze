"""Read-only inspection of auth-related Postgres functions."""
import os
from urllib.parse import quote, unquote

import psycopg
from dotenv import load_dotenv

load_dotenv()
u = os.environ["DATABASE_URL"]
s, rest = u.split("://", 1)
cred, host = rest.rsplit("@", 1)
user, _, pw = cred.partition(":")
if pw.startswith("[") and pw.endswith("]"):
    pw = pw[1:-1]
url = f"{s}://{user}:{quote(unquote(pw), safe='')}@{host}"

with psycopg.connect(url, autocommit=False) as conn:
    conn.read_only = True
    with conn.cursor() as cur:
        for fn in ("handle_new_user", "prevent_role_self_escalation", "user_role", "is_admin"):
            cur.execute(
                "select pg_get_functiondef(oid) from pg_proc "
                "where pronamespace='public'::regnamespace and proname=%s",
                (fn,),
            )
            row = cur.fetchone()
            print(f"=== {fn} ===")
            print(row[0] if row else "(not found)")
