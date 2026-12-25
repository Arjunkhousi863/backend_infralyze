from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import HTTPException, status

from app.core.permissions import has_permission
from app.core.role_permissions import TABLE_WRITE_PERMISSIONS
from app.core.security import CurrentUser
from app.core.supabase import get_supabase_admin, get_supabase_user_client
from app.schemas.change_requests import (
    REVIEWABLE_TABLES,
    ChangeRequestCreateRequest,
    ChangeRequestDeleteResponse,
    ChangeRequestRejectRequest,
    ChangeRequestResponse,
)
from app.services.test_refs_service import invalidate_list_caches


def _ensure_insert_defaults(new_data: Dict[str, Any]) -> Dict[str, Any]:
    payload = dict(new_data)
    if "created_at" not in payload or payload.get("created_at") is None:
        payload["created_at"] = datetime.now(timezone.utc).isoformat()
    return payload

_SUMMARY_KEYS = ("title", "name", "test_name", "code_number", "question", "subject")


def _parse_dt(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _blank_to_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _to_response(row: Dict[str, Any]) -> ChangeRequestResponse:
    requested_by = row.get("requested_by")
    reviewed_by = row.get("reviewed_by")
    undone_by = row.get("undone_by")
    return ChangeRequestResponse(
        id=str(row["id"]),
        table_name=row["table_name"],
        action=row["action"],
        record_id=_blank_to_none(row.get("record_id")),
        old_data=row.get("old_data"),
        new_data=row.get("new_data"),
        summary=_blank_to_none(row.get("summary")),
        status=row["status"],
        requested_by=str(requested_by) if requested_by else None,
        requested_by_name=_blank_to_none(row.get("requested_by_name")),
        created_at=_parse_dt(row["created_at"]) or datetime.now(timezone.utc),
        reviewed_by=str(reviewed_by) if reviewed_by else None,
        reviewed_at=_parse_dt(row.get("reviewed_at")),
        review_note=_blank_to_none(row.get("review_note")),
        error=_blank_to_none(row.get("error")),
        undone_by=str(undone_by) if undone_by else None,
        undone_at=_parse_dt(row.get("undone_at")),
    )


def _display_name(user: CurrentUser) -> Optional[str]:
    profile = user.profile or {}
    parts = [
        str(profile.get("first_name") or "").strip(),
        str(profile.get("last_name") or "").strip(),
    ]
    full_name = " ".join(part for part in parts if part)
    if full_name:
        return full_name
    return _blank_to_none(user.email)


def _build_summary(summary: Optional[str], src: Any) -> Optional[str]:
    if summary:
        return summary[:120]
    if not isinstance(src, dict):
        return None
    for key in _SUMMARY_KEYS:
        value = _blank_to_none(src.get(key))
        if value:
            return value[:120]
    return None


def _fetch_row(table_name: str, record_id: str) -> Dict[str, Any]:
    admin = get_supabase_admin()
    try:
        res = (
            admin.table(table_name)
            .select("*")
            .eq("id", record_id)
            .maybe_single()
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if res is None or not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{table_name} record not found.",
        )
    return res.data


def _raise_rpc_error(exc: Exception) -> None:
    detail = str(exc)
    lowered = detail.lower()
    if "only admins can review changes" in lowered:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins can review change requests.",
        )
    if "not pending" in lowered:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Change request is not pending.",
        )
    if "only approved" in lowered:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only approved changes can be undone.",
        )
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


