from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from fastapi import HTTPException, status

from app.core.security import CurrentUser
from app.core.supabase import get_supabase_admin
from app.schemas.plan_access import (
    PLAN_ACCESS_SECTIONS,
    UnlockPlanResponse,
    PlanAccessCatalogResponse,
    PlanAccessItemResponse,
    PlanAccessOption,
    PlanAccessOptionsResponse,
    PlanAccessResponse,
    PlanAccessRuleInput,
    PlanAccessRuleResponse,
    PlanAccessUpdateRequest,
)
from app.services.billing_service import (
    _active_versions_map,
    _label_access_items,
    _owned_versions,
    ensure_default_plan_entitlement,
)

_SECTION_TABLE = {
    "circulars": ("circulars", "circular"),
    "tests": ("tests", "test"),
    "labs": ("labs", "lab"),
    "acceptance_criteria": ("acceptance_criteria", "acceptance_criteria"),
    "chapters": ("chapters", "chapter"),
    "chapter_items": ("chapter_items", "chapter_item"),
}

_SOR_TABLES: Tuple[Tuple[str, str], ...] = (
    ("project_categories", "project_category"),
    ("chapters", "chapter"),
    ("chapter_items", "chapter_item"),
)


def plan_required_exception(
    *,
    section: str,
    resource_id: Optional[str],
    login_required: bool,
    plans: List[Dict[str, Any]],
    message: Optional[str] = None,
) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "PLAN_REQUIRED",
            "message": message
            or (
                "Log in and buy a plan to access this content."
                if login_required
                else "Buy a plan to access this content."
            ),
            "section": section,
            "resource_id": resource_id,
            "login_required": login_required,
            "plans": plans,
        },
    )


def _item_id(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("id") or "")
    return str(getattr(item, "id", "") or "")


def _item_version(item: Any) -> Optional[int]:
    value = item.get("data_version") if isinstance(item, dict) else getattr(item, "data_version", None)
    if value is None:
        return None
    return int(value)


def _item_category_id(item: Any) -> Optional[str]:
    value = (
        item.get("project_category_id")
        if isinstance(item, dict)
        else getattr(item, "project_category_id", None)
    )
    return str(value) if value else None


def _item_chapter_id(item: Any) -> Optional[str]:
    value = item.get("chapter_id") if isinstance(item, dict) else getattr(item, "chapter_id", None)
    return str(value) if value else None


@dataclass
class _Rule:
    plan_id: str
    section: str
    scope: str
    resource_ids: Set[str] = field(default_factory=set)
    resource_types: Dict[str, str] = field(default_factory=dict)


