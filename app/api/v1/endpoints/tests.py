from typing import List, Optional, Union
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.change_review import queue_if_maintainer
from app.core.permissions import require_permission
from app.core.security import CurrentUser, get_current_user
from app.schemas.change_requests import ChangeRequestResponse
from app.schemas.tests import (
    TestCreateRequest,
    TestDeleteResponse,
    TestResponse,
    TestUpdateRequest,
)
from app.services.plan_access_service import (
    build_access_context,
    filter_accessible,
    paginate,
    require_accessible,
)
from app.services.tests_service import TestsService

router = APIRouter(prefix="/tests", tags=["Tests"])


# ---------- Admin / maintainer (declared before /{test_id}) ----------

@router.get("/admin", response_model=List[TestResponse])
def admin_list_tests(
    test_type: Optional[str] = Query(default=None, min_length=1, max_length=200),
    test_on: Optional[str] = Query(default=None, min_length=1, max_length=200),
    test_material: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("tests.access")),
):
    """Admin/maintainer: list tests newest first."""
    return TestsService.list_all(
        test_type=test_type,
        test_on=test_on,
        test_material=test_material,
        data_version=data_version,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/{test_id}", response_model=TestResponse)
def admin_get_test(
    test_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("tests.access")),
):
    """Admin/maintainer: get one test."""
    return TestsService.get_by_id(str(test_id))


@router.post("/admin", response_model=Union[TestResponse, ChangeRequestResponse])
def admin_create_test(
    body: TestCreateRequest,
    user: CurrentUser = Depends(require_permission("tests.create")),
):
    """
    Admin: create immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    payload = body.model_dump(mode="json")
    payload["uploaded_by"] = user.id
    queued = queue_if_maintainer(
        user,
        table_name="tests",
        action="insert",
        new_data=payload,
        summary=body.test_name,
    )
    if queued:
        return queued
    return TestsService.create(body, uploaded_by=user.id)


@router.patch(
    "/admin/{test_id}",
    response_model=Union[TestResponse, ChangeRequestResponse],
)
def admin_update_test(
    test_id: UUID,
    body: TestUpdateRequest,
    user: CurrentUser = Depends(require_permission("tests.edit")),
):
    """
    Admin: update immediately.
    Maintainer: queues a pending change request for admin approval.
    """
    updates = body.model_dump(exclude_unset=True, mode="json")
    queued = queue_if_maintainer(
        user,
        table_name="tests",
        action="update",
        record_id=str(test_id),
        new_data=updates,
        summary=body.test_name,
    )
    if queued:
        return queued
    return TestsService.update(str(test_id), body)


@router.delete(
    "/admin/{test_id}",
    response_model=Union[TestDeleteResponse, ChangeRequestResponse],
)
def admin_delete_test(
    test_id: UUID,
    user: CurrentUser = Depends(require_permission("tests.delete")),
):
    """
    Admin: delete immediately.
    Maintainer: queues a pending delete request for admin approval.
    """
    queued = queue_if_maintainer(
        user,
        table_name="tests",
        action="delete",
        record_id=str(test_id),
    )
    if queued:
        return queued
    return TestsService.delete(str(test_id))


# ---------- Authenticated user ----------

@router.get("", response_model=List[TestResponse])
def list_tests(
    test_type: Optional[str] = Query(default=None, min_length=1, max_length=200),
    test_on: Optional[str] = Query(default=None, min_length=1, max_length=200),
    test_material: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: list tests newest first."""
    rows = TestsService.list_all(
        test_type=test_type,
        test_on=test_on,
        test_material=test_material,
        data_version=data_version,
        search=search,
    )
    rows = filter_accessible(build_access_context(user), "tests", rows)
    return paginate(rows, limit, offset)


@router.get("/{test_id}", response_model=TestResponse)
def get_test(
    test_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: get one test by id."""
    test = TestsService.get_by_id(str(test_id))
    return require_accessible(build_access_context(user), "tests", test)
