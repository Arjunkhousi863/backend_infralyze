import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

import razorpay
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.supabase import get_supabase_admin
from app.schemas.billing import (
    CreateOrderRequest,
    CreateOrderResponse,
    EntitlementResponse,
    PlanCreateRequest,
    PlanDeleteResponse,
    PlanResponse,
    PlanUpdateRequest,
    UserAccessSummaryResponse,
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


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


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
        project_category_id=str(row["project_category_id"]) if row.get("project_category_id") else None,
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


def _owned_versions(owned_map: Dict[str, Set[int]], cat_key: str) -> Set[int]:
    return set(owned_map.get(cat_key, set())) | set(owned_map.get("global", set()))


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
                "project_category_id": plan.get("project_category_id"),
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

    # Idempotency: if entitlement already granted for this payment, return it
    existing_ent = (
        admin.table("user_entitlements")
        .select("*")
        .eq("payment_id", payment_id)
        .maybe_single()
        .execute()
    )
    if existing_ent.data:
        return _to_entitlement_response(existing_ent.data)

    now = datetime.now(timezone.utc)
    plan_res = admin.table("plans").select("*").eq("id", payment_row["plan_id"]).single().execute()
    plan = plan_res.data

    # Mark payment as paid
    update_pay: Dict[str, Any] = {
        "status": "paid",
        "razorpay_payment_id": razorpay_payment_id,
        "paid_at": now.isoformat(),
    }
    if razorpay_signature:
        update_pay["razorpay_signature"] = razorpay_signature
    admin.table("payments").update(update_pay).eq("id", payment_id).execute()

    # Grant time-based entitlement for plan.duration_days
    expires_at = now + timedelta(days=int(plan["duration_days"]))
    ent_payload = {
        "user_id": payment_row["user_id"],
        "plan_id": plan["id"],
        "payment_id": payment_id,
        "project_category_id": plan.get("project_category_id"),
        "unlocked_versions": plan["unlocks_versions"],
        "starts_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "status": "active",
    }
    ent_res = admin.table("user_entitlements").insert(ent_payload).execute()
    return _to_entitlement_response(ent_res.data[0])


class BillingService:
    # ---------- 1. Admin Plan Management ----------

    @staticmethod
    def create_plan(body: PlanCreateRequest, admin_user_id: str) -> PlanResponse:
        admin = get_supabase_admin()
        payload = body.model_dump()
        payload["currency"] = payload["currency"].upper()
        payload["created_by"] = admin_user_id
        try:
            res = admin.table("plans").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return _to_plan_response(res.data[0])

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
        res = admin.table("plans").update(updates).eq("id", plan_id).execute()
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found.")
        return _to_plan_response(res.data[0])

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
        if project_category_id:
            # Include the global default plan alongside category-scoped plans.
            q = q.or_(
                f"project_category_id.eq.{project_category_id},project_category_id.is.null"
            )
        rows = q.execute().data or []

        if user_id:
            ensure_default_plan_entitlement(user_id)
        owned_map = _active_versions_map(user_id) if user_id else {}
        result: List[PlanResponse] = []
        for row in rows:
            cat_key = str(row["project_category_id"]) if row.get("project_category_id") else "global"
            owned_versions = _owned_versions(owned_map, cat_key)
            unlocks = set(row.get("unlocks_versions") or [])
            req_ver = row.get("requires_version")

            already_owned = bool(user_id and unlocks.issubset(owned_versions))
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

            result.append(_to_plan_response(row, user_eligible=eligible, already_owned=already_owned))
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
        cat_key = str(plan["project_category_id"]) if plan.get("project_category_id") else "global"
        owned_versions = _owned_versions(_active_versions_map(user_id), cat_key)
        unlocks = set(plan["unlocks_versions"])

        if unlocks.issubset(owned_versions):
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

        rzp = _get_razorpay_client()
        settings = get_settings()
        order_payload = {
            "amount": int(plan["price_paise"]),
            "currency": plan.get("currency", "INR"),
            "receipt": f"inf_{user_id[:8]}_{str(plan['id'])[:8]}",
            "notes": {
                "user_id": user_id,
                "plan_id": str(plan["id"]),
                "plan_code": plan["code"],
            },
        }
        try:
            rzp_order = rzp.order.create(data=order_payload)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Razorpay order creation failed: {exc}",
            )

        pay_res = (
            admin.table("payments")
            .insert(
                {
                    "user_id": user_id,
                    "plan_id": plan["id"],
                    "razorpay_order_id": rzp_order["id"],
                    "amount_paise": int(plan["price_paise"]),
                    "currency": plan.get("currency", "INR"),
                    "status": "created",
                }
            )
            .execute()
        )
        payment = pay_res.data[0]
        return CreateOrderResponse(
            payment_id=str(payment["id"]),
            razorpay_order_id=rzp_order["id"],
            razorpay_key_id=settings.RAZORPAY_KEY_ID,
            amount_paise=int(plan["price_paise"]),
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

        admin = get_supabase_admin()
        pay_res = (
            admin.table("payments")
            .select("*")
            .eq("razorpay_order_id", body.razorpay_order_id)
            .eq("user_id", user_id)
            .maybe_single()
            .execute()
        )
        payment = pay_res.data
        if not payment:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment order not found.")

        # Verify HMAC-SHA256 signature: razorpay_order_id|razorpay_payment_id
        msg = f"{body.razorpay_order_id}|{body.razorpay_payment_id}".encode("utf-8")
        expected = hmac.new(
            settings.RAZORPAY_KEY_SECRET.encode("utf-8"), msg, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, body.razorpay_signature):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Razorpay payment signature.",
            )

        entitlement = _activate_payment_and_grant_entitlement(
            payment_row=payment,
            razorpay_payment_id=body.razorpay_payment_id,
            razorpay_signature=body.razorpay_signature,
        )
        return VerifyPaymentResponse(
            message="Payment verified and access unlocked.",
            payment_id=str(payment["id"]),
            razorpay_payment_id=body.razorpay_payment_id,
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
        pay_entity = ((event.get("payload") or {}).get("payment") or {}).get("entity") or {}
        order_id = pay_entity.get("order_id")
        rzp_payment_id = pay_entity.get("id")

        if not order_id:
            return {"status": "ignored"}

        admin = get_supabase_admin()
        pay_res = (
            admin.table("payments")
            .select("*")
            .eq("razorpay_order_id", order_id)
            .maybe_single()
            .execute()
        )
        payment = pay_res.data
        if not payment:
            return {"status": "order_not_found"}

        if event_type == "payment.captured" and rzp_payment_id:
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
        return UserAccessSummaryResponse(
            user_id=user_id,
            role=role,
            has_full_admin_access=(role in ("admin", "maintainer")),
            active_versions_by_category=active_map,
            entitlements=entitlements,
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
