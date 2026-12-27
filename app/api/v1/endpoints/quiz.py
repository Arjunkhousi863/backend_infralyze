from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Response

from app.core.permissions import require_permission, require_write_permission
from app.core.security import CurrentUser, get_current_user, get_optional_current_user
from app.schemas.quiz import (
    QuizAttemptSummary,
    QuizQuestionAdminResponse,
    QuizQuestionCreateRequest,
    QuizQuestionDeleteResponse,
    QuizQuestionUpdateRequest,
    QuizResultResponse,
    QuizScoreResponse,
    QuizSettingsResponse,
    QuizSettingsUpdateRequest,
    QuizStartRequest,
    QuizStartResponse,
    QuizSubmitRequest,
)
from app.services.quiz_service import QuizService

router = APIRouter(prefix="/quiz", tags=["Quiz"])


# ---------- Public / user test flow ----------

@router.get("/settings", response_model=QuizSettingsResponse)
def get_quiz_settings():
    """Public: quiz title, description, and how many questions are shown per test."""
    return QuizService.get_settings(include_available_count=True)


@router.post("/start", response_model=QuizStartResponse)
def start_quiz(
    response: Response,
    body: Optional[QuizStartRequest] = Body(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Start a test without login.
    Every request returns a new random set of questions (count from quiz settings).
    Logged-in users get questions they have not recently seen when the bank allows it.
    Optionally send previous_attempt_id + guest_token to avoid repeating that paper.
    Correct answers are hidden. Keep attempt_id + guest_token for submit/result.
    """
    response.headers["Cache-Control"] = "no-store"
    return QuizService.start_test(
        user_id=user.id if user else None,
        previous_attempt_id=body.previous_attempt_id if body else None,
        guest_token=body.guest_token if body else None,
    )


@router.post("/retake", response_model=QuizStartResponse)
def retake_quiz(
    response: Response,
    body: Optional[QuizStartRequest] = Body(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Retake: new attempt with a fresh random question set. No login required."""
    response.headers["Cache-Control"] = "no-store"
    return QuizService.retake_test(
        user_id=user.id if user else None,
        previous_attempt_id=body.previous_attempt_id if body else None,
        guest_token=body.guest_token if body else None,
    )


@router.post("/submit", response_model=QuizScoreResponse)
def submit_quiz(
    body: QuizSubmitRequest,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Submit answers and get the score.
    Answer key is not returned here for guests — log in and call the answer-key endpoint.
    """
    return QuizService.submit_test(body, user_id=user.id if user else None)


@router.get("/attempts/{attempt_id}", response_model=QuizResultResponse)
def get_quiz_result(
    attempt_id: UUID,
    guest_token: Optional[str] = Query(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Get score for an attempt.
    Answer key is included only when the caller is logged in.
    Guests must pass guest_token.
    """
    return QuizService.get_result(
        attempt_id=str(attempt_id),
        user_id=user.id if user else None,
        guest_token=guest_token,
        include_answer_key=bool(user),
    )


@router.get("/attempts/{attempt_id}/answer-key", response_model=QuizResultResponse)
def get_quiz_answer_key(
    attempt_id: UUID,
    guest_token: Optional[str] = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
):
    """Logged-in only: score + full answer key (correct options / explanations)."""
    return QuizService.get_result(
        attempt_id=str(attempt_id),
        user_id=user.id,
        guest_token=guest_token,
        include_answer_key=True,
    )


@router.get("/me/attempts", response_model=List[QuizAttemptSummary])
def list_my_quiz_attempts(
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
):
    """Logged-in only: previous completed attempts for the current user."""
    return QuizService.list_my_attempts(user_id=user.id, limit=limit)


# ---------- Admin ----------

@router.get("/admin/settings", response_model=QuizSettingsResponse)
def admin_get_quiz_settings(admin_user: CurrentUser = Depends(require_permission("quiz_settings.view", "quiz_settings.edit"))):
    """Admin-only: view quiz settings including questions_per_test."""
    return QuizService.get_settings(include_available_count=True)


@router.patch("/admin/settings", response_model=QuizSettingsResponse)
def admin_update_quiz_settings(
    body: QuizSettingsUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("quiz_settings.edit")),
):
    """Admin-only: set title/description and how many questions each test uses (e.g. 10 or 15)."""
    return QuizService.update_settings(body)


@router.get("/admin/questions", response_model=List[QuizQuestionAdminResponse])
def admin_list_questions(
    search: Optional[str] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("quiz_questions.manage")),
):
    """Admin-only: list all quiz questions including correct answers."""
    return QuizService.admin_list_questions(limit=limit, offset=offset, search=search)


@router.get("/admin/questions/{question_id}", response_model=QuizQuestionAdminResponse)
def admin_get_question(
    question_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("quiz_questions.manage")),
):
    """Admin-only: get one question with answer key."""
    return QuizService.admin_get_question(str(question_id))


@router.post("/admin/questions", response_model=QuizQuestionAdminResponse)
def admin_create_question(
    body: QuizQuestionCreateRequest,
    admin_user: CurrentUser = Depends(require_write_permission("quiz_questions.manage")),
):
    """Admin-only: create a question. Exactly 4 options; correct_option is 0-3."""
    return QuizService.admin_create_question(body)


@router.patch("/admin/questions/{question_id}", response_model=QuizQuestionAdminResponse)
def admin_update_question(
    question_id: UUID,
    body: QuizQuestionUpdateRequest,
    admin_user: CurrentUser = Depends(require_write_permission("quiz_questions.manage")),
):
    """Admin-only: update a quiz question."""
    return QuizService.admin_update_question(str(question_id), body)


@router.delete("/admin/questions/{question_id}", response_model=QuizQuestionDeleteResponse)
def admin_delete_question(
    question_id: UUID,
    admin_user: CurrentUser = Depends(require_write_permission("quiz_questions.manage")),
):
    """Admin-only: delete a quiz question."""
    return QuizService.admin_delete_question(str(question_id))


@router.get("/admin/attempts", response_model=List[QuizAttemptSummary])
def admin_list_attempts(
    limit: Optional[int] = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("quiz_attempts.view")),
):
    """Admin-only: list quiz attempts newest first."""
    return QuizService.admin_list_attempts(limit=limit, offset=offset)
