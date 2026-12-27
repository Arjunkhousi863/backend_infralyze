-- ============================================================================
-- Migration 025: Plans are global; SOR category scope lives in access rules
-- Additive / safe. Keeps project_category_id columns for old rows, but new
-- access is decided by plan_access_rules.
-- Run after 024_plan_access_rules.sql.
-- ============================================================================

-- Convert any old category-scoped plan into a partial SOR access rule.
INSERT INTO public.plan_access_rules (plan_id, section, scope)
SELECT p.id, 'sors', 'partial'
FROM public.plans p
WHERE p.project_category_id IS NOT NULL
  AND NOT EXISTS (
      SELECT 1
      FROM public.plan_access_rules r
      WHERE r.plan_id = p.id
        AND r.section = 'sors'
  );

INSERT INTO public.plan_access_items (rule_id, resource_id, resource_type)
SELECT r.id, p.project_category_id, 'project_category'
FROM public.plans p
JOIN public.plan_access_rules r
  ON r.plan_id = p.id
 AND r.section = 'sors'
WHERE p.project_category_id IS NOT NULL
ON CONFLICT (rule_id, resource_id) DO NOTHING;

-- New plan writes are global. Keep the columns so old entitlements still load.
UPDATE public.plans
SET project_category_id = NULL,
    updated_at = now()
WHERE project_category_id IS NOT NULL;

UPDATE public.user_entitlements
SET project_category_id = NULL
WHERE project_category_id IS NOT NULL;
