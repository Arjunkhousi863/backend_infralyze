from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.security import CurrentUser, require_role
from app.schemas.users import (
    AdminUserCreateRequest,
    AdminUserDeleteResponse,
    AdminUserPasswordRequest,
    AdminUserPasswordResponse,
    AdminUserResponse,
    AdminUserUpdateRequest,
    ProfileRole,
)
from app.services.users_service import UsersService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/admin", response_model=List[AdminUserResponse])
def admin_list_users(
    role: Optional[ProfileRole] = Query(default=None),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: list profiles. Filter by role or search name, email, or mobile."""
    return UsersService.list_all(role=role, search=search, limit=limit, offset=offset)


@router.get("/admin/{user_id}", response_model=AdminUserResponse)
def admin_get_user(
    user_id: UUID,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: get one profile."""
    return UsersService.get_by_id(str(user_id))


@router.post("/admin", response_model=AdminUserResponse)
def admin_create_user(
    body: AdminUserCreateRequest,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """
    Admin-only: create a user.
    role is stored on profiles and must be admin, maintainer, consumer, or viewer.
    """
    return UsersService.create(body)


@router.patch("/admin/{user_id}", response_model=AdminUserResponse)
def admin_update_user(
    user_id: UUID,
    body: AdminUserUpdateRequest,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """
    Admin-only: edit a profile, including role.
    Send first_name, last_name, mobile, or avatar_path as an empty string to clear it.
    """
    return UsersService.update(str(user_id), body, actor_id=admin_user.id)


@router.patch("/admin/{user_id}/password", response_model=AdminUserPasswordResponse)
def admin_update_user_password(
    user_id: UUID,
    body: AdminUserPasswordRequest,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: set a new password for a user."""
    return UsersService.update_password(str(user_id), body.password)


@router.delete("/admin/{user_id}", response_model=AdminUserDeleteResponse)
def admin_delete_user(
    user_id: UUID,
    admin_user: CurrentUser = Depends(require_role("admin")),
):
    """Admin-only: delete a user and the matching profile."""
    return UsersService.delete(str(user_id), actor_id=admin_user.id)
