from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.role_permissions import ASSIGNABLE_ROLES

AssignableRole = Literal["guest", "maintainer", "consumer", "viewer"]


class PermissionCatalogItem(BaseModel):
    permission: str
    group: str
    label: str = ""
    description: str = ""
    guest_allowed: bool = False


class PermissionSection(BaseModel):
    key: str
    label: str
    description: str
    permissions: List[PermissionCatalogItem]


class RolePermissionMatrixResponse(BaseModel):
    roles: List[str] = Field(default_factory=lambda: list(ASSIGNABLE_ROLES))
    permissions: List[PermissionCatalogItem]
    sections: List[PermissionSection] = Field(default_factory=list)
    grants: Dict[str, List[str]]


def _clean_permission_list(value: List[str]) -> List[str]:
    cleaned: List[str] = []
    seen = set()
    for item in value:
        name = (item or "").strip()
        if not name:
            raise ValueError("Permission must not be blank")
        if name in seen:
            continue
        seen.add(name)
        cleaned.append(name)
    return cleaned


class RolePermissionSaveRequest(BaseModel):
    role: AssignableRole
    permissions: List[str] = Field(default_factory=list, max_length=200)

    @field_validator("permissions")
    @classmethod
    def clean_permissions(cls, value: List[str]) -> List[str]:
        return _clean_permission_list(value)


class RolePermissionBulkSaveRequest(BaseModel):
    """Save several roles at once. Roles that are omitted are left unchanged."""

    grants: Dict[AssignableRole, List[str]]

    @field_validator("grants")
    @classmethod
    def clean_grants(cls, value: Dict[str, List[str]]) -> Dict[str, List[str]]:
        return {role: _clean_permission_list(perms) for role, perms in value.items()}


class RolePermissionToggleRequest(BaseModel):
    role: AssignableRole
    permission: str = Field(..., min_length=1, max_length=200)
    granted: bool


class MyPermissionsResponse(BaseModel):
    role: str
    permissions: List[str]
    all_permissions: bool = False


class RolePermissionResetResponse(BaseModel):
    message: str
    role: Optional[str] = None
    grants: Dict[str, List[str]]
