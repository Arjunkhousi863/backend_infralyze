from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

ContactMessageStatus = Literal["new", "read", "resolved"]


class ContactMessageCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    subject: str = Field(..., min_length=1, max_length=300)
    message: str = Field(..., min_length=1, max_length=10000)
    screenshot_path: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Optional storage path already uploaded to contact-attachments",
    )

    @field_validator("name", "subject", "message")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Must not be blank")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return str(value).strip().lower()

    @field_validator("screenshot_path")
    @classmethod
    def normalize_path(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ContactMessageUpdateRequest(BaseModel):
    status: ContactMessageStatus


class ContactMessageResponse(BaseModel):
    id: str
    name: str
    email: str
    subject: str
    message: str
    submitted_by: Optional[str] = None
    status: str
    screenshot_path: Optional[str] = None
    screenshot_url: Optional[str] = None
    created_at: datetime


class ContactMessageDeleteResponse(BaseModel):
    message: str
    id: str
