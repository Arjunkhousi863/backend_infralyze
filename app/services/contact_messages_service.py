import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, UploadFile, status

from app.core.supabase import get_supabase_admin
from app.schemas.contact_messages import (
    ContactMessageCreateRequest,
    ContactMessageDeleteResponse,
    ContactMessageResponse,
    ContactMessageUpdateRequest,
)

CONTACT_ATTACHMENTS_BUCKET = "contact-attachments"
ALLOWED_SCREENSHOT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024  # 5 MB
SIGNED_URL_TTL_SECONDS = 60 * 60  # 1 hour


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _to_message_response(
    row: Dict[str, Any],
    screenshot_url: Optional[str] = None,
) -> ContactMessageResponse:
    submitted_by = row.get("submitted_by")
    return ContactMessageResponse(
        id=str(row["id"]),
        name=row["name"],
        email=row["email"],
        subject=row["subject"],
        message=row["message"],
        submitted_by=str(submitted_by) if submitted_by else None,
        status=row["status"],
        screenshot_path=row.get("screenshot_path"),
        screenshot_url=screenshot_url,
        created_at=_parse_dt(row["created_at"]),
    )


def _signed_screenshot_url(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    admin = get_supabase_admin()
    try:
        res = admin.storage.from_(CONTACT_ATTACHMENTS_BUCKET).create_signed_url(
            path, SIGNED_URL_TTL_SECONDS
        )
    except Exception:
        return None
    if isinstance(res, dict):
        return res.get("signedURL") or res.get("signedUrl") or res.get("signed_url")
    return None


async def _upload_screenshot(file: UploadFile) -> str:
    content_type = (file.content_type or "").lower().strip()
    ext = ALLOWED_SCREENSHOT_TYPES.get(content_type)
    if not ext:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Screenshot must be jpeg, png, webp, or gif.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Screenshot file is empty.",
        )
    if len(data) > MAX_SCREENSHOT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Screenshot must be 5 MB or smaller.",
        )

    path = f"screenshots/{uuid.uuid4().hex}{ext}"
    admin = get_supabase_admin()
    try:
        admin.storage.from_(CONTACT_ATTACHMENTS_BUCKET).upload(
            path,
            data,
            file_options={"content-type": content_type, "upsert": "false"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to upload screenshot: {exc}",
        )
    return path


def _delete_screenshot(path: Optional[str]) -> None:
    if not path:
        return
    admin = get_supabase_admin()
    try:
        admin.storage.from_(CONTACT_ATTACHMENTS_BUCKET).remove([path])
    except Exception:
        # Row delete should still succeed even if storage cleanup fails.
        pass


class ContactMessagesService:
    @staticmethod
    async def create(
        body: ContactMessageCreateRequest,
        submitted_by: Optional[str] = None,
        screenshot: Optional[UploadFile] = None,
    ) -> ContactMessageResponse:
        screenshot_path = body.screenshot_path
        uploaded_path: Optional[str] = None

        if screenshot is not None and screenshot.filename:
            uploaded_path = await _upload_screenshot(screenshot)
            screenshot_path = uploaded_path

        admin = get_supabase_admin()
        payload: Dict[str, Any] = {
            "name": body.name,
            "email": body.email,
            "subject": body.subject,
            "message": body.message,
        }
        if submitted_by:
            payload["submitted_by"] = submitted_by
        if screenshot_path:
            payload["screenshot_path"] = screenshot_path

        try:
            res = admin.table("contact_messages").insert(payload).execute()
        except Exception as exc:
            if uploaded_path:
                _delete_screenshot(uploaded_path)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        if not res.data:
            if uploaded_path:
                _delete_screenshot(uploaded_path)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Contact message was not saved.",
            )

        row = res.data[0]
        return _to_message_response(row, screenshot_url=_signed_screenshot_url(row.get("screenshot_path")))

    @staticmethod
    def list_all(
        status_filter: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
        include_signed_urls: bool = True,
    ) -> List[ContactMessageResponse]:
        admin = get_supabase_admin()
        query = admin.table("contact_messages").select("*").order("created_at", desc=True)
        if status_filter:
            query = query.eq("status", status_filter)
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        results: List[ContactMessageResponse] = []
        for row in rows:
            url = _signed_screenshot_url(row.get("screenshot_path")) if include_signed_urls else None
            results.append(_to_message_response(row, screenshot_url=url))
        return results

    @staticmethod
    def get_by_id(message_id: str) -> ContactMessageResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("contact_messages")
                .select("*")
                .eq("id", message_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact message not found.")
        row = res.data
        return _to_message_response(row, screenshot_url=_signed_screenshot_url(row.get("screenshot_path")))

    @staticmethod
    def update_status(message_id: str, body: ContactMessageUpdateRequest) -> ContactMessageResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("contact_messages")
                .update({"status": body.status})
                .eq("id", message_id)
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact message not found.")
        row = res.data[0]
        return _to_message_response(row, screenshot_url=_signed_screenshot_url(row.get("screenshot_path")))

    @staticmethod
    def delete(message_id: str) -> ContactMessageDeleteResponse:
        admin = get_supabase_admin()
        try:
            existing = (
                admin.table("contact_messages")
                .select("id, screenshot_path")
                .eq("id", message_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not existing.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact message not found.")

        screenshot_path = existing.data.get("screenshot_path")
        try:
            res = admin.table("contact_messages").delete().eq("id", message_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact message not found.")

        _delete_screenshot(screenshot_path)
        return ContactMessageDeleteResponse(message="Contact message deleted.", id=message_id)