@dataclass
class AccessContext:
    user_id: Optional[str]
    role: Optional[str]
    bypass: bool
    owned_plan_ids: Set[str]
    versions_by_cat: Dict[str, Set[int]]
    rules: List[_Rule]
    plans_by_id: Dict[str, Dict[str, Any]]
    chapter_category: Dict[str, str] = field(default_factory=dict)

    def owned_versions(self, category_id: Optional[str] = None) -> Set[int]:
        if self.bypass:
            return set()
        if not self.user_id:
            return {1}
        return _owned_versions(self.versions_by_cat, category_id or "global")

    def version_allowed(self, data_version: Optional[int], category_id: Optional[str] = None) -> bool:
        if self.bypass or data_version is None:
            return True
        return int(data_version) in self.owned_versions(category_id)

    def _covering_rules(
        self,
        section: str,
        resource_id: str,
        parent_ids: Optional[Set[str]] = None,
    ) -> List[_Rule]:
        parents = set(parent_ids or [])
        parents.add(resource_id)
        covering: List[_Rule] = []
        for rule in self.rules:
            if rule.scope == "section":
                if rule.section == section:
                    covering.append(rule)
                elif rule.section == "sors" and section in {"sors", "chapters", "chapter_items"}:
                    covering.append(rule)
                elif rule.section == "chapters" and section in {"chapters", "chapter_items"}:
                    covering.append(rule)
                continue
            if rule.scope != "partial":
                continue
            if rule.section == section and (rule.resource_ids & parents):
                covering.append(rule)
            elif rule.section == "sors" and section in {"sors", "chapters", "chapter_items"} and (
                rule.resource_ids & parents
            ):
                covering.append(rule)
            elif rule.section == "chapters" and section == "chapter_items" and (rule.resource_ids & parents):
                covering.append(rule)
        return covering

    def covering_plans(
        self,
        section: str,
        resource_id: str,
        parent_ids: Optional[Set[str]] = None,
    ) -> List[Dict[str, Any]]:
        plans: List[Dict[str, Any]] = []
        seen: Set[str] = set()
        for rule in self._covering_rules(section, resource_id, parent_ids):
            if rule.plan_id in seen:
                continue
            seen.add(rule.plan_id)
            plan = self.plans_by_id.get(rule.plan_id)
            if not plan:
                continue
            price_paise = int(plan.get("price_paise") or 0)
            plans.append(
                {
                    "id": str(plan["id"]),
                    "code": plan.get("code"),
                    "name": plan.get("name"),
                    "price_paise": price_paise,
                    "price_inr": round(price_paise / 100.0, 2),
                }
            )
        return plans

    def plan_gate_allowed(
        self,
        section: str,
        resource_id: str,
        parent_ids: Optional[Set[str]] = None,
    ) -> bool:
        if self.bypass:
            return True
        covering = self._covering_rules(section, resource_id, parent_ids)
        if not covering:
            return True
        return any(rule.plan_id in self.owned_plan_ids for rule in covering)

    def can_access(
        self,
        section: str,
        resource_id: str,
        data_version: Optional[int] = None,
        category_id: Optional[str] = None,
        parent_ids: Optional[Set[str]] = None,
    ) -> bool:
        if not self.version_allowed(data_version, category_id):
            return False
        return self.plan_gate_allowed(section, resource_id, parent_ids)

    def locked_section_names(self) -> List[str]:
        locked: List[str] = []
        for section in PLAN_ACCESS_SECTIONS:
            section_rules = [
                rule for rule in self.rules if rule.section == section and rule.scope == "section"
            ]
            if section == "sors":
                section_rules.extend(
                    rule
                    for rule in self.rules
                    if rule.section in {"chapters", "chapter_items"} and rule.scope == "section"
                )
            if section_rules and not any(rule.plan_id in self.owned_plan_ids for rule in section_rules):
                if not self.bypass:
                    locked.append(section)
        return locked

    def unlocked_section_names(self) -> List[str]:
        locked = set(self.locked_section_names())
        return [section for section in PLAN_ACCESS_SECTIONS if section not in locked]


def _load_active_plans() -> Dict[str, Dict[str, Any]]:
    admin = get_supabase_admin()
    try:
        rows = admin.table("plans").select("*").eq("is_active", True).execute().data or []
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {str(row["id"]): row for row in rows}


