from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class ImportantLinkCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    url: str = Field(..., min_length=8, max_length=2000)
    sort_order: int = Field(default=0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be blank")
        if len(cleaned) > 200:
            raise ValueError("Name must be at most 200 characters")
        return cleaned

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.lower().startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return cleaned


class ImportantLinkUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    url: Optional[str] = Field(default=None, min_length=8, max_length=2000)
    sort_order: Optional[int] = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be blank")
        if len(cleaned) > 200:
            raise ValueError("Name must be at most 200 characters")
        return cleaned

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned.lower().startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return cleaned

    @model_validator(mode="after")
    def require_one_field(self) -> "ImportantLinkUpdateRequest":
        if self.name is None and self.url is None and self.sort_order is None:
            raise ValueError("Provide at least one of name, url, or sort_order")
        return self


class ImportantLinkResponse(BaseModel):
    id: str
    name: str
    url: str
    sort_order: int
    created_at: datetime


class ImportantLinkDeleteResponse(BaseModel):
    message: str
    id: str
