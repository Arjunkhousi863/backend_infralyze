from typing import List, Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.change_review import queue_if_maintainer
from app.core.permissions import require_permission
from app.core.security import CurrentUser, get_current_user
from app.schemas.acceptance_criteria import (
    AcceptanceCriteriaCreateRequest,
    AcceptanceCriteriaDeleteResponse,
    AcceptanceCriteriaResponse,
    AcceptanceCriteriaUpdateRequest,
)
from app.schemas.change_requests import ChangeRequestResponse
from app.services.acceptance_criteria_service import AcceptanceCriteriaService
from app.services.plan_access_service import (
    build_access_context,
    filter_accessible,
    paginate,
    require_accessible,
)

router = APIRouter(prefix="/acceptance-criteria", tags=["Acceptance Criteria"])


# ---------- Admin / maintainer (declared before /{criteria_id}) ----------

@router.get("/admin", response_model=List[AcceptanceCriteriaResponse])
def admin_list_acceptance_criteria(
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("acceptance_criteria.access")),
):
    """Admin/maintainer: list acceptance criteria newest first."""
    return AcceptanceCriteriaService.list_all(
        search=search,
        data_version=data_version,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/{criteria_id}", response_model=AcceptanceCriteriaResponse)
def admin_get_acceptance_criteria(
    criteria_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("acceptance_criteria.access")),
):
    """Admin/maintainer: get one acceptance criteria record."""
    return AcceptanceCriteriaService.get_by_id(str(criteria_id))


@router.post(
    "/admin",
    response_model=Union[AcceptanceCriteriaResponse, ChangeRequestResponse],
)
def admin_create_acceptance_criteria(
    body: AcceptanceCriteriaCreateRequest,
    user: CurrentUser = Depends(require_permission("acceptance_criteria.create")),
):
    """
    Admin: create immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    payload = body.model_dump(mode="json")
    payload["uploaded_by"] = user.id
    queued = queue_if_maintainer(
        user,
        table_name="acceptance_criteria",
        action="insert",
        new_data=payload,
        summary=body.name,
    )
    if queued:
        return queued
    return AcceptanceCriteriaService.create(body, uploaded_by=user.id)


@router.patch(
    "/admin/{criteria_id}",
    response_model=Union[AcceptanceCriteriaResponse, ChangeRequestResponse],
)
def admin_update_acceptance_criteria(
    criteria_id: UUID,
    body: AcceptanceCriteriaUpdateRequest,
    user: CurrentUser = Depends(require_permission("acceptance_criteria.edit")),
):
    """
    Admin: update immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    updates = body.model_dump(exclude_unset=True, mode="json")
    queued = queue_if_maintainer(
        user,
        table_name="acceptance_criteria",
        action="update",
        record_id=str(criteria_id),
        new_data=updates,
        summary=body.name,
    )
    if queued:
        return queued
    return AcceptanceCriteriaService.update(str(criteria_id), body)


@router.delete(
    "/admin/{criteria_id}",
    response_model=Union[AcceptanceCriteriaDeleteResponse, ChangeRequestResponse],
)
def admin_delete_acceptance_criteria(
    criteria_id: UUID,
    user: CurrentUser = Depends(require_permission("acceptance_criteria.delete")),
):
    """
    Admin: delete immediately.
    Maintainer: queues a pending delete request for admin approval.
    """
    queued = queue_if_maintainer(
        user,
        table_name="acceptance_criteria",
        action="delete",
        record_id=str(criteria_id),
    )
    if queued:
        return queued
    return AcceptanceCriteriaService.delete(str(criteria_id))


# ---------- Authenticated user ----------

@router.get("", response_model=List[AcceptanceCriteriaResponse])
def list_acceptance_criteria(
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: list acceptance criteria newest first."""
    rows = AcceptanceCriteriaService.list_all(
        search=search,
        data_version=data_version,
    )
    rows = filter_accessible(build_access_context(user), "acceptance_criteria", rows)
    return paginate(rows, limit, offset)


@router.get("/{criteria_id}", response_model=AcceptanceCriteriaResponse)
def get_acceptance_criteria(
    criteria_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: get one acceptance criteria record by id."""
    criteria = AcceptanceCriteriaService.get_by_id(str(criteria_id))
    return require_accessible(build_access_context(user), "acceptance_criteria", criteria)
