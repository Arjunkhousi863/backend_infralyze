from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

ChangeAction = Literal["insert", "update", "delete", "replace"]
ChangeStatus = Literal["pending", "approved", "rejected", "failed", "undone"]

# Tables that carry aaa_divert_for_review in live Supabase.
REVIEWABLE_TABLES = (
    "acceptance_criteria",
    "ai_settings",
    "chapter_item_tests",
    "chapter_items",
    "chapters",
    "circular_categories",
    "circular_issuers",
    "circulars",
    "code_categories",
    "code_issuers",
    "codes",
    "construction_operations",
    "contact_messages",
    "feedback_requests",
    "important_links",
    "labs",
    "mailjet_settings",
    "project_categories",
    "quiz_questions",
    "test_materials",
    "test_on_options",
    "test_types",
    "tests",
    "tool_listings",
)


class ChangeRequestCreateRequest(BaseModel):
    """Maintainer proposes a content change. Admin must approve before it applies."""

    table_name: str = Field(..., min_length=1, max_length=100)
    action: ChangeAction
    record_id: Optional[str] = Field(default=None, max_length=100)
    old_data: Optional[Any] = None
    new_data: Optional[Any] = None
    summary: Optional[str] = Field(default=None, max_length=120)

    @field_validator("table_name")
    @classmethod
    def validate_table(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned not in REVIEWABLE_TABLES:
            raise ValueError(
                f"Unsupported table_name. Allowed: {', '.join(REVIEWABLE_TABLES)}"
            )
        return cleaned

    @field_validator("record_id", "summary")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_payload(self) -> "ChangeRequestCreateRequest":
        if self.action == "insert":
            if not isinstance(self.new_data, dict) or not self.new_data:
                raise ValueError("new_data must be a non-empty object for insert")
        elif self.action == "update":
            if not self.record_id:
                raise ValueError("record_id is required for update")
            if not isinstance(self.new_data, dict) or not self.new_data:
                raise ValueError("new_data must be a non-empty object for update")
        elif self.action == "delete":
            if not self.record_id:
                raise ValueError("record_id is required for delete")
        elif self.action == "replace":
            if self.table_name != "chapter_item_tests":
                raise ValueError("replace is only supported for chapter_item_tests")
            if not self.record_id:
                raise ValueError("record_id is required for replace")
            if not isinstance(self.new_data, list):
                raise ValueError("new_data must be a list of rows for replace")
        return self


class ChangeRequestRejectRequest(BaseModel):
    review_note: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("review_note")
    @classmethod
    def strip_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ChangeRequestResponse(BaseModel):
    id: str
    table_name: str
    action: str
    record_id: Optional[str] = None
    old_data: Optional[Any] = None
    new_data: Optional[Any] = None
    summary: Optional[str] = None
    status: str
    requested_by: Optional[str] = None
    requested_by_name: Optional[str] = None
    created_at: datetime
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    review_note: Optional[str] = None
    error: Optional[str] = None
    undone_by: Optional[str] = None
    undone_at: Optional[datetime] = None


class ChangeRequestDeleteResponse(BaseModel):
    message: str
    id: str
