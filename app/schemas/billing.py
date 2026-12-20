from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


# ---------- Admin Plan Management ----------

class PlanCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=80, description="Unique slug, e.g. roads_v1_yearly or roads_v2_upgrade")
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, max_length=1000)
    project_category_id: Optional[str] = Field(
        default=None,
        description="Scope to a project_category UUID, or null for global/shared content",
    )
    unlocks_versions: List[int] = Field(..., min_length=1, description="e.g. [1], [2], or [1, 2]")
    requires_version: Optional[int] = Field(
        default=None,
        ge=1,
        description="If set (e.g. 1), only users with an active entitlement for that version can buy this upgrade plan",
    )
    price_paise: int = Field(..., ge=0, description="Amount in paise (e.g. 99900 = Rs 999.00)")
    currency: str = Field(default="INR", min_length=3, max_length=3)
    duration_days: int = Field(..., ge=1, le=3650, description="Access duration in days (e.g. 30, 90, 365)")
    is_active: bool = True

    @field_validator("unlocks_versions")
    @classmethod
    def check_versions(cls, v: List[int]) -> List[int]:
        if any(ver < 1 for ver in v):
            raise ValueError("All version numbers must be >= 1")
        return sorted(set(v))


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
    project_category_id: Optional[str] = None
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
    razorpay_key_id: str
    amount_paise: int
    currency: str
    plan_id: str
    plan_name: str
    duration_days: int


class VerifyPaymentRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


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
