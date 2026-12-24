"""Runtime permission checks backed by the role_permissions table."""

import threading
import time
from typing import Callable, Dict, FrozenSet, Optional, Tuple

from fastapi import Depends, HTTPException, status

from app.core.role_permissions import ASSIGNABLE_ROLES, KNOWN_PERMISSIONS
from app.core.security import CurrentUser, get_current_user, get_optional_current_user
from app.core.supabase import get_supabase_admin

# Short so edits on the admin screen reach other workers on the next page load.
_CACHE_TTL_SECONDS = 15.0

_lock = threading.Lock()
_cache: Optional[Tuple[float, Dict[str, FrozenSet[str]]]] = None


def _fetch_all_grants() -> Dict[str, FrozenSet[str]]:
    admin = get_supabase_admin()
    try:
        rows = admin.table("role_permissions").select("role, permission").execute().data or []
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Could not load role permissions: {exc}",
        )
    grouped: Dict[str, set] = {role: set() for role in ASSIGNABLE_ROLES}
    for row in rows:
        role = row.get("role")
        permission = row.get("permission")
        if role in grouped and permission:
            grouped[role].add(permission)
    return {role: frozenset(perms) for role, perms in grouped.items()}


def all_role_grants() -> Dict[str, FrozenSet[str]]:
    global _cache
    now = time.monotonic()
    with _lock:
        if _cache is not None and now - _cache[0] < _CACHE_TTL_SECONDS:
            return _cache[1]
    grants = _fetch_all_grants()
    with _lock:
        _cache = (time.monotonic(), grants)
    return grants


def invalidate_role_grants() -> None:
    global _cache
    with _lock:
        _cache = None


def role_permissions(role: str) -> FrozenSet[str]:
    if role == "admin":
        return frozenset(KNOWN_PERMISSIONS)
    return all_role_grants().get(role, frozenset())


def has_permission(role: str, *permissions: str) -> bool:
    """True when the role holds at least one of the given permissions."""
    if role == "admin":
        return True
    granted = role_permissions(role)
    return any(permission in granted for permission in permissions)


def can_bypass_review(user: CurrentUser) -> bool:
    return has_permission(user.role, "changes.bypass_review")


def _forbidden(permissions: Tuple[str, ...]) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "PERMISSION_DENIED",
            "message": "Your role does not have permission for this action.",
            "required_any_of": list(permissions),
        },
    )


def require_permission(*permissions: str) -> Callable[..., CurrentUser]:
    """Signed-in caller must hold at least one of the permissions. Admins always pass."""

    def _checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not has_permission(user.role, *permissions):
            raise _forbidden(permissions)
        return user

    return _checker


def require_write_permission(*permissions: str) -> Callable[..., CurrentUser]:
    """
    For endpoints that write immediately and have no change-request path.
    Non-admins need one of the permissions and changes.bypass_review, so edits
    on reviewable tables never skip admin approval.
    """

    def _checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not has_permission(user.role, *permissions):
            raise _forbidden(permissions)
        if user.role != "admin" and not can_bypass_review(user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "REVIEW_REQUIRED",
                    "message": (
                        "Edits on this screen apply immediately, so your role also "
                        "needs the Bypass review permission."
                    ),
                    "required_any_of": list(permissions),
                    "also_required": ["changes.bypass_review"],
                },
            )
        return user

    return _checker


def require_permission_or_guest(*permissions: str) -> Callable[..., Optional[CurrentUser]]:
    """Like require_permission, but signed-out callers are checked against the guest role."""

    def _checker(
        user: Optional[CurrentUser] = Depends(get_optional_current_user),
    ) -> Optional[CurrentUser]:
        role = user.role if user else "guest"
        if not has_permission(role, *permissions):
            raise _forbidden(permissions)
        return user

    return _checker
