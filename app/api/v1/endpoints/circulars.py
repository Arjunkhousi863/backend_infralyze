from datetime import date
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import ValidationError

from app.core.permissions import require_permission, require_write_permission
from app.core.security import CurrentUser, get_current_user
from app.schemas.circulars import (
    CircularCreateRequest,
    CircularDeleteResponse,
    CircularResponse,
    CircularUpdateRequest,
)
from app.services.circulars_service import CircularsService
from app.services.plan_access_service import (
    build_access_context,
    filter_accessible,
    paginate,
    require_accessible,
)

router = APIRouter(prefix="/circulars", tags=["Circulars"])


def _parse_optional_date(value: Optional[str]) -> Optional[date]:
    if value is None or str(value).strip() == "":
        return None
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="circular_date must be YYYY-MM-DD.",
        ) from exc


def _parse_required_date(value: Optional[str]) -> date:
    parsed = _parse_optional_date(value)
    if parsed is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="circular_date is required.",
        )
    return parsed


def _validation_error(exc: ValidationError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.errors())


# ---------- Admin (declared before /{circular_id}) ----------

@router.get("/admin", response_model=List[CircularResponse])
def admin_list_circulars(
    category: Optional[str] = Query(default=None, min_length=1, max_length=200),
    issued_by: Optional[str] = Query(default=None, min_length=1, max_length=200),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("circulars.create", "circulars.edit", "circulars.delete")),
):
    """Admin-only: list circulars newest first, including file URLs for viewing and download."""
    return CircularsService.list_all(
        category=category,
        issued_by=issued_by,
        search=search,
        data_version=data_version,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/{circular_id}", response_model=CircularResponse)
def admin_get_circular(
    circular_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("circulars.create", "circulars.edit", "circulars.delete")),
):
    """Admin-only: get one circular, including file URLs for viewing and download."""
    return CircularsService.get_by_id(str(circular_id))


@router.post("/admin", response_model=CircularResponse)
async def admin_create_circular(
    title: str = Form(..., min_length=1, max_length=500),
    issued_by: str = Form(..., min_length=1, max_length=200),
    category: str = Form(default="General"),
    circular_date: str = Form(..., min_length=1),
    description: Optional[str] = Form(default=None),
    notify_push: bool = Form(default=False),
    data_version: int = Form(default=1),
    file: UploadFile = File(...),
    admin_user: CurrentUser = Depends(require_write_permission("circulars.create")),
):
    """
    Admin-only: create a circular.
    Send multipart/form-data with a PDF in the file field.
    category must exist in circular_categories. issued_by must exist in circular_issuers.
    """
    try:
        body = CircularCreateRequest(
            title=title,
            circular_date=_parse_required_date(circular_date),
            category=category,
            issued_by=issued_by,
            description=description,
            notify_push=notify_push,
            data_version=data_version,
        )
    except ValidationError as exc:
        raise _validation_error(exc) from exc
    return await CircularsService.create(body, uploaded_by=admin_user.id, file=file)


@router.patch("/admin/{circular_id}", response_model=CircularResponse)
async def admin_update_circular(
    circular_id: UUID,
    title: Optional[str] = Form(default=None),
    issued_by: Optional[str] = Form(default=None),
    category: Optional[str] = Form(default=None),
    circular_date: Optional[str] = Form(default=None),
    description: Optional[str] = Form(default=None),
    notify_push: Optional[bool] = Form(default=None),
    data_version: Optional[int] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    admin_user: CurrentUser = Depends(require_write_permission("circulars.edit")),
):
    """
    Admin-only: update circular fields.
    Send multipart/form-data. Pass a new PDF to replace the stored file.
    """
    try:
        body = CircularUpdateRequest(
            title=title,
            circular_date=_parse_optional_date(circular_date),
            category=category,
            issued_by=issued_by,
            description=description,
            notify_push=notify_push,
            data_version=data_version,
        )
    except ValidationError as exc:
        raise _validation_error(exc) from exc
    return await CircularsService.update(
        str(circular_id),
        body,
        file=file,
        uploader_id=admin_user.id,
    )


@router.delete("/admin/{circular_id}", response_model=CircularDeleteResponse)
def admin_delete_circular(
    circular_id: UUID,
    admin_user: CurrentUser = Depends(require_write_permission("circulars.delete")),
):
    """Admin-only: delete a circular and its PDF from storage."""
    return CircularsService.delete(str(circular_id))


# ---------- Authenticated user ----------

@router.get("", response_model=List[CircularResponse])
def list_circulars(
    category: Optional[str] = Query(default=None, min_length=1, max_length=200),
    issued_by: Optional[str] = Query(default=None, min_length=1, max_length=200),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: list circulars. Locked rows stay visible with file URLs removed."""
    rows = CircularsService.list_all(
        category=category,
        issued_by=issued_by,
        search=search,
        data_version=data_version,
    )
    rows = filter_accessible(build_access_context(user), "circulars", rows)
    return paginate(rows, limit, offset)


@router.get("/{circular_id}", response_model=CircularResponse)
def get_circular(
    circular_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    """Authenticated: get one circular, including file URLs for viewing and download."""
    circular = CircularsService.get_by_id(str(circular_id))
    return require_accessible(build_access_context(user), "circulars", circular)
