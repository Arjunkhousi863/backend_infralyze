from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.chapter_items import (
    ChapterItemCreateRequest,
    ChapterItemDeleteResponse,
    ChapterItemResponse,
    ChapterItemTestResponse,
    ChapterItemUpdateRequest,
)
from app.services.chapter_item_tests_service import load_tests_for_items

_ITEM_SELECT = "*, chapters(chapter_number, title)"


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _blank_to_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _as_list(value: Any) -> List[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def _as_rate(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    return float(value)


def _chapter_fields(row: Dict[str, Any]) -> Dict[str, Optional[str]]:
    chapter = row.get("chapters") or {}
    if isinstance(chapter, list):
        chapter = chapter[0] if chapter else {}
    if not isinstance(chapter, dict):
        chapter = {}
    return {
        "chapter_number": _blank_to_none(chapter.get("chapter_number")),
        "chapter_title": _blank_to_none(chapter.get("title")),
    }


def _to_response(
    row: Dict[str, Any],
    tests: Optional[List[ChapterItemTestResponse]] = None,
) -> ChapterItemResponse:
    chapter = _chapter_fields(row)
    added_by = row.get("added_by")
    return ChapterItemResponse(
        id=str(row["id"]),
        chapter_id=str(row["chapter_id"]),
        chapter_number=chapter["chapter_number"],
        chapter_title=chapter["chapter_title"],
        item_number=row.get("item_number") or "",
        title=row["title"],
        description=_blank_to_none(row.get("description")),
        scope=_blank_to_none(row.get("scope")),
        material=_as_list(row.get("material")),
        job_mix_formula=_blank_to_none(row.get("job_mix_formula")),
        construction_operation=_blank_to_none(row.get("construction_operation")),
        construction_operations=_as_list(row.get("construction_operations")),
        opening_to_traffic=_blank_to_none(row.get("opening_to_traffic")),
        tips_and_tricks=_blank_to_none(row.get("tips_and_tricks")),
        unit=_blank_to_none(row.get("unit")),
        rate=_as_rate(row.get("rate")),
        sort_order=int(row.get("sort_order") or 0),
        data_version=int(row.get("data_version") or 1),
        added_by=str(added_by) if added_by else None,
        added_by_name=_blank_to_none(row.get("added_by_name")),
        created_at=_parse_dt(row["created_at"]),
        tests=tests or [],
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


def _require_chapter(chapter_id: str) -> None:
    admin = get_supabase_admin()
    try:
        res = (
            admin.table("chapters")
            .select("id")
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


def _missing_names(table: str, names: List[str]) -> List[str]:
    admin = get_supabase_admin()
    rows = admin.table(table).select("name").in_("name", names).execute().data or []
    found = {row["name"] for row in rows}
    return [name for name in names if name not in found]


def _validate_refs(
    material: Optional[List[str]] = None,
    construction_operation: Optional[str] = None,
    construction_operations: Optional[List[str]] = None,
) -> None:
    try:
        if material:
            missing = _missing_names("test_materials", material)
            if missing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown material: {', '.join(missing)}",
                )
        if construction_operation:
            missing = _missing_names("construction_operations", [construction_operation])
            if missing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown construction operation: {construction_operation}",
                )
        if construction_operations:
            missing = _missing_names("construction_operations", construction_operations)
            if missing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown construction operation: {', '.join(missing)}",
                )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _raise_write_error(exc: Exception) -> None:
    detail = str(exc)
    lowered = detail.lower()
    if "chapter_items_chapter_id_item_number_key" in lowered or (
        "duplicate" in lowered and "item_number" in lowered
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An item with this number already exists in that chapter.",
        )
    if "chapter_items_chapter_id_fkey" in lowered:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chapter not found.",
        )
    if "duplicate" in lowered or "unique" in lowered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class ChapterItemsService:
    @staticmethod
    def list_all(
        chapter_id: Optional[str] = None,
        data_version: Optional[int] = None,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[ChapterItemResponse]:
        admin = get_supabase_admin()
        query = (
            admin.table("chapter_items")
            .select(_ITEM_SELECT)
            .order("sort_order", desc=False)
            .order("item_number", desc=False)
        )
        if chapter_id:
            query = query.eq("chapter_id", chapter_id)
        if data_version is not None:
            query = query.eq("data_version", data_version)
        if search:
            safe = search.replace(",", " ").replace("(", " ").replace(")", " ").strip()
            if safe:
                query = query.or_(f"title.ilike.%{safe}%,item_number.ilike.%{safe}%")
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        item_ids = [str(row["id"]) for row in rows]
        tests_by_item = load_tests_for_items(item_ids, data_version=data_version)
        return [
            _to_response(row, tests=tests_by_item.get(str(row["id"]), []))
            for row in rows
        ]

    @staticmethod
    def get_by_id(item_id: str) -> ChapterItemResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("chapter_items")
                .select(_ITEM_SELECT)
                .eq("id", item_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if res is None or not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter item not found.",
            )
        row = res.data
        tests_by_item = load_tests_for_items(
            [str(row["id"])],
            data_version=int(row.get("data_version") or 1),
        )
        return _to_response(row, tests=tests_by_item.get(str(row["id"]), []))

    @staticmethod
    def create(body: ChapterItemCreateRequest, added_by: str) -> ChapterItemResponse:
        chapter_id = str(body.chapter_id)
        _require_chapter(chapter_id)
        _validate_refs(
            material=body.material,
            construction_operation=body.construction_operation,
            construction_operations=body.construction_operations,
        )
        payload: Dict[str, Any] = {
            "chapter_id": chapter_id,
            "item_number": body.item_number,
            "title": body.title,
            "sort_order": body.sort_order,
            "data_version": body.data_version,
            "added_by": added_by,
            "added_by_name": _added_by_name(added_by),
        }
        optional = {
            "description": body.description,
            "scope": body.scope,
            "material": body.material,
            "job_mix_formula": body.job_mix_formula,
            "construction_operation": body.construction_operation,
            "construction_operations": body.construction_operations,
            "opening_to_traffic": body.opening_to_traffic,
            "tips_and_tricks": body.tips_and_tricks,
            "unit": body.unit,
            "rate": body.rate,
        }
        for key, value in optional.items():
            if value is not None:
                payload[key] = value

        admin = get_supabase_admin()
        try:
            res = admin.table("chapter_items").insert(payload).execute()
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Chapter item was not saved.",
            )
        return ChapterItemsService.get_by_id(str(res.data[0]["id"]))

    @staticmethod
    def update(item_id: str, body: ChapterItemUpdateRequest) -> ChapterItemResponse:
        ChapterItemsService.get_by_id(item_id)
        updates = body.model_dump(exclude_unset=True)
        if "chapter_id" in updates and updates["chapter_id"] is not None:
            updates["chapter_id"] = str(updates["chapter_id"])
            _require_chapter(updates["chapter_id"])
        _validate_refs(
            material=updates.get("material"),
            construction_operation=updates.get("construction_operation"),
            construction_operations=updates.get("construction_operations"),
        )
        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field to update.",
            )

        admin = get_supabase_admin()
        try:
            res = admin.table("chapter_items").update(updates).eq("id", item_id).execute()
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter item not found.",
            )
        return ChapterItemsService.get_by_id(item_id)

    @staticmethod
    def delete(item_id: str) -> ChapterItemDeleteResponse:
        ChapterItemsService.get_by_id(item_id)
        admin = get_supabase_admin()
        try:
            res = admin.table("chapter_items").delete().eq("id", item_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "violates" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot delete chapter item while related records still reference it.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter item not found.",
            )
        return ChapterItemDeleteResponse(message="Chapter item deleted.", id=item_id)
