from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from supabase_auth.errors import AuthApiError

from app.core.supabase import get_supabase_admin
from app.services.billing_service import ensure_default_plan_entitlement
from app.schemas.users import (
    AdminUserCreateRequest,
    AdminUserDeleteResponse,
    AdminUserPasswordResponse,
    AdminUserResponse,
    AdminUserUpdateRequest,
)


def _parse_dt(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _blank_to_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _login_method(auth_user: Any) -> str:
    if auth_user is None:
        return "unknown"
    identities = getattr(auth_user, "identities", None) or []
    if identities:
        first = identities[0]
        provider = getattr(first, "provider", None) or (
            first.get("provider") if isinstance(first, dict) else None
        )
        if provider:
            return str(provider)
    app_meta = getattr(auth_user, "app_metadata", None) or {}
    if isinstance(app_meta, dict) and app_meta.get("provider"):
        return str(app_meta["provider"])
    if getattr(auth_user, "phone", None) and not getattr(auth_user, "email", None):
        return "phone"
    return "email"


def _to_response(profile: Dict[str, Any], auth_user: Any = None) -> AdminUserResponse:
    created = _parse_dt(profile.get("created_at"))
    if created is None:
        created = datetime.now(timezone.utc)
    email = _blank_to_none(profile.get("email"))
    if email is None and auth_user is not None:
        email = _blank_to_none(getattr(auth_user, "email", None))
    mobile = _blank_to_none(profile.get("mobile"))
    if mobile is None and auth_user is not None:
        mobile = _blank_to_none(getattr(auth_user, "phone", None))
    confirmed = False
    last_sign_in = None
    if auth_user is not None:
        confirmed = _parse_dt(getattr(auth_user, "email_confirmed_at", None)) is not None
        last_sign_in = _parse_dt(getattr(auth_user, "last_sign_in_at", None))
    return AdminUserResponse(
        id=str(profile["id"]),
        first_name=_blank_to_none(profile.get("first_name")),
        last_name=_blank_to_none(profile.get("last_name")),
        email=email,
        mobile=mobile,
        role=profile.get("role") or "consumer",
        avatar_path=_blank_to_none(profile.get("avatar_path")),
        created_at=created,
        login_method=_login_method(auth_user),
        last_sign_in_at=last_sign_in,
        email_confirmed=confirmed,
    )


def _raise_auth_error(exc: Exception) -> None:
    message = getattr(exc, "message", None) or str(exc)
    lowered = message.lower()
    if isinstance(exc, AuthApiError) and (
        exc.status == 422 or "already" in lowered or "exists" in lowered or "registered" in lowered
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=message,
        )
    if "already" in lowered or "duplicate" in lowered or "unique" in lowered:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)


def _list_auth_users() -> Dict[str, Any]:
    admin = get_supabase_admin()
    found: Dict[str, Any] = {}
    page = 1
    per_page = 200
    while True:
        batch = admin.auth.admin.list_users(page=page, per_page=per_page)
        if not batch:
            break
        for user in batch:
            found[str(user.id)] = user
        if len(batch) < per_page:
            break
        page += 1
    return found


def _get_auth_user(user_id: str) -> Any:
    admin = get_supabase_admin()
    try:
        res = admin.auth.admin.get_user_by_id(user_id)
    except Exception as exc:
        message = (getattr(exc, "message", None) or str(exc)).lower()
        if "not found" in message or getattr(exc, "status", None) == 404:
            return None
        _raise_auth_error(exc)
    return getattr(res, "user", None)


def _get_profile(user_id: str) -> Dict[str, Any]:
    admin = get_supabase_admin()
    try:
        res = admin.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if res is None or not res.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return res.data


def _admin_count() -> int:
    admin = get_supabase_admin()
    rows = admin.table("profiles").select("id").eq("role", "admin").execute().data or []
    return len(rows)


def _guard_last_admin(profile: Dict[str, Any], next_role: Optional[str], deleting: bool) -> None:
    if profile.get("role") != "admin":
        return
    if not deleting and next_role in (None, "admin"):
        return
    if _admin_count() <= 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot remove the last admin.",
        )


