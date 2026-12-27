from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------- Admin question CRUD ----------

class QuizQuestionCreateRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=5000)
    options: List[str] = Field(..., min_length=4, max_length=4)
    correct_option: int = Field(..., ge=0, le=3)
    explanation: Optional[str] = Field(default=None, max_length=5000)
    reference: Optional[str] = Field(default=None, max_length=1000)
    sort_order: int = Field(default=0)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question must not be blank")
        return cleaned

    @field_validator("options")
    @classmethod
    def strip_options(cls, value: List[str]) -> List[str]:
        cleaned = [opt.strip() for opt in value]
        if len(cleaned) != 4:
            raise ValueError("Exactly 4 options are required")
        if any(not opt for opt in cleaned):
            raise ValueError("Options must not be blank")
        return cleaned

    @field_validator("explanation", "reference")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class QuizQuestionUpdateRequest(BaseModel):
    question: Optional[str] = Field(default=None, min_length=1, max_length=5000)
    options: Optional[List[str]] = Field(default=None, min_length=4, max_length=4)
    correct_option: Optional[int] = Field(default=None, ge=0, le=3)
    explanation: Optional[str] = Field(default=None, max_length=5000)
    reference: Optional[str] = Field(default=None, max_length=1000)
    sort_order: Optional[int] = None

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question must not be blank")
        return cleaned

    @field_validator("options")
    @classmethod
    def strip_options(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        cleaned = [opt.strip() for opt in value]
        if len(cleaned) != 4:
            raise ValueError("Exactly 4 options are required")
        if any(not opt for opt in cleaned):
            raise ValueError("Options must not be blank")
        return cleaned

    @field_validator("explanation", "reference")
    @classmethod
    def strip_optional(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def require_one_field(self) -> "QuizQuestionUpdateRequest":
        if all(
            getattr(self, field) is None
            for field in ("question", "options", "correct_option", "explanation", "reference", "sort_order")
        ):
            raise ValueError("Provide at least one field to update")
        return self


class QuizQuestionAdminResponse(BaseModel):
    id: str
    question: str
    options: List[str]
    correct_option: int
    explanation: Optional[str] = None
    reference: Optional[str] = None
    sort_order: int
    created_at: datetime


class QuizQuestionDeleteResponse(BaseModel):
    message: str
    id: str


# ---------- Settings ----------

class QuizSettingsUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    questions_per_test: Optional[int] = Field(default=None, ge=1, le=100)

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Must not be blank")
        return cleaned

    @model_validator(mode="after")
    def require_one_field(self) -> "QuizSettingsUpdateRequest":
        if self.title is None and self.description is None and self.questions_per_test is None:
            raise ValueError("Provide at least one field to update")
        return self


class QuizSettingsResponse(BaseModel):
    title: str
    description: str
    questions_per_test: int
    total_questions_available: Optional[int] = None
    updated_at: Optional[datetime] = None


# ---------- User test flow ----------

class QuizPublicQuestion(BaseModel):
    id: str
    question: str
    options: List[str]


class QuizStartRequest(BaseModel):
    previous_attempt_id: Optional[str] = None
    guest_token: Optional[str] = None


class QuizStartResponse(BaseModel):
    attempt_id: str
    guest_token: Optional[str] = None
    title: str
    description: str
    total: int
    questions: List[QuizPublicQuestion]


class QuizAnswerItem(BaseModel):
    question_id: str
    selected_option: int = Field(..., ge=0, le=3)


class QuizSubmitRequest(BaseModel):
    attempt_id: str
    guest_token: Optional[str] = None
    answers: List[QuizAnswerItem] = Field(..., min_length=1)

    @model_validator(mode="after")
    def unique_question_ids(self) -> "QuizSubmitRequest":
        ids = [item.question_id for item in self.answers]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate question_id in answers")
        return self


class QuizScoreResponse(BaseModel):
    attempt_id: str
    score: int
    total: int
    message: str
    answer_key_available: bool = False
    login_required_for_answers: bool = True


class QuizAnswerKeyItem(BaseModel):
    question_id: str
    question: str
    options: List[str]
    selected_option: Optional[int] = None
    correct_option: int
    is_correct: bool
    explanation: Optional[str] = None
    reference: Optional[str] = None


class QuizResultResponse(BaseModel):
    attempt_id: str
    score: int
    total: int
    created_at: datetime
    completed_at: Optional[datetime] = None
    answer_key: Optional[List[QuizAnswerKeyItem]] = None
    login_required_for_answers: bool = True


class QuizAttemptSummary(BaseModel):
    id: str
    user_id: Optional[str] = None
    score: int
    total: int
    created_at: datetime
    completed_at: Optional[datetime] = None
