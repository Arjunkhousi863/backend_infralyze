-- ============================================================================
-- Migration 002: feedback_requests
-- Verified against live Supabase on 2026-12-08.
-- Table ALREADY EXISTS — do NOT recreate it or replace RLS policies.
-- This file is documentation + optional additive indexes only.
-- ============================================================================

-- Live columns (confirmed):
--   id uuid PK DEFAULT gen_random_uuid()
--   name text NOT NULL
--   email text NOT NULL
--   type text NOT NULL DEFAULT 'feedback'
--       CHECK (type IN ('feedback', 'bug', 'feature'))
--   message text NOT NULL
--   submitted_by uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL
--   status text NOT NULL DEFAULT 'new'
--       CHECK (status IN ('new', 'read', 'resolved'))
--   created_at timestamptz NOT NULL DEFAULT now()
--
-- Live trigger (confirmed):
--   aaa_divert_for_review BEFORE DELETE OR UPDATE
--     => divert_for_review('', 'feedback.manage', 'feedback.manage')
--
-- Live RLS policies (confirmed — keep these):
--   INSERT  "Anyone can submit feedback"          TO anon, authenticated  WITH CHECK (true)
--   SELECT  "rbac select feedback.view"           TO authenticated        USING (has_permission('feedback.view'))
--   UPDATE  "rbac update feedback.manage"         TO authenticated        USING/WITH CHECK (has_permission('feedback.manage'))
--   DELETE  "rbac delete feedback.manage"         TO authenticated        USING (has_permission('feedback.manage'))
--
-- Backend APIs use the service role (bypasses RLS). When auth.uid() is null,
-- divert_for_review applies UPDATE/DELETE immediately (no change-request divert).

-- Optional indexes (safe if missing). Skip if you do not want them.
CREATE INDEX IF NOT EXISTS feedback_requests_created_at_idx
    ON public.feedback_requests (created_at DESC);

CREATE INDEX IF NOT EXISTS feedback_requests_status_idx
    ON public.feedback_requests (status, created_at DESC);
