"""Live role_permissions catalog.

Fetched from Supabase on 2026-12-12.
role_permissions stores only (role, permission).
admin is not a row in this table: has_permission() returns true for every
permission when profiles.role is admin.
DEFAULT_GRANTS is the live row set and is what Reset restores.
PERMISSION_CATALOG is every permission named by a live RLS policy or by an
existing role_permissions row, so the admin screen can grant one that is
currently unchecked.
"""

from typing import Dict, List, Tuple

ASSIGNABLE_ROLES: Tuple[str, ...] = ("guest", "maintainer", "consumer", "viewer")

# Exact live rows at the time this catalog was taken.
DEFAULT_GRANTS: Dict[str, Tuple[str, ...]] = {
    "guest": (
        "chapter_items.see_date_added",
        "chapters.see_date_added",
        "chapters.see_description",
        "labs.view",
    ),
    "maintainer": (
        "acceptance_criteria.access",
        "acceptance_criteria.create",
        "acceptance_criteria.edit",
        "chapter_item_details.create",
        "chapter_item_details.edit",
        "chapter_items.create",
        "chapter_items.edit",
        "chapter_items.see_date_added",
        "chapters.create",
        "chapters.edit",
        "chapters.see_date_added",
        "chapters.see_description",
        "circular_refs.manage",
        "circulars.create",
        "circulars.edit",
        "circulars.see_uploader",
        "code_refs.manage",
        "codes.create",
        "codes.edit",
        "codes.see_uploader",
        "codes.view",
        "labs.create",
        "labs.edit",
        "labs.view",
        "quiz_questions.manage",
        "sor_categories.manage",
        "test_refs.manage",
        "tests.access",
        "tests.create",
        "tests.edit",
        "tools.create",
        "tools.edit",
        "tools.view",
    ),
    "consumer": (
        "codes.view",
        "labs.view",
        "tools.view",
    ),
    "viewer": ("labs.view",),
}

# Permissions used by RLS that are not in the current default rows.
_POLICY_ONLY: Tuple[str, ...] = (
    "acceptance_criteria.delete",
    "ai_settings.edit",
    "ai_settings.view",
    "analytics.view",
    "chapter_item_details.delete",
    "chapter_items.delete",
    "chapter_items.manage",
    "chapters.delete",
    "chapters.manage",
    "circulars.delete",
    "codes.delete",
    "feedback.manage",
    "feedback.view",
    "important_links.manage",
    "labs.delete",
    "mailjet_settings.edit",
    "mailjet_settings.view",
    "messages.manage",
    "messages.view",
    "tests.delete",
    "tools.delete",
)

PERMISSION_CATALOG: Tuple[str, ...] = tuple(
    sorted(
        {
            permission
            for grants in DEFAULT_GRANTS.values()
            for permission in grants
        }
        | set(_POLICY_ONLY)
    )
)

KNOWN_PERMISSIONS = frozenset(PERMISSION_CATALOG)


def permission_group(permission: str) -> str:
    return permission.split(".", 1)[0]
