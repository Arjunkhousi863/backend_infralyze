from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.plan_access import UnlockPlanResponse


def _clean_required(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} must not be blank")
    return cleaned


def _clean_optional(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class ChapterCreateRequest(BaseModel):
    project_category_id: UUID
    chapter_number: str = Field(..., min_length=1, max_length=200)
    title: str = Field(..., min_length=1, max_length=500)
    description: Optional[str] = Field(default=None, max_length=10000)
    sort_order: int = Field(default=0, ge=0)
    data_version: int = Field(default=1, ge=1)

    @field_validator("chapter_number")
    @classmethod
    def strip_chapter_number(cls, value: str) -> str:
        return _clean_required(value, "Chapter number")

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return _clean_required(value, "Title")

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)


class ChapterUpdateRequest(BaseModel):
    project_category_id: Optional[UUID] = None
    chapter_number: Optional[str] = Field(default=None, min_length=1, max_length=200)
    title: Optional[str] = Field(default=None, min_length=1, max_length=500)
    description: Optional[str] = Field(default=None, max_length=10000)
    sort_order: Optional[int] = Field(default=None, ge=0)
    data_version: Optional[int] = Field(default=None, ge=1)

    @field_validator("chapter_number")
    @classmethod
    def strip_chapter_number(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Chapter number")

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Title")

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)

    @model_validator(mode="after")
    def require_one_field(self) -> "ChapterUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        return self


class ChapterResponse(BaseModel):
    id: str
    project_category_id: str
    project_category_name: Optional[str] = None
    project_category_slug: Optional[str] = None
    chapter_number: str
    title: str
    description: Optional[str] = None
    sort_order: int
    data_version: int
    added_by: Optional[str] = None
    added_by_name: Optional[str] = None
    created_at: datetime
    locked: bool = False
    plans: List[UnlockPlanResponse] = Field(default_factory=list)


class ChapterDeleteResponse(BaseModel):
    message: str
    id: str
