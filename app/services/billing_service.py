import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

import razorpay
from fastapi import HTTPException, status

logger = logging.getLogger(__name__)

from app.core.config import get_settings
from app.core.supabase import get_supabase_admin
from app.schemas.plan_access import PlanAccessItemResponse, PlanAccessRuleResponse
from app.schemas.billing import (
    AdminBillingSummaryResponse,
    AdminEntitlementResponse,
    AdminPaymentResponse,
    AdminUserBillingResponse,
    CheckoutConfigResponse,
    CreateOrderRequest,
    CreateOrderResponse,
    EntitlementResponse,
    PaymentFailedRequest,
    PaymentFailedResponse,
    PaymentResponse,
    PlanCreateRequest,
    PlanDeleteResponse,
    PlanResponse,
    PlanUpdateRequest,
    UserAccessSummaryResponse,
    ConfirmPaymentRequest,
    VerifyPaymentRequest,
    VerifyPaymentResponse,
)


def _get_razorpay_client() -> razorpay.Client:
    settings = get_settings()
    if not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay is not configured. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env.",
        )
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def _raise_razorpay_order_error(exc: Exception) -> None:
    text = str(exc).lower()
    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status_code in (401, "401") or any(
        token in text
        for token in (
            "authentication failed",
            "unauthorized",
            "invalid api key",
            "invalid key",
            "api key provided is invalid",
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Razorpay authentication failed. Check RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.",
        )
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Razorpay order creation failed.",
    )


def _signatures_match(expected: str, received: str) -> bool:
    try:
        return hmac.compare_digest(expected, received)
    except (TypeError, ValueError):
        return False


def _first_row(result: Any) -> Optional[Dict[str, Any]]:
    data = getattr(result, "data", None)
    if isinstance(data, list):
        return data[0] if data else None
    if isinstance(data, dict):
        return data
    return None


def _fetch_one(table: str, filters: Dict[str, Any], columns: str = "*") -> Optional[Dict[str, Any]]:
    """Fetch at most one row without PostgREST maybe_single 0-row errors."""
    admin = get_supabase_admin()
    query = admin.table(table).select(columns)
    for key, value in filters.items():
        query = query.eq(key, value)
    return _first_row(query.limit(1).execute())


def _db_error_detail(exc: Exception) -> str:
    for attr in ("message", "details", "hint"):
        value = getattr(exc, attr, None)
        if value:
            return str(value)
    args = getattr(exc, "args", None)
    if args:
        first = args[0]
        if isinstance(first, dict):
            return str(first.get("message") or first.get("details") or first)
        return str(first)
    text = str(exc).strip()
    return text or exc.__class__.__name__


def _user_display_name(profile: Optional[Dict[str, Any]]) -> Optional[str]:
    if not profile:
        return None
    parts = [str(profile.get("first_name") or "").strip(), str(profile.get("last_name") or "").strip()]
    name = " ".join(part for part in parts if part)
    return name or None


