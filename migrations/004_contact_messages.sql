-- ============================================================================
-- Migration 004: contact_messages
-- Verified against live Supabase on 2026-12-08.
-- Table ALREADY EXISTS — do NOT recreate it or replace RLS policies.
-- This file documents the live schema used by the Contact Messages APIs.
-- ============================================================================

-- Live columns (confirmed):
--   id uuid PK DEFAULT gen_random_uuid()
--   name text NOT NULL
--   email text NOT NULL
--   subject text NOT NULL
--   message text NOT NULL
--   submitted_by uuid NULL REFERENCES auth.users(id) ON DELETE SET NULL
--   status text NOT NULL DEFAULT 'new'
--       CHECK (status IN ('new', 'read', 'resolved'))
--   created_at timestamptz NOT NULL DEFAULT now()
--   screenshot_path text NULL
--
-- Live trigger (confirmed):
--   aaa_divert_for_review BEFORE DELETE OR UPDATE
--     => divert_for_review('', 'messages.manage', 'messages.manage')
--
-- Live RLS policies (confirmed — keep these):
--   INSERT  "Anyone can submit a contact message"
--           TO anon, authenticated WITH CHECK (true)
--   SELECT  "rbac select messages.view"
--           TO authenticated USING (has_permission('messages.view'))
--   UPDATE  "rbac update messages.manage"
--           TO authenticated USING/WITH CHECK (has_permission('messages.manage'))
--   DELETE  "rbac delete messages.manage"
--           TO authenticated USING (has_permission('messages.manage'))
--
-- Storage bucket (confirmed):
--   contact-attachments (private)
--   INSERT open to anyone for this bucket
--   SELECT/DELETE gated by messages.view / messages.manage
--
-- Backend APIs use the service role (bypasses RLS). When auth.uid() is null,
-- divert_for_review applies UPDATE/DELETE immediately.

-- Optional indexes (safe if missing).
CREATE INDEX IF NOT EXISTS contact_messages_created_at_idx
    ON public.contact_messages (created_at DESC);

CREATE INDEX IF NOT EXISTS contact_messages_status_idx
    ON public.contact_messages (status, created_at DESC);
