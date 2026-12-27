from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.plan_access import PlanAccessRuleInput, PlanAccessRuleResponse


# ---------- Admin Plan Management ----------

class PlanCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=80, description="Unique slug, e.g. roads_v1_yearly or roads_v2_upgrade")
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, max_length=1000)
    unlocks_versions: List[int] = Field(
        default_factory=lambda: [1],
        min_length=1,
        description="e.g. [1], [2], or [1, 2]. Defaults to [1] for section-only plans.",
    )
    requires_version: Optional[int] = Field(
        default=None,
        ge=1,
        description="If set (e.g. 1), only users with an active entitlement for that version can buy this upgrade plan",
    )
    price_paise: int = Field(..., ge=0, description="Amount in paise (e.g. 99900 = Rs 999.00)")
    currency: str = Field(default="INR", min_length=3, max_length=3)
    duration_days: int = Field(..., ge=1, le=3650, description="Access duration in days (e.g. 30, 90, 365)")
    is_active: bool = True
    access_rules: List[PlanAccessRuleInput] = Field(
        default_factory=list,
        description="Optional section or partial-row unlocks. SOR categories belong here, not on the plan.",
    )

    @field_validator("unlocks_versions")
    @classmethod
    def check_versions(cls, v: List[int]) -> List[int]:
        if any(ver < 1 for ver in v):
            raise ValueError("All version numbers must be >= 1")
        return sorted(set(v))

    @field_validator("access_rules")
    @classmethod
    def unique_access_sections(cls, value: List[PlanAccessRuleInput]) -> List[PlanAccessRuleInput]:
        sections = [rule.section for rule in value]
        if len(sections) != len(set(sections)):
            raise ValueError("Each section can appear only once per plan")
        return value


class PlanUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, max_length=1000)
    unlocks_versions: Optional[List[int]] = Field(default=None, min_length=1)
    requires_version: Optional[int] = Field(default=None, ge=1)
    price_paise: Optional[int] = Field(default=None, ge=0)
    duration_days: Optional[int] = Field(default=None, ge=1, le=3650)
    is_active: Optional[bool] = None

    @field_validator("unlocks_versions")
    @classmethod
    def check_versions(cls, v: Optional[List[int]]) -> Optional[List[int]]:
        if v is None:
            return None
        if any(ver < 1 for ver in v):
            raise ValueError("All version numbers must be >= 1")
        return sorted(set(v))


class PlanResponse(BaseModel):
    id: str
    code: str
    name: str
    description: Optional[str] = None
    unlocks_versions: List[int]
    requires_version: Optional[int] = None
    price_paise: int
    price_inr: float
    currency: str
    duration_days: int
    is_active: bool
    is_default: bool = False
    is_upgrade_plan: bool
    user_eligible: Optional[bool] = None
    already_owned: Optional[bool] = None
    access_rules: List[PlanAccessRuleResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None


class PlanDeleteResponse(BaseModel):
    message: str
    id: str


# ---------- Razorpay Order & Verification ----------

class CreateOrderRequest(BaseModel):
    plan_id: str


class CreateOrderResponse(BaseModel):
    payment_id: str
    razorpay_order_id: str
    order_id: str
    razorpay_key_id: str
    amount_paise: int
    amount: int
    currency: str
    plan_id: str
    plan_name: str
    duration_days: int


class VerifyPaymentRequest(BaseModel):
    razorpay_order_id: str = Field(..., min_length=1)
    razorpay_payment_id: str = Field(..., min_length=1)
    razorpay_signature: str = Field(..., min_length=1)


class ConfirmPaymentRequest(BaseModel):
    razorpay_order_id: str = Field(..., min_length=1)
    razorpay_payment_id: Optional[str] = Field(default=None, min_length=1)


class PaymentFailedRequest(BaseModel):
    razorpay_order_id: str = Field(..., min_length=1)
    reason: Optional[str] = Field(default=None, max_length=500)


class CheckoutConfigResponse(BaseModel):
    razorpay_key_id: str
    currency: str = "INR"
    min_amount_paise: int = 100


class EntitlementResponse(BaseModel):
    id: str
    user_id: str
    plan_id: str
    payment_id: Optional[str] = None
    project_category_id: Optional[str] = None
    unlocked_versions: List[int]
    starts_at: datetime
    expires_at: datetime
    status: str
    is_currently_active: bool


class VerifyPaymentResponse(BaseModel):
    message: str
    payment_id: str
    razorpay_payment_id: str
    entitlement: EntitlementResponse


class UserAccessSummaryResponse(BaseModel):
    user_id: str
    role: str
    has_full_admin_access: bool
    active_versions_by_category: Dict[str, List[int]]
    entitlements: List[EntitlementResponse]
    owned_plan_ids: List[str] = Field(default_factory=list)
    unlocked_sections: List[str] = Field(default_factory=list)
    locked_sections: List[str] = Field(default_factory=list)


class PaymentResponse(BaseModel):
    id: str
    user_id: Optional[str] = None
    plan_id: str
    plan_code: Optional[str] = None
    plan_name: Optional[str] = None
    duration_days: Optional[int] = None
    razorpay_order_id: str
    razorpay_payment_id: Optional[str] = None
    amount_paise: int
    amount_inr: float
    currency: str
    status: str
    failure_reason: Optional[str] = None
    created_at: datetime
    paid_at: Optional[datetime] = None
    entitlement_id: Optional[str] = None
    entitlement_status: Optional[str] = None
    entitlement_starts_at: Optional[datetime] = None
    entitlement_expires_at: Optional[datetime] = None
    is_plan_active: bool = False


class AdminPaymentResponse(PaymentResponse):
    user_email: Optional[str] = None
    user_name: Optional[str] = None
    user_mobile: Optional[str] = None
    user_role: Optional[str] = None


class AdminEntitlementResponse(EntitlementResponse):
    plan_code: Optional[str] = None
    plan_name: Optional[str] = None
    duration_days: Optional[int] = None
    user_email: Optional[str] = None
    user_name: Optional[str] = None
    user_mobile: Optional[str] = None
    user_role: Optional[str] = None
    is_paid_plan: bool = False


class AdminUserBillingResponse(BaseModel):
    user_id: str
    user_email: Optional[str] = None
    user_name: Optional[str] = None
    user_mobile: Optional[str] = None
    user_role: Optional[str] = None
    has_active_paid_plan: bool
    has_active_default_plan: bool
    active_versions_by_category: Dict[str, List[int]]
    payments: List[AdminPaymentResponse]
    entitlements: List[AdminEntitlementResponse]


class AdminBillingSummaryResponse(BaseModel):
    total_payments: int
    created_payments: int
    paid_payments: int
    failed_payments: int
    refunded_payments: int
    revenue_paise: int
    revenue_inr: float
    active_entitlements: int
    expired_entitlements: int
    revoked_entitlements: int
    users_with_active_paid_plan: int
    users_with_active_plan: int


class PaymentFailedResponse(BaseModel):
    message: str
    payment_id: str
    status: str
