from typing import List, Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.permissions import require_permission
from app.core.security import CurrentUser, get_current_user
from app.schemas.change_requests import ChangeRequestResponse
from app.schemas.chapter_item_tests import (
    ChapterItemTestCreateRequest,
    ChapterItemTestDeleteResponse,
    ChapterItemTestReplaceRequest,
    ChapterItemTestsGroupedResponse,
    ChapterItemTestUpdateRequest,
)
from app.schemas.chapter_items import ChapterItemTestResponse
from app.services.chapter_item_tests_service import ChapterItemTestsService
from app.services.chapter_items_service import ChapterItemsService
from app.services.plan_access_service import (
    build_access_context,
    filter_nested_tests,
    require_accessible,
)

router = APIRouter(prefix="/chapter-items", tags=["Chapter Item Tests"])


def _ensure_link_belongs(item_id: UUID, link_id: UUID) -> ChapterItemTestResponse:
    current = ChapterItemTestsService.get_by_id(str(link_id))
    if current.chapter_item_id != str(item_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chapter item test not found for this item.",
        )
    return current


# ---------- Authenticated user reads ----------

@router.get("/{item_id}/tests", response_model=List[ChapterItemTestResponse])
def list_chapter_item_tests(
    item_id: UUID,
    data_version: Optional[int] = Query(default=None, ge=1),
    group_value: Optional[str] = Query(default=None, min_length=1, max_length=200),
    user: CurrentUser = Depends(get_current_user),
):
    """
    Authenticated: list quality-control tests linked to a chapter item.
    Optional group_value filters one material / construction-operation column.
    """
    ctx = build_access_context(user)
    item = ChapterItemsService.get_by_id(str(item_id))
    require_accessible(ctx, "chapter_items", item)
    tests = ChapterItemTestsService.list_for_item(
        str(item_id),
        data_version=data_version,
        group_value=group_value,
    )
    return filter_nested_tests(ctx, tests)


@router.get(
    "/{item_id}/tests/grouped",
    response_model=ChapterItemTestsGroupedResponse,
)
def list_chapter_item_tests_grouped(
    item_id: UUID,
    data_version: Optional[int] = Query(default=None, ge=1),
    user: CurrentUser = Depends(get_current_user),
):
    """
    Authenticated: tests grouped by group_value
    (material column vs construction-operation column in the UI).
    """
    ctx = build_access_context(user)
    item = ChapterItemsService.get_by_id(str(item_id))
    require_accessible(ctx, "chapter_items", item)
    grouped = ChapterItemTestsService.list_grouped(
        str(item_id),
        data_version=data_version,
    )
    grouped.groups = [
        group.model_copy(update={"tests": filter_nested_tests(ctx, group.tests)})
        for group in grouped.groups
    ]
    grouped.groups = [group for group in grouped.groups if group.tests]
    return grouped


# ---------- Admin / maintainer ----------

@router.get(
    "/{item_id}/tests/admin",
    response_model=List[ChapterItemTestResponse],
)
def admin_list_chapter_item_tests(
    item_id: UUID,
    data_version: Optional[int] = Query(default=None, ge=1),
    group_value: Optional[str] = Query(default=None, min_length=1, max_length=200),
    admin_user: CurrentUser = Depends(require_permission("chapter_item_details.create", "chapter_item_details.edit", "chapter_item_details.delete")),
):
    """Admin/maintainer: list linked tests for the item editor."""
    return ChapterItemTestsService.list_for_item(
        str(item_id),
        data_version=data_version,
        group_value=group_value,
    )


@router.get(
    "/{item_id}/tests/admin/grouped",
    response_model=ChapterItemTestsGroupedResponse,
)
def admin_list_chapter_item_tests_grouped(
    item_id: UUID,
    data_version: Optional[int] = Query(default=None, ge=1),
    admin_user: CurrentUser = Depends(require_permission("chapter_item_details.create", "chapter_item_details.edit", "chapter_item_details.delete")),
):
    """Admin/maintainer: grouped view for the two-column editor."""
    return ChapterItemTestsService.list_grouped(
        str(item_id),
        data_version=data_version,
    )


@router.post(
    "/{item_id}/tests/admin",
    response_model=Union[ChapterItemTestResponse, ChangeRequestResponse],
)
def admin_create_chapter_item_test(
    item_id: UUID,
    body: ChapterItemTestCreateRequest,
    user: CurrentUser = Depends(require_permission("chapter_item_details.create")),
):
    """
    Admin: add one test card immediately.
    Maintainer: queues a pending change request.
    group_value is the material or construction-operation label for the column.
    """
    return ChapterItemTestsService.create(str(item_id), body, user)


@router.put(
    "/{item_id}/tests/admin/replace",
    response_model=Union[ChapterItemTestsGroupedResponse, ChangeRequestResponse],
)
def admin_replace_chapter_item_tests(
    item_id: UUID,
    body: ChapterItemTestReplaceRequest,
    user: CurrentUser = Depends(require_permission("chapter_item_details.edit")),
):
    """
    Admin: replace the full set of linked tests for the item (editor save-all).
    Maintainer: files a pending replace change request for admin approval.
    """
    return ChapterItemTestsService.replace_all(str(item_id), body, user)


@router.patch(
    "/{item_id}/tests/admin/{link_id}",
    response_model=Union[ChapterItemTestResponse, ChangeRequestResponse],
)
def admin_update_chapter_item_test(
    item_id: UUID,
    link_id: UUID,
    body: ChapterItemTestUpdateRequest,
    user: CurrentUser = Depends(require_permission("chapter_item_details.edit")),
):
    """
    Admin: update frequency / reference / acceptance_criteria / remark / sort_order.
    Maintainer: queues a pending change request.
    """
    _ensure_link_belongs(item_id, link_id)
    return ChapterItemTestsService.update(str(link_id), body, user)


@router.delete(
    "/{item_id}/tests/admin/{link_id}",
    response_model=Union[ChapterItemTestDeleteResponse, ChangeRequestResponse],
)
def admin_delete_chapter_item_test(
    item_id: UUID,
    link_id: UUID,
    user: CurrentUser = Depends(require_permission("chapter_item_details.delete")),
):
    """
    Admin: remove one linked test card.
    Maintainer: queues a pending delete request.
    """
    _ensure_link_belongs(item_id, link_id)
    return ChapterItemTestsService.delete(str(link_id), user)
