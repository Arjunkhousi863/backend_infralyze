from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


def _clean_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Name must not be blank")
    return cleaned


class TestRefCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    sort_order: int = Field(default=0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return _clean_name(value)


class TestRefUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sort_order: Optional[int] = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_name(value)

    @model_validator(mode="after")
    def require_one_field(self) -> "TestRefUpdateRequest":
        if self.name is None and self.sort_order is None:
            raise ValueError("Provide at least one of name or sort_order")
        return self


class TestMaterialCreateRequest(TestRefCreateRequest):
    is_standard: bool = Field(default=True)


class TestMaterialUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sort_order: Optional[int] = None
    is_standard: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_name(value)

    @model_validator(mode="after")
    def require_one_field(self) -> "TestMaterialUpdateRequest":
        if self.name is None and self.sort_order is None and self.is_standard is None:
            raise ValueError("Provide at least one of name, sort_order, or is_standard")
        return self


class TestRefResponse(BaseModel):
    id: str
    name: str
    sort_order: int
    created_at: datetime


class TestMaterialResponse(TestRefResponse):
    is_standard: bool


class TestRefDeleteResponse(BaseModel):
    message: str
    id: str
