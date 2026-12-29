from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.plan_access import UnlockPlanResponse


def _clean_required(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} must not be blank")
    return cleaned


def _clean_materials(value: List[str]) -> List[str]:
    cleaned: List[str] = []
    seen = set()
    for item in value:
        name = (item or "").strip()
        if not name:
            raise ValueError("Each test material must not be blank")
        if name in seen:
            continue
        seen.add(name)
        cleaned.append(name)
    if not cleaned:
        raise ValueError("Provide at least one test material")
    return cleaned


class TestCreateRequest(BaseModel):
    test_name: str = Field(..., min_length=1, max_length=500)
    test_type: str = Field(..., min_length=1, max_length=200)
    test_material: List[str] = Field(..., min_length=1, max_length=50)
    test_method: str = Field(..., min_length=1, max_length=500)
    test_on: str = Field(..., min_length=1, max_length=200)
    data_version: int = Field(default=1, ge=1)

    @field_validator("test_name")
    @classmethod
    def strip_test_name(cls, value: str) -> str:
        return _clean_required(value, "Test name")

    @field_validator("test_type")
    @classmethod
    def strip_test_type(cls, value: str) -> str:
        return _clean_required(value, "Test type")

    @field_validator("test_method")
    @classmethod
    def strip_test_method(cls, value: str) -> str:
        return _clean_required(value, "Test method")

    @field_validator("test_on")
    @classmethod
    def strip_test_on(cls, value: str) -> str:
        return _clean_required(value, "Test on")

    @field_validator("test_material")
    @classmethod
    def strip_materials(cls, value: List[str]) -> List[str]:
        return _clean_materials(value)


class TestUpdateRequest(BaseModel):
    test_name: Optional[str] = Field(default=None, min_length=1, max_length=500)
    test_type: Optional[str] = Field(default=None, min_length=1, max_length=200)
    test_material: Optional[List[str]] = Field(default=None, min_length=1, max_length=50)
    test_method: Optional[str] = Field(default=None, min_length=1, max_length=500)
    test_on: Optional[str] = Field(default=None, min_length=1, max_length=200)
    data_version: Optional[int] = Field(default=None, ge=1)

    @field_validator("test_name")
    @classmethod
    def strip_test_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Test name")

    @field_validator("test_type")
    @classmethod
    def strip_test_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Test type")

    @field_validator("test_method")
    @classmethod
    def strip_test_method(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Test method")

    @field_validator("test_on")
    @classmethod
    def strip_test_on(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _clean_required(value, "Test on")

    @field_validator("test_material")
    @classmethod
    def strip_materials(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        return _clean_materials(value)

    @model_validator(mode="after")
    def require_one_field(self) -> "TestUpdateRequest":
        if (
            self.test_name is None
            and self.test_type is None
            and self.test_material is None
            and self.test_method is None
            and self.test_on is None
            and self.data_version is None
        ):
            raise ValueError(
                "Provide at least one of test_name, test_type, test_material, "
                "test_method, test_on, or data_version"
            )
        return self


class TestResponse(BaseModel):
    id: str
    test_name: str
    test_type: str
    test_material: List[str]
    test_method: str
    uploaded_by: str
    uploader_name: Optional[str] = None
    created_at: datetime
    test_on: str
    data_version: int
    locked: bool = False
    plans: List[UnlockPlanResponse] = Field(default_factory=list)


class TestDeleteResponse(BaseModel):
    message: str
    id: str
