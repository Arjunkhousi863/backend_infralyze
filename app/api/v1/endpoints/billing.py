from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.permissions import require_permission
from app.core.security import CurrentUser, get_current_user, get_optional_current_user
from app.schemas.billing import (
    AdminBillingSummaryResponse,
    AdminEntitlementResponse,
    AdminPaymentResponse,
    AdminUserBillingResponse,
    CheckoutConfigResponse,
    ConfirmPaymentRequest,
    CreateOrderRequest,
    CreateOrderResponse,
    PaymentFailedRequest,
    PaymentFailedResponse,
    PaymentResponse,
    PlanCreateRequest,
    PlanDeleteResponse,
    PlanResponse,
    PlanUpdateRequest,
    UserAccessSummaryResponse,
    VerifyPaymentRequest,
    VerifyPaymentResponse,
)
from app.schemas.plan_access import (
    PlanAccessCatalogResponse,
    PlanAccessOptionsResponse,
    PlanAccessResponse,
    PlanAccessUpdateRequest,
)
from app.services.billing_service import BillingService
from app.services.plan_access_service import PlanAccessService, build_access_context

router = APIRouter(prefix="/billing", tags=["Plans & Razorpay Payments"])


# ---------- 1. Admin Plan Management ----------

@router.post("/admin/plans", response_model=PlanResponse)
def admin_create_plan(
    body: PlanCreateRequest,
    admin_user: CurrentUser = Depends(require_permission("billing.manage")),
):
    """
    Admin-only: create a global plan. Do not send project_category_id.
    Optional access_rules can be sent here, or saved later with PUT .../access.
    """
    plan = BillingService.create_plan(body, admin_user_id=admin_user.id)
    if not body.access_rules:
        return plan
    try:
        PlanAccessService.replace_plan_access(
            plan.id, PlanAccessUpdateRequest(rules=body.access_rules)
        )
    except HTTPException:
        BillingService.delete_plan(plan.id)
        raise
    return BillingService.get_plan(plan.id)


@router.patch("/admin/plans/{plan_id}", response_model=PlanResponse)
def admin_update_plan(
    plan_id: str,
    body: PlanUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("billing.manage")),
):
    """Admin-only: Update price, duration_days, unlocked versions, or active status."""
    return BillingService.update_plan(plan_id, body)


@router.get("/admin/access", response_model=PlanAccessCatalogResponse)
def admin_plan_access_catalog(
    admin_user: CurrentUser = Depends(require_permission("billing.view", "billing.manage")),
):
    """Admin-only: every plan and the sections or rows it unlocks."""
    return PlanAccessService.list_catalog(active_only=False)


@router.get("/admin/access/options", response_model=PlanAccessOptionsResponse)
def admin_plan_access_options(
    admin_user: CurrentUser = Depends(require_permission("billing.view", "billing.manage")),
):
    """Admin-only: section list plus picker rows for whole-section or partial plan access."""
    return PlanAccessService.list_options()


@router.get("/admin/plans/{plan_id}/access", response_model=PlanAccessResponse)
def admin_get_plan_access(
    plan_id: str,
    admin_user: CurrentUser = Depends(require_permission("billing.view", "billing.manage")),
):
    """Admin-only: sections and selected rows attached to one plan."""
    return PlanAccessService.get_plan_access(plan_id)


@router.put("/admin/plans/{plan_id}/access", response_model=PlanAccessResponse)
def admin_replace_plan_access(
    plan_id: str,
    body: PlanAccessUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("billing.manage")),
):
    """
    Admin-only: replace which sections or selected rows this plan unlocks.
    Use scope=section for a whole section, or scope=partial with resource_ids.
    Send rules=[] to clear plan gating for this plan.
    """
    return PlanAccessService.replace_plan_access(plan_id, body)


@router.get("/admin/plans", response_model=List[PlanResponse])
def admin_list_all_plans(
    admin_user: CurrentUser = Depends(require_permission("billing.view", "billing.manage")),
):
    """Admin-only: List all plans (including inactive), with access_rules."""
    return BillingService.list_plans(user_id=None, include_inactive=True)


@router.get("/admin/plans/{plan_id}", response_model=PlanResponse)
def admin_get_plan(
    plan_id: str,
    admin_user: CurrentUser = Depends(require_permission("billing.view", "billing.manage")),
):
    """Admin-only: one plan with its access rules."""
    return BillingService.get_plan(plan_id)


@router.delete("/admin/plans/{plan_id}", response_model=PlanDeleteResponse)
def admin_delete_plan(
    plan_id: str,
    admin_user: CurrentUser = Depends(require_permission("billing.manage")),
):
    """
    Admin-only: delete a billing plan.
    Plans with payment or entitlement history cannot be deleted; deactivate them instead.
    """
    return BillingService.delete_plan(plan_id)


@router.get("/admin/summary", response_model=AdminBillingSummaryResponse)
def admin_billing_summary(
    admin_user: CurrentUser = Depends(require_permission("billing.view")),
):
    """Admin-only: payment totals, revenue, and active/expired plan counts."""
    return BillingService.admin_billing_summary()


