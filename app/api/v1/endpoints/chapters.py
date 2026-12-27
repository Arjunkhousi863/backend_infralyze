from typing import List, Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.change_review import queue_if_maintainer
from app.core.permissions import require_permission
from app.core.security import CurrentUser, get_current_user
from app.schemas.change_requests import ChangeRequestResponse
from app.schemas.chapters import (
    ChapterCreateRequest,
    ChapterDeleteResponse,
    ChapterResponse,
    ChapterUpdateRequest,
)
from app.services.chapters_service import ChaptersService
from app.services.plan_access_service import (
    build_access_context,
    filter_accessible,
    paginate,
    require_accessible,
)

router = APIRouter(prefix="/chapters", tags=["Chapters"])


# ---------- Admin / maintainer writes (declared before /{chapter_id}) ----------

@router.get("/admin", response_model=List[ChapterResponse])
def admin_list_chapters(
    project_category_id: Optional[UUID] = Query(default=None),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("chapters.create", "chapters.edit", "chapters.delete", "chapters.manage")),
):
    """
    Admin/maintainer: list chapters for the screen opened after selecting a project category.
    Pass project_category_id to load that category. Omit it to list every chapter.
    Ordered by sort_order, then chapter number.
    """
    return ChaptersService.list_all(
        project_category_id=str(project_category_id) if project_category_id else None,
        data_version=data_version,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/{chapter_id}", response_model=ChapterResponse)
def admin_get_chapter(
    chapter_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("chapters.create", "chapters.edit", "chapters.delete", "chapters.manage")),
):
    """Admin/maintainer: get one chapter."""
    return ChaptersService.get_by_id(str(chapter_id))


@router.post("/admin", response_model=Union[ChapterResponse, ChangeRequestResponse])
def admin_create_chapter(
    body: ChapterCreateRequest,
    user: CurrentUser = Depends(require_permission("chapters.create", "chapters.manage")),
):
    """
    Admin: create immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    payload = body.model_dump(mode="json")
    payload["added_by"] = user.id
    queued = queue_if_maintainer(
        user,
        table_name="chapters",
        action="insert",
        new_data=payload,
        summary=body.title,
    )
    if queued:
        return queued
    return ChaptersService.create(body, added_by=user.id)


@router.patch(
    "/admin/{chapter_id}",
    response_model=Union[ChapterResponse, ChangeRequestResponse],
)
def admin_update_chapter(
    chapter_id: UUID,
    body: ChapterUpdateRequest,
    user: CurrentUser = Depends(require_permission("chapters.edit", "chapters.manage")),
):
    """
    Admin: update immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    updates = body.model_dump(exclude_unset=True, mode="json")
    queued = queue_if_maintainer(
        user,
        table_name="chapters",
        action="update",
        record_id=str(chapter_id),
        new_data=updates,
        summary=body.title,
    )
    if queued:
        return queued
    return ChaptersService.update(str(chapter_id), body)


@router.delete(
    "/admin/{chapter_id}",
    response_model=Union[ChapterDeleteResponse, ChangeRequestResponse],
)
def admin_delete_chapter(
    chapter_id: UUID,
    user: CurrentUser = Depends(require_permission("chapters.delete", "chapters.manage")),
):
    """
    Admin: delete immediately.
    Maintainer: queues a pending delete request for admin approval.
    """
    queued = queue_if_maintainer(
        user,
        table_name="chapters",
        action="delete",
        record_id=str(chapter_id),
    )
    if queued:
        return queued
    return ChaptersService.delete(str(chapter_id))


# ---------- Authenticated user ----------

@router.get("", response_model=List[ChapterResponse])
def list_chapters(
    project_category_id: Optional[UUID] = Query(default=None),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    """
    Authenticated: list chapters.
    Omit project_category_id to return every chapter.
    Pass it to load the chapters for the selected project category.
    """
    rows = ChaptersService.list_all(
        project_category_id=str(project_category_id) if project_category_id else None,
        data_version=data_version,
        search=search,
    )
    rows = filter_accessible(build_access_context(user), "chapters", rows)
    return paginate(rows, limit, offset)


@router.get("/{chapter_id}", response_model=ChapterResponse)
def get_chapter(
    chapter_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: get one chapter by id."""
    chapter = ChaptersService.get_by_id(str(chapter_id))
    return require_accessible(build_access_context(user), "chapters", chapter)
