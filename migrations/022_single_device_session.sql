-- ============================================================================
-- Migration 022: single-device login (profiles.active_session_id)
-- Safe & additive. One user may have only one active auth session at a time.
-- Run this in Supabase Dashboard -> SQL Editor (or apply via the backend).
-- ============================================================================

ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS active_session_id uuid NULL;

COMMENT ON COLUMN public.profiles.active_session_id IS
    'Supabase auth session_id of the currently allowed device. Other sessions are rejected.';

-- Users can UPDATE their own profile row. Block client-side changes to the
-- active session so a kicked device cannot restore itself. Service-role writes
-- (auth.uid() IS NULL) from the backend are allowed.
CREATE OR REPLACE FUNCTION public.prevent_active_session_self_update()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.active_session_id IS DISTINCT FROM OLD.active_session_id
       AND auth.uid() IS NOT NULL THEN
        RAISE EXCEPTION 'active_session_id can only be changed by the backend';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS prevent_active_session_self_update ON public.profiles;
CREATE TRIGGER prevent_active_session_self_update
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.prevent_active_session_self_update();
