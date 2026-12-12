from typing import List, Union
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.change_review import queue_if_maintainer
from app.core.security import CurrentUser, require_role
from app.schemas.change_requests import ChangeRequestResponse
from app.schemas.important_links import (
    ImportantLinkCreateRequest,
    ImportantLinkDeleteResponse,
    ImportantLinkResponse,
    ImportantLinkUpdateRequest,
)
from app.services.important_links_service import ImportantLinksService

router = APIRouter(prefix="/important-links", tags=["Important Links"])


# ---------- User / public ----------

@router.get("", response_model=List[ImportantLinkResponse])
def list_important_links():
    """Public: list all important links ordered by sort_order."""
    return ImportantLinksService.list_all()


# ---------- Admin / maintainer ----------

@router.get("/admin", response_model=List[ImportantLinkResponse])
def admin_list_important_links(
    admin_user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """Admin/maintainer: list all important links ordered by sort_order."""
    return ImportantLinksService.list_all()


@router.get("/admin/{link_id}", response_model=ImportantLinkResponse)
def admin_get_important_link(
    link_id: UUID,
    admin_user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """Admin/maintainer: get one important link by id."""
    return ImportantLinksService.get_by_id(str(link_id))


@router.post(
    "/admin",
    response_model=Union[ImportantLinkResponse, ChangeRequestResponse],
)
def admin_create_important_link(
    body: ImportantLinkCreateRequest,
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """
    Admin: create immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    queued = queue_if_maintainer(
        user,
        table_name="important_links",
        action="insert",
        new_data=body.model_dump(mode="json"),
        summary=body.name,
    )
    if queued:
        return queued
    return ImportantLinksService.create(body)


@router.patch(
    "/admin/{link_id}",
    response_model=Union[ImportantLinkResponse, ChangeRequestResponse],
)
def admin_update_important_link(
    link_id: UUID,
    body: ImportantLinkUpdateRequest,
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """
    Admin: update immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    updates = body.model_dump(exclude_none=True, mode="json")
    queued = queue_if_maintainer(
        user,
        table_name="important_links",
        action="update",
        record_id=str(link_id),
        new_data=updates,
        summary=body.name,
    )
    if queued:
        return queued
    return ImportantLinksService.update(str(link_id), body)


@router.delete(
    "/admin/{link_id}",
    response_model=Union[ImportantLinkDeleteResponse, ChangeRequestResponse],
)
def admin_delete_important_link(
    link_id: UUID,
    user: CurrentUser = Depends(require_role("admin", "maintainer")),
):
    """
    Admin: delete immediately.
    Maintainer: queues a pending delete request for admin approval.
    """
    queued = queue_if_maintainer(
        user,
        table_name="important_links",
        action="delete",
        record_id=str(link_id),
    )
    if queued:
        return queued
    return ImportantLinksService.delete(str(link_id))
