from typing import Dict, List, Optional

from fastapi import HTTPException, status

from app.core.permissions import invalidate_role_grants
from app.core.role_permissions import (
    ASSIGNABLE_ROLES,
    DEFAULT_GRANTS,
    GUEST_ALLOWED,
    KNOWN_PERMISSIONS,
    PERMISSION_CATALOG,
    PERMISSION_SECTIONS,
)
from app.core.supabase import get_supabase_admin
from app.schemas.role_permissions import (
    MyPermissionsResponse,
    PermissionCatalogItem,
    PermissionSection,
    RolePermissionBulkSaveRequest,
    RolePermissionMatrixResponse,
    RolePermissionResetResponse,
    RolePermissionSaveRequest,
    RolePermissionToggleRequest,
)


def _empty_grants() -> Dict[str, List[str]]:
    return {role: [] for role in ASSIGNABLE_ROLES}


def _load_grants() -> Dict[str, List[str]]:
    admin = get_supabase_admin()
    try:
        rows = (
            admin.table("role_permissions")
            .select("role, permission")
            .order("role", desc=False)
            .order("permission", desc=False)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    grants = _empty_grants()
    for row in rows:
        role = row.get("role")
        permission = row.get("permission")
        if role in grants and permission:
            grants[role].append(permission)
    for role in grants:
        grants[role] = sorted(set(grants[role]))
    return grants


def _catalog_item(definition: dict, group: str) -> PermissionCatalogItem:
    name = definition["permission"]
    return PermissionCatalogItem(
        permission=name,
        group=group,
        label=definition["label"],
        description=definition["description"],
        guest_allowed=name in GUEST_ALLOWED,
    )


def _sections() -> List[PermissionSection]:
    return [
        PermissionSection(
            key=section["key"],
            label=section["label"],
            description=section["description"],
            permissions=[_catalog_item(item, section["key"]) for item in section["permissions"]],
        )
        for section in PERMISSION_SECTIONS
    ]


def _matrix(grants: Dict[str, List[str]]) -> RolePermissionMatrixResponse:
    sections = _sections()
    return RolePermissionMatrixResponse(
        roles=list(ASSIGNABLE_ROLES),
        permissions=[item for section in sections for item in section.permissions],
        sections=sections,
        grants=grants,
    )


def _validate_permissions(role: str, permissions: List[str]) -> None:
    unknown = [name for name in permissions if name not in KNOWN_PERMISSIONS]
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown permission: {', '.join(unknown)}",
        )
    if role == "guest":
        blocked = [name for name in permissions if name not in GUEST_ALLOWED]
        if blocked:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Guests are signed-out visitors and can only be given display options. "
                    f"Not allowed for guest: {', '.join(blocked)}"
                ),
            )


def _replace_role(role: str, permissions: List[str]) -> None:
    desired = set(permissions)
    admin = get_supabase_admin()
    try:
        existing_rows = (
            admin.table("role_permissions")
            .select("permission")
            .eq("role", role)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    existing = {row["permission"] for row in existing_rows if row.get("permission")}
    to_add = sorted(desired - existing)
    to_remove = sorted(existing - desired)
    try:
        if to_add:
            admin.table("role_permissions").insert(
                [{"role": role, "permission": name} for name in to_add]
            ).execute()
        if to_remove:
            (
                admin.table("role_permissions")
                .delete()
                .eq("role", role)
                .in_("permission", to_remove)
                .execute()
            )
    except Exception as exc:
        detail = str(exc)
        lowered = detail.lower()
        if "role_permissions_role_check" in lowered:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Role must be guest, maintainer, consumer, or viewer.",
            )
        if "duplicate" in lowered or "unique" in lowered:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That role permission already exists.",
            )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)
    finally:
        invalidate_role_grants()


class RolePermissionsService:
    @staticmethod
    def matrix() -> RolePermissionMatrixResponse:
        return _matrix(_load_grants())

    @staticmethod
    def save(body: RolePermissionSaveRequest) -> RolePermissionMatrixResponse:
        _validate_permissions(body.role, body.permissions)
        _replace_role(body.role, body.permissions)
        return _matrix(_load_grants())

    @staticmethod
    def save_many(body: RolePermissionBulkSaveRequest) -> RolePermissionMatrixResponse:
        for role, permissions in body.grants.items():
            _validate_permissions(role, permissions)
        for role, permissions in body.grants.items():
            _replace_role(role, permissions)
        return _matrix(_load_grants())

    @staticmethod
    def toggle(body: RolePermissionToggleRequest) -> RolePermissionMatrixResponse:
        _validate_permissions(body.role, [body.permission] if body.granted else [])
        if body.permission not in KNOWN_PERMISSIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown permission: {body.permission}",
            )
        current = set(_load_grants().get(body.role, []))
        if body.granted:
            current.add(body.permission)
        else:
            current.discard(body.permission)
        _replace_role(body.role, sorted(current))
        return _matrix(_load_grants())

    @staticmethod
    def reset(role: Optional[str] = None) -> RolePermissionResetResponse:
        roles = (role,) if role else ASSIGNABLE_ROLES
        if role is not None and role not in ASSIGNABLE_ROLES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Role must be guest, maintainer, consumer, or viewer.",
            )
        for item in roles:
            _replace_role(item, list(DEFAULT_GRANTS[item]))
        grants = _load_grants()
        if role:
            message = f"Permissions for {role} were reset to the default set."
        else:
            message = "Permissions for every role were reset to the default set."
        return RolePermissionResetResponse(message=message, role=role, grants=grants)

    @staticmethod
    def for_profile_role(role: str) -> MyPermissionsResponse:
        if role == "admin":
            return MyPermissionsResponse(
                role="admin",
                permissions=list(PERMISSION_CATALOG),
                all_permissions=True,
            )
        grants = _load_grants()
        return MyPermissionsResponse(
            role=role,
            permissions=grants.get(role, []),
            all_permissions=False,
        )
