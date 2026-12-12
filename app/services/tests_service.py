from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.tests import (
    TestCreateRequest,
    TestDeleteResponse,
    TestResponse,
    TestUpdateRequest,
)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _to_response(row: Dict[str, Any]) -> TestResponse:
    materials = row.get("test_material") or []
    return TestResponse(
        id=str(row["id"]),
        test_name=row["test_name"],
        test_type=row["test_type"],
        test_material=list(materials),
        test_method=row["test_method"],
        uploaded_by=str(row["uploaded_by"]),
        uploader_name=row.get("uploader_name"),
        created_at=_parse_dt(row["created_at"]),
        test_on=row["test_on"],
        data_version=int(row.get("data_version") or 1),
    )


def _name_exists(table: str, name: str) -> bool:
    admin = get_supabase_admin()
    rows = admin.table(table).select("id").eq("name", name).limit(1).execute().data or []
    return bool(rows)


def _missing_names(table: str, names: List[str]) -> List[str]:
    if not names:
        return []
    admin = get_supabase_admin()
    rows = admin.table(table).select("name").in_("name", names).execute().data or []
    found = {row["name"] for row in rows}
    return [name for name in names if name not in found]


def _uploader_name(user_id: str) -> Optional[str]:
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


def _validate_refs(
    test_type: Optional[str] = None,
    test_on: Optional[str] = None,
    test_material: Optional[List[str]] = None,
    current_test_on: Optional[str] = None,
) -> None:
    try:
        if test_type is not None and not _name_exists("test_types", test_type):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown test type: {test_type}",
            )
        resolved_on = test_on if test_on is not None else current_test_on
        if test_on is not None and not _name_exists("test_on_options", test_on):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown test on option: {test_on}",
            )
        if test_material is None:
            return
        if resolved_on == "Material":
            missing = _missing_names("test_materials", test_material)
            if missing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown test material: {', '.join(missing)}",
                )
        elif resolved_on == "Construction Operation":
            missing = _missing_names("construction_operations", test_material)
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
    if "tests_test_type_fkey" in lowered or "test_type" in lowered and "foreign key" in lowered:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown test type.",
        )
    if "tests_test_on_fkey" in lowered or "test_on" in lowered and "foreign key" in lowered:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown test on option.",
        )
    if "foreign key" in lowered or "violates" in lowered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class TestsService:
    @staticmethod
    def list_all(
        test_type: Optional[str] = None,
        test_on: Optional[str] = None,
        test_material: Optional[str] = None,
        data_version: Optional[int] = None,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[TestResponse]:
        admin = get_supabase_admin()
        query = admin.table("tests").select("*").order("created_at", desc=True)
        if test_type:
            query = query.eq("test_type", test_type)
        if test_on:
            query = query.eq("test_on", test_on)
        if test_material:
            query = query.contains("test_material", [test_material])
        if data_version is not None:
            query = query.eq("data_version", data_version)
        if search:
            query = query.ilike("test_name", f"%{search}%")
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
    def get_by_id(test_id: str) -> TestResponse:
        admin = get_supabase_admin()
        try:
            res = admin.table("tests").select("*").eq("id", test_id).maybe_single().execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if res is None or not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found.")
        return _to_response(res.data)

    @staticmethod
    def create(body: TestCreateRequest, uploaded_by: str) -> TestResponse:
        _validate_refs(
            test_type=body.test_type,
            test_on=body.test_on,
            test_material=body.test_material,
        )
        payload = {
            "test_name": body.test_name,
            "test_type": body.test_type,
            "test_material": body.test_material,
            "test_method": body.test_method,
            "test_on": body.test_on,
            "data_version": body.data_version,
            "uploaded_by": uploaded_by,
            "uploader_name": _uploader_name(uploaded_by),
        }
        admin = get_supabase_admin()
        try:
            res = admin.table("tests").insert(payload).execute()
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Test was not saved.",
            )
        return _to_response(res.data[0])

    @staticmethod
    def update(test_id: str, body: TestUpdateRequest) -> TestResponse:
        existing = TestsService.get_by_id(test_id)
        updates = body.model_dump(exclude_none=True)
        next_on = updates.get("test_on", existing.test_on)
        materials = updates.get("test_material")
        if materials is None and "test_on" in updates:
            materials = existing.test_material
        _validate_refs(
            test_type=updates.get("test_type"),
            test_on=updates.get("test_on"),
            test_material=materials if ("test_material" in updates or "test_on" in updates) else None,
            current_test_on=next_on,
        )
        admin = get_supabase_admin()
        try:
            res = admin.table("tests").update(updates).eq("id", test_id).execute()
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found.")
        return _to_response(res.data[0])

    @staticmethod
    def delete(test_id: str) -> TestDeleteResponse:
        TestsService.get_by_id(test_id)
        admin = get_supabase_admin()
        try:
            res = admin.table("tests").delete().eq("id", test_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "violates" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot delete test while related records still reference it.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test not found.")
        return TestDeleteResponse(message="Test deleted.", id=test_id)
