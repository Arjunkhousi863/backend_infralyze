import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.acceptance_criteria import (
    AcceptanceCriteriaCreateRequest,
    AcceptanceCriteriaDeleteResponse,
    AcceptanceCriteriaResponse,
    AcceptanceCriteriaUpdateRequest,
)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _parse_criteria_json(value: Any) -> Optional[Any]:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def _to_response(row: Dict[str, Any]) -> AcceptanceCriteriaResponse:
    criteria_text = row.get("criteria_text") or ""
    return AcceptanceCriteriaResponse(
        id=str(row["id"]),
        name=row["name"],
        criteria_text=criteria_text,
        criteria_json=_parse_criteria_json(criteria_text),
        uploaded_by=str(row["uploaded_by"]),
        uploader_name=row.get("uploader_name"),
        created_at=_parse_dt(row["created_at"]),
        data_version=int(row.get("data_version") or 1),
    )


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


class AcceptanceCriteriaService:
    @staticmethod
    def list_all(
        search: Optional[str] = None,
        data_version: Optional[int] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AcceptanceCriteriaResponse]:
        admin = get_supabase_admin()
        query = admin.table("acceptance_criteria").select("*").order("created_at", desc=True)
        if search:
            query = query.ilike("name", f"%{search}%")
        if data_version is not None:
            query = query.eq("data_version", data_version)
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
    def get_by_id(criteria_id: str) -> AcceptanceCriteriaResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("acceptance_criteria")
                .select("*")
                .eq("id", criteria_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if res is None or not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Acceptance criteria not found.",
            )
        return _to_response(res.data)

    @staticmethod
    def create(
        body: AcceptanceCriteriaCreateRequest,
        uploaded_by: str,
    ) -> AcceptanceCriteriaResponse:
        payload = {
            "name": body.name,
            "criteria_text": body.criteria_text,
            "data_version": body.data_version,
            "uploaded_by": uploaded_by,
            "uploader_name": _uploader_name(uploaded_by),
        }
        admin = get_supabase_admin()
        try:
            res = admin.table("acceptance_criteria").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Acceptance criteria was not saved.",
            )
        return _to_response(res.data[0])

    @staticmethod
    def update(
        criteria_id: str,
        body: AcceptanceCriteriaUpdateRequest,
    ) -> AcceptanceCriteriaResponse:
        AcceptanceCriteriaService.get_by_id(criteria_id)
        updates = body.model_dump(exclude_none=True)
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("acceptance_criteria")
                .update(updates)
                .eq("id", criteria_id)
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Acceptance criteria not found.",
            )
        return _to_response(res.data[0])

    @staticmethod
    def delete(criteria_id: str) -> AcceptanceCriteriaDeleteResponse:
        AcceptanceCriteriaService.get_by_id(criteria_id)
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("acceptance_criteria")
                .delete()
                .eq("id", criteria_id)
                .execute()
            )
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "violates" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot delete acceptance criteria while related records still reference it.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Acceptance criteria not found.",
            )
        return AcceptanceCriteriaDeleteResponse(
            message="Acceptance criteria deleted.",
            id=criteria_id,
        )
