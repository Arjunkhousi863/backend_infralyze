from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.core.permissions import require_permission, require_write_permission
from app.core.security import CurrentUser, get_optional_current_user
from app.schemas.labs import (
    LabCreateRequest,
    LabDeleteResponse,
    LabReorderRequest,
    LabResponse,
    LabType,
    LabUpdateRequest,
)
from app.services.labs_service import LabsService
from app.services.plan_access_service import (
    build_access_context,
    filter_accessible,
    paginate,
    require_accessible,
)

router = APIRouter(prefix="/labs", tags=["Labs"])


# ---------- Admin (declared before /{lab_id}) ----------

@router.get("/admin", response_model=List[LabResponse])
def admin_list_labs(
    lab_type: Optional[LabType] = Query(default=None),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("labs.create", "labs.edit", "labs.delete")),
):
    """Admin-only: list labs by admin sort_order."""
    return LabsService.list_all(
        lab_type=lab_type,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.put("/admin/reorder", response_model=List[LabResponse])
def admin_reorder_labs(
    body: LabReorderRequest,
    admin_user: CurrentUser = Depends(require_write_permission("labs.edit")),
):
    """
    Admin-only: save the display order of labs.
    Send every lab id in the new order. The first id becomes sort_order 0.
    """
    return LabsService.reorder(body)


@router.get("/admin/{lab_id}", response_model=LabResponse)
def admin_get_lab(
    lab_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("labs.create", "labs.edit", "labs.delete")),
):
    """Admin-only: get one lab."""
    return LabsService.get_by_id(str(lab_id))


@router.post("/admin", response_model=LabResponse)
async def admin_create_lab(
    name: str = Form(..., min_length=1, max_length=200),
    lab_type: LabType = Form(...),
    contact_person: Optional[str] = Form(default=None),
    contact_mobile: Optional[str] = Form(default=None),
    address: Optional[str] = Form(default=None),
    email: Optional[str] = Form(default=None),
    website: Optional[str] = Form(default=None),
    description: Optional[str] = Form(default=None),
    map_url: Optional[str] = Form(default=None),
    logo: Optional[UploadFile] = File(default=None),
    admin_user: CurrentUser = Depends(require_write_permission("labs.create")),
):
    """
    Admin-only: create a lab.
    Send multipart/form-data. Optional logo uploads to public lab-images bucket.
    lab_type must be private or government. description max 50 words.
    """
    body = LabCreateRequest(
        name=name,
        lab_type=lab_type,
        contact_person=contact_person,
        contact_mobile=contact_mobile,
        address=address,
        email=email,
        website=website,
        description=description,
        map_url=map_url,
    )
    return await LabsService.create(body, uploaded_by=admin_user.id, logo=logo)


@router.patch("/admin/{lab_id}", response_model=LabResponse)
async def admin_update_lab(
    lab_id: UUID,
    name: Optional[str] = Form(default=None),
    lab_type: Optional[LabType] = Form(default=None),
    contact_person: Optional[str] = Form(default=None),
    contact_mobile: Optional[str] = Form(default=None),
    address: Optional[str] = Form(default=None),
    email: Optional[str] = Form(default=None),
    website: Optional[str] = Form(default=None),
    description: Optional[str] = Form(default=None),
    map_url: Optional[str] = Form(default=None),
    clear_logo: bool = Form(default=False),
    logo: Optional[UploadFile] = File(default=None),
    admin_user: CurrentUser = Depends(require_write_permission("labs.edit")),
):
    """
    Admin-only: update a lab.
    Pass a new logo to replace, or clear_logo=true to remove it.
    """
    body = LabUpdateRequest(
        name=name,
        lab_type=lab_type,
        contact_person=contact_person,
        contact_mobile=contact_mobile,
        address=address,
        email=email,
        website=website,
        description=description,
        map_url=map_url,
    )
    return await LabsService.update(
        str(lab_id),
        body,
        logo=logo,
        clear_logo=clear_logo,
        uploader_id=admin_user.id,
    )


@router.delete("/admin/{lab_id}", response_model=LabDeleteResponse)
def admin_delete_lab(
    lab_id: UUID,
    admin_user: CurrentUser = Depends(require_write_permission("labs.delete")),
):
    """Admin-only: delete a lab and its logo from storage if present."""
    return LabsService.delete(str(lab_id))


# ---------- User / public ----------

@router.get("", response_model=List[LabResponse])
def list_labs(
    lab_type: Optional[LabType] = Query(default=None),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Public: list labs by admin sort_order. Filter by lab_type or name search."""
    rows = LabsService.list_all(
        lab_type=lab_type,
        search=search,
    )
    rows = filter_accessible(build_access_context(user), "labs", rows)
    return paginate(rows, limit, offset)


@router.get("/{lab_id}", response_model=LabResponse)
def get_lab(
    lab_id: UUID,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Public: get one lab by id, including logo_url when present."""
    lab = LabsService.get_by_id(str(lab_id))
    return require_accessible(build_access_context(user), "labs", lab)