def _index_by_id(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {str(row["id"]): row for row in rows}


def _fetch_by_ids(table: str, ids: List[str], columns: str = "*") -> Dict[str, Dict[str, Any]]:
    unique_ids = [item for item in dict.fromkeys(ids) if item]
    if not unique_ids:
        return {}
    admin = get_supabase_admin()
    res = admin.table(table).select(columns).in_("id", unique_ids).execute()
    return _index_by_id(res.data or [])


def _entitlements_by_payment_ids(payment_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    unique_ids = [item for item in dict.fromkeys(payment_ids) if item]
    if not unique_ids:
        return {}
    admin = get_supabase_admin()
    res = admin.table("user_entitlements").select("*").in_("payment_id", unique_ids).execute()
    mapped: Dict[str, Dict[str, Any]] = {}
    for row in res.data or []:
        payment_id = str(row["payment_id"]) if row.get("payment_id") else None
        if payment_id:
            mapped[payment_id] = row
    return mapped


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip().replace("Z", "+00:00")
    if " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _to_entitlement_response(row: Dict[str, Any]) -> EntitlementResponse:
    now = datetime.now(timezone.utc)
    expires_at = _parse_dt(row["expires_at"])
    is_active = row.get("status") == "active" and expires_at > now
    return EntitlementResponse(
        id=str(row["id"]),
        user_id=str(row["user_id"]),
        plan_id=str(row["plan_id"]),
        payment_id=str(row["payment_id"]) if row.get("payment_id") else None,
        project_category_id=str(row["project_category_id"]) if row.get("project_category_id") else None,
        unlocked_versions=row.get("unlocked_versions") or [],
        starts_at=_parse_dt(row["starts_at"]),
        expires_at=expires_at,
        status=row.get("status", "active"),
        is_currently_active=is_active,
    )


def _to_plan_response(
    row: Dict[str, Any],
    user_eligible: Optional[bool] = None,
    already_owned: Optional[bool] = None,
) -> PlanResponse:
    price_paise = int(row["price_paise"])
    return PlanResponse(
        id=str(row["id"]),
        code=row["code"],
        name=row["name"],
        description=row.get("description"),
        unlocks_versions=row.get("unlocks_versions") or [],
        requires_version=row.get("requires_version"),
        price_paise=price_paise,
        price_inr=round(price_paise / 100.0, 2),
        currency=row.get("currency", "INR"),
        duration_days=int(row["duration_days"]),
        is_active=bool(row.get("is_active", True)),
        is_default=bool(row.get("is_default", False)),
        is_upgrade_plan=row.get("requires_version") is not None,
        user_eligible=user_eligible,
        already_owned=already_owned,
        created_at=_parse_dt(row["created_at"]) if row.get("created_at") else None,
    )


def _entitlement_is_active(row: Optional[Dict[str, Any]]) -> bool:
    if not row:
        return False
    expires_at = _parse_dt(row["expires_at"])
    return row.get("status") == "active" and expires_at > datetime.now(timezone.utc)


def _to_payment_response(
    row: Dict[str, Any],
    plan: Optional[Dict[str, Any]] = None,
    entitlement: Optional[Dict[str, Any]] = None,
) -> PaymentResponse:
    amount_paise = int(row["amount_paise"])
    return PaymentResponse(
        id=str(row["id"]),
        user_id=str(row["user_id"]) if row.get("user_id") else None,
        plan_id=str(row["plan_id"]),
        plan_code=plan.get("code") if plan else None,
        plan_name=plan.get("name") if plan else None,
        duration_days=int(plan["duration_days"]) if plan and plan.get("duration_days") is not None else None,
        razorpay_order_id=row["razorpay_order_id"],
        razorpay_payment_id=row.get("razorpay_payment_id"),
        amount_paise=amount_paise,
        amount_inr=round(amount_paise / 100.0, 2),
        currency=row.get("currency", "INR"),
        status=row.get("status", "created"),
        failure_reason=row.get("failure_reason"),
        created_at=_parse_dt(row["created_at"]),
        paid_at=_parse_dt(row["paid_at"]) if row.get("paid_at") else None,
        entitlement_id=str(entitlement["id"]) if entitlement else None,
        entitlement_status=entitlement.get("status") if entitlement else None,
        entitlement_starts_at=_parse_dt(entitlement["starts_at"]) if entitlement else None,
        entitlement_expires_at=_parse_dt(entitlement["expires_at"]) if entitlement else None,
        is_plan_active=_entitlement_is_active(entitlement),
    )


def _to_admin_payment_response(
    row: Dict[str, Any],
    plan: Optional[Dict[str, Any]] = None,
    entitlement: Optional[Dict[str, Any]] = None,
    profile: Optional[Dict[str, Any]] = None,
) -> AdminPaymentResponse:
    base = _to_payment_response(row, plan=plan, entitlement=entitlement)
    profile = profile or {}
    deleted = not profile
    return AdminPaymentResponse(
        **base.model_dump(),
        user_email=profile.get("email") or row.get("buyer_email"),
        user_name=_user_display_name(profile) or row.get("buyer_name") or ("Deleted user" if deleted else None),
        user_mobile=profile.get("mobile") or row.get("buyer_mobile"),
        user_role=profile.get("role") or ("deleted" if deleted else None),
    )


def _to_admin_entitlement_response(
    row: Dict[str, Any],
    plan: Optional[Dict[str, Any]] = None,
    profile: Optional[Dict[str, Any]] = None,
) -> AdminEntitlementResponse:
    base = _to_entitlement_response(row)
    return AdminEntitlementResponse(
        **base.model_dump(),
        plan_code=plan.get("code") if plan else None,
        plan_name=plan.get("name") if plan else None,
        duration_days=int(plan["duration_days"]) if plan and plan.get("duration_days") is not None else None,
        user_email=(profile or {}).get("email"),
        user_name=_user_display_name(profile),
        user_mobile=(profile or {}).get("mobile"),
        user_role=(profile or {}).get("role"),
        is_paid_plan=bool(row.get("payment_id")),
    )


def _active_versions_map(user_id: str) -> Dict[str, Set[int]]:
    """Returns {category_id_or_'global': {1, 2, ...}} for all non-expired active entitlements."""
    admin = get_supabase_admin()
    now_iso = datetime.now(timezone.utc).isoformat()
    res = (
        admin.table("user_entitlements")
        .select("*")
        .eq("user_id", user_id)
        .eq("status", "active")
        .gt("expires_at", now_iso)
        .execute()
    )
    versions_by_cat: Dict[str, Set[int]] = {}
    for row in res.data or []:
        key = str(row["project_category_id"]) if row.get("project_category_id") else "global"
        versions_by_cat.setdefault(key, set()).update(row.get("unlocked_versions") or [])

    # The default plan is global (project_category_id IS NULL) and unlocks v1
    # for every category, so merge those versions into each category key.
    global_versions = versions_by_cat.get("global", set())
    if global_versions:
        cats = admin.table("project_categories").select("id").execute()
        for cat in cats.data or []:
            versions_by_cat.setdefault(str(cat["id"]), set()).update(global_versions)
    return versions_by_cat


def _active_plan_ids(user_id: str) -> Set[str]:
    admin = get_supabase_admin()
    now_iso = datetime.now(timezone.utc).isoformat()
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
    return {str(row["plan_id"]) for row in rows if row.get("plan_id")}


_ACCESS_LABEL_TABLES = {
    "project_category": ("project_categories", "id,name", "name"),
    "chapter": ("chapters", "id,chapter_number,title", None),
    "chapter_item": ("chapter_items", "id,item_number,title", None),
    "circular": ("circulars", "id,title", "title"),
    "test": ("tests", "id,test_name", "test_name"),
    "lab": ("labs", "id,name", "name"),
    "acceptance_criteria": ("acceptance_criteria", "id,name", "name"),
}


def _label_access_items(items: List[PlanAccessItemResponse]) -> List[PlanAccessItemResponse]:
    if not items:
        return items
    admin = get_supabase_admin()
    ids_by_type: Dict[str, List[str]] = {}
    for item in items:
        ids_by_type.setdefault(item.resource_type, []).append(item.resource_id)
    labels: Dict[str, str] = {}
    for resource_type, resource_ids in ids_by_type.items():
        table_info = _ACCESS_LABEL_TABLES.get(resource_type)
        if not table_info:
            continue
        table, columns, name_field = table_info
        try:
            rows = admin.table(table).select(columns).in_("id", resource_ids).execute().data or []
        except Exception:
            continue
        for row in rows:
            resource_id = str(row["id"])
            if resource_type == "chapter":
                labels[resource_id] = f"{row.get('chapter_number') or ''} {row.get('title') or ''}".strip()
            elif resource_type == "chapter_item":
                labels[resource_id] = f"{row.get('item_number') or ''} {row.get('title') or ''}".strip()
            else:
                labels[resource_id] = str(row.get(name_field) or resource_id)
    return [
        item.model_copy(update={"label": labels.get(item.resource_id)})
        for item in items
    ]


def _access_rules_by_plan(plan_ids: List[str]) -> Dict[str, List[PlanAccessRuleResponse]]:
    mapped: Dict[str, List[PlanAccessRuleResponse]] = {plan_id: [] for plan_id in plan_ids}
    if not plan_ids:
        return mapped
    admin = get_supabase_admin()
    try:
        rule_rows = (
            admin.table("plan_access_rules").select("*").in_("plan_id", plan_ids).execute().data or []
        )
    except Exception:
        return mapped
    if not rule_rows:
        return mapped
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
    labeled_items = {
        rule_id: _label_access_items(rule_items)
        for rule_id, rule_items in items_by_rule.items()
    }
    for row in rule_rows:
        mapped.setdefault(str(row["plan_id"]), []).append(
            PlanAccessRuleResponse(
                id=str(row["id"]),
                plan_id=str(row["plan_id"]),
                section=row["section"],
                scope=row["scope"],
                items=labeled_items.get(str(row["id"]), []),
            )
        )
    return mapped


def _owned_versions(owned_map: Dict[str, Set[int]], cat_key: str = "global") -> Set[int]:
    # Plans are global. Category scope now lives in plan access rules.
    versions: Set[int] = set()
    for owned in owned_map.values():
        versions.update(owned)
    if cat_key:
        versions.update(owned_map.get(cat_key, set()))
    versions.update(owned_map.get("global", set()))
    return versions


def ensure_default_plan_entitlement(user_id: str) -> None:
    """Grant the free default v1 plan if the user does not already have it."""
    admin = get_supabase_admin()
    try:
        plan_res = (
            admin.table("plans")
            .select("*")
            .eq("is_default", True)
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
    except Exception:
        return
    plan = (plan_res.data or [None])[0]
    if not plan:
        return

    now = datetime.now(timezone.utc)
    existing = (
        admin.table("user_entitlements")
        .select("id")
        .eq("user_id", user_id)
        .eq("plan_id", plan["id"])
        .eq("status", "active")
        .gt("expires_at", now.isoformat())
        .limit(1)
        .execute()
    )
    if existing.data:
        return

    expires_at = now + timedelta(days=int(plan["duration_days"]))
    try:
        admin.table("user_entitlements").insert(
            {
                "user_id": user_id,
                "plan_id": plan["id"],
                "payment_id": None,
                "project_category_id": None,
                "unlocked_versions": plan.get("unlocks_versions") or [1],
                "starts_at": now.isoformat(),
                "expires_at": expires_at.isoformat(),
                "status": "active",
            }
        ).execute()
    except Exception:
        # Unique/race with the DB trigger is fine; access checks re-read entitlements.
        return


def _activate_payment_and_grant_entitlement(
    payment_row: Dict[str, Any],
    razorpay_payment_id: str,
    razorpay_signature: Optional[str] = None,
) -> EntitlementResponse:
    """Idempotently marks payment paid and grants the time-based entitlement."""
    admin = get_supabase_admin()
    payment_id = str(payment_row["id"])

    existing_ent = _fetch_one("user_entitlements", {"payment_id": payment_id})
    if existing_ent:
        return _to_entitlement_response(existing_ent)

    plan = _fetch_one("plans", {"id": payment_row["plan_id"]})
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found for this payment.")

    unlocks = [int(v) for v in (plan.get("unlocks_versions") or []) if v is not None]
    if not unlocks:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="This plan has no unlock versions configured. Ask an admin to fix the plan.",
        )

    now = datetime.now(timezone.utc)
    update_pay: Dict[str, Any] = {
        "status": "paid",
        "razorpay_payment_id": razorpay_payment_id,
        "paid_at": now.isoformat(),
        "failure_reason": None,
    }
    if razorpay_signature:
        update_pay["razorpay_signature"] = razorpay_signature
    try:
        admin.table("payments").update(update_pay).eq("id", payment_id).execute()
    except Exception as exc:
        logger.exception("Failed to mark payment %s as paid", payment_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Payment was captured, but saving paid status failed: {_db_error_detail(exc)}",
        ) from exc

    expires_at = now + timedelta(days=int(plan["duration_days"]))
    ent_payload = {
        "user_id": payment_row["user_id"],
        "plan_id": plan["id"],
        "payment_id": payment_id,
        "project_category_id": None,
        "unlocked_versions": unlocks,
        "starts_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "status": "active",
    }
    try:
        ent_res = admin.table("user_entitlements").insert(ent_payload).execute()
    except Exception as exc:
        existing_ent = _fetch_one("user_entitlements", {"payment_id": payment_id})
        if existing_ent:
            return _to_entitlement_response(existing_ent)
        logger.exception("Failed to grant entitlement for payment %s", payment_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Payment was captured, but unlocking the plan failed: {_db_error_detail(exc)}",
        ) from exc

    granted = _first_row(ent_res) or _fetch_one("user_entitlements", {"payment_id": payment_id})
    if not granted:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Payment was captured, but the plan entitlement was not returned.",
        )
    return _to_entitlement_response(granted)


class BillingService:
    # ---------- 1. Admin Plan Management ----------

    @staticmethod
    def create_plan(body: PlanCreateRequest, admin_user_id: str) -> PlanResponse:
        admin = get_supabase_admin()
        payload = body.model_dump(exclude={"access_rules"})
        payload["currency"] = payload["currency"].upper()
        payload["created_by"] = admin_user_id
        payload["project_category_id"] = None
        try:
            res = admin.table("plans").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        plan = _to_plan_response(res.data[0])
        plan.access_rules = []
        return plan

    @staticmethod
    def update_plan(plan_id: str, body: PlanUpdateRequest) -> PlanResponse:
        admin = get_supabase_admin()
        updates = body.model_dump(exclude_none=True)
        if not updates:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No fields to update.")
        existing = admin.table("plans").select("id, is_default").eq("id", plan_id).maybe_single().execute()
        if not existing.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
        if existing.data.get("is_default") and updates.get("is_active") is False:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The default v1 plan cannot be deactivated.",
            )
        updates["updated_at"] = datetime.now(timezone.utc).isoformat()
        updates["project_category_id"] = None
        res = admin.table("plans").update(updates).eq("id", plan_id).execute()
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
        plan = _to_plan_response(res.data[0])
        plan.access_rules = _access_rules_by_plan([plan_id]).get(plan_id, [])
        return plan

    @staticmethod
    def get_plan(plan_id: str) -> PlanResponse:
        admin = get_supabase_admin()
        res = admin.table("plans").select("*").eq("id", plan_id).maybe_single().execute()
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
        plan = _to_plan_response(res.data)
        plan.access_rules = _access_rules_by_plan([plan_id]).get(plan_id, [])
        return plan

    @staticmethod
    def delete_plan(plan_id: str) -> PlanDeleteResponse:
        admin = get_supabase_admin()
        existing = admin.table("plans").select("id, is_default").eq("id", plan_id).maybe_single().execute()
        if not existing.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
        if existing.data.get("is_default"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The default v1 plan cannot be deleted.",
            )

        payments = (
            admin.table("payments").select("id").eq("plan_id", plan_id).limit(1).execute()
        )
        entitlements = (
            admin.table("user_entitlements").select("id").eq("plan_id", plan_id).limit(1).execute()
        )
        if payments.data or entitlements.data:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This plan has payment or entitlement history and cannot be deleted. "
                    "Deactivate it instead with PATCH /api/v1/billing/admin/plans/{plan_id} "
                    "and is_active=false."
                ),
            )

        try:
            res = admin.table("plans").delete().eq("id", plan_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "23503" in detail:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "This plan has payment or entitlement history and cannot be deleted. "
                        "Deactivate it instead with PATCH /api/v1/billing/admin/plans/{plan_id} "
                        "and is_active=false."
                    ),
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)

        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
        return PlanDeleteResponse(message="Plan deleted.", id=plan_id)

    @staticmethod
    def list_plans(
        user_id: Optional[str] = None,
        project_category_id: Optional[str] = None,
        include_inactive: bool = False,
    ) -> List[PlanResponse]:
        admin = get_supabase_admin()
        q = admin.table("plans").select("*").order("created_at", desc=False)
        if not include_inactive:
            q = q.eq("is_active", True)
        # Plans are global. Keep the query param so older clients do not break.
        _ = project_category_id
        rows = q.execute().data or []

        if user_id:
            ensure_default_plan_entitlement(user_id)
        owned_map = _active_versions_map(user_id) if user_id else {}
        owned_versions = _owned_versions(owned_map)
        owned_plan_ids = _active_plan_ids(user_id) if user_id else set()
        access_by_plan = _access_rules_by_plan([str(row["id"]) for row in rows])
        result: List[PlanResponse] = []
        for row in rows:
            plan_id = str(row["id"])
            unlocks = set(row.get("unlocks_versions") or [])
            req_ver = row.get("requires_version")
            rules = access_by_plan.get(plan_id, [])
            owns_plan = bool(user_id and plan_id in owned_plan_ids)
            versions_owned = bool(user_id and unlocks.issubset(owned_versions))
            # Version-only plans stay owned when those versions are already unlocked.
            # Plans with section/row rules stay buyable until this plan itself is owned.
            already_owned = owns_plan or (versions_owned and not rules and not row.get("is_default"))
            if user_id is None:
                eligible = None
            elif row.get("is_default"):
                eligible = True
                already_owned = True
            elif already_owned:
                eligible = False
            elif req_ver is not None:
                eligible = req_ver in owned_versions
            else:
                eligible = True

            plan = _to_plan_response(row, user_eligible=eligible, already_owned=already_owned)
            plan.access_rules = rules
            result.append(plan)
        return result

    # ---------- 2. Razorpay Order & Payment Verification ----------

    @staticmethod
    def create_order(body: CreateOrderRequest, user_id: str) -> CreateOrderResponse:
        admin = get_supabase_admin()
        plan_res = admin.table("plans").select("*").eq("id", body.plan_id).maybe_single().execute()
        plan = plan_res.data
        if not plan or not plan.get("is_active"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active plan not found.")
        if plan.get("is_default") or int(plan.get("price_paise") or 0) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The default v1 plan is already included for every user.",
            )

        ensure_default_plan_entitlement(user_id)
        owned_versions = _owned_versions(_active_versions_map(user_id))
        owned_plan_ids = _active_plan_ids(user_id)
        unlocks = set(plan["unlocks_versions"])
        rules = _access_rules_by_plan([str(plan["id"])]).get(str(plan["id"]), [])

        if str(plan["id"]) in owned_plan_ids:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You already have active access to this plan.",
            )
        if unlocks.issubset(owned_versions) and not rules:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You already have active access to all versions included in this plan.",
            )

        req_ver = plan.get("requires_version")
        if req_ver is not None and req_ver not in owned_versions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"This upgrade plan requires an active entitlement for version {req_ver} first."
                ),
            )

        amount_paise = int(plan["price_paise"])
        if amount_paise < 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Plan amount must be at least 100 paise.",
            )

        rzp = _get_razorpay_client()
        settings = get_settings()
        order_payload = {
            "amount": amount_paise,
            "currency": plan.get("currency", "INR"),
            "receipt": f"inf_{user_id[:8]}_{int(time.time())}",
            "notes": {
                "user_id": user_id,
                "plan_id": str(plan["id"]),
                "plan_code": plan["code"],
            },
        }
        try:
            rzp_order = rzp.order.create(data=order_payload)
        except HTTPException:
            raise
        except Exception as exc:
            _raise_razorpay_order_error(exc)
            raise

        profile_res = (
            admin.table("profiles")
            .select("first_name, last_name, email, mobile")
            .eq("id", user_id)
            .maybe_single()
            .execute()
        )
        profile = (profile_res.data if profile_res is not None else None) or {}
        pay_res = (
            admin.table("payments")
            .insert(
                {
                    "user_id": user_id,
                    "plan_id": plan["id"],
                    "razorpay_order_id": rzp_order["id"],
                    "amount_paise": amount_paise,
                    "currency": plan.get("currency", "INR"),
                    "status": "created",
                    "buyer_name": _user_display_name(profile) or profile.get("email"),
                    "buyer_email": profile.get("email"),
                    "buyer_mobile": profile.get("mobile"),
                }
            )
            .execute()
        )
        payment = pay_res.data[0]
        return CreateOrderResponse(
            payment_id=str(payment["id"]),
            razorpay_order_id=rzp_order["id"],
            order_id=rzp_order["id"],
            razorpay_key_id=settings.RAZORPAY_KEY_ID,
            amount_paise=amount_paise,
            amount=amount_paise,
            currency=plan.get("currency", "INR"),
            plan_id=str(plan["id"]),
            plan_name=plan["name"],
            duration_days=int(plan["duration_days"]),
        )

    @staticmethod
    def verify_payment(body: VerifyPaymentRequest, user_id: str) -> VerifyPaymentResponse:
        settings = get_settings()
        if not settings.RAZORPAY_KEY_SECRET:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="RAZORPAY_KEY_SECRET is not configured.",
            )
        if not (body.razorpay_order_id and body.razorpay_payment_id and body.razorpay_signature):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="razorpay_order_id, razorpay_payment_id, and razorpay_signature are required.",
            )

        payment = _fetch_one(
            "payments",
            {"razorpay_order_id": body.razorpay_order_id, "user_id": user_id},
        )
        if not payment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment order not found.")

        # Verify HMAC-SHA256 signature: razorpay_order_id|razorpay_payment_id
        msg = f"{body.razorpay_order_id}|{body.razorpay_payment_id}".encode("utf-8")
        expected = hmac.new(
            settings.RAZORPAY_KEY_SECRET.encode("utf-8"), msg, hashlib.sha256
        ).hexdigest()
        if not _signatures_match(expected, body.razorpay_signature):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Razorpay payment signature.",
            )

        try:
            entitlement = _activate_payment_and_grant_entitlement(
                payment_row=payment,
                razorpay_payment_id=body.razorpay_payment_id,
                razorpay_signature=body.razorpay_signature,
            )
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("verify_payment failed for order %s", body.razorpay_order_id)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Payment verification failed: {_db_error_detail(exc)}",
            ) from exc
        return VerifyPaymentResponse(
            message="Payment verified and access unlocked.",
            payment_id=str(payment["id"]),
            razorpay_payment_id=body.razorpay_payment_id,
            entitlement=entitlement,
        )

    @staticmethod
    def confirm_payment(body: ConfirmPaymentRequest, user_id: str) -> VerifyPaymentResponse:
        """Unlock access by confirming a captured Razorpay payment for this user's order."""
        payment = _fetch_one(
            "payments",
            {"razorpay_order_id": body.razorpay_order_id, "user_id": user_id},
        )
        if not payment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment order not found.")

        if payment.get("status") == "paid" and payment.get("razorpay_payment_id"):
            entitlement = _activate_payment_and_grant_entitlement(
                payment_row=payment,
                razorpay_payment_id=str(payment["razorpay_payment_id"]),
            )
            return VerifyPaymentResponse(
                message="Payment already verified and access unlocked.",
                payment_id=str(payment["id"]),
                razorpay_payment_id=str(payment["razorpay_payment_id"]),
                entitlement=entitlement,
            )

        rzp = _get_razorpay_client()
        try:
            order_payments = rzp.order.payments(body.razorpay_order_id)
        except Exception as exc:
            _raise_razorpay_order_error(exc)
            raise

        items = (order_payments or {}).get("items") or []
        captured = None
        for item in items:
            if body.razorpay_payment_id and item.get("id") != body.razorpay_payment_id:
                continue
            if item.get("status") == "captured" and item.get("order_id") == body.razorpay_order_id:
                captured = item
                break
        if not captured:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Razorpay has not captured this payment yet.",
            )

        entitlement = _activate_payment_and_grant_entitlement(
            payment_row=payment,
            razorpay_payment_id=str(captured["id"]),
        )
        return VerifyPaymentResponse(
            message="Payment confirmed and access unlocked.",
            payment_id=str(payment["id"]),
            razorpay_payment_id=str(captured["id"]),
            entitlement=entitlement,
        )

    @staticmethod
    def handle_razorpay_webhook(raw_body: bytes, signature: Optional[str]) -> Dict[str, Any]:
        settings = get_settings()
        if not settings.RAZORPAY_WEBHOOK_SECRET:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="RAZORPAY_WEBHOOK_SECRET is not configured.",
            )
        if not signature:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing X-Razorpay-Signature header.",
            )

        expected = hmac.new(
            settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Razorpay webhook signature.",
            )

        event = json.loads(raw_body.decode("utf-8"))
        event_type = event.get("event")
        payload = event.get("payload") or {}
        pay_entity = ((payload.get("payment") or {}).get("entity")) or {}
        order_entity = ((payload.get("order") or {}).get("entity")) or {}
        order_id = pay_entity.get("order_id") or order_entity.get("id")
        rzp_payment_id = pay_entity.get("id")

        if not order_id:
            return {"status": "ignored"}

        admin = get_supabase_admin()
        payment = _fetch_one("payments", {"razorpay_order_id": order_id})
        if not payment:
            return {"status": "order_not_found"}

        if event_type in ("payment.captured", "order.paid"):
            if not rzp_payment_id:
                return {"status": "ignored", "event": event_type}
            _activate_payment_and_grant_entitlement(payment, razorpay_payment_id=rzp_payment_id)
        elif event_type == "payment.failed":
            admin.table("payments").update(
                {
                    "status": "failed",
                    "failure_reason": pay_entity.get("error_description") or "Payment failed",
                }
            ).eq("id", payment["id"]).execute()
        elif event_type == "refund.processed":
            admin.table("payments").update({"status": "refunded"}).eq("id", payment["id"]).execute()
            admin.table("user_entitlements").update({"status": "revoked"}).eq(
                "payment_id", payment["id"]
            ).execute()

        return {"status": "ok", "event": event_type}

    # ---------- 3. User Entitlements & Version Access Check ----------

    @staticmethod
    def get_user_access_summary(user_id: str, role: str) -> UserAccessSummaryResponse:
        ensure_default_plan_entitlement(user_id)
        admin = get_supabase_admin()
        res = (
            admin.table("user_entitlements")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        entitlements = [_to_entitlement_response(r) for r in (res.data or [])]
        active_map = {k: sorted(v) for k, v in _active_versions_map(user_id).items()}
        from app.core.security import CurrentUser
        from app.services.plan_access_service import build_access_context

        access_user = CurrentUser(
            user_id=user_id,
            access_token="",
            claims={},
            profile={"id": user_id, "role": role},
        )
        access_ctx = build_access_context(access_user)
        owned_plan_ids = sorted(access_ctx.owned_plan_ids)
        return UserAccessSummaryResponse(
            user_id=user_id,
            role=role,
            has_full_admin_access=(role in ("admin", "maintainer")),
            active_versions_by_category=active_map,
            entitlements=entitlements,
            owned_plan_ids=owned_plan_ids,
            unlocked_sections=access_ctx.unlocked_section_names(),
            locked_sections=access_ctx.locked_section_names(),
        )

    @staticmethod
    def user_has_version_access(
        user_id: str,
        role: str,
        data_version: int,
        project_category_id: Optional[str] = None,
    ) -> bool:
        """Helper for content endpoints to gate data_version access."""
        if role in ("admin", "maintainer"):
            return True
        ensure_default_plan_entitlement(user_id)
        active_map = _active_versions_map(user_id)
        key = project_category_id or "global"
        return data_version in _owned_versions(active_map, key)

    # ---------- 4. Payment history, checkout config, and admin tracking ----------

    @staticmethod
    def checkout_config() -> CheckoutConfigResponse:
        settings = get_settings()
        if not settings.RAZORPAY_KEY_ID:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Razorpay is not configured. Set RAZORPAY_KEY_ID in .env.",
            )
        return CheckoutConfigResponse(razorpay_key_id=settings.RAZORPAY_KEY_ID)

    @staticmethod
    def mark_payment_failed(body: PaymentFailedRequest, user_id: str) -> PaymentFailedResponse:
        payment = _fetch_one(
            "payments",
            {"razorpay_order_id": body.razorpay_order_id, "user_id": user_id},
        )
        if not payment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment order not found.")
        if payment.get("status") == "paid":
            return PaymentFailedResponse(
                message="Payment is already marked paid.",
                payment_id=str(payment["id"]),
                status="paid",
            )
        admin.table("payments").update(
            {
                "status": "failed",
                "failure_reason": (body.reason or "Payment cancelled or failed").strip()[:500],
            }
        ).eq("id", payment["id"]).execute()
        return PaymentFailedResponse(
            message="Payment marked as failed.",
            payment_id=str(payment["id"]),
            status="failed",
        )

    @staticmethod
    def list_user_payments(user_id: str) -> List[PaymentResponse]:
        admin = get_supabase_admin()
        rows = (
            admin.table("payments")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
        plans = _fetch_by_ids("plans", [str(row["plan_id"]) for row in rows], "id, code, name, duration_days")
        entitlements = _entitlements_by_payment_ids([str(row["id"]) for row in rows])
        return [
            _to_payment_response(
                row,
                plan=plans.get(str(row["plan_id"])),
                entitlement=entitlements.get(str(row["id"])),
            )
            for row in rows
        ]

    @staticmethod
    def list_admin_payments(
        status_filter: Optional[str] = None,
        user_id: Optional[str] = None,
        plan_id: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AdminPaymentResponse]:
        admin = get_supabase_admin()
        query = admin.table("payments").select("*").order("created_at", desc=True)
        if status_filter:
            query = query.eq("status", status_filter)
        if user_id:
            query = query.eq("user_id", user_id)
        if plan_id:
            query = query.eq("plan_id", plan_id)
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        rows = query.execute().data or []
        plans = _fetch_by_ids("plans", [str(row["plan_id"]) for row in rows], "id, code, name, duration_days")
        profiles = _fetch_by_ids(
            "profiles",
            [str(row["user_id"]) for row in rows if row.get("user_id")],
            "id, first_name, last_name, email, mobile, role",
        )
        entitlements = _entitlements_by_payment_ids([str(row["id"]) for row in rows])
        return [
            _to_admin_payment_response(
                row,
                plan=plans.get(str(row["plan_id"])),
                entitlement=entitlements.get(str(row["id"])),
                profile=profiles.get(str(row["user_id"])) if row.get("user_id") else None,
            )
            for row in rows
        ]

    @staticmethod
    def get_admin_payment(payment_id: str) -> AdminPaymentResponse:
        admin = get_supabase_admin()
        res = admin.table("payments").select("*").eq("id", payment_id).maybe_single().execute()
        row = res.data
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found.")
        plans = _fetch_by_ids("plans", [str(row["plan_id"])], "id, code, name, duration_days")
        profiles = _fetch_by_ids(
            "profiles",
            [str(row["user_id"])] if row.get("user_id") else [],
            "id, first_name, last_name, email, mobile, role",
        )
        entitlements = _entitlements_by_payment_ids([str(row["id"])])
        return _to_admin_payment_response(
            row,
            plan=plans.get(str(row["plan_id"])),
            entitlement=entitlements.get(str(row["id"])),
            profile=profiles.get(str(row["user_id"])) if row.get("user_id") else None,
        )

    @staticmethod
    def list_admin_entitlements(
        user_id: Optional[str] = None,
        plan_id: Optional[str] = None,
        status_filter: Optional[str] = None,
        active_only: bool = False,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AdminEntitlementResponse]:
        admin = get_supabase_admin()
        query = admin.table("user_entitlements").select("*").order("created_at", desc=True)
        if user_id:
            query = query.eq("user_id", user_id)
        if plan_id:
            query = query.eq("plan_id", plan_id)
        if status_filter:
            query = query.eq("status", status_filter)
        if active_only:
            query = query.eq("status", "active").gt("expires_at", datetime.now(timezone.utc).isoformat())
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        rows = query.execute().data or []
        plans = _fetch_by_ids("plans", [str(row["plan_id"]) for row in rows], "id, code, name, duration_days")
        profiles = _fetch_by_ids(
            "profiles",
            [str(row["user_id"]) for row in rows],
            "id, first_name, last_name, email, mobile, role",
        )
        return [
            _to_admin_entitlement_response(
                row,
                plan=plans.get(str(row["plan_id"])),
                profile=profiles.get(str(row["user_id"])),
            )
            for row in rows
        ]

    @staticmethod
    def get_admin_user_billing(user_id: str) -> AdminUserBillingResponse:
        admin = get_supabase_admin()
        profile_res = (
            admin.table("profiles")
            .select("id, first_name, last_name, email, mobile, role")
            .eq("id", user_id)
            .maybe_single()
            .execute()
        )
        profile = profile_res.data
        if not profile:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

        payments = BillingService.list_admin_payments(user_id=user_id)
        entitlements = BillingService.list_admin_entitlements(user_id=user_id)
        has_active_paid_plan = any(item.is_currently_active and item.is_paid_plan for item in entitlements)
        has_active_default_plan = any(
            item.is_currently_active and not item.is_paid_plan for item in entitlements
        )
        role = profile.get("role") or "consumer"
        access = BillingService.get_user_access_summary(user_id=user_id, role=role)
        return AdminUserBillingResponse(
            user_id=user_id,
            user_email=profile.get("email"),
            user_name=_user_display_name(profile),
            user_mobile=profile.get("mobile"),
            user_role=role,
            has_active_paid_plan=has_active_paid_plan,
            has_active_default_plan=has_active_default_plan,
            active_versions_by_category=access.active_versions_by_category,
            payments=payments,
            entitlements=entitlements,
        )

    @staticmethod
    def admin_billing_summary() -> AdminBillingSummaryResponse:
        admin = get_supabase_admin()
        payments = admin.table("payments").select("status, amount_paise").execute().data or []
        entitlements = (
            admin.table("user_entitlements").select("user_id, payment_id, status, expires_at").execute().data
            or []
        )
        counts = {"created": 0, "paid": 0, "failed": 0, "refunded": 0}
        revenue_paise = 0
        for row in payments:
            status_value = row.get("status") or "created"
            if status_value in counts:
                counts[status_value] += 1
            if status_value == "paid":
                revenue_paise += int(row.get("amount_paise") or 0)

        now = datetime.now(timezone.utc)
        active_entitlements = 0
        expired_entitlements = 0
        revoked_entitlements = 0
        paid_users: Set[str] = set()
        active_users: Set[str] = set()
        for row in entitlements:
            status_value = row.get("status") or "active"
            is_active = status_value == "active" and _parse_dt(row["expires_at"]) > now
            if status_value == "revoked":
                revoked_entitlements += 1
            elif is_active:
                active_entitlements += 1
                active_users.add(str(row["user_id"]))
                if row.get("payment_id"):
                    paid_users.add(str(row["user_id"]))
            else:
                expired_entitlements += 1

        return AdminBillingSummaryResponse(
            total_payments=len(payments),
            created_payments=counts["created"],
            paid_payments=counts["paid"],
            failed_payments=counts["failed"],
            refunded_payments=counts["refunded"],
            revenue_paise=revenue_paise,
            revenue_inr=round(revenue_paise / 100.0, 2),
            active_entitlements=active_entitlements,
            expired_entitlements=expired_entitlements,
            revoked_entitlements=revoked_entitlements,
            users_with_active_paid_plan=len(paid_users),
            users_with_active_plan=len(active_users),
        )
