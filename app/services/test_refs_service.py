import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.test_refs import (
    TestMaterialCreateRequest,
    TestMaterialResponse,
    TestMaterialUpdateRequest,
    TestRefCreateRequest,
    TestRefDeleteResponse,
    TestRefResponse,
    TestRefUpdateRequest,
)

TestRefCreateBody = Union[TestRefCreateRequest, TestMaterialCreateRequest]
TestRefUpdateBody = Union[TestRefUpdateRequest, TestMaterialUpdateRequest]
TestRefResponseBody = Union[TestRefResponse, TestMaterialResponse]

# Bounds staleness across workers; writes in this process clear the cache immediately.
LIST_CACHE_SECONDS = 300


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _row_exists(table: str, column: str, value: Any, *, contains: bool = False) -> bool:
    admin = get_supabase_admin()
    query = admin.table(table).select("id").limit(1)
    if contains:
        query = query.contains(column, value)
    else:
        query = query.eq(column, value)
    rows = query.execute().data or []
    return bool(rows)


def _material_is_referenced(name: str) -> bool:
    return (
        _row_exists("tests", "test_material", [name], contains=True)
        or _row_exists("chapter_items", "material", [name], contains=True)
        or _row_exists("chapter_item_tests", "group_value", name)
    )


def _operation_is_referenced(name: str) -> bool:
    return (
        _row_exists("tests", "test_material", [name], contains=True)
        or _row_exists("chapter_items", "construction_operations", [name], contains=True)
        or _row_exists("chapter_items", "construction_operation", name)
        or _row_exists("chapter_item_tests", "group_value", name)
    )


class TestRefsService:
    def __init__(
        self,
        table_name: str,
        label: str,
        *,
        include_is_standard: bool = False,
        referenced_detail: Optional[str] = None,
        usage_checker: Optional[Callable[[str], bool]] = None,
    ) -> None:
        self.table_name = table_name
        self.label = label
        self.include_is_standard = include_is_standard
        self.referenced_detail = referenced_detail or (
            f"Cannot delete {self.label.lower()} while tests still reference it."
        )
        self.usage_checker = usage_checker
        self._list_cache: Dict[Optional[bool], Tuple[List[TestRefResponseBody], float]] = {}
        self._cache_lock = threading.Lock()

    def _to_response(self, row: Dict[str, Any]) -> TestRefResponseBody:
        payload = {
            "id": str(row["id"]),
            "name": row["name"],
            "sort_order": int(row.get("sort_order") or 0),
            "created_at": _parse_dt(row["created_at"]),
        }
        if self.include_is_standard:
            payload["is_standard"] = bool(row.get("is_standard", True))
            return TestMaterialResponse(**payload)
        return TestRefResponse(**payload)

    def _invalidate_cache(self) -> None:
        with self._cache_lock:
            self._list_cache.clear()

    def list_all(self, is_standard: Optional[bool] = None) -> List[TestRefResponseBody]:
        key = is_standard if self.include_is_standard else None
        entry = self._list_cache.get(key)
        if entry is not None and entry[1] > time.monotonic():
            return [item.model_copy() for item in entry[0]]
        items = self._fetch_all(is_standard=is_standard)
        with self._cache_lock:
            self._list_cache[key] = (items, time.monotonic() + LIST_CACHE_SECONDS)
        return [item.model_copy() for item in items]

    def _fetch_all(self, is_standard: Optional[bool] = None) -> List[TestRefResponseBody]:
        admin = get_supabase_admin()
        query = (
            admin.table(self.table_name)
            .select("*")
            .order("sort_order", desc=False)
            .order("name", desc=False)
        )
        if self.include_is_standard and is_standard is not None:
            query = query.eq("is_standard", is_standard)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [self._to_response(row) for row in rows]

    def list_names(self, is_standard: Optional[bool] = None) -> List[str]:
        return [row.name for row in self.list_all(is_standard=is_standard)]

    def get_by_id(self, ref_id: str) -> TestRefResponseBody:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table(self.table_name)
                .select("*")
                .eq("id", ref_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if res is None or not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{self.label} not found.",
            )
        return self._to_response(res.data)

    def create(self, body: TestRefCreateBody) -> TestRefResponseBody:
        admin = get_supabase_admin()
        payload: Dict[str, Any] = {"name": body.name, "sort_order": body.sort_order}
        if self.include_is_standard:
            payload["is_standard"] = getattr(body, "is_standard", True)
        try:
            res = admin.table(self.table_name).insert(payload).execute()
        except Exception as exc:
            detail = str(exc)
            if "duplicate" in detail.lower() or "unique" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"{self.label} name already exists.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"{self.label} was not saved.",
            )
        self._invalidate_cache()
        return self._to_response(res.data[0])

    def update(self, ref_id: str, body: TestRefUpdateBody) -> TestRefResponseBody:
        admin = get_supabase_admin()
        updates = body.model_dump(exclude_none=True)
        try:
            res = admin.table(self.table_name).update(updates).eq("id", ref_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "duplicate" in detail.lower() or "unique" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"{self.label} name already exists.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{self.label} not found.",
            )
        self._invalidate_cache()
        return self._to_response(res.data[0])

    def delete(self, ref_id: str) -> TestRefDeleteResponse:
        existing = self.get_by_id(ref_id)
        if self.usage_checker is not None:
            try:
                referenced = self.usage_checker(existing.name)
            except Exception as exc:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
            if referenced:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=self.referenced_detail,
                )

        admin = get_supabase_admin()
        try:
            res = admin.table(self.table_name).delete().eq("id", ref_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "violates" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=self.referenced_detail,
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{self.label} not found.",
            )
        self._invalidate_cache()
        return TestRefDeleteResponse(message=f"{self.label} deleted.", id=ref_id)


test_types_service = TestRefsService("test_types", "Test type")
test_materials_service = TestRefsService(
    "test_materials",
    "Test material",
    include_is_standard=True,
    referenced_detail=(
        "Cannot delete test material while tests, chapter items, "
        "or chapter item tests still reference it."
    ),
    usage_checker=_material_is_referenced,
)
construction_operations_service = TestRefsService(
    "construction_operations",
    "Construction operation",
    referenced_detail=(
        "Cannot delete construction operation while tests, chapter items, "
        "or chapter item tests still reference it."
    ),
    usage_checker=_operation_is_referenced,
)
test_on_options_service = TestRefsService("test_on_options", "Test on option")


def invalidate_list_caches() -> None:
    for service in (
        test_types_service,
        test_materials_service,
        construction_operations_service,
        test_on_options_service,
    ):
        service._invalidate_cache()
