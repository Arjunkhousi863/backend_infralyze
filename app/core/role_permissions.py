"""Role permission catalog.

role_permissions stores only (role, permission).
admin is not a row in this table: has_permission() returns true for every
permission when profiles.role is admin, and the API does the same.
DEFAULT_GRANTS is the live row set fetched on 2026-12-12 and is what Reset restores.
PERMISSION_SECTIONS lists every permission the admin screen can grant, grouped by
section. It covers every permission named by a live RLS policy, every existing
role_permissions row, and the permissions the API checks.
Managing users and the role permission screen itself stay admin-only and are
not part of the catalog.
"""

from typing import Dict, FrozenSet, List, Tuple, TypedDict

ASSIGNABLE_ROLES: Tuple[str, ...] = ("guest", "viewer", "consumer", "maintainer")


class PermissionDef(TypedDict):
    permission: str
    label: str
    description: str


class SectionDef(TypedDict):
    key: str
    label: str
    description: str
    permissions: List[PermissionDef]


def _p(permission: str, label: str, description: str) -> PermissionDef:
    return {"permission": permission, "label": label, "description": description}


PERMISSION_SECTIONS: Tuple[SectionDef, ...] = (
    {
        "key": "chapters",
        "label": "Chapters",
        "description": "Chapters shown after a project category is selected.",
        "permissions": [
            _p("chapters.create", "Create", "Add new chapters."),
            _p("chapters.edit", "Edit", "Change existing chapters."),
            _p("chapters.delete", "Delete", "Remove chapters."),
            _p("chapters.manage", "Manage", "Full control of chapters, including the admin chapter list."),
            _p("chapters.see_date_added", "See date added", "Show the date a chapter was added."),
            _p("chapters.see_description", "See description", "Show chapter descriptions."),
        ],
    },
    {
        "key": "chapter_items",
        "label": "Chapter Items",
        "description": "Items listed inside a chapter.",
        "permissions": [
            _p("chapter_items.create", "Create", "Add new chapter items."),
            _p("chapter_items.edit", "Edit", "Change existing chapter items."),
            _p("chapter_items.delete", "Delete", "Remove chapter items."),
            _p("chapter_items.manage", "Manage", "Full control of chapter items, including the admin item list."),
            _p("chapter_items.see_date_added", "See date added", "Show the date an item was added."),
        ],
    },
    {
        "key": "chapter_item_details",
        "label": "Chapter Item Details",
        "description": "Tests linked to a chapter item (frequency, acceptance criteria, reference, remark).",
        "permissions": [
            _p("chapter_item_details.create", "Create", "Link tests to a chapter item."),
            _p("chapter_item_details.edit", "Edit", "Change or replace linked tests."),
            _p("chapter_item_details.delete", "Delete", "Unlink tests from a chapter item."),
        ],
    },
    {
        "key": "tests",
        "label": "Tests",
        "description": "Test master list.",
        "permissions": [
            _p("tests.access", "Access", "Open the admin tests screen."),
            _p("tests.create", "Create", "Add new tests."),
            _p("tests.edit", "Edit", "Change existing tests."),
            _p("tests.delete", "Delete", "Remove tests."),
        ],
    },
    {
        "key": "test_refs",
        "label": "Test References",
        "description": "Test types, test materials, construction operations, and test-on options.",
        "permissions": [
            _p("test_refs.manage", "Manage", "Add, change, and remove test reference lists."),
        ],
    },
    {
        "key": "acceptance_criteria",
        "label": "Acceptance Criteria",
        "description": "Acceptance criteria records.",
        "permissions": [
            _p("acceptance_criteria.access", "Access", "Open the admin acceptance criteria screen."),
            _p("acceptance_criteria.create", "Create", "Add acceptance criteria."),
            _p("acceptance_criteria.edit", "Edit", "Change acceptance criteria."),
            _p("acceptance_criteria.delete", "Delete", "Remove acceptance criteria."),
        ],
    },
    {
        "key": "sor_categories",
        "label": "Project Categories (SOR)",
        "description": "Project categories shown on the home screen.",
        "permissions": [
            _p("sor_categories.manage", "Manage", "Add, change, reorder, and remove project categories."),
        ],
    },
    {
        "key": "circulars",
        "label": "Circulars",
        "description": "Circular documents.",
        "permissions": [
            _p("circulars.create", "Create", "Upload new circulars."),
            _p("circulars.edit", "Edit", "Change existing circulars."),
            _p("circulars.delete", "Delete", "Remove circulars."),
            _p("circulars.see_uploader", "See uploader", "Show who uploaded a circular."),
        ],
    },
    {
        "key": "circular_refs",
        "label": "Circular Categories & Issuers",
        "description": "Category and issuer lists used by circulars.",
        "permissions": [
            _p("circular_refs.manage", "Manage", "Add, change, and remove circular categories and issuers."),
        ],
    },
    {
        "key": "codes",
        "label": "Codes",
        "description": "Code documents.",
        "permissions": [
            _p("codes.view", "View", "Open and read codes."),
            _p("codes.create", "Create", "Upload new codes."),
            _p("codes.edit", "Edit", "Change existing codes."),
            _p("codes.delete", "Delete", "Remove codes."),
            _p("codes.see_uploader", "See uploader", "Show who uploaded a code."),
        ],
    },
    {
        "key": "code_refs",
        "label": "Code Categories & Issuers",
        "description": "Category and issuer lists used by codes.",
        "permissions": [
            _p("code_refs.manage", "Manage", "Add, change, and remove code categories and issuers."),
        ],
    },
    {
        "key": "labs",
        "label": "Labs",
        "description": "Private and government labs directory.",
        "permissions": [
            _p("labs.view", "View", "See the labs directory."),
            _p("labs.create", "Create", "Add new labs."),
            _p("labs.edit", "Edit", "Change labs and their display order."),
            _p("labs.delete", "Delete", "Remove labs."),
        ],
    },
    {
        "key": "tools",
        "label": "Tools",
        "description": "Tool listings.",
        "permissions": [
            _p("tools.view", "View", "See tool listings."),
            _p("tools.create", "Create", "Add new tools."),
            _p("tools.edit", "Edit", "Change existing tools."),
            _p("tools.delete", "Delete", "Remove tools."),
        ],
    },
    {
        "key": "important_links",
        "label": "Important Links",
        "description": "Useful external links.",
        "permissions": [
            _p("important_links.manage", "Manage", "Add, change, and remove important links."),
        ],
    },
    {
        "key": "quiz_questions",
        "label": "Quiz Questions",
        "description": "Questions used in the knowledge test.",
        "permissions": [
            _p("quiz_questions.manage", "Manage", "Add, change, and remove quiz questions."),
        ],
    },
    {
        "key": "quiz_settings",
        "label": "Quiz Settings",
        "description": "Quiz title, description, and questions per test.",
        "permissions": [
            _p("quiz_settings.view", "View", "Open the admin quiz settings."),
            _p("quiz_settings.edit", "Edit", "Change quiz settings."),
        ],
    },
    {
        "key": "quiz_attempts",
        "label": "Quiz Attempts",
        "description": "Every user's and guest's quiz attempts.",
        "permissions": [
            _p("quiz_attempts.view", "View", "See all quiz attempts."),
        ],
    },
    {
        "key": "feedback",
        "label": "Feedback",
        "description": "Feedback sent by users.",
        "permissions": [
            _p("feedback.view", "View", "Read submitted feedback."),
            _p("feedback.manage", "Manage", "Update status of and delete feedback."),
        ],
    },
    {
        "key": "messages",
        "label": "Contact Messages",
        "description": "Messages sent from the contact form.",
        "permissions": [
            _p("messages.view", "View", "Read contact messages."),
            _p("messages.manage", "Manage", "Update status of and delete contact messages."),
        ],
    },
    {
        "key": "analytics",
        "label": "Analytics",
        "description": "Dashboard, page views, and sign-in activity.",
        "permissions": [
            _p("analytics.view", "View", "Open analytics dashboards."),
        ],
    },
    {
        "key": "billing",
        "label": "Billing & Plans",
        "description": "Subscription plans, payments, and user entitlements.",
        "permissions": [
            _p("billing.view", "View", "See plans, payments, entitlements, and billing summary."),
            _p("billing.manage", "Manage plans", "Create, change, and delete subscription plans."),
        ],
    },
    {
        "key": "changes",
        "label": "Change Review",
        "description": "Approval flow for content edits made by non-admins.",
        "permissions": [
            _p(
                "changes.bypass_review",
                "Bypass review",
                "Content edits apply immediately instead of waiting for admin approval.",
            ),
        ],
    },
    {
        "key": "ai_settings",
        "label": "AI Settings",
        "description": "AI assistant configuration.",
        "permissions": [
            _p("ai_settings.view", "View", "Open AI settings."),
            _p("ai_settings.edit", "Edit", "Change AI settings."),
        ],
    },
    {
        "key": "mailjet_settings",
        "label": "Mailjet Settings",
        "description": "Email delivery configuration.",
        "permissions": [
            _p("mailjet_settings.view", "View", "Open Mailjet settings."),
            _p("mailjet_settings.edit", "Edit", "Change Mailjet settings."),
        ],
    },
)

