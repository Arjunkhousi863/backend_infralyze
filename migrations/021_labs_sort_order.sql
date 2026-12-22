-- ============================================================================
-- Migration 021: labs.sort_order
-- Safe & additive. Lets admins control the display order of labs.
-- Run this in Supabase Dashboard -> SQL Editor (or apply via the backend).
-- ============================================================================

ALTER TABLE public.labs
    ADD COLUMN IF NOT EXISTS sort_order integer NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS labs_sort_order_idx
    ON public.labs (sort_order, created_at DESC);

-- Backfill newest-first only while every row is still the default 0.
-- Re-running this file after an admin reorder will not overwrite that order.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM public.labs WHERE sort_order <> 0
    ) THEN
        WITH ranked AS (
            SELECT
                id,
                ROW_NUMBER() OVER (ORDER BY created_at DESC, id) - 1 AS new_order
            FROM public.labs
        )
        UPDATE public.labs AS l
        SET sort_order = ranked.new_order
        FROM ranked
        WHERE l.id = ranked.id;
    END IF;
END $$;
