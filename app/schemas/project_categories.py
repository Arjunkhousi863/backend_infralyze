from datetime import datetime
from typing import List, Optional

import re

from pydantic import BaseModel, Field, field_validator

from app.schemas.plan_access import UnlockPlanResponse


_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def slugify(value: str) -> str:
    cleaned = value.strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned)
    cleaned = cleaned.strip("-")
    return cleaned


class ProjectCategoryCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    slug: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sort_order: int = Field(default=0)
    coming_soon: bool = False
    icon: str = Field(default="ruler", min_length=1, max_length=100)
    image_path: Optional[str] = Field(
        default=None,
        max_length=2000,
        description="Optional existing public URL/path if not uploading a file",
    )

    @field_validator("name", "icon")
    @classmethod
    def strip_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Must not be blank")
        return cleaned

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not _SLUG_RE.match(cleaned):
            raise ValueError("Slug must be lowercase letters, numbers, and hyphens")
        return cleaned

    @field_validator("image_path")
    @classmethod
    def normalize_image_path(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    def resolved_slug(self) -> str:
        return self.slug or slugify(self.name)


class ProjectCategoryUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    slug: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sort_order: Optional[int] = None
    coming_soon: Optional[bool] = None
    icon: Optional[str] = Field(default=None, min_length=1, max_length=100)
    image_path: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("name", "icon")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Must not be blank")
        return cleaned

    @field_validator("slug")
    @classmethod
    def normalize_slug(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("Slug must not be blank")
        if not _SLUG_RE.match(cleaned):
            raise ValueError("Slug must be lowercase letters, numbers, and hyphens")
        return cleaned

    @field_validator("image_path")
    @classmethod
    def normalize_image_path(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ProjectCategoryResponse(BaseModel):
    id: str
    name: str
    slug: str
    image_path: str
    image_url: Optional[str] = None
    sort_order: int
    coming_soon: bool
    icon: str
    created_at: datetime
    locked: bool = False
    plans: List[UnlockPlanResponse] = Field(default_factory=list)


class ProjectCategoryDeleteResponse(BaseModel):
    message: str
    id: str
