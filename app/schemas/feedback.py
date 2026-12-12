from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator

FeedbackType = Literal["feedback", "bug", "feature"]
FeedbackStatus = Literal["new", "read", "resolved"]


class FeedbackCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    type: FeedbackType = "feedback"
    message: str = Field(..., min_length=1, max_length=5000)

    @field_validator("name", "message")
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


class FeedbackUpdateRequest(BaseModel):
    status: FeedbackStatus


class FeedbackResponse(BaseModel):
    id: str
    name: str
    email: str
    type: str
    message: str
    submitted_by: Optional[str] = None
    status: str
    created_at: datetime


class FeedbackDeleteResponse(BaseModel):
    message: str
    id: str
