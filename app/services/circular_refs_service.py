from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.circular_refs import (
    CircularRefCreateRequest,
    CircularRefDeleteResponse,
    CircularRefResponse,
    CircularRefUpdateRequest,
)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _to_ref_response(row: Dict[str, Any]) -> CircularRefResponse:
    return CircularRefResponse(
        id=str(row["id"]),
        name=row["name"],
        sort_order=int(row.get("sort_order") or 0),
        created_at=_parse_dt(row["created_at"]),
    )


class CircularRefsService:
    def __init__(self, table_name: str, label: str) -> None:
        self.table_name = table_name
        self.label = label

    def list_all(self) -> List[CircularRefResponse]:
        admin = get_supabase_admin()
        try:
            rows = (
                admin.table(self.table_name)
                .select("*")
                .order("sort_order", desc=False)
                .order("name", desc=False)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_ref_response(row) for row in rows]

    def get_by_id(self, ref_id: str) -> CircularRefResponse:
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
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{self.label} not found.",
            )
        return _to_ref_response(res.data)

    def create(self, body: CircularRefCreateRequest) -> CircularRefResponse:
        admin = get_supabase_admin()
        payload = {"name": body.name, "sort_order": body.sort_order}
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
        return _to_ref_response(res.data[0])

    def update(self, ref_id: str, body: CircularRefUpdateRequest) -> CircularRefResponse:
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
        return _to_ref_response(res.data[0])

    def delete(self, ref_id: str) -> CircularRefDeleteResponse:
        admin = get_supabase_admin()
        try:
            res = admin.table(self.table_name).delete().eq("id", ref_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "foreign key" in detail.lower() or "violates" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot delete {self.label.lower()} while circulars still reference it.",
                )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{self.label} not found.",
            )
        return CircularRefDeleteResponse(message=f"{self.label} deleted.", id=ref_id)


circular_categories_service = CircularRefsService("circular_categories", "Circular category")
circular_issuers_service = CircularRefsService("circular_issuers", "Circular issuer")
