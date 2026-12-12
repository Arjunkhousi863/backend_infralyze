import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings
from app.core.supabase import get_supabase_admin
from app.schemas.project_categories import (
    ProjectCategoryCreateRequest,
    ProjectCategoryDeleteResponse,
    ProjectCategoryResponse,
    ProjectCategoryUpdateRequest,
)

PROJECT_CATEGORIES_BUCKET = "project-categories"
ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _public_image_url(image_path: Optional[str]) -> Optional[str]:
    if not image_path:
        return None
    if image_path.startswith("http://") or image_path.startswith("https://"):
        return image_path
    settings = get_settings()
    base = settings.SUPABASE_URL.rstrip("/")
    return f"{base}/storage/v1/object/public/{PROJECT_CATEGORIES_BUCKET}/{image_path.lstrip('/')}"


def _storage_object_path(image_path: Optional[str]) -> Optional[str]:
    """Convert a stored public URL or relative path into a bucket object path."""
    if not image_path:
        return None
    value = image_path.strip()
    if not value:
        return None

    if value.startswith("http://") or value.startswith("https://"):
        parsed = urlparse(value)
        marker = f"/storage/v1/object/public/{PROJECT_CATEGORIES_BUCKET}/"
        if marker in parsed.path:
            return unquote(parsed.path.split(marker, 1)[1])
        # Unknown host/path — not managed by this bucket.
        return None

    return value.lstrip("/")


def _to_response(row: Dict[str, Any]) -> ProjectCategoryResponse:
    image_path = row.get("image_path") or ""
    return ProjectCategoryResponse(
        id=str(row["id"]),
        name=row["name"],
        slug=row["slug"],
        image_path=image_path,
        image_url=_public_image_url(image_path),
        sort_order=int(row.get("sort_order") or 0),
        coming_soon=bool(row.get("coming_soon", False)),
        icon=row.get("icon") or "ruler",
        created_at=_parse_dt(row["created_at"]),
    )


async def _upload_image(file: UploadFile) -> str:
    content_type = (file.content_type or "").lower().strip()
    ext = ALLOWED_IMAGE_TYPES.get(content_type)
    if not ext:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image must be jpeg, png, webp, or gif.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image file is empty.",
        )
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image must be 5 MB or smaller.",
        )

    original = (file.filename or "image").rsplit(".", 1)[0]
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", original).strip("-").lower() or "image"
    path = f"{int(time.time() * 1000)}-{safe_name}-{uuid.uuid4().hex[:8]}{ext}"

    admin = get_supabase_admin()
    try:
        admin.storage.from_(PROJECT_CATEGORIES_BUCKET).upload(
            path,
            data,
            file_options={"content-type": content_type, "upsert": "false"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to upload image: {exc}",
        )

    # Existing rows store the full public URL — keep the same convention.
    return _public_image_url(path) or path


def _delete_image(image_path: Optional[str]) -> None:
    object_path = _storage_object_path(image_path)
    if not object_path:
        return
    admin = get_supabase_admin()
    try:
        admin.storage.from_(PROJECT_CATEGORIES_BUCKET).remove([object_path])
    except Exception:
        pass


def _raise_unique_conflict(exc: Exception) -> None:
    detail = str(exc)
    lowered = detail.lower()
    if "project_categories_name_key" in lowered or ("name" in lowered and "unique" in lowered):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project category name already exists.",
        )
    if "project_categories_slug_key" in lowered or ("slug" in lowered and "unique" in lowered):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project category slug already exists.",
        )
    if "duplicate" in lowered or "unique" in lowered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class ProjectCategoriesService:
    @staticmethod
    def list_all() -> List[ProjectCategoryResponse]:
        admin = get_supabase_admin()
        try:
            rows = (
                admin.table("project_categories")
                .select("*")
                .order("sort_order", desc=False)
                .order("name", desc=False)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_response(row) for row in rows]

    @staticmethod
    def get_by_id(category_id: str) -> ProjectCategoryResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("project_categories")
                .select("*")
                .eq("id", category_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project category not found.",
            )
        return _to_response(res.data)

    @staticmethod
    async def create(
        body: ProjectCategoryCreateRequest,
        image: Optional[UploadFile] = None,
    ) -> ProjectCategoryResponse:
        slug = body.resolved_slug()
        if not slug:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Could not derive a valid slug from name.",
            )

        uploaded_url: Optional[str] = None
        image_path = body.image_path or ""
        if image is not None and image.filename:
            uploaded_url = await _upload_image(image)
            image_path = uploaded_url

        payload = {
            "name": body.name,
            "slug": slug,
            "sort_order": body.sort_order,
            "coming_soon": body.coming_soon,
            "icon": body.icon,
            "image_path": image_path,
        }

        admin = get_supabase_admin()
        try:
            res = admin.table("project_categories").insert(payload).execute()
        except Exception as exc:
            if uploaded_url:
                _delete_image(uploaded_url)
            _raise_unique_conflict(exc)

        if not res.data:
            if uploaded_url:
                _delete_image(uploaded_url)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Project category was not saved.",
            )
        return _to_response(res.data[0])

    @staticmethod
    async def update(
        category_id: str,
        body: ProjectCategoryUpdateRequest,
        image: Optional[UploadFile] = None,
        clear_image: bool = False,
    ) -> ProjectCategoryResponse:
        admin = get_supabase_admin()
        existing = ProjectCategoriesService.get_by_id(category_id)
        updates = body.model_dump(exclude_none=True)

        uploaded_url: Optional[str] = None
        old_image = existing.image_path

        if clear_image and not (image and image.filename):
            updates["image_path"] = ""
        elif image is not None and image.filename:
            uploaded_url = await _upload_image(image)
            updates["image_path"] = uploaded_url

        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field or image to update.",
            )

        try:
            res = (
                admin.table("project_categories")
                .update(updates)
                .eq("id", category_id)
                .execute()
            )
        except Exception as exc:
            if uploaded_url:
                _delete_image(uploaded_url)
            _raise_unique_conflict(exc)

        if not res.data:
            if uploaded_url:
                _delete_image(uploaded_url)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project category not found.",
            )

        new_image = res.data[0].get("image_path") or ""
        if (uploaded_url or clear_image) and old_image and old_image != new_image:
            _delete_image(old_image)

        return _to_response(res.data[0])

    @staticmethod
    def delete(category_id: str) -> ProjectCategoryDeleteResponse:
        admin = get_supabase_admin()
        existing = ProjectCategoriesService.get_by_id(category_id)
        try:
            res = admin.table("project_categories").delete().eq("id", category_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "violates" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot delete project category while related records still reference it.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project category not found.",
            )
        _delete_image(existing.image_path)
        return ProjectCategoryDeleteResponse(
            message="Project category deleted.",
            id=category_id,
        )
