from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.schemas.plan_access import UnlockPlanResponse

LabType = Literal["private", "government"]


def _word_count(value: str) -> int:
    parts = [p for p in value.strip().split() if p]
    return len(parts)


class LabCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    lab_type: LabType
    contact_person: Optional[str] = Field(default=None, max_length=200)
    contact_mobile: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=1000)
    email: Optional[EmailStr] = None
    website: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=2000)
    map_url: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be blank")
        return cleaned

    @field_validator("contact_person", "contact_mobile", "address", "website", "description", "map_url")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("description")
    @classmethod
    def check_description_words(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if _word_count(value) > 50:
            raise ValueError("Description must be 50 words or fewer")
        return value

    @field_validator("website", "map_url")
    @classmethod
    def check_http_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return value


class LabUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    lab_type: Optional[LabType] = None
    contact_person: Optional[str] = Field(default=None, max_length=200)
    contact_mobile: Optional[str] = Field(default=None, max_length=30)
    address: Optional[str] = Field(default=None, max_length=1000)
    email: Optional[EmailStr] = None
    website: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=2000)
    map_url: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Name must not be blank")
        return cleaned

    @field_validator("contact_person", "contact_mobile", "address", "website", "description", "map_url")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("description")
    @classmethod
    def check_description_words(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if _word_count(value) > 50:
            raise ValueError("Description must be 50 words or fewer")
        return value

    @field_validator("website", "map_url")
    @classmethod
    def check_http_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return value


class LabResponse(BaseModel):
    id: str
    name: str
    lab_type: str
    contact_person: Optional[str] = None
    contact_mobile: Optional[str] = None
    address: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    description: Optional[str] = None
    logo_path: Optional[str] = None
    logo_url: Optional[str] = None
    map_url: Optional[str] = None
    uploaded_by: str
    created_at: datetime
    sort_order: int = 0
    locked: bool = False
    plans: List[UnlockPlanResponse] = Field(default_factory=list)


class LabDeleteResponse(BaseModel):
    message: str
    id: str


class LabReorderRequest(BaseModel):
    lab_ids: List[UUID] = Field(..., min_length=1)

    @model_validator(mode="after")
    def unique_ids(self) -> "LabReorderRequest":
        ids = [str(lab_id) for lab_id in self.lab_ids]
        if len(ids) != len(set(ids)):
            raise ValueError("lab_ids must not contain duplicates")
        return self
