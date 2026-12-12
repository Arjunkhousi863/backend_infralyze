from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.important_links import (
    ImportantLinkCreateRequest,
    ImportantLinkDeleteResponse,
    ImportantLinkResponse,
    ImportantLinkUpdateRequest,
)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _to_link_response(row: Dict[str, Any]) -> ImportantLinkResponse:
    return ImportantLinkResponse(
        id=str(row["id"]),
        name=row["name"],
        url=row["url"],
        sort_order=int(row.get("sort_order") or 0),
        created_at=_parse_dt(row["created_at"]),
    )


class ImportantLinksService:
    @staticmethod
    def list_all() -> List[ImportantLinkResponse]:
        admin = get_supabase_admin()
        try:
            rows = (
                admin.table("important_links")
                .select("*")
                .order("sort_order", desc=False)
                .order("created_at", desc=False)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [_to_link_response(row) for row in rows]

    @staticmethod
    def get_by_id(link_id: str) -> ImportantLinkResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("important_links")
                .select("*")
                .eq("id", link_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Important link not found.")
        return _to_link_response(res.data)

    @staticmethod
    def create(body: ImportantLinkCreateRequest) -> ImportantLinkResponse:
        admin = get_supabase_admin()
        payload = {
            "name": body.name,
            "url": body.url,
            "sort_order": body.sort_order,
        }
        try:
            res = admin.table("important_links").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Important link was not saved.",
            )
        return _to_link_response(res.data[0])

    @staticmethod
    def update(link_id: str, body: ImportantLinkUpdateRequest) -> ImportantLinkResponse:
        admin = get_supabase_admin()
        updates = body.model_dump(exclude_none=True)
        try:
            res = admin.table("important_links").update(updates).eq("id", link_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Important link not found.")
        return _to_link_response(res.data[0])

    @staticmethod
    def delete(link_id: str) -> ImportantLinkDeleteResponse:
        admin = get_supabase_admin()
        try:
            res = admin.table("important_links").delete().eq("id", link_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Important link not found.")
        return ImportantLinkDeleteResponse(message="Important link deleted.", id=link_id)
