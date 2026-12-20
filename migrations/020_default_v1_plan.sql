-- ============================================================================
-- Migration 020: Default v1 plan for every user
-- Safe & additive. Inserts one free default plan that unlocks data_version 1,
-- grants it to every existing user, and auto-grants it to new users.
-- Run this in Supabase Dashboard -> SQL Editor (or apply via the backend).
-- ============================================================================

ALTER TABLE public.plans
    ADD COLUMN IF NOT EXISTS is_default boolean NOT NULL DEFAULT false;

CREATE UNIQUE INDEX IF NOT EXISTS plans_one_default_idx
    ON public.plans ((is_default))
    WHERE is_default = true;

INSERT INTO public.plans (
    code,
    name,
    description,
    project_category_id,
    unlocks_versions,
    requires_version,
    price_paise,
    currency,
    duration_days,
    is_active,
    is_default
)
VALUES (
    'default_v1',
    'Default Plan',
    'Included for every user. Unlocks v1 APIs and content across all project categories.',
    NULL,
    ARRAY[1],
    NULL,
    0,
    'INR',
    3650,
    true,
    true
)
ON CONFLICT (code) DO UPDATE
SET
    name = EXCLUDED.name,
    description = EXCLUDED.description,
    project_category_id = EXCLUDED.project_category_id,
    unlocks_versions = EXCLUDED.unlocks_versions,
    requires_version = EXCLUDED.requires_version,
    price_paise = EXCLUDED.price_paise,
    duration_days = EXCLUDED.duration_days,
    is_active = true,
    is_default = true,
    updated_at = now();

-- Grant the default plan to every existing profile that does not already have it.
INSERT INTO public.user_entitlements (
    user_id,
    plan_id,
    payment_id,
    project_category_id,
    unlocked_versions,
    starts_at,
    expires_at,
    status
)
SELECT
    p.id,
    pl.id,
    NULL,
    pl.project_category_id,
    pl.unlocks_versions,
    now(),
    now() + make_interval(days => pl.duration_days),
    'active'
FROM public.profiles p
CROSS JOIN public.plans pl
WHERE pl.is_default = true
  AND NOT EXISTS (
      SELECT 1
      FROM public.user_entitlements e
      WHERE e.user_id = p.id
        AND e.plan_id = pl.id
        AND e.status = 'active'
        AND e.expires_at > now()
  );

CREATE OR REPLACE FUNCTION public.grant_default_plan()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public'
AS $$
DECLARE
    default_plan public.plans%ROWTYPE;
BEGIN
    SELECT *
    INTO default_plan
    FROM public.plans
    WHERE is_default = true
      AND is_active = true
    LIMIT 1;

    IF default_plan.id IS NULL THEN
        RETURN NEW;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM public.user_entitlements e
        WHERE e.user_id = NEW.id
          AND e.plan_id = default_plan.id
          AND e.status = 'active'
          AND e.expires_at > now()
    ) THEN
        INSERT INTO public.user_entitlements (
            user_id,
            plan_id,
            payment_id,
            project_category_id,
            unlocked_versions,
            starts_at,
            expires_at,
            status
        )
        VALUES (
            NEW.id,
            default_plan.id,
            NULL,
            default_plan.project_category_id,
            default_plan.unlocks_versions,
            now(),
            now() + make_interval(days => default_plan.duration_days),
            'active'
        );
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS grant_default_plan_on_profile ON public.profiles;
CREATE TRIGGER grant_default_plan_on_profile
    AFTER INSERT ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.grant_default_plan();
