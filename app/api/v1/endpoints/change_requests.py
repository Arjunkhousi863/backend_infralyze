from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.security import CurrentUser, require_role
from app.schemas.change_requests import (
    REVIEWABLE_TABLES,
    ChangeAction,
    ChangeRequestCreateRequest,
    ChangeRequestDeleteResponse,
    ChangeRequestRejectRequest,
    ChangeRequestResponse,
    ChangeStatus,
)
from app.services.change_requests_service import ChangeRequestsService

router = APIRouter(prefix="/change-requests", tags=["Change Requests"])


@router.get("/tables", response_model=List[str])
def list_reviewable_tables(
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """Tables that can be proposed through the change-request approval flow."""
    return list(REVIEWABLE_TABLES)


@router.get("", response_model=List[ChangeRequestResponse])
def list_change_requests(
    status_filter: Optional[ChangeStatus] = Query(default=None, alias="status"),
    table_name: Optional[str] = Query(default=None),
    action: Optional[ChangeAction] = Query(default=None),
    requested_by: Optional[UUID] = Query(default=None),
    mine: bool = Query(default=False),
    limit: Optional[int] = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """
    List change requests.
    Admins see every request (filter with status, table_name, requested_by, mine).
    Maintainers only see their own requests.
    """
    return ChangeRequestsService.list_all(
        viewer=user,
        status_filter=status_filter,
        table_name=table_name,
        action=action,
        requested_by=str(requested_by) if requested_by else None,
        mine=mine,
        limit=limit,
        offset=offset,
    )


@router.get("/{change_id}", response_model=ChangeRequestResponse)
def get_change_request(
    change_id: UUID,
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """Get one change request. Maintainers may only read their own."""
    return ChangeRequestsService.get_by_id(str(change_id), user)


@router.post("", response_model=ChangeRequestResponse, status_code=201)
def create_change_request(
    body: ChangeRequestCreateRequest,
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """
    File a pending change request.

    Maintainers use this for insert / update / delete / replace instead of
    writing content tables directly. The change is not applied until an admin
    calls approve.

    For update/delete, old_data is loaded automatically when omitted.
    For insert, an id is generated when new_data.id is missing.
    """
    return ChangeRequestsService.create(body, user)


@router.post("/{change_id}/approve", response_model=ChangeRequestResponse)
def approve_change_request(
    change_id: UUID,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: apply a pending change to the target table."""
    return ChangeRequestsService.approve(str(change_id), admin_user)


@router.post("/{change_id}/reject", response_model=ChangeRequestResponse)
def reject_change_request(
    change_id: UUID,
    body: ChangeRequestRejectRequest = ChangeRequestRejectRequest(),
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: reject a pending or failed change request."""
    return ChangeRequestsService.reject(str(change_id), admin_user, body)


@router.post("/{change_id}/undo", response_model=ChangeRequestResponse)
def undo_change_request(
    change_id: UUID,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: reverse an approved change when it is still safe to undo."""
    return ChangeRequestsService.undo(str(change_id), admin_user)


@router.delete("/{change_id}", response_model=ChangeRequestDeleteResponse)
def cancel_change_request(
    change_id: UUID,
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """Cancel a pending change request (requester or admin)."""
    return ChangeRequestsService.cancel(str(change_id), user)
