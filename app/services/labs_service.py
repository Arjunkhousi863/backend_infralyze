import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings
from app.core.supabase import get_supabase_admin
from app.schemas.labs import (
    LabCreateRequest,
    LabDeleteResponse,
    LabReorderRequest,
    LabResponse,
    LabUpdateRequest,
)

LAB_IMAGES_BUCKET = "lab-images"
ALLOWED_LOGO_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
MAX_LOGO_BYTES = 5 * 1024 * 1024  # 5 MB


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _public_logo_url(logo_path: Optional[str]) -> Optional[str]:
    if not logo_path:
        return None
    if logo_path.startswith("http://") or logo_path.startswith("https://"):
        return logo_path
    settings = get_settings()
    base = settings.SUPABASE_URL.rstrip("/")
    return f"{base}/storage/v1/object/public/{LAB_IMAGES_BUCKET}/{logo_path.lstrip('/')}"


def _storage_object_path(logo_path: Optional[str]) -> Optional[str]:
    if not logo_path:
        return None
    value = logo_path.strip()
    if not value:
        return None
    if value.startswith("http://") or value.startswith("https://"):
        parsed = urlparse(value)
        marker = f"/storage/v1/object/public/{LAB_IMAGES_BUCKET}/"
        if marker in parsed.path:
            return unquote(parsed.path.split(marker, 1)[1])
        return None
    return value.lstrip("/")


def _to_lab_response(row: Dict[str, Any]) -> LabResponse:
    logo_path = row.get("logo_path")
    return LabResponse(
        id=str(row["id"]),
        name=row["name"],
        lab_type=row["lab_type"],
        contact_person=row.get("contact_person"),
        contact_mobile=row.get("contact_mobile"),
        address=row.get("address"),
        email=row.get("email"),
        website=row.get("website"),
        description=row.get("description"),
        logo_path=logo_path,
        logo_url=_public_logo_url(logo_path),
        map_url=row.get("map_url"),
        uploaded_by=str(row["uploaded_by"]),
        created_at=_parse_dt(row["created_at"]),
        sort_order=int(row.get("sort_order") or 0),
    )


