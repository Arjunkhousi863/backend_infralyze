from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.chapters import (
    ChapterCreateRequest,
    ChapterDeleteResponse,
    ChapterResponse,
    ChapterUpdateRequest,
)

_CHAPTER_SELECT = "*, project_categories(name, slug)"


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _blank_to_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _category_fields(row: Dict[str, Any]) -> Dict[str, Optional[str]]:
    category = row.get("project_categories") or {}
    if isinstance(category, list):
        category = category[0] if category else {}
    if not isinstance(category, dict):
        category = {}
    return {
        "project_category_name": _blank_to_none(category.get("name")),
        "project_category_slug": _blank_to_none(category.get("slug")),
    }


def _to_response(row: Dict[str, Any]) -> ChapterResponse:
    category = _category_fields(row)
    added_by = row.get("added_by")
    return ChapterResponse(
        id=str(row["id"]),
        project_category_id=str(row["project_category_id"]),
        project_category_name=category["project_category_name"],
        project_category_slug=category["project_category_slug"],
        chapter_number=row.get("chapter_number") or "",
        title=row["title"],
        description=_blank_to_none(row.get("description")),
        sort_order=int(row.get("sort_order") or 0),
        data_version=int(row.get("data_version") or 1),
        added_by=str(added_by) if added_by else None,
        added_by_name=_blank_to_none(row.get("added_by_name")),
        created_at=_parse_dt(row["created_at"]),
    )


def _added_by_name(user_id: str) -> Optional[str]:
    admin = get_supabase_admin()
    res = (
        admin.table("profiles")
        .select("first_name, last_name, email")
        .eq("id", user_id)
        .maybe_single()
        .execute()
    )
    profile = (res.data if res is not None else None) or {}
    parts = [
        str(profile.get("first_name") or "").strip(),
        str(profile.get("last_name") or "").strip(),
    ]
    full_name = " ".join(part for part in parts if part)
    if full_name:
        return full_name
    email = str(profile.get("email") or "").strip()
    return email or None


def _require_category(category_id: str) -> None:
    admin = get_supabase_admin()
    try:
        res = (
            admin.table("project_categories")
            .select("id")
            .eq("id", category_id)
            .maybe_single()
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if res is None or not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project category not found.",
        )


def _raise_write_error(exc: Exception) -> None:
    detail = str(exc)
    lowered = detail.lower()
    if "chapters_project_category_id_chapter_number_key" in lowered or (
        "duplicate" in lowered and "chapter_number" in lowered
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A chapter with this number already exists in that project category.",
        )
    if "chapters_project_category_id_fkey" in lowered:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project category not found.",
        )
    if "duplicate" in lowered or "unique" in lowered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class ChaptersService:
    @staticmethod
    def list_all(
        project_category_id: Optional[str] = None,
        data_version: Optional[int] = None,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[ChapterResponse]:
        admin = get_supabase_admin()
        query = (
            admin.table("chapters")
            .select(_CHAPTER_SELECT)
            .order("sort_order", desc=False)
            .order("chapter_number", desc=False)
        )
        if project_category_id:
            query = query.eq("project_category_id", project_category_id)
        if data_version is not None:
            query = query.eq("data_version", data_version)
        if search:
            safe = search.replace(",", " ").replace("(", " ").replace(")", " ").strip()
            if safe:
                query = query.or_(
                    f"title.ilike.%{safe}%,chapter_number.ilike.%{safe}%"
                )
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_response(row) for row in rows]

    @staticmethod
    def get_by_id(chapter_id: str) -> ChapterResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("chapters")
                .select(_CHAPTER_SELECT)
                .eq("id", chapter_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if res is None or not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter not found.",
            )
        return _to_response(res.data)

    @staticmethod
    def create(body: ChapterCreateRequest, added_by: str) -> ChapterResponse:
        category_id = str(body.project_category_id)
        _require_category(category_id)
        payload = {
            "project_category_id": category_id,
            "chapter_number": body.chapter_number,
            "title": body.title,
            "sort_order": body.sort_order,
            "data_version": body.data_version,
            "added_by": added_by,
            "added_by_name": _added_by_name(added_by),
        }
        if body.description is not None:
            payload["description"] = body.description

        admin = get_supabase_admin()
        try:
            res = admin.table("chapters").insert(payload).execute()
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Chapter was not saved.",
            )
        return ChaptersService.get_by_id(str(res.data[0]["id"]))

    @staticmethod
    def update(chapter_id: str, body: ChapterUpdateRequest) -> ChapterResponse:
        ChaptersService.get_by_id(chapter_id)
        updates = body.model_dump(exclude_unset=True)
        if "project_category_id" in updates and updates["project_category_id"] is not None:
            updates["project_category_id"] = str(updates["project_category_id"])
            _require_category(updates["project_category_id"])
        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field to update.",
            )

        admin = get_supabase_admin()
        try:
            res = admin.table("chapters").update(updates).eq("id", chapter_id).execute()
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter not found.",
            )
        return ChaptersService.get_by_id(chapter_id)

    @staticmethod
    def delete(chapter_id: str) -> ChapterDeleteResponse:
        ChaptersService.get_by_id(chapter_id)
        admin = get_supabase_admin()
        try:
            res = admin.table("chapters").delete().eq("id", chapter_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "violates" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot delete chapter while related records still reference it.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter not found.",
            )
        return ChapterDeleteResponse(message="Chapter deleted.", id=chapter_id)
