-- ============================================================================
-- Migration 005: Quiz settings + guest attempts + answer storage
-- Additive / safe for existing quiz_questions and quiz_attempts data.
-- Run in Supabase SQL Editor.
-- ============================================================================

-- 1) Singleton settings: admin chooses how many questions appear in a test
CREATE TABLE IF NOT EXISTS public.quiz_settings (
    id                  integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    title               text NOT NULL DEFAULT 'Test your knowledge',
    description         text NOT NULL DEFAULT 'Questions on civil engineering quality control.',
    questions_per_test  integer NOT NULL DEFAULT 10
                        CHECK (questions_per_test >= 1 AND questions_per_test <= 100),
    updated_at          timestamptz NOT NULL DEFAULT now()
);

INSERT INTO public.quiz_settings (id, title, description, questions_per_test)
VALUES (1, 'Test your knowledge', 'Questions on civil engineering quality control.', 10)
ON CONFLICT (id) DO NOTHING;

ALTER TABLE public.quiz_settings ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Anyone can view quiz settings" ON public.quiz_settings;
CREATE POLICY "Anyone can view quiz settings"
    ON public.quiz_settings FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS "Admins can manage quiz settings" ON public.quiz_settings;
CREATE POLICY "Admins can manage quiz settings"
    ON public.quiz_settings FOR ALL
    TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

GRANT SELECT ON public.quiz_settings TO anon, authenticated;
GRANT ALL ON public.quiz_settings TO service_role;

-- 2) Allow anonymous attempts and store chosen answers for later answer-key reveal
ALTER TABLE public.quiz_attempts
    ALTER COLUMN user_id DROP NOT NULL;

ALTER TABLE public.quiz_attempts
    ADD COLUMN IF NOT EXISTS guest_token text,
    ADD COLUMN IF NOT EXISTS question_ids uuid[] NOT NULL DEFAULT '{}'::uuid[],
    ADD COLUMN IF NOT EXISTS answers jsonb,
    ADD COLUMN IF NOT EXISTS completed_at timestamptz;

-- Existing rows stay valid; new guest attempts must send a guest_token.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'quiz_attempts_actor_check'
    ) THEN
        ALTER TABLE public.quiz_attempts
            ADD CONSTRAINT quiz_attempts_actor_check
            CHECK (user_id IS NOT NULL OR guest_token IS NOT NULL);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS quiz_attempts_user_id_created_at_idx
    ON public.quiz_attempts (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS quiz_attempts_guest_token_idx
    ON public.quiz_attempts (guest_token)
    WHERE guest_token IS NOT NULL;

-- Keep RLS: authenticated users still only see their own rows.
-- Anonymous persistence goes through the backend service role.
DROP POLICY IF EXISTS "Users can add their own quiz attempts" ON public.quiz_attempts;
CREATE POLICY "Users can add their own quiz attempts"
    ON public.quiz_attempts FOR INSERT
    TO authenticated
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users can view their own quiz attempts" ON public.quiz_attempts;
CREATE POLICY "Users can view their own quiz attempts"
    ON public.quiz_attempts FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id);

GRANT SELECT, INSERT ON public.quiz_attempts TO authenticated;
GRANT ALL ON public.quiz_attempts TO service_role;