def _next_sort_order(admin) -> int:
    rows = (
        admin.table("labs")
        .select("sort_order")
        .order("sort_order", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not rows:
        return 0
    return int(rows[0].get("sort_order") or 0) + 1


async def _upload_logo(file: UploadFile, uploader_id: str) -> str:
    content_type = (file.content_type or "").lower().strip()
    ext = ALLOWED_LOGO_TYPES.get(content_type)
    if not ext:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Logo must be jpeg, png, webp, or gif.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Logo file is empty.",
        )
    if len(data) > MAX_LOGO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Logo must be 5 MB or smaller.",
        )

    original = (file.filename or "logo").rsplit(".", 1)[0]
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", original).strip("-") or "logo"
    # Match existing convention: {user_id}/{timestamp}-{filename}.ext
    path = f"{uploader_id}/{int(time.time() * 1000)}-{safe_name}{ext}"

    admin = get_supabase_admin()
    try:
        admin.storage.from_(LAB_IMAGES_BUCKET).upload(
            path,
            data,
            file_options={"content-type": content_type, "upsert": "false"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to upload logo: {exc}",
        )
    return path


def _delete_logo(logo_path: Optional[str]) -> None:
    object_path = _storage_object_path(logo_path)
    if not object_path:
        return
    admin = get_supabase_admin()
    try:
        admin.storage.from_(LAB_IMAGES_BUCKET).remove([object_path])
    except Exception:
        pass


class LabsService:
    @staticmethod
    def list_all(
        lab_type: Optional[str] = None,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[LabResponse]:
        admin = get_supabase_admin()
        query = (
            admin.table("labs")
            .select("*")
            .order("sort_order", desc=False)
            .order("created_at", desc=True)
        )
        if lab_type:
            query = query.eq("lab_type", lab_type)
        if search:
            query = query.ilike("name", f"%{search}%")
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_lab_response(row) for row in rows]

    @staticmethod
    def get_by_id(lab_id: str) -> LabResponse:
        admin = get_supabase_admin()
        try:
            res = admin.table("labs").select("*").eq("id", lab_id).maybe_single().execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab not found.")
        return _to_lab_response(res.data)

    @staticmethod
    async def create(
        body: LabCreateRequest,
        uploaded_by: str,
        logo: Optional[UploadFile] = None,
    ) -> LabResponse:
        logo_path: Optional[str] = None
        if logo is not None and logo.filename:
            logo_path = await _upload_logo(logo, uploader_id=uploaded_by)

        payload = body.model_dump(exclude_none=True)
        payload["uploaded_by"] = uploaded_by
        if logo_path:
            payload["logo_path"] = logo_path
        if "email" in payload and payload["email"] is not None:
            payload["email"] = str(payload["email"]).strip().lower()

        admin = get_supabase_admin()
        try:
            payload["sort_order"] = _next_sort_order(admin)
            res = admin.table("labs").insert(payload).execute()
        except Exception as exc:
            if logo_path:
                _delete_logo(logo_path)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        if not res.data:
            if logo_path:
                _delete_logo(logo_path)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Lab was not saved.",
            )
        return _to_lab_response(res.data[0])

    @staticmethod
    async def update(
        lab_id: str,
        body: LabUpdateRequest,
        logo: Optional[UploadFile] = None,
        clear_logo: bool = False,
        uploader_id: Optional[str] = None,
    ) -> LabResponse:
        admin = get_supabase_admin()
        existing = LabsService.get_by_id(lab_id)
        updates = body.model_dump(exclude_none=True)
        if "email" in updates and updates["email"] is not None:
            updates["email"] = str(updates["email"]).strip().lower()

        uploaded_path: Optional[str] = None
        old_logo = existing.logo_path

        if clear_logo and not (logo and logo.filename):
            updates["logo_path"] = None
        elif logo is not None and logo.filename:
            owner = uploader_id or existing.uploaded_by
            uploaded_path = await _upload_logo(logo, uploader_id=owner)
            updates["logo_path"] = uploaded_path

        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field or logo to update.",
            )

        try:
            res = admin.table("labs").update(updates).eq("id", lab_id).execute()
        except Exception as exc:
            if uploaded_path:
                _delete_logo(uploaded_path)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        if not res.data:
            if uploaded_path:
                _delete_logo(uploaded_path)
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab not found.")

        new_logo = res.data[0].get("logo_path")
        if (uploaded_path or clear_logo) and old_logo and old_logo != new_logo:
            _delete_logo(old_logo)

        return _to_lab_response(res.data[0])

    @staticmethod
    def delete(lab_id: str) -> LabDeleteResponse:
        admin = get_supabase_admin()
        existing = LabsService.get_by_id(lab_id)
        try:
            res = admin.table("labs").delete().eq("id", lab_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab not found.")
        _delete_logo(existing.logo_path)
        return LabDeleteResponse(message="Lab deleted.", id=lab_id)

    @staticmethod
    def reorder(body: LabReorderRequest) -> List[LabResponse]:
        admin = get_supabase_admin()
        requested_ids = [str(lab_id) for lab_id in body.lab_ids]

        try:
            existing_rows = admin.table("labs").select("id").execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        existing_ids = {str(row["id"]) for row in existing_rows}
        requested_set = set(requested_ids)

        missing = [lab_id for lab_id in requested_ids if lab_id not in existing_ids]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Lab not found: {missing[0]}",
            )

        omitted = existing_ids - requested_set
        if omitted:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Send every lab id in the new display order.",
            )

        try:
            for index, lab_id in enumerate(requested_ids):
                admin.table("labs").update({"sort_order": index}).eq("id", lab_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        return LabsService.list_all()
