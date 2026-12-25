-- ============================================================================
-- Migration 023: Keep payment records when a user account is deleted
-- Safe & additive. Run once in Supabase SQL Editor before using DELETE /api/v1/user/me.
-- ============================================================================

-- 1) Snapshot buyer identity on payments so records stay readable after account deletion.
ALTER TABLE public.payments
    ADD COLUMN IF NOT EXISTS buyer_name text,
    ADD COLUMN IF NOT EXISTS buyer_email text,
    ADD COLUMN IF NOT EXISTS buyer_mobile text;

-- Backfill snapshots from current profiles where possible.
UPDATE public.payments p
SET
    buyer_name = COALESCE(
        p.buyer_name,
        NULLIF(btrim(concat_ws(' ', pr.first_name, pr.last_name)), ''),
        pr.email
    ),
    buyer_email = COALESCE(p.buyer_email, pr.email),
    buyer_mobile = COALESCE(p.buyer_mobile, pr.mobile)
FROM public.profiles pr
WHERE p.user_id = pr.id
  AND (p.buyer_name IS NULL OR p.buyer_email IS NULL OR p.buyer_mobile IS NULL);

-- 2) Keep payment rows when auth.users is deleted.
ALTER TABLE public.payments
    ALTER COLUMN user_id DROP NOT NULL;

DO $$
DECLARE
    fk_name text;
BEGIN
    SELECT con.conname
    INTO fk_name
    FROM pg_constraint con
    JOIN pg_class rel ON rel.oid = con.conrelid
    JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
    WHERE nsp.nspname = 'public'
      AND rel.relname = 'payments'
      AND con.contype = 'f'
      AND pg_get_constraintdef(con.oid) ILIKE '%user_id%';

    IF fk_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.payments DROP CONSTRAINT %I', fk_name);
    END IF;
END $$;

ALTER TABLE public.payments DROP CONSTRAINT IF EXISTS payments_user_id_fkey;
ALTER TABLE public.payments
    ADD CONSTRAINT payments_user_id_fkey
    FOREIGN KEY (user_id) REFERENCES auth.users(id) ON DELETE SET NULL;

-- 3) Safety: do not cascade-delete product content if a user row is removed.
--    The delete-account API reassigns these rows to an admin first.
DO $$
DECLARE
    rec record;
    fk_name text;
BEGIN
    FOR rec IN
        SELECT *
        FROM (
            VALUES
                ('circulars', 'uploaded_by'),
                ('labs', 'uploaded_by'),
                ('tests', 'uploaded_by'),
                ('acceptance_criteria', 'uploaded_by')
        ) AS t(table_name, column_name)
    LOOP
        SELECT con.conname
        INTO fk_name
        FROM pg_constraint con
        JOIN pg_class rel ON rel.oid = con.conrelid
        JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
        JOIN pg_attribute att ON att.attrelid = rel.oid AND att.attnum = ANY (con.conkey)
        WHERE nsp.nspname = 'public'
          AND rel.relname = rec.table_name
          AND con.contype = 'f'
          AND att.attname = rec.column_name
        LIMIT 1;

        IF fk_name IS NOT NULL THEN
            EXECUTE format('ALTER TABLE public.%I DROP CONSTRAINT %I', rec.table_name, fk_name);
        END IF;

        EXECUTE format(
            'ALTER TABLE public.%I ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES auth.users(id) ON DELETE RESTRICT',
            rec.table_name,
            rec.table_name || '_' || rec.column_name || '_fkey',
            rec.column_name
        );
    END LOOP;
END $$;
