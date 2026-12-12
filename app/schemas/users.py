import re
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

ProfileRole = Literal["admin", "maintainer", "consumer", "viewer"]
E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_PASSWORD_CLASSES = (
    re.compile(r"[a-z]"),
    re.compile(r"[A-Z]"),
    re.compile(r"[0-9]"),
    re.compile(r"[^A-Za-z0-9]"),
)


def _validate_password(value: str) -> str:
    if not all(pattern.search(value) for pattern in _PASSWORD_CLASSES):
        raise ValueError(
            "Password must include a lowercase letter, an uppercase letter, a number, and a symbol"
        )
    return value


def _clean_optional(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _clean_mobile(value: Optional[str]) -> Optional[str]:
    cleaned = _clean_optional(value)
    if cleaned is None:
        return None
    cleaned = cleaned.replace(" ", "").replace("-", "")
    if not E164_RE.match(cleaned):
        raise ValueError("Phone number must be in E.164 format, e.g. +919876543210")
    return cleaned


class AdminUserCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    mobile: Optional[str] = Field(default=None, max_length=20)
    role: ProfileRole = "consumer"
    avatar_path: Optional[str] = Field(default=None, max_length=500)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_password(value)

    @field_validator("first_name", "last_name", "avatar_path")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)

    @field_validator("mobile")
    @classmethod
    def check_mobile(cls, value: Optional[str]) -> Optional[str]:
        return _clean_mobile(value)


class AdminUserUpdateRequest(BaseModel):
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    email: Optional[EmailStr] = None
    mobile: Optional[str] = Field(default=None, max_length=20)
    role: Optional[ProfileRole] = None
    avatar_path: Optional[str] = Field(default=None, max_length=500)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("Email must not be blank")
        return cleaned

    @field_validator("first_name", "last_name", "avatar_path")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)

    @field_validator("mobile")
    @classmethod
    def check_mobile(cls, value: Optional[str]) -> Optional[str]:
        return _clean_mobile(value)

    @model_validator(mode="after")
    def require_one_field(self) -> "AdminUserUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        return self


class AdminUserPasswordRequest(BaseModel):
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return _validate_password(value)


class AdminUserResponse(BaseModel):
    id: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    mobile: Optional[str] = None
    role: str
    avatar_path: Optional[str] = None
    created_at: datetime
    login_method: str
    last_sign_in_at: Optional[datetime] = None
    email_confirmed: bool = False


class AdminUserDeleteResponse(BaseModel):
    message: str
    id: str


class AdminUserPasswordResponse(BaseModel):
    message: str
    id: str
