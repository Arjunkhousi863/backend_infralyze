from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.permissions import require_permission, require_write_permission
from app.core.security import CurrentUser, get_optional_current_user
from app.schemas.feedback import (
    FeedbackCreateRequest,
    FeedbackDeleteResponse,
    FeedbackResponse,
    FeedbackStatus,
    FeedbackType,
    FeedbackUpdateRequest,
)
from app.services.feedback_service import FeedbackService

router = APIRouter(prefix="/feedback", tags=["Feedback"])


@router.post("", response_model=FeedbackResponse)
def submit_feedback(
    body: FeedbackCreateRequest,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Public: submit feedback, a bug, or a feature request.
    A Bearer token is optional. When present, submitted_by is stored.
    """
    return FeedbackService.create(body, submitted_by=user.id if user else None)


@router.get("/admin", response_model=List[FeedbackResponse])
def admin_list_feedback(
    status: Optional[FeedbackStatus] = Query(default=None),
    type: Optional[FeedbackType] = Query(default=None, alias="type"),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("feedback.view", "feedback.manage")),
):
    """Admin-only: list feedback requests, newest first. Filter by status or type."""
    return FeedbackService.list_all(
        status_filter=status,
        request_type=type,
        limit=limit,
        offset=offset,
    )


@router.patch("/admin/{feedback_id}", response_model=FeedbackResponse)
def admin_update_feedback(
    feedback_id: UUID,
    body: FeedbackUpdateRequest,
    admin_user: CurrentUser = Depends(require_write_permission("feedback.manage")),
):
    """Admin-only: set status to new, read, or resolved."""
    return FeedbackService.update_status(str(feedback_id), body)


@router.delete("/admin/{feedback_id}", response_model=FeedbackDeleteResponse)
def admin_delete_feedback(
    feedback_id: UUID,
    admin_user: CurrentUser = Depends(require_write_permission("feedback.manage")),
):
    """Admin-only: delete a feedback request."""
    return FeedbackService.delete(str(feedback_id))
