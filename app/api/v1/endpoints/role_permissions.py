from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.security import CurrentUser, get_current_user, require_role
from app.schemas.role_permissions import (
    AssignableRole,
    MyPermissionsResponse,
    RolePermissionBulkSaveRequest,
    RolePermissionMatrixResponse,
    RolePermissionResetResponse,
    RolePermissionSaveRequest,
    RolePermissionToggleRequest,
)
from app.services.role_permissions_service import RolePermissionsService

router = APIRouter(prefix="/role-permissions", tags=["Role Permissions"])


@router.get("/admin", response_model=RolePermissionMatrixResponse)
def admin_get_role_permissions(
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """
    Admin-only: permission screen.
    roles are guest, maintainer, consumer, and viewer.
    grants lists the permissions currently saved for each role.
    permissions lists every known permission so unchecked items can be turned on.
    admin is not stored here and always has every permission.
    """
    return RolePermissionsService.matrix()


@router.put("/admin", response_model=RolePermissionMatrixResponse)
def admin_save_role_permissions(
    body: RolePermissionSaveRequest,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """
    Admin-only: save one role.
    Replaces that role's rows with the given permission list.
    Send an empty list to remove every permission from the role.
    """
    return RolePermissionsService.save(body)


@router.put("/admin/bulk", response_model=RolePermissionMatrixResponse)
def admin_bulk_save_role_permissions(
    body: RolePermissionBulkSaveRequest,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """
    Admin-only: save several roles in one request (the whole matrix "Save" button).
    Body: {"grants": {"viewer": [...], "consumer": [...]}}. Omitted roles are unchanged.
    """
    return RolePermissionsService.save_many(body)


@router.patch("/admin/toggle", response_model=RolePermissionMatrixResponse)
def admin_toggle_role_permission(
    body: RolePermissionToggleRequest,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: turn one permission on or off for one role (single checkbox click)."""
    return RolePermissionsService.toggle(body)


@router.post("/admin/reset", response_model=RolePermissionResetResponse)
def admin_reset_role_permissions(
    role: Optional[AssignableRole] = Query(default=None),
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """
    Admin-only: reset to the default permission set fetched from the live table.
    Pass role to reset one role. Omit it to reset guest, maintainer, consumer, and viewer.
    """
    return RolePermissionsService.reset(role)


@router.get("/me", response_model=MyPermissionsResponse)
def my_role_permissions(user: CurrentUser = Depends(get_current_user)):
    """
    Signed-in user: permissions for the caller's profile role.
    An admin receives every catalog permission with all_permissions true.
    """
    return RolePermissionsService.for_profile_role(user.role)


@router.get("", response_model=RolePermissionMatrixResponse)
def list_role_permissions():
    """Public: current grants for guest, maintainer, consumer, and viewer."""
    return RolePermissionsService.matrix()
