-- ============================================================================
-- Migration 024: Plan access rules for whole sections or selected rows
-- Additive. Existing content stays open until an admin attaches it to a plan.
-- Run in Supabase SQL Editor.
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.plan_access_rules (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    plan_id     uuid NOT NULL REFERENCES public.plans(id) ON DELETE CASCADE,
    section     text NOT NULL
                CHECK (section IN (
                    'sors',
                    'chapters',
                    'chapter_items',
                    'circulars',
                    'tests',
                    'labs',
                    'acceptance_criteria'
                )),
    scope       text NOT NULL CHECK (scope IN ('section', 'partial')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (plan_id, section)
);

CREATE TABLE IF NOT EXISTS public.plan_access_items (
    rule_id        uuid NOT NULL REFERENCES public.plan_access_rules(id) ON DELETE CASCADE,
    resource_id    uuid NOT NULL,
    resource_type  text NOT NULL
                   CHECK (resource_type IN (
                       'project_category',
                       'chapter',
                       'chapter_item',
                       'circular',
                       'test',
                       'lab',
                       'acceptance_criteria'
                   )),
    PRIMARY KEY (rule_id, resource_id)
);

CREATE INDEX IF NOT EXISTS plan_access_rules_plan_id_idx
    ON public.plan_access_rules (plan_id);
CREATE INDEX IF NOT EXISTS plan_access_items_resource_idx
    ON public.plan_access_items (resource_type, resource_id);

ALTER TABLE public.plan_access_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.plan_access_items ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Anyone can view plan access rules" ON public.plan_access_rules;
CREATE POLICY "Anyone can view plan access rules"
    ON public.plan_access_rules FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS "Admins can manage plan access rules" ON public.plan_access_rules;
CREATE POLICY "Admins can manage plan access rules"
    ON public.plan_access_rules FOR ALL
    TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

DROP POLICY IF EXISTS "Anyone can view plan access items" ON public.plan_access_items;
CREATE POLICY "Anyone can view plan access items"
    ON public.plan_access_items FOR SELECT
    TO anon, authenticated
    USING (true);

DROP POLICY IF EXISTS "Admins can manage plan access items" ON public.plan_access_items;
CREATE POLICY "Admins can manage plan access items"
    ON public.plan_access_items FOR ALL
    TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

GRANT SELECT ON public.plan_access_rules TO anon, authenticated;
GRANT SELECT ON public.plan_access_items TO anon, authenticated;
GRANT ALL ON public.plan_access_rules TO service_role;
GRANT ALL ON public.plan_access_items TO service_role;
