from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.core.permissions import require_permission, require_write_permission
from app.core.security import CurrentUser, get_optional_current_user
from app.schemas.project_categories import (
    ProjectCategoryCreateRequest,
    ProjectCategoryDeleteResponse,
    ProjectCategoryResponse,
    ProjectCategoryUpdateRequest,
)
from app.services.plan_access_service import (
    build_access_context,
    filter_accessible,
    require_accessible,
)
from app.services.project_categories_service import ProjectCategoriesService

router = APIRouter(prefix="/project-categories", tags=["Project Categories"])


@router.get("", response_model=List[ProjectCategoryResponse])
def list_project_categories(
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Public: list project categories ordered by sort_order."""
    rows = ProjectCategoriesService.list_all()
    return filter_accessible(build_access_context(user), "sors", rows)


@router.get("/admin", response_model=List[ProjectCategoryResponse])
def admin_list_project_categories(
    admin_user: CurrentUser = Depends(require_permission("sor_categories.manage")),
):
    """Admin-only: list all project categories."""
    return ProjectCategoriesService.list_all()


@router.get("/admin/{category_id}", response_model=ProjectCategoryResponse)
def admin_get_project_category(
    category_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("sor_categories.manage")),
):
    """Admin-only: get one project category."""
    return ProjectCategoriesService.get_by_id(str(category_id))


@router.post("/admin", response_model=ProjectCategoryResponse)
async def admin_create_project_category(
    name: str = Form(..., min_length=1, max_length=200),
    slug: Optional[str] = Form(default=None),
    sort_order: int = Form(default=0),
    coming_soon: bool = Form(default=False),
    icon: str = Form(default="ruler"),
    image: Optional[UploadFile] = File(default=None),
    admin_user: CurrentUser = Depends(require_write_permission("sor_categories.manage")),
):
    """
    Admin-only: create a project category.
    Send multipart/form-data. Optional image uploads to the public project-categories bucket.
    If slug is omitted, it is generated from name.
    """
    body = ProjectCategoryCreateRequest(
        name=name,
        slug=slug,
        sort_order=sort_order,
        coming_soon=coming_soon,
        icon=icon,
    )
    return await ProjectCategoriesService.create(body, image=image)


@router.patch("/admin/{category_id}", response_model=ProjectCategoryResponse)
async def admin_update_project_category(
    category_id: UUID,
    name: Optional[str] = Form(default=None),
    slug: Optional[str] = Form(default=None),
    sort_order: Optional[int] = Form(default=None),
    coming_soon: Optional[bool] = Form(default=None),
    icon: Optional[str] = Form(default=None),
    clear_image: bool = Form(default=False),
    image: Optional[UploadFile] = File(default=None),
    admin_user: CurrentUser = Depends(require_write_permission("sor_categories.manage")),
):
    """
    Admin-only: update a project category.
    Send multipart/form-data. Pass a new image to replace, or clear_image=true to remove it.
    """
    body = ProjectCategoryUpdateRequest(
        name=name,
        slug=slug,
        sort_order=sort_order,
        coming_soon=coming_soon,
        icon=icon,
    )
    return await ProjectCategoriesService.update(
        str(category_id),
        body,
        image=image,
        clear_image=clear_image,
    )


@router.delete("/admin/{category_id}", response_model=ProjectCategoryDeleteResponse)
def admin_delete_project_category(
    category_id: UUID,
    admin_user: CurrentUser = Depends(require_write_permission("sor_categories.manage")),
):
    """Admin-only: delete a project category and its image from storage if present."""
    return ProjectCategoriesService.delete(str(category_id))
