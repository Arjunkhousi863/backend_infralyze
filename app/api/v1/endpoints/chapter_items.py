from typing import List, Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.change_review import queue_if_maintainer
from app.core.permissions import require_permission
from app.core.security import CurrentUser, get_current_user
from app.schemas.change_requests import ChangeRequestResponse
from app.schemas.chapter_items import (
    ChapterItemCreateRequest,
    ChapterItemDeleteResponse,
    ChapterItemResponse,
    ChapterItemUpdateRequest,
)
from app.services.chapter_items_service import ChapterItemsService
from app.services.plan_access_service import (
    build_access_context,
    filter_chapter_items,
    paginate,
    require_accessible,
)

router = APIRouter(prefix="/chapter-items", tags=["Chapter Items"])


# ---------- Admin / maintainer (declared before /{item_id}) ----------

@router.get("/admin", response_model=List[ChapterItemResponse])
def admin_list_chapter_items(
    chapter_id: Optional[UUID] = Query(default=None),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("chapter_items.create", "chapter_items.edit", "chapter_items.delete", "chapter_items.manage")),
):
    """
    Admin/maintainer: list items for the screen opened after selecting a chapter.
    Pass chapter_id to load that chapter. Omit it to list every item.
    Ordered by sort_order, then item number.
    """
    return ChapterItemsService.list_all(
        chapter_id=str(chapter_id) if chapter_id else None,
        data_version=data_version,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/{item_id}", response_model=ChapterItemResponse)
def admin_get_chapter_item(
    item_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("chapter_items.create", "chapter_items.edit", "chapter_items.delete", "chapter_items.manage")),
):
    """Admin/maintainer: get one chapter item."""
    return ChapterItemsService.get_by_id(str(item_id))


@router.post("/admin", response_model=Union[ChapterItemResponse, ChangeRequestResponse])
def admin_create_chapter_item(
    body: ChapterItemCreateRequest,
    user: CurrentUser = Depends(require_permission("chapter_items.create", "chapter_items.manage")),
):
    """
    Admin: create immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    payload = body.model_dump(mode="json")
    payload["added_by"] = user.id
    queued = queue_if_maintainer(
        user,
        table_name="chapter_items",
        action="insert",
        new_data=payload,
        summary=body.title,
    )
    if queued:
        return queued
    return ChapterItemsService.create(body, added_by=user.id)


@router.patch(
    "/admin/{item_id}",
    response_model=Union[ChapterItemResponse, ChangeRequestResponse],
)
def admin_update_chapter_item(
    item_id: UUID,
    body: ChapterItemUpdateRequest,
    user: CurrentUser = Depends(require_permission("chapter_items.edit", "chapter_items.manage")),
):
    """
    Admin: update immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    updates = body.model_dump(exclude_unset=True, mode="json")
    queued = queue_if_maintainer(
        user,
        table_name="chapter_items",
        action="update",
        record_id=str(item_id),
        new_data=updates,
        summary=body.title,
    )
    if queued:
        return queued
    return ChapterItemsService.update(str(item_id), body)


@router.delete(
    "/admin/{item_id}",
    response_model=Union[ChapterItemDeleteResponse, ChangeRequestResponse],
)
def admin_delete_chapter_item(
    item_id: UUID,
    user: CurrentUser = Depends(require_permission("chapter_items.delete", "chapter_items.manage")),
):
    """
    Admin: delete immediately.
    Maintainer: queues a pending delete request for admin approval.
    """
    queued = queue_if_maintainer(
        user,
        table_name="chapter_items",
        action="delete",
        record_id=str(item_id),
    )
    if queued:
        return queued
    return ChapterItemsService.delete(str(item_id))


# ---------- Authenticated user ----------

@router.get("", response_model=List[ChapterItemResponse])
def list_chapter_items(
    chapter_id: Optional[UUID] = Query(default=None),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    """
    Authenticated: list chapter items. Locked rows stay visible with rates, descriptions, and tests removed.
    Omit chapter_id to return every item.
    Pass it to load the items for the selected chapter.
    """
    rows = ChapterItemsService.list_all(
        chapter_id=str(chapter_id) if chapter_id else None,
        data_version=data_version,
        search=search,
    )
    rows = filter_chapter_items(build_access_context(user), rows)
    return paginate(rows, limit, offset)


@router.get("/{item_id}", response_model=ChapterItemResponse)
def get_chapter_item(
    item_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: get one chapter item by id."""
    item = ChapterItemsService.get_by_id(str(item_id))
    ctx = build_access_context(user)
    require_accessible(ctx, "chapter_items", item)
    return filter_chapter_items(ctx, [item])[0]
