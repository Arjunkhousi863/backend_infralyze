import json
from datetime import datetime
from typing import Any, List, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.plan_access import UnlockPlanResponse

CriteriaInput = Union[str, dict, list]


def _clean_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Name must not be blank")
    return cleaned


def _normalize_criteria_text(value: Any) -> str:
    if isinstance(value, (dict, list)):
        encoded = json.dumps(value, ensure_ascii=False)
        if not encoded or encoded in ("{}", "[]"):
            raise ValueError("criteria_text must not be empty")
        return encoded
    if not isinstance(value, str):
        raise ValueError("criteria_text must be a string or JSON object")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("criteria_text must not be blank")
    return cleaned


class AcceptanceCriteriaCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=500)
    criteria_text: CriteriaInput
    data_version: int = Field(default=1, ge=1)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return _clean_name(value)

    @field_validator("criteria_text")
    @classmethod
    def normalize_criteria(cls, value: CriteriaInput) -> str:
        return _normalize_criteria_text(value)


class AcceptanceCriteriaUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=500)
    criteria_text: Optional[CriteriaInput] = None
    data_version: Optional[int] = Field(default=None, ge=1)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_name(value)

    @field_validator("criteria_text")
    @classmethod
    def normalize_criteria(cls, value: Optional[CriteriaInput]) -> Optional[str]:
        if value is None:
            return None
        return _normalize_criteria_text(value)

    @model_validator(mode="after")
    def require_one_field(self) -> "AcceptanceCriteriaUpdateRequest":
        if self.name is None and self.criteria_text is None and self.data_version is None:
            raise ValueError("Provide at least one of name, criteria_text, or data_version")
        return self


class AcceptanceCriteriaResponse(BaseModel):
    id: str
    name: str
    criteria_text: str
    criteria_json: Optional[Any] = None
    uploaded_by: str
    uploader_name: Optional[str] = None
    created_at: datetime
    data_version: int
    locked: bool = False
    plans: List[UnlockPlanResponse] = Field(default_factory=list)


class AcceptanceCriteriaDeleteResponse(BaseModel):
    message: str
    id: str