class UsersService:
    @staticmethod
    def list_all(
        role: Optional[str] = None,
        search: Optional[str] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[AdminUserResponse]:
        admin = get_supabase_admin()
        query = admin.table("profiles").select("*").order("created_at", desc=True)
        if role:
            query = query.eq("role", role)
        if search:
            safe = search.replace(",", " ").replace("(", " ").replace(")", " ").replace("%", "").strip()
            if safe:
                query = query.or_(
                    "first_name.ilike.%"
                    + safe
                    + "%,last_name.ilike.%"
                    + safe
                    + "%,email.ilike.%"
                    + safe
                    + "%,mobile.ilike.%"
                    + safe
                    + "%"
                )
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        auth_users = _list_auth_users()
        return [_to_response(row, auth_users.get(str(row["id"]))) for row in rows]

    @staticmethod
    def get_by_id(user_id: str) -> AdminUserResponse:
        profile = _get_profile(user_id)
        return _to_response(profile, _get_auth_user(user_id))

    @staticmethod
    def create(body: AdminUserCreateRequest) -> AdminUserResponse:
        metadata = {
            key: value
            for key, value in {
                "first_name": body.first_name,
                "last_name": body.last_name,
                "mobile": body.mobile,
            }.items()
            if value is not None
        }
        admin = get_supabase_admin()
        try:
            res = admin.auth.admin.create_user(
                {
                    "email": body.email,
                    "password": body.password,
                    "email_confirm": True,
                    "user_metadata": metadata,
                }
            )
        except Exception as exc:
            _raise_auth_error(exc)
        auth_user = getattr(res, "user", None)
        if auth_user is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="User was not created.",
            )
        user_id = str(auth_user.id)
        profile_updates = {
            "first_name": body.first_name,
            "last_name": body.last_name,
            "email": body.email,
            "mobile": body.mobile,
            "avatar_path": body.avatar_path,
            "role": body.role,
        }
        profile_updates = {key: value for key, value in profile_updates.items() if value is not None}
        try:
            existing = (
                admin.table("profiles").select("id").eq("id", user_id).maybe_single().execute()
            )
            if existing is None or not existing.data:
                profile_updates["id"] = user_id
                admin.table("profiles").insert(profile_updates).execute()
            elif profile_updates:
                admin.table("profiles").update(profile_updates).eq("id", user_id).execute()
            ensure_default_plan_entitlement(user_id)
        except Exception as exc:
            try:
                admin.auth.admin.delete_user(user_id)
            except Exception:
                pass
            _raise_auth_error(exc)
        return UsersService.get_by_id(user_id)

    @staticmethod
    def update(
        user_id: str,
        body: AdminUserUpdateRequest,
        actor_id: str,
    ) -> AdminUserResponse:
        profile = _get_profile(user_id)
        updates = body.model_dump(exclude_unset=True)
        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field to update.",
            )
        next_role = updates.get("role")
        if user_id == actor_id and next_role is not None and next_role != "admin":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You cannot remove your own admin role.",
            )
        _guard_last_admin(profile, next_role, deleting=False)

        auth_user = _get_auth_user(user_id)
        auth_payload: Dict[str, Any] = {}
        current_email = (_blank_to_none(profile.get("email")) or "").lower()
        if "email" in updates and updates["email"] and updates["email"] != current_email:
            auth_payload["email"] = updates["email"]
            auth_payload["email_confirm"] = True

        metadata_keys = ("first_name", "last_name", "mobile")
        if any(key in updates for key in metadata_keys):
            metadata = dict(getattr(auth_user, "user_metadata", None) or {})
            for key in metadata_keys:
                if key in updates:
                    metadata[key] = updates[key]
            auth_payload["user_metadata"] = metadata

        if "mobile" in updates and updates["mobile"] and _login_method(auth_user) == "phone":
            auth_payload["phone"] = updates["mobile"]
            auth_payload["phone_confirm"] = True

        admin = get_supabase_admin()
        if auth_payload:
            try:
                admin.auth.admin.update_user_by_id(user_id, auth_payload)
            except Exception as exc:
                _raise_auth_error(exc)

        try:
            res = admin.table("profiles").update(updates).eq("id", user_id).execute()
        except Exception as exc:
            detail = str(exc)
            if "profiles_role_check" in detail.lower() or "role" in detail.lower() and "check" in detail.lower():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Role must be admin, maintainer, consumer, or viewer.",
                )
            _raise_auth_error(exc)
        if not res.data:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        return UsersService.get_by_id(user_id)

    @staticmethod
    def update_password(user_id: str, password: str) -> AdminUserPasswordResponse:
        _get_profile(user_id)
        admin = get_supabase_admin()
        try:
            admin.auth.admin.update_user_by_id(user_id, {"password": password})
        except Exception as exc:
            _raise_auth_error(exc)
        return AdminUserPasswordResponse(message="Password updated.", id=user_id)

    @staticmethod
    def delete(user_id: str, actor_id: str) -> AdminUserDeleteResponse:
        if user_id == actor_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="You cannot delete your own account.",
            )
        profile = _get_profile(user_id)
        _guard_last_admin(profile, next_role=None, deleting=True)
        admin = get_supabase_admin()
        try:
            admin.auth.admin.delete_user(user_id)
        except Exception as exc:
            _raise_auth_error(exc)
        return AdminUserDeleteResponse(message="User deleted.", id=user_id)
