from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class CircularRefCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    sort_order: int = Field(default=0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be blank")
        return cleaned


class CircularRefUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sort_order: Optional[int] = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be blank")
        return cleaned

    @model_validator(mode="after")
    def require_one_field(self) -> "CircularRefUpdateRequest":
        if self.name is None and self.sort_order is None:
            raise ValueError("Provide at least one of name or sort_order")
        return self


class CircularRefResponse(BaseModel):
    id: str
    name: str
    sort_order: int
    created_at: datetime


class CircularRefDeleteResponse(BaseModel):
    message: str
    id: str
