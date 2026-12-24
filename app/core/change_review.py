"""Helpers for maintainer writes that must wait for admin approval."""

from typing import Any, Dict, Optional

from fastapi import HTTPException, status

from app.core.permissions import can_bypass_review
from app.core.security import CurrentUser
from app.core.supabase import get_supabase_admin, get_supabase_user_client
from app.schemas.change_requests import ChangeRequestCreateRequest, ChangeRequestResponse
from app.services.change_requests_service import ChangeRequestsService


def needs_review(user: CurrentUser) -> bool:
    """Writes by this user must wait for admin approval."""
    return user.role != "admin" and not can_bypass_review(user)


def queue_if_maintainer(
    user: CurrentUser,
    *,
    table_name: str,
    action: str,
    record_id: Optional[str] = None,
    new_data: Optional[Dict[str, Any]] = None,
    old_data: Optional[Any] = None,
    summary: Optional[str] = None,
) -> Optional[ChangeRequestResponse]:
    """
    Admins and roles with changes.bypass_review return None so the caller
    applies the write immediately.
    Any other role (the endpoint has already checked its permission) attempts
    the write with its JWT so divert_for_review files a pending change_requests
    row (full row snapshot) and cancels the write.
    """
    if not needs_review(user):
        return None

    client = get_supabase_user_client(user.access_token)
    admin = get_supabase_admin()

    try:
        prior = (
            admin.table("change_requests")
            .select("id")
            .eq("requested_by", user.id)
            .eq("status", "pending")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    prior_id = str(prior[0]["id"]) if prior else None

    try:
        if action == "insert":
            if not new_data:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="new_data is required for insert.",
                )
            client.table(table_name).insert(new_data).execute()
        elif action == "update":
            if not record_id or not new_data:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="record_id and new_data are required for update.",
                )
            client.table(table_name).update(new_data).eq("id", record_id).execute()
        elif action == "delete":
            if not record_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="record_id is required for delete.",
                )
            client.table(table_name).delete().eq("id", record_id).execute()
        else:
            return ChangeRequestsService.create(
                ChangeRequestCreateRequest(
                    table_name=table_name,
                    action=action,  # type: ignore[arg-type]
                    record_id=record_id,
                    new_data=new_data,
                    old_data=old_data,
                    summary=summary,
                ),
                user,
            )
    except HTTPException:
        raise
    except Exception as exc:
        detail = str(exc)
        lowered = detail.lower()
        if "permission denied" in lowered or "42501" in lowered:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=detail,
            ) from exc
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail) from exc

    try:
        rows = (
            admin.table("change_requests")
            .select("*")
            .eq("requested_by", user.id)
            .eq("status", "pending")
            .eq("table_name", table_name)
            .eq("action", action)
            .order("created_at", desc=True)
            .limit(5)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    chosen = None
    for row in rows:
        if prior_id and str(row["id"]) == prior_id:
            continue
        if record_id and str(row.get("record_id") or "") not in ("", str(record_id)):
            continue
        chosen = row
        break
    if chosen is None and rows:
        chosen = rows[0]
    if chosen is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Write was not applied and no pending change request was created. "
                "Check maintainer permissions for this table."
            ),
        )
    return ChangeRequestsService.get_by_id(str(chosen["id"]), user)
