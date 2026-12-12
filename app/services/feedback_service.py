from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.feedback import (
    FeedbackCreateRequest,
    FeedbackDeleteResponse,
    FeedbackResponse,
    FeedbackUpdateRequest,
)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _to_feedback_response(row: Dict[str, Any]) -> FeedbackResponse:
    submitted_by = row.get("submitted_by")
    return FeedbackResponse(
        id=str(row["id"]),
        name=row["name"],
        email=row["email"],
        type=row["type"],
        message=row["message"],
        submitted_by=str(submitted_by) if submitted_by else None,
        status=row["status"],
        created_at=_parse_dt(row["created_at"]),
    )


class FeedbackService:
    @staticmethod
    def create(body: FeedbackCreateRequest, submitted_by: Optional[str] = None) -> FeedbackResponse:
        admin = get_supabase_admin()
        payload: Dict[str, Any] = {
            "name": body.name,
            "email": body.email,
            "type": body.type,
            "message": body.message,
        }
        if submitted_by:
            payload["submitted_by"] = submitted_by
        try:
            res = admin.table("feedback_requests").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Feedback was not saved.",
            )
        return _to_feedback_response(res.data[0])

    @staticmethod
    def list_all(
        status_filter: Optional[str] = None,
        request_type: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[FeedbackResponse]:
        admin = get_supabase_admin()
        query = admin.table("feedback_requests").select("*").order("created_at", desc=True)
        if status_filter:
            query = query.eq("status", status_filter)
        if request_type:
            query = query.eq("type", request_type)
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_feedback_response(row) for row in rows]

    @staticmethod
    def update_status(feedback_id: str, body: FeedbackUpdateRequest) -> FeedbackResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("feedback_requests")
                .update({"status": body.status})
                .eq("id", feedback_id)
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback request not found.")
        return _to_feedback_response(res.data[0])

    @staticmethod
    def delete(feedback_id: str) -> FeedbackDeleteResponse:
        admin = get_supabase_admin()
        try:
            res = admin.table("feedback_requests").delete().eq("id", feedback_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback request not found.")
        return FeedbackDeleteResponse(message="Feedback request deleted.", id=feedback_id)
