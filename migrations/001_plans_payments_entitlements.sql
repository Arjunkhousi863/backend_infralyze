-- ============================================================================
-- Migration 001: Versioned Plans, Razorpay Payments & Time-Based Entitlements
-- Safe & Additive ONLY: Does NOT drop or modify any existing data.
-- Run this in Supabase Dashboard -> SQL Editor.
-- ============================================================================

-- 1. Tag existing content tables with data_version (existing rows default to v1)
ALTER TABLE public.chapters            ADD COLUMN IF NOT EXISTS data_version integer NOT NULL DEFAULT 1 CHECK (data_version >= 1);
ALTER TABLE public.chapter_items       ADD COLUMN IF NOT EXISTS data_version integer NOT NULL DEFAULT 1 CHECK (data_version >= 1);
ALTER TABLE public.chapter_item_tests  ADD COLUMN IF NOT EXISTS data_version integer NOT NULL DEFAULT 1 CHECK (data_version >= 1);
ALTER TABLE public.tests               ADD COLUMN IF NOT EXISTS data_version integer NOT NULL DEFAULT 1 CHECK (data_version >= 1);
ALTER TABLE public.circulars           ADD COLUMN IF NOT EXISTS data_version integer NOT NULL DEFAULT 1 CHECK (data_version >= 1);
ALTER TABLE public.codes               ADD COLUMN IF NOT EXISTS data_version integer NOT NULL DEFAULT 1 CHECK (data_version >= 1);
ALTER TABLE public.acceptance_criteria ADD COLUMN IF NOT EXISTS data_version integer NOT NULL DEFAULT 1 CHECK (data_version >= 1);

CREATE INDEX IF NOT EXISTS chapters_data_version_idx      ON public.chapters (project_category_id, data_version);
CREATE INDEX IF NOT EXISTS chapter_items_data_version_idx ON public.chapter_items (chapter_id, data_version);
CREATE INDEX IF NOT EXISTS circulars_data_version_idx     ON public.circulars (data_version);
CREATE INDEX IF NOT EXISTS codes_data_version_idx         ON public.codes (data_version);
CREATE INDEX IF NOT EXISTS tests_data_version_idx         ON public.tests (data_version);

-- 2. Admin-managed Plans table
--    project_category_id IS NULL  => applies to global/shared content (circulars, codes, tests, etc.)
--    project_category_id IS NOT NULL => scoped to a specific project_category (e.g. Roads v1, Roads v2 upgrade)
CREATE TABLE IF NOT EXISTS public.plans (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code                text NOT NULL UNIQUE,
    name                text NOT NULL,
    description         text,
    project_category_id uuid REFERENCES public.project_categories(id) ON DELETE SET NULL,
    unlocks_versions    integer[] NOT NULL CHECK (array_length(unlocks_versions, 1) >= 1),
    requires_version    integer CHECK (requires_version IS NULL OR requires_version >= 1),
    price_paise         integer NOT NULL CHECK (price_paise >= 0),
    currency            text NOT NULL DEFAULT 'INR',
    duration_days       integer NOT NULL CHECK (duration_days >= 1),
    is_active           boolean NOT NULL DEFAULT true,
    created_by          uuid REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now()
);

-- 3. Razorpay Payments audit table
CREATE TABLE IF NOT EXISTS public.payments (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id              uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    plan_id              uuid NOT NULL REFERENCES public.plans(id) ON DELETE RESTRICT,
    razorpay_order_id    text NOT NULL UNIQUE,
    razorpay_payment_id  text UNIQUE,
    razorpay_signature   text,
    amount_paise         integer NOT NULL CHECK (amount_paise >= 0),
    currency             text NOT NULL DEFAULT 'INR',
    status               text NOT NULL DEFAULT 'created'
                         CHECK (status IN ('created', 'paid', 'failed', 'refunded')),
    failure_reason       text,
    created_at           timestamptz NOT NULL DEFAULT now(),
    paid_at              timestamptz
);

CREATE INDEX IF NOT EXISTS payments_user_id_idx ON public.payments (user_id, created_at DESC);

-- 4. Time-based User Entitlements (per category + unlocked versions)
CREATE TABLE IF NOT EXISTS public.user_entitlements (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    plan_id             uuid NOT NULL REFERENCES public.plans(id) ON DELETE RESTRICT,
    payment_id          uuid REFERENCES public.payments(id) ON DELETE SET NULL,
    project_category_id uuid REFERENCES public.project_categories(id) ON DELETE SET NULL,
    unlocked_versions   integer[] NOT NULL CHECK (array_length(unlocked_versions, 1) >= 1),
    starts_at           timestamptz NOT NULL DEFAULT now(),
    expires_at          timestamptz NOT NULL,
    status              text NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'expired', 'revoked')),
    created_at          timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS user_entitlements_user_active_idx
    ON public.user_entitlements (user_id, status, expires_at DESC);

-- 5. Enable Row Level Security (matching all other public tables)
ALTER TABLE public.plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_entitlements ENABLE ROW LEVEL SECURITY;

-- Policies for plans
DROP POLICY IF EXISTS "Anyone can view active plans" ON public.plans;
CREATE POLICY "Anyone can view active plans"
    ON public.plans FOR SELECT
    TO anon, authenticated
    USING (is_active = true OR public.is_admin());

DROP POLICY IF EXISTS "Admins can manage plans" ON public.plans;
CREATE POLICY "Admins can manage plans"
    ON public.plans FOR ALL
    TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

-- Policies for payments
DROP POLICY IF EXISTS "Users can view their own payments" ON public.payments;
CREATE POLICY "Users can view their own payments"
    ON public.payments FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id OR public.is_admin());

-- Policies for user_entitlements
DROP POLICY IF EXISTS "Users can view their own entitlements" ON public.user_entitlements;
CREATE POLICY "Users can view their own entitlements"
    ON public.user_entitlements FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id OR public.is_admin());

DROP POLICY IF EXISTS "Admins can manage entitlements" ON public.user_entitlements;
CREATE POLICY "Admins can manage entitlements"
    ON public.user_entitlements FOR ALL
    TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());
