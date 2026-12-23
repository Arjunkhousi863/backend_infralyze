from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.chapter_items import ChapterItemTestResponse


def _clean_optional(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class ChapterItemTestCreateRequest(BaseModel):
    test_id: UUID
    group_value: Optional[str] = Field(default=None, max_length=200)
    frequency: Optional[str] = Field(default=None, max_length=5000)
    acceptance_criteria: Optional[str] = Field(default=None, max_length=10000)
    reference: Optional[str] = Field(default=None, max_length=10000)
    remark: Optional[str] = Field(default=None, max_length=10000)
    sort_order: int = Field(default=0, ge=0)
    data_version: int = Field(default=1, ge=1)

    @field_validator(
        "group_value",
        "frequency",
        "acceptance_criteria",
        "reference",
        "remark",
    )
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)


class ChapterItemTestUpdateRequest(BaseModel):
    test_id: Optional[UUID] = None
    group_value: Optional[str] = Field(default=None, max_length=200)
    frequency: Optional[str] = Field(default=None, max_length=5000)
    acceptance_criteria: Optional[str] = Field(default=None, max_length=10000)
    reference: Optional[str] = Field(default=None, max_length=10000)
    remark: Optional[str] = Field(default=None, max_length=10000)
    sort_order: Optional[int] = Field(default=None, ge=0)
    data_version: Optional[int] = Field(default=None, ge=1)

    @field_validator(
        "group_value",
        "frequency",
        "acceptance_criteria",
        "reference",
        "remark",
    )
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)

    @model_validator(mode="after")
    def require_one_field(self) -> "ChapterItemTestUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        return self


class ChapterItemTestReplaceRow(BaseModel):
    test_id: UUID
    group_value: Optional[str] = Field(default=None, max_length=200)
    frequency: Optional[str] = Field(default=None, max_length=5000)
    acceptance_criteria: Optional[str] = Field(default=None, max_length=10000)
    reference: Optional[str] = Field(default=None, max_length=10000)
    remark: Optional[str] = Field(default=None, max_length=10000)
    sort_order: int = Field(default=0, ge=0)

    @field_validator(
        "group_value",
        "frequency",
        "acceptance_criteria",
        "reference",
        "remark",
    )
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional(value)


class ChapterItemTestReplaceRequest(BaseModel):
    """Replace the full set of linked tests for one chapter item (admin editor save)."""

    rows: List[ChapterItemTestReplaceRow] = Field(default_factory=list)


class ChapterItemTestGroup(BaseModel):
    group_value: Optional[str] = None
    tests: List[ChapterItemTestResponse] = Field(default_factory=list)


class ChapterItemTestsGroupedResponse(BaseModel):
    chapter_item_id: str
    groups: List[ChapterItemTestGroup]


class ChapterItemMaterialTestsResponse(BaseModel):
    """Tests for one selected standard material on a SOR chapter item."""

    chapter_item_id: str
    material: str
    is_standard: bool
    tests: List[ChapterItemTestResponse] = Field(default_factory=list)


class ChapterItemTestDeleteResponse(BaseModel):
    message: str
    id: str
