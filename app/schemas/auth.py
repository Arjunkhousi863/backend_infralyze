import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def _validate_e164(v: str) -> str:
    cleaned = v.strip().replace(" ", "").replace("-", "")
    if not E164_RE.match(cleaned):
        raise ValueError("Phone number must be in E.164 format, e.g. +919876543210")
    return cleaned


# ---------- Email & Password ----------

class EmailRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    mobile: Optional[str] = Field(default=None, max_length=20)

    @field_validator("mobile")
    @classmethod
    def check_mobile(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v.strip() == "":
            return None
        return _validate_e164(v)


class EmailLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr
    redirect_to: Optional[str] = Field(
        default=None,
        description="Optional trusted frontend URL. The reset link always opens /reset-password.",
    )


class ResetPasswordRequest(BaseModel):
    access_token: str = Field(..., min_length=1, description="Recovery access_token from the reset link URL fragment")
    new_password: str = Field(..., min_length=6, max_length=128)


# ---------- Google OAuth ----------

class GoogleOAuthUrlResponse(BaseModel):
    url: str
    provider: str = "google"


class GoogleCallbackRequest(BaseModel):
    """Exchange OAuth PKCE code or pass an already-issued Google Supabase access_token."""
    code: Optional[str] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None


class GoogleIdTokenLoginRequest(BaseModel):
    """For mobile apps / Google One Tap sending a Google ID token directly."""
    id_token: str
    nonce: Optional[str] = None


# ---------- Phone OTP (Meta WhatsApp Cloud API via Supabase Send SMS Hook) ----------

class PhoneOtpSendRequest(BaseModel):
    phone: str = Field(..., description="E.164 format, e.g. +919876543210")
    mode: str = Field(
        default="login",
        pattern="^(login|register)$",
        description="'register' for new users, 'login' for existing phone users",
    )
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        return _validate_e164(v)


class PhoneOtpVerifyRequest(BaseModel):
    phone: str = Field(..., description="E.164 format, e.g. +919876543210")
    token: str = Field(..., min_length=4, max_length=10, description="OTP code received on WhatsApp")

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str) -> str:
        return _validate_e164(v)


class MessageResponse(BaseModel):
    message: str
    detail: Optional[Dict[str, Any]] = None


# ---------- Session / Token ----------

class RefreshTokenRequest(BaseModel):
    refresh_token: str


class LastLoginInfo(BaseModel):
    last_sign_in_at: Optional[datetime] = None
    last_event_at: Optional[datetime] = None
    method: Optional[str] = None
    user_agent: Optional[str] = None


class UserProfileResponse(BaseModel):
    id: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    mobile: Optional[str] = None
    role: str = "consumer"
    avatar_path: Optional[str] = None
    created_at: Optional[datetime] = None
    login_method: str
    last_login: LastLoginInfo


class AuthTokenResponse(BaseModel):
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    expires_in: Optional[int] = None
    expires_at: Optional[int] = None
    user: UserProfileResponse
    email_confirmation_required: bool = False


class UpdateProfileRequest(BaseModel):
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    mobile: Optional[str] = Field(default=None, max_length=20)
    avatar_path: Optional[str] = Field(default=None, max_length=500)


class LoginEventItem(BaseModel):
    id: int
    user_id: str
    method: str
    user_agent: Optional[str] = None
    created_at: datetime


class LoginHistoryResponse(BaseModel):
    user_id: str
    last_sign_in_at: Optional[datetime] = None
    events: List[LoginEventItem]