def _load_rules(active_plan_ids: Iterable[str]) -> List[_Rule]:
    plan_ids = [plan_id for plan_id in active_plan_ids if plan_id]
    if not plan_ids:
        return []
    admin = get_supabase_admin()
    try:
        rule_rows = (
            admin.table("plan_access_rules").select("*").in_("plan_id", plan_ids).execute().data or []
        )
    except Exception as exc:
        detail = str(exc).lower()
        if "plan_access_rules" in detail or "does not exist" in detail or "42p01" in detail:
            return []
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if not rule_rows:
        return []
    rule_ids = [str(row["id"]) for row in rule_rows]
    try:
        item_rows = (
            admin.table("plan_access_items").select("*").in_("rule_id", rule_ids).execute().data or []
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    items_by_rule: Dict[str, List[Dict[str, Any]]] = {}
    for row in item_rows:
        items_by_rule.setdefault(str(row["rule_id"]), []).append(row)
    rules: List[_Rule] = []
    for row in rule_rows:
        items = items_by_rule.get(str(row["id"]), [])
        rules.append(
            _Rule(
                plan_id=str(row["plan_id"]),
                section=str(row["section"]),
                scope=str(row["scope"]),
                resource_ids={str(item["resource_id"]) for item in items},
                resource_types={str(item["resource_id"]): str(item["resource_type"]) for item in items},
            )
        )
    return rules


def _owned_plan_ids(user_id: str) -> Set[str]:
    admin = get_supabase_admin()
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        rows = (
            admin.table("user_entitlements")
            .select("plan_id")
            .eq("user_id", user_id)
            .eq("status", "active")
            .gt("expires_at", now_iso)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {str(row["plan_id"]) for row in rows if row.get("plan_id")}


def build_access_context(user: Optional[CurrentUser] = None) -> AccessContext:
    plans_by_id = _load_active_plans()
    rules = _load_rules(plans_by_id.keys())
    if user and user.role in ("admin", "maintainer"):
        return AccessContext(
            user_id=user.id,
            role=user.role,
            bypass=True,
            owned_plan_ids=set(plans_by_id),
            versions_by_cat={},
            rules=rules,
            plans_by_id=plans_by_id,
        )
    owned: Set[str] = set()
    versions: Dict[str, Set[int]] = {}
    if user:
        ensure_default_plan_entitlement(user.id)
        owned = _owned_plan_ids(user.id)
        versions = _active_versions_map(user.id)
    return AccessContext(
        user_id=user.id if user else None,
        role=user.role if user else None,
        bypass=False,
        owned_plan_ids=owned,
        versions_by_cat=versions,
        rules=rules,
        plans_by_id=plans_by_id,
    )


def _parent_ids_for_item(section: str, item: Any, ctx: AccessContext) -> Set[str]:
    parents: Set[str] = set()
    resource_id = _item_id(item)
    if resource_id:
        parents.add(resource_id)
    category_id = _item_category_id(item)
    chapter_id = _item_chapter_id(item)
    if category_id:
        parents.add(category_id)
    if chapter_id:
        parents.add(chapter_id)
        if chapter_id not in ctx.chapter_category:
            _hydrate_chapter_categories(ctx, [chapter_id])
        mapped = ctx.chapter_category.get(chapter_id)
        if mapped:
            parents.add(mapped)
    return parents


def _hydrate_chapter_categories(ctx: AccessContext, chapter_ids: Sequence[str]) -> None:
    missing = [chapter_id for chapter_id in chapter_ids if chapter_id and chapter_id not in ctx.chapter_category]
    if not missing:
        return
    admin = get_supabase_admin()
    try:
        rows = (
            admin.table("chapters")
            .select("id, project_category_id")
            .in_("id", missing)
            .execute()
            .data
            or []
        )
    except Exception:
        return
    for row in rows:
        if row.get("id") and row.get("project_category_id"):
            ctx.chapter_category[str(row["id"])] = str(row["project_category_id"])


_LOCKED_FIELDS: Dict[str, Dict[str, Any]] = {
    "circulars": {
        "description": None,
        "description_json": None,
        "file_path": "",
        "file_name": None,
        "file_url": None,
        "download_url": None,
    },
    "chapter_items": {
        "description": None,
        "scope": None,
        "material": [],
        "job_mix_formula": None,
        "construction_operation": None,
        "construction_operations": [],
        "opening_to_traffic": None,
        "tips_and_tricks": None,
        "rate": None,
        "tests": [],
    },
    "chapters": {"description": None},
    "tests": {"test_method": ""},
    "labs": {
        "contact_person": None,
        "contact_mobile": None,
        "address": None,
        "email": None,
        "website": None,
        "description": None,
        "map_url": None,
    },
    "acceptance_criteria": {"criteria_text": "", "criteria_json": None},
    "sors": {},
}


def _unlock_plans(plans: Sequence[Dict[str, Any]]) -> List[UnlockPlanResponse]:
    return [UnlockPlanResponse(**plan) for plan in plans]


def _plans_for_locked_item(
    ctx: AccessContext,
    section: str,
    item: Any,
    category_id: Optional[str],
) -> List[Dict[str, Any]]:
    resource_id = _item_id(item)
    plans = ctx.covering_plans(section, resource_id, _parent_ids_for_item(section, item, ctx))
    if not ctx.version_allowed(_item_version(item), category_id) and not plans:
        version = _item_version(item) or 1
        for plan in ctx.plans_by_id.values():
            unlocks = {int(v) for v in (plan.get("unlocks_versions") or [])}
            if version in unlocks and not plan.get("is_default"):
                price_paise = int(plan.get("price_paise") or 0)
                plans.append(
                    {
                        "id": str(plan["id"]),
                        "code": plan.get("code"),
                        "name": plan.get("name"),
                        "price_paise": price_paise,
                        "price_inr": round(price_paise / 100.0, 2),
                    }
                )
    return plans


def _with_lock(item: Any, locked: bool, plans: Sequence[Dict[str, Any]], section: str) -> Any:
    update: Dict[str, Any] = {"locked": locked, "plans": _unlock_plans(plans) if locked else []}
    if locked:
        update.update(_LOCKED_FIELDS.get(section, {}))
    if hasattr(item, "model_copy"):
        return item.model_copy(update=update)
    if isinstance(item, dict):
        copied = dict(item)
        copied.update(update)
        return copied
    return item


def filter_accessible(
    ctx: AccessContext,
    section: str,
    items: Sequence[Any],
) -> List[Any]:
    """Keep every list row. Locked rows stay visible with protected fields stripped."""
    if section in {"chapter_items", "chapters"}:
        _hydrate_chapter_categories(
            ctx,
            [_item_chapter_id(item) or "" for item in items] if section == "chapter_items" else [],
        )
    marked: List[Any] = []
    for item in items:
        if ctx.bypass:
            marked.append(_with_lock(item, False, [], section))
            continue
        category_id = _item_category_id(item)
        chapter_id = _item_chapter_id(item)
        if not category_id and chapter_id:
            category_id = ctx.chapter_category.get(chapter_id)
        if ctx.can_access(
            section,
            _item_id(item),
            data_version=_item_version(item),
            category_id=category_id,
            parent_ids=_parent_ids_for_item(section, item, ctx),
        ):
            marked.append(_with_lock(item, False, [], section))
            continue
        marked.append(
            _with_lock(item, True, _plans_for_locked_item(ctx, section, item, category_id), section)
        )
    return marked


def require_accessible(
    ctx: AccessContext,
    section: str,
    item: Any,
) -> Any:
    category_id = _item_category_id(item)
    chapter_id = _item_chapter_id(item)
    if not category_id and chapter_id:
        _hydrate_chapter_categories(ctx, [chapter_id])
        category_id = ctx.chapter_category.get(chapter_id)
    resource_id = _item_id(item)
    if ctx.can_access(
        section,
        resource_id,
        data_version=_item_version(item),
        category_id=category_id,
        parent_ids=_parent_ids_for_item(section, item, ctx),
    ):
        return item
    plans = _plans_for_locked_item(ctx, section, item, category_id)
    raise plan_required_exception(
        section=section,
        resource_id=resource_id,
        login_required=ctx.user_id is None,
        plans=plans,
    )


def paginate(items: Sequence[Any], limit: Optional[int], offset: int = 0) -> List[Any]:
    sliced = list(items)[offset:] if offset else list(items)
    if limit is not None:
        sliced = sliced[:limit]
    return sliced


def filter_nested_tests(ctx: AccessContext, tests: Sequence[Any], category_id: Optional[str] = None) -> List[Any]:
    if ctx.bypass:
        return list(tests)
    return [test for test in tests if ctx.version_allowed(_item_version(test), category_id)]


def filter_chapter_items(ctx: AccessContext, items: Sequence[Any]) -> List[Any]:
    marked = filter_accessible(ctx, "chapter_items", items)
    filtered: List[Any] = []
    for item in marked:
        if getattr(item, "locked", False):
            filtered.append(item)
            continue
        chapter_id = _item_chapter_id(item)
        category_id = ctx.chapter_category.get(chapter_id or "")
        tests = filter_nested_tests(ctx, getattr(item, "tests", []) or [], category_id)
        if hasattr(item, "model_copy"):
            filtered.append(item.model_copy(update={"tests": tests}))
        else:
            filtered.append(item)
    return filtered


class PlanAccessService:
    @staticmethod
    def _plan_or_404(plan_id: str) -> Dict[str, Any]:
        admin = get_supabase_admin()
        try:
            res = admin.table("plans").select("*").eq("id", plan_id).limit(1).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        row = (res.data or [None])[0]
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
        return row

    @staticmethod
    def _rules_for_plan(plan_id: str) -> List[PlanAccessRuleResponse]:
        admin = get_supabase_admin()
        try:
            rule_rows = (
                admin.table("plan_access_rules").select("*").eq("plan_id", plan_id).execute().data or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not rule_rows:
            return []
        rule_ids = [str(row["id"]) for row in rule_rows]
        item_rows = (
            admin.table("plan_access_items").select("*").in_("rule_id", rule_ids).execute().data or []
        )
        items_by_rule: Dict[str, List[PlanAccessItemResponse]] = {}
        for row in item_rows:
            items_by_rule.setdefault(str(row["rule_id"]), []).append(
                PlanAccessItemResponse(
                    resource_id=str(row["resource_id"]),
                    resource_type=row["resource_type"],
                )
            )
        return [
            PlanAccessRuleResponse(
                id=str(row["id"]),
                plan_id=str(row["plan_id"]),
                section=row["section"],
                scope=row["scope"],
                items=_label_access_items(items_by_rule.get(str(row["id"]), [])),
            )
            for row in rule_rows
        ]

    @staticmethod
    def get_plan_access(plan_id: str) -> PlanAccessResponse:
        plan = PlanAccessService._plan_or_404(plan_id)
        return PlanAccessResponse(
            plan_id=str(plan["id"]),
            plan_code=plan.get("code"),
            plan_name=plan.get("name"),
            unlocks_versions=plan.get("unlocks_versions") or [],
            rules=PlanAccessService._rules_for_plan(plan_id),
        )

    @staticmethod
    def list_catalog(active_only: bool = True) -> PlanAccessCatalogResponse:
        admin = get_supabase_admin()
        query = admin.table("plans").select("*").order("created_at")
        if active_only:
            query = query.eq("is_active", True)
        try:
            plans = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return PlanAccessCatalogResponse(
            plans=[PlanAccessService.get_plan_access(str(plan["id"])) for plan in plans]
        )

    @staticmethod
    def _resolve_resource_type(section: str, resource_id: str) -> str:
        admin = get_supabase_admin()
        if section == "sors":
            for table, resource_type in _SOR_TABLES:
                row = admin.table(table).select("id").eq("id", resource_id).limit(1).execute().data
                if row:
                    return resource_type
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SOR resource {resource_id} was not found.",
            )
        table_info = _SECTION_TABLE.get(section)
        if not table_info:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown section.")
        table, resource_type = table_info
        row = admin.table(table).select("id").eq("id", resource_id).limit(1).execute().data
        if not row:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{section} resource {resource_id} was not found.",
            )
        return resource_type

    @staticmethod
    def replace_plan_access(plan_id: str, body: PlanAccessUpdateRequest) -> PlanAccessResponse:
        PlanAccessService._plan_or_404(plan_id)
        admin = get_supabase_admin()
        resolved: List[Tuple[PlanAccessRuleInput, List[Tuple[str, str]]]] = []
        for rule in body.rules:
            items: List[Tuple[str, str]] = []
            if rule.scope == "partial":
                for resource_id in rule.resource_ids:
                    items.append((resource_id, PlanAccessService._resolve_resource_type(rule.section, resource_id)))
            resolved.append((rule, items))
        try:
            admin.table("plan_access_rules").delete().eq("plan_id", plan_id).execute()
            for rule, items in resolved:
                inserted = (
                    admin.table("plan_access_rules")
                    .insert({"plan_id": plan_id, "section": rule.section, "scope": rule.scope})
                    .execute()
                )
                rule_id = str(inserted.data[0]["id"])
                if items:
                    admin.table("plan_access_items").insert(
                        [
                            {
                                "rule_id": rule_id,
                                "resource_id": resource_id,
                                "resource_type": resource_type,
                            }
                            for resource_id, resource_type in items
                        ]
                    ).execute()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return PlanAccessService.get_plan_access(plan_id)

    @staticmethod
    def _fetch_all(table: str, columns: str, order: Optional[str] = None) -> List[Dict[str, Any]]:
        admin = get_supabase_admin()
        rows: List[Dict[str, Any]] = []
        page_size = 1000
        offset = 0
        while True:
            query = admin.table(table).select(columns).range(offset, offset + page_size - 1)
            if order:
                query = query.order(order)
            try:
                batch = query.execute().data or []
            except Exception as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
            rows.extend(batch)
            if len(batch) < page_size:
                break
            offset += page_size
        return rows

    @staticmethod
    def list_options() -> PlanAccessOptionsResponse:
        categories = PlanAccessService._fetch_all("project_categories", "id,name,sort_order", "sort_order")
        chapters = PlanAccessService._fetch_all(
            "chapters", "id,project_category_id,chapter_number,title,sort_order", "sort_order"
        )
        items = PlanAccessService._fetch_all(
            "chapter_items", "id,chapter_id,item_number,title,sort_order", "sort_order"
        )
        circulars = PlanAccessService._fetch_all("circulars", "id,title,circular_date")
        tests = PlanAccessService._fetch_all("tests", "id,test_name")
        labs = PlanAccessService._fetch_all("labs", "id,name,sort_order", "sort_order")
        criteria = PlanAccessService._fetch_all("acceptance_criteria", "id,name")
        category_names = {str(row["id"]): str(row.get("name") or "") for row in categories}
        chapter_labels = {
            str(row["id"]): f"{row.get('chapter_number') or ''} {row.get('title') or ''}".strip()
            for row in chapters
        }
        sor_options = [
            PlanAccessOption(
                id=str(row["id"]),
                label=str(row.get("name") or row["id"]),
                resource_type="project_category",
            )
            for row in categories
        ]
        chapter_options = [
            PlanAccessOption(
                id=str(row["id"]),
                label=chapter_labels[str(row["id"])],
                resource_type="chapter",
                parent_id=str(row["project_category_id"]) if row.get("project_category_id") else None,
                parent_label=category_names.get(str(row.get("project_category_id") or "")),
            )
            for row in chapters
        ]
        item_options = [
            PlanAccessOption(
                id=str(row["id"]),
                label=f"{row.get('item_number') or ''} {row.get('title') or ''}".strip(),
                resource_type="chapter_item",
                parent_id=str(row["chapter_id"]) if row.get("chapter_id") else None,
                parent_label=chapter_labels.get(str(row.get("chapter_id") or "")),
            )
            for row in items
        ]
        return PlanAccessOptionsResponse(
            options={
                "sors": sor_options + chapter_options + item_options,
                "chapters": chapter_options,
                "chapter_items": item_options,
                "circulars": [
                    PlanAccessOption(id=str(row["id"]), label=str(row.get("title") or row["id"]), resource_type="circular")
                    for row in circulars
                ],
                "tests": [
                    PlanAccessOption(
                        id=str(row["id"]), label=str(row.get("test_name") or row["id"]), resource_type="test"
                    )
                    for row in tests
                ],
                "labs": [
                    PlanAccessOption(id=str(row["id"]), label=str(row.get("name") or row["id"]), resource_type="lab")
                    for row in labs
                ],
                "acceptance_criteria": [
                    PlanAccessOption(
                        id=str(row["id"]), label=str(row.get("name") or row["id"]), resource_type="acceptance_criteria"
                    )
                    for row in criteria
                ],
            }
        )
