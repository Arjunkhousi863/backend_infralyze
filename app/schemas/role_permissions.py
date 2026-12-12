from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.role_permissions import ASSIGNABLE_ROLES

AssignableRole = Literal["guest", "maintainer", "consumer", "viewer"]


class PermissionCatalogItem(BaseModel):
    permission: str
    group: str


class RolePermissionMatrixResponse(BaseModel):
    roles: List[str] = Field(default_factory=lambda: list(ASSIGNABLE_ROLES))
    permissions: List[PermissionCatalogItem]
    grants: Dict[str, List[str]]


class RolePermissionSaveRequest(BaseModel):
    role: AssignableRole
    permissions: List[str] = Field(default_factory=list, max_length=200)

    @field_validator("permissions")
    @classmethod
    def clean_permissions(cls, value: List[str]) -> List[str]:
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


class MyPermissionsResponse(BaseModel):
    role: str
    permissions: List[str]
    all_permissions: bool = False


class RolePermissionResetResponse(BaseModel):
    message: str
    role: Optional[str] = None
    grants: Dict[str, List[str]]
