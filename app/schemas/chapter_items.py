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


def _clean_names(value: Optional[List[str]], label: str) -> Optional[List[str]]:
    if value is None:
        return None
    cleaned: List[str] = []
    seen = set()
    for item in value:
        name = (item or "").strip()
        if not name:
            raise ValueError(f"Each {label} must not be blank")
        if name in seen:
            continue
        seen.add(name)
        cleaned.append(name)
    return cleaned or None


class ChapterItemCreateRequest(BaseModel):
    chapter_id: UUID
    item_number: str = Field(..., min_length=1, max_length=100)
    title: str = Field(..., min_length=1, max_length=500)
    description: Optional[str] = Field(default=None, max_length=20000)
    scope: Optional[str] = Field(default=None, max_length=20000)
    material: Optional[List[str]] = Field(default=None, max_length=50)
    job_mix_formula: Optional[str] = Field(default=None, max_length=10000)
    construction_operation: Optional[str] = Field(default=None, max_length=200)
    construction_operations: Optional[List[str]] = Field(default=None, max_length=50)
    opening_to_traffic: Optional[str] = Field(default=None, max_length=10000)
    tips_and_tricks: Optional[str] = Field(default=None, max_length=20000)
    unit: Optional[str] = Field(default=None, max_length=50)
    rate: Optional[float] = Field(default=None, ge=0)
    sort_order: int = Field(default=0, ge=0)
    data_version: int = Field(default=1, ge=1)

    @field_validator("item_number")
    @classmethod
    def strip_item_number(cls, value: str) -> str:
        return _clean_required(value, "Item number")

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return _clean_required(value, "Title")

    @field_validator(
        "description",
        "scope",
        "job_mix_formula",
        "construction_operation",
        "opening_to_traffic",
        "tips_and_tricks",
        "unit",
    )
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)

    @field_validator("material")
    @classmethod
    def strip_material(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return _clean_names(value, "material")

    @field_validator("construction_operations")
    @classmethod
    def strip_operations(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return _clean_names(value, "construction operation")


class ChapterItemUpdateRequest(BaseModel):
    chapter_id: Optional[UUID] = None
    item_number: Optional[str] = Field(default=None, min_length=1, max_length=100)
    title: Optional[str] = Field(default=None, min_length=1, max_length=500)
    description: Optional[str] = Field(default=None, max_length=20000)
    scope: Optional[str] = Field(default=None, max_length=20000)
    material: Optional[List[str]] = Field(default=None, max_length=50)
    job_mix_formula: Optional[str] = Field(default=None, max_length=10000)
    construction_operation: Optional[str] = Field(default=None, max_length=200)
    construction_operations: Optional[List[str]] = Field(default=None, max_length=50)
    opening_to_traffic: Optional[str] = Field(default=None, max_length=10000)
    tips_and_tricks: Optional[str] = Field(default=None, max_length=20000)
    unit: Optional[str] = Field(default=None, max_length=50)
    rate: Optional[float] = Field(default=None, ge=0)
    sort_order: Optional[int] = Field(default=None, ge=0)
    data_version: Optional[int] = Field(default=None, ge=1)

    @field_validator("item_number")
    @classmethod
    def strip_item_number(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Item number")

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Title")

    @field_validator(
        "description",
        "scope",
        "job_mix_formula",
        "construction_operation",
        "opening_to_traffic",
        "tips_and_tricks",
        "unit",
    )
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)

    @field_validator("material")
    @classmethod
    def strip_material(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return _clean_names(value, "material")

    @field_validator("construction_operations")
    @classmethod
    def strip_operations(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return _clean_names(value, "construction operation")

    @model_validator(mode="after")
    def require_one_field(self) -> "ChapterItemUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        return self


class ChapterItemTestResponse(BaseModel):
    id: str
    chapter_item_id: str
    test_id: str
    test_name: Optional[str] = None
    test_type: Optional[str] = None
    test_method: Optional[str] = None
    test_on: Optional[str] = None
    test_material: List[str] = Field(default_factory=list)
    frequency: Optional[str] = None
    acceptance_criteria: Optional[str] = None
    reference: Optional[str] = None
    remark: Optional[str] = None
    group_value: Optional[str] = None
    sort_order: int = 0
    data_version: int = 1
    created_at: datetime


class ChapterItemResponse(BaseModel):
    id: str
    chapter_id: str
    chapter_number: Optional[str] = None
    chapter_title: Optional[str] = None
    item_number: str
    title: str
    description: Optional[str] = None
    scope: Optional[str] = None
    material: List[str] = Field(default_factory=list)
    job_mix_formula: Optional[str] = None
    construction_operation: Optional[str] = None
    construction_operations: List[str] = Field(default_factory=list)
    opening_to_traffic: Optional[str] = None
    tips_and_tricks: Optional[str] = None
    unit: Optional[str] = None
    rate: Optional[float] = None
    sort_order: int
    data_version: int
    added_by: Optional[str] = None
    added_by_name: Optional[str] = None
    created_at: datetime
    tests: List[ChapterItemTestResponse] = Field(default_factory=list)
    locked: bool = False
    plans: List[UnlockPlanResponse] = Field(default_factory=list)


class ChapterItemDeleteResponse(BaseModel):
    message: str
    id: str