class ChangeRequestsService:
    @staticmethod
    def list_all(
        viewer: CurrentUser,
        status_filter: Optional[str] = None,
        table_name: Optional[str] = None,
        action: Optional[str] = None,
        requested_by: Optional[str] = None,
        mine: bool = False,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[ChangeRequestResponse]:
        admin = get_supabase_admin()
        query = (
            admin.table("change_requests")
            .select("*")
            .order("created_at", desc=True)
        )
        if viewer.role != "admin":
            query = query.eq("requested_by", viewer.id)
        elif mine:
            query = query.eq("requested_by", viewer.id)
        elif requested_by:
            query = query.eq("requested_by", requested_by)
        if status_filter:
            query = query.eq("status", status_filter)
        if table_name:
            if table_name not in REVIEWABLE_TABLES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unsupported table_name: {table_name}",
                )
            query = query.eq("table_name", table_name)
        if action:
            query = query.eq("action", action)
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
    def get_by_id(change_id: str, viewer: CurrentUser) -> ChangeRequestResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("change_requests")
                .select("*")
                .eq("id", change_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if res is None or not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Change request not found.",
            )
        row = res.data
        if viewer.role != "admin" and str(row.get("requested_by") or "") != viewer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only view your own change requests.",
            )
        return _to_response(row)

    @staticmethod
    def create(
        body: ChangeRequestCreateRequest,
        user: CurrentUser,
    ) -> ChangeRequestResponse:
        table_name = body.table_name
        action = body.action
        if user.role != "admin":
            allowed = TABLE_WRITE_PERMISSIONS.get(table_name, {}).get(action, ())
            if not allowed or not has_permission(user.role, *allowed):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Your role cannot propose {action} on {table_name}.",
                )

        record_id = body.record_id
        old_data = body.old_data
        new_data = body.new_data

        if action == "insert":
            assert isinstance(new_data, dict)
            payload = _ensure_insert_defaults(new_data)
            if not payload.get("id"):
                payload["id"] = str(uuid4())
            record_id = str(payload["id"])
            new_data = payload
            old_data = None
        elif action == "update":
            assert record_id and isinstance(new_data, dict)
            if old_data is None:
                old_data = _fetch_row(table_name, record_id)
            if not isinstance(old_data, dict):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="old_data must be an object for update.",
                )
            # Store a full proposed row, matching divert_for_review(to_jsonb(new)).
            merged = dict(old_data)
            merged.update(new_data)
            merged["id"] = old_data.get("id", record_id)
            new_data = merged
        elif action == "delete":
            assert record_id
            if old_data is None:
                old_data = _fetch_row(table_name, record_id)
            new_data = None
        elif action == "replace":
            assert record_id and isinstance(new_data, list)
            if old_data is None:
                admin = get_supabase_admin()
                try:
                    rows = (
                        admin.table("chapter_item_tests")
                        .select("*")
                        .eq("chapter_item_id", record_id)
                        .order("sort_order", desc=False)
                        .execute()
                        .data
                        or []
                    )
                except Exception as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=str(exc),
                    )
                old_data = rows

        summary = _build_summary(
            body.summary,
            new_data if isinstance(new_data, dict) else old_data,
        )

        row = {
            "table_name": table_name,
            "action": action,
            "record_id": record_id,
            "old_data": old_data,
            "new_data": new_data,
            "summary": summary,
            "status": "pending",
            "requested_by": user.id,
            "requested_by_name": _display_name(user),
        }

        admin = get_supabase_admin()
        try:
            res = admin.table("change_requests").insert(row).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Change request was not saved.",
            )
        return _to_response(res.data[0])

    @staticmethod
    def approve(change_id: str, admin_user: CurrentUser) -> ChangeRequestResponse:
        ChangeRequestsService.get_by_id(change_id, admin_user)
        client = get_supabase_user_client(admin_user.access_token)
        try:
            client.rpc("apply_change", {"p_id": change_id}).execute()
        except Exception as exc:
            _raise_rpc_error(exc)
        invalidate_list_caches()
        return ChangeRequestsService.get_by_id(change_id, admin_user)

    @staticmethod
    def reject(
        change_id: str,
        admin_user: CurrentUser,
        body: Optional[ChangeRequestRejectRequest] = None,
    ) -> ChangeRequestResponse:
        current = ChangeRequestsService.get_by_id(change_id, admin_user)
        if current.status not in ("pending", "failed"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending or failed change requests can be rejected.",
            )
        note = body.review_note if body else None
        client = get_supabase_user_client(admin_user.access_token)
        try:
            client.rpc(
                "reject_change",
                {"p_id": change_id, "p_note": note},
            ).execute()
        except Exception as exc:
            _raise_rpc_error(exc)
        return ChangeRequestsService.get_by_id(change_id, admin_user)

    @staticmethod
    def undo(change_id: str, admin_user: CurrentUser) -> ChangeRequestResponse:
        ChangeRequestsService.get_by_id(change_id, admin_user)
        client = get_supabase_user_client(admin_user.access_token)
        try:
            client.rpc("undo_change", {"p_id": change_id}).execute()
        except Exception as exc:
            _raise_rpc_error(exc)
        invalidate_list_caches()
        return ChangeRequestsService.get_by_id(change_id, admin_user)

    @staticmethod
    def cancel(change_id: str, user: CurrentUser) -> ChangeRequestDeleteResponse:
        current = ChangeRequestsService.get_by_id(change_id, user)
        if current.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending change requests can be cancelled.",
            )
        if user.role != "admin" and current.requested_by != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only cancel your own change requests.",
            )

        admin = get_supabase_admin()
        try:
            res = (
                admin.table("change_requests")
                .update(
                    {
                        "status": "rejected",
                        "reviewed_by": user.id,
                        "reviewed_at": datetime.now(timezone.utc).isoformat(),
                        "review_note": "Cancelled by requester."
                        if user.role != "admin"
                        else "Cancelled by admin.",
                    }
                )
                .eq("id", change_id)
                .eq("status", "pending")
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Change request is no longer pending.",
            )
        return ChangeRequestDeleteResponse(
            message="Change request cancelled.",
            id=change_id,
        )
