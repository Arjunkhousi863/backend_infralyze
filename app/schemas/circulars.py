import json
from datetime import date, datetime
from typing import Any, List, Optional, Union

from pydantic import BaseModel, Field, field_validator

from app.schemas.plan_access import UnlockPlanResponse

DescriptionInput = Union[str, dict, list]


def _clean_required(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} must not be blank")
    return cleaned


def _normalize_description(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if not isinstance(value, str):
        raise ValueError("description must be a string or JSON object")
    cleaned = value.strip()
    return cleaned or None


class CircularCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    circular_date: date
    category: str = Field(default="General", min_length=1, max_length=200)
    issued_by: str = Field(..., min_length=1, max_length=200)
    description: Optional[DescriptionInput] = None
    notify_push: bool = False
    data_version: int = Field(default=1, ge=1)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return _clean_required(value, "Title")

    @field_validator("category")
    @classmethod
    def strip_category(cls, value: str) -> str:
        return _clean_required(value, "Category")

    @field_validator("issued_by")
    @classmethod
    def strip_issued_by(cls, value: str) -> str:
        return _clean_required(value, "Issued by")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: Optional[DescriptionInput]) -> Optional[str]:
        return _normalize_description(value)


class CircularUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=500)
    circular_date: Optional[date] = None
    category: Optional[str] = Field(default=None, min_length=1, max_length=200)
    issued_by: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[DescriptionInput] = None
    notify_push: Optional[bool] = None
    data_version: Optional[int] = Field(default=None, ge=1)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Title")

    @field_validator("category")
    @classmethod
    def strip_category(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Category")

    @field_validator("issued_by")
    @classmethod
    def strip_issued_by(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Issued by")

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: Optional[DescriptionInput]) -> Optional[str]:
        return _normalize_description(value)

    def has_field_updates(self) -> bool:
        return any(
            value is not None
            for value in (
                self.title,
                self.circular_date,
                self.category,
                self.issued_by,
                self.description,
                self.notify_push,
                self.data_version,
            )
        )


class CircularResponse(BaseModel):
    id: str
    title: str
    circular_date: date
    category: str
    issued_by: str
    description: Optional[str] = None
    description_json: Optional[Any] = None
    notify_push: bool
    file_path: str
    file_name: Optional[str] = None
    file_url: Optional[str] = None
    download_url: Optional[str] = None
    uploaded_by: str
    uploader_name: Optional[str] = None
    created_at: datetime
    data_version: int
    locked: bool = False
    plans: List[UnlockPlanResponse] = Field(default_factory=list)


class CircularDeleteResponse(BaseModel):
    message: str
    id: str