# Guests are signed-out visitors, so they can only get display options.
GUEST_ALLOWED: FrozenSet[str] = frozenset(
    {
        "chapters.see_date_added",
        "chapters.see_description",
        "chapter_items.see_date_added",
        "labs.view",
    }
)

# Exact live rows at the time the catalog was taken.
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

PERMISSION_CATALOG: Tuple[str, ...] = tuple(
    item["permission"] for section in PERMISSION_SECTIONS for item in section["permissions"]
)

KNOWN_PERMISSIONS = frozenset(PERMISSION_CATALOG)

# Change-request table -> permissions that allow filing a change on it.
TABLE_WRITE_PERMISSIONS: Dict[str, Dict[str, Tuple[str, ...]]] = {}


def _crud(prefix: str, *, manage: bool = False) -> Dict[str, Tuple[str, ...]]:
    extra = (f"{prefix}.manage",) if manage else ()
    return {
        "insert": (f"{prefix}.create",) + extra,
        "update": (f"{prefix}.edit",) + extra,
        "delete": (f"{prefix}.delete",) + extra,
        "replace": (f"{prefix}.edit",) + extra,
    }


def _all(permission: str) -> Dict[str, Tuple[str, ...]]:
    return {action: (permission,) for action in ("insert", "update", "delete", "replace")}