@router.get("/admin/payments", response_model=List[AdminPaymentResponse])
def admin_list_payments(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    user_id: Optional[str] = Query(default=None),
    plan_id: Optional[str] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("billing.view")),
):
    """Admin-only: list Razorpay payments with user, plan, and active/expired status."""
    return BillingService.list_admin_payments(
        status_filter=status_filter,
        user_id=user_id,
        plan_id=plan_id,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/payments/{payment_id}", response_model=AdminPaymentResponse)
def admin_get_payment(
    payment_id: str,
    admin_user: CurrentUser = Depends(require_permission("billing.view")),
):
    """Admin-only: one payment with buyer, plan, and entitlement details."""
    return BillingService.get_admin_payment(payment_id)


@router.get("/admin/entitlements", response_model=List[AdminEntitlementResponse])
def admin_list_entitlements(
    user_id: Optional[str] = Query(default=None),
    plan_id: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    active_only: bool = Query(default=False),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("billing.view")),
):
    """Admin-only: list user plan entitlements and whether each is currently active."""
    return BillingService.list_admin_entitlements(
        user_id=user_id,
        plan_id=plan_id,
        status_filter=status_filter,
        active_only=active_only,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/users/{user_id}", response_model=AdminUserBillingResponse)
def admin_user_billing(
    user_id: str,
    admin_user: CurrentUser = Depends(require_permission("billing.view")),
):
    """Admin-only: one user's purchases, entitlements, and whether plans are active."""
    return BillingService.get_admin_user_billing(user_id)


# ---------- 2. User Plan Discovery ----------

@router.get("/access", response_model=PlanAccessCatalogResponse)
def public_plan_access_catalog():
    """Which active plans unlock which sections or selected rows."""
    return PlanAccessService.list_catalog(active_only=True)


@router.get("/plans/{plan_id}/access", response_model=PlanAccessResponse)
def public_plan_access(plan_id: str):
    """Sections and selected rows unlocked by one plan."""
    return PlanAccessService.get_plan_access(plan_id)


@router.get("/plans", response_model=List[PlanResponse])
def list_plans_for_user(
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    List active global plans, including access_rules.
    Bearer token is optional. With a token, user_eligible and already_owned are filled.
    """
    return BillingService.list_plans(user_id=user.id if user else None, include_inactive=False)


# ---------- 3. Razorpay Checkout & Webhook ----------

@router.get("/checkout-config", response_model=CheckoutConfigResponse)
def checkout_config():
    """Public Razorpay key id for Standard Checkout. Never returns the key secret."""
    return BillingService.checkout_config()


@router.post("/payments/create-order", response_model=CreateOrderResponse)
def create_razorpay_order(
    body: CreateOrderRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Create a Razorpay order for an eligible plan or upgrade plan."""
    return BillingService.create_order(body, user_id=user.id)


@router.post("/payments/verify", response_model=VerifyPaymentResponse)
def verify_razorpay_payment(
    body: VerifyPaymentRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Verify Razorpay Checkout HMAC signature and grant time-based version entitlement."""
    return BillingService.verify_payment(body, user_id=user.id)


@router.post("/payments/confirm", response_model=VerifyPaymentResponse)
def confirm_razorpay_payment(
    body: ConfirmPaymentRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Confirm a captured Razorpay payment with the Razorpay API and unlock access."""
    return BillingService.confirm_payment(body, user_id=user.id)


@router.post("/payments/failed", response_model=PaymentFailedResponse)
def mark_razorpay_payment_failed(
    body: PaymentFailedRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Record a cancelled or failed checkout so admin payment history stays accurate."""
    return BillingService.mark_payment_failed(body, user_id=user.id)


@router.post("/payments/webhook")
async def razorpay_webhook(request: Request):
    """Server-to-server Razorpay webhook (handles payment.captured, payment.failed, refund.processed)."""
    raw_body = await request.body()
    sig = request.headers.get("X-Razorpay-Signature")
    return BillingService.handle_razorpay_webhook(raw_body=raw_body, signature=sig)


# ---------- 4. My Entitlements / Access Summary ----------

@router.get("/me/entitlements", response_model=UserAccessSummaryResponse)
def get_my_entitlements(user: CurrentUser = Depends(get_current_user)):
    """Return active unlocked versions per category and all time-based entitlements."""
    return BillingService.get_user_access_summary(user_id=user.id, role=user.role)


@router.get("/me/access", response_model=UserAccessSummaryResponse)
def get_my_plan_access(user: CurrentUser = Depends(get_current_user)):
    """Owned plans, unlocked versions, and which sections are locked for this user."""
    return BillingService.get_user_access_summary(user_id=user.id, role=user.role)


@router.get("/guest/access", response_model=UserAccessSummaryResponse)
def get_guest_plan_access(user: Optional[CurrentUser] = Depends(get_optional_current_user)):
    """Guest or logged-in access snapshot. Guests only see free v1 content."""
    if user:
        return BillingService.get_user_access_summary(user_id=user.id, role=user.role)
    ctx = build_access_context(None)
    return UserAccessSummaryResponse(
        user_id="",
        role="guest",
        has_full_admin_access=False,
        active_versions_by_category={"global": [1]},
        entitlements=[],
        owned_plan_ids=[],
        unlocked_sections=ctx.unlocked_section_names(),
        locked_sections=ctx.locked_section_names(),
    )


@router.get("/me/payments", response_model=List[PaymentResponse])
def get_my_payments(user: CurrentUser = Depends(get_current_user)):
    """Return the current user's Razorpay payment history and whether each plan is active."""
    return BillingService.list_user_payments(user_id=user.id)
