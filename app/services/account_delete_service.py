from typing import Any, Dict, Optional

from fastapi import HTTPException, status
from supabase_auth.errors import AuthApiError

from app.core.supabase import get_supabase_admin
from app.schemas.auth import MessageResponse
from app.services.contact_messages_service import CONTACT_ATTACHMENTS_BUCKET


def _blank_to_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _display_name(profile: Dict[str, Any]) -> str:
    parts = [
        str(profile.get("first_name") or "").strip(),
        str(profile.get("last_name") or "").strip(),
    ]
    name = " ".join(part for part in parts if part)
    return name or str(profile.get("email") or profile.get("mobile") or "User")


def _get_profile(user_id: str) -> Dict[str, Any]:
    admin = get_supabase_admin()
    res = admin.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    if res is None or not res.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return res.data


def _pick_reassign_admin(exclude_user_id: str) -> Dict[str, Any]:
    admin = get_supabase_admin()
    rows = (
        admin.table("profiles")
        .select("id, first_name, last_name, email, created_at")
        .eq("role", "admin")
        .order("created_at")
        .execute()
        .data
        or []
    )
    for row in rows:
        if str(row["id"]) != exclude_user_id:
            return row
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Cannot delete this account because no admin is available to keep the content.",
    )


def _reassign_eq(table: str, column: str, user_id: str, updates: Dict[str, Any]) -> None:
    admin = get_supabase_admin()
    admin.table(table).update(updates).eq(column, user_id).execute()


def _reassign_content(user_id: str, admin_profile: Dict[str, Any]) -> None:
    admin_id = str(admin_profile["id"])
    admin_name = _display_name(admin_profile)

    _reassign_eq(
        "circulars",
        "uploaded_by",
        user_id,
        {"uploaded_by": admin_id, "uploader_name": admin_name},
    )
    _reassign_eq("labs", "uploaded_by", user_id, {"uploaded_by": admin_id})
    _reassign_eq(
        "tests",
        "uploaded_by",
        user_id,
        {"uploaded_by": admin_id, "uploader_name": admin_name},
    )
    _reassign_eq(
        "acceptance_criteria",
        "uploaded_by",
        user_id,
        {"uploaded_by": admin_id, "uploader_name": admin_name},
    )
    _reassign_eq(
        "chapters",
        "added_by",
        user_id,
        {"added_by": admin_id, "added_by_name": admin_name},
    )
    _reassign_eq(
        "chapter_items",
        "added_by",
        user_id,
        {"added_by": admin_id, "added_by_name": admin_name},
    )
    _reassign_eq("plans", "created_by", user_id, {"created_by": admin_id})
    _reassign_eq(
        "change_requests",
        "requested_by",
        user_id,
        {"requested_by": admin_id, "requested_by_name": admin_name},
    )
    _reassign_eq("change_requests", "reviewed_by", user_id, {"reviewed_by": admin_id})
    _reassign_eq("change_requests", "undone_by", user_id, {"undone_by": admin_id})


def _snapshot_payments(user_id: str, profile: Dict[str, Any]) -> None:
    admin = get_supabase_admin()
    payload = {
        "buyer_name": _display_name(profile),
        "buyer_email": _blank_to_none(profile.get("email")),
        "buyer_mobile": _blank_to_none(profile.get("mobile")),
    }
    admin.table("payments").update(payload).eq("user_id", user_id).execute()


def _delete_contact_messages(user_id: str) -> None:
    admin = get_supabase_admin()
    rows = (
        admin.table("contact_messages")
        .select("id, screenshot_path")
        .eq("submitted_by", user_id)
        .execute()
        .data
        or []
    )
    paths = [row["screenshot_path"] for row in rows if row.get("screenshot_path")]
    admin.table("contact_messages").delete().eq("submitted_by", user_id).execute()
    if paths:
        try:
            admin.storage.from_(CONTACT_ATTACHMENTS_BUCKET).remove(paths)
        except Exception:
            pass


def _delete_personal_rows(user_id: str) -> None:
    admin = get_supabase_admin()
    admin.table("quiz_attempts").delete().eq("user_id", user_id).execute()
    admin.table("user_entitlements").delete().eq("user_id", user_id).execute()
    admin.table("login_events").delete().eq("user_id", user_id).execute()
    admin.table("page_views").delete().eq("user_id", user_id).execute()
    admin.table("feedback_requests").delete().eq("submitted_by", user_id).execute()
    _delete_contact_messages(user_id)


def _raise_auth_error(exc: Exception) -> None:
    message = getattr(exc, "message", None) or str(exc)
    if isinstance(exc, AuthApiError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=message)


def purge_user_account(user_id: str) -> None:
    """Reassign important content, keep payments, delete personal data, then remove auth user."""
    profile = _get_profile(user_id)
    admin_profile = _pick_reassign_admin(exclude_user_id=user_id)
    try:
        _reassign_content(user_id, admin_profile)
        _snapshot_payments(user_id, profile)
        _delete_personal_rows(user_id)
        get_supabase_admin().auth.admin.delete_user(user_id)
    except HTTPException:
        raise
    except Exception as exc:
        _raise_auth_error(exc)


class AccountDeleteService:
    @staticmethod
    def delete_own_account(user_id: str, role: str) -> MessageResponse:
        if role == "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin accounts cannot be deleted.",
            )
        purge_user_account(user_id)
        return MessageResponse(message="Account deleted.")