TABLE_WRITE_PERMISSIONS.update(
    {
        "acceptance_criteria": _crud("acceptance_criteria"),
        "ai_settings": _all("ai_settings.edit"),
        "chapter_item_tests": _crud("chapter_item_details"),
        "chapter_items": _crud("chapter_items", manage=True),
        "chapters": _crud("chapters", manage=True),
        "circular_categories": _all("circular_refs.manage"),
        "circular_issuers": _all("circular_refs.manage"),
        "circulars": _crud("circulars"),
        "code_categories": _all("code_refs.manage"),
        "code_issuers": _all("code_refs.manage"),
        "codes": _crud("codes"),
        "construction_operations": _all("test_refs.manage"),
        "contact_messages": _all("messages.manage"),
        "feedback_requests": _all("feedback.manage"),
        "important_links": _all("important_links.manage"),
        "labs": _crud("labs"),
        "mailjet_settings": _all("mailjet_settings.edit"),
        "project_categories": _all("sor_categories.manage"),
        "quiz_questions": _all("quiz_questions.manage"),
        "test_materials": _all("test_refs.manage"),
        "test_on_options": _all("test_refs.manage"),
        "test_types": _all("test_refs.manage"),
        "tests": _crud("tests"),
        "tool_listings": _crud("tools"),
    }
)


def permission_group(permission: str) -> str:
    return permission.split(".", 1)[0]


def is_assignable(role: str, permission: str) -> bool:
    if permission not in KNOWN_PERMISSIONS:
        return False
    if role == "guest":
        return permission in GUEST_ALLOWED
    return True
