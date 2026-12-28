import logging
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import psycopg
from fastapi import HTTPException, status
from supabase_auth.errors import AuthError

from app.core.config import get_settings
from app.core.security import verify_supabase_jwt
from app.core.supabase import get_supabase_admin, get_supabase_anon
from app.schemas.auth import MessageResponse, ResetPasswordRequest

logger = logging.getLogger(__name__)

RECOVERY_METHODS = {"recovery", "otp", "magiclink"}
RECOVERY_MAX_AGE_SECONDS = 60 * 60
_locks = [threading.Lock() for _ in range(64)]


def _origin(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        parsed = urlsplit(url.strip())
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            return None
        _ = parsed.port
        return f"{parsed.scheme}://{parsed.netloc}".lower()
    except ValueError:
        return None


def password_reset_redirect(requested: Optional[str] = None) -> str:
    """Always land on /reset-password, preserving only trusted frontend origins."""
    settings = get_settings()
    base = settings.FRONTEND_URL.rstrip("/")
    if "FRONTEND_URL" not in settings.model_fields_set and (
        os.environ.get("RENDER") or settings.APP_ENV.lower() in ("production", "prod")
    ):
        base = "https://infralyze.in"

    requested_origin = _origin(requested)
    if requested_origin:
        allowed = {_origin(origin) for origin in settings.cors_origins_list}
        allowed.add(_origin(base))
        if requested_origin in allowed:
            return f"{requested_origin}/reset-password"
    return f"{base}/reset-password"


def _invalid_link() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "code": "INVALID_RESET_TOKEN",
            "message": "This password reset link is invalid, expired, or already used. Request a new link.",
        },
    )


@contextmanager
def _reset_lock(user_id: str) -> Iterator[Any]:
    settings = get_settings()
    with _locks[hash(user_id) % len(_locks)]:
        if not settings.DATABASE_URL:
            yield None
            return
        with psycopg.connect(settings.DATABASE_URL, connect_timeout=10) as conn:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"password-reset:{user_id}",),
            )
            yield conn


def _timestamp(value: Any) -> float:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    if isinstance(value, str):
        return _timestamp(datetime.fromisoformat(value.replace("Z", "+00:00")))
    return float(value)


def reset_password(body: ResetPasswordRequest) -> MessageResponse:
    from app.services.auth_service import _extract_user_provider

    token = body.access_token
    try:
        claims = verify_supabase_jwt(token)
        user_id = str(UUID(str(claims.get("sub"))))
        session_id = str(UUID(str(claims.get("session_id"))))
    except (HTTPException, ValueError, TypeError):
        raise _invalid_link()

    amr = claims.get("amr") or []
    if not isinstance(amr, list):
        raise _invalid_link()
    methods = {entry.get("method") for entry in amr if isinstance(entry, dict)}
    if not methods or not methods.issubset(RECOVERY_METHODS):
        raise _invalid_link()
    try:
        authenticated_at = max(
            _timestamp(entry["timestamp"])
            for entry in amr
            if isinstance(entry, dict) and entry.get("method") in RECOVERY_METHODS
        )
    except (KeyError, ValueError, TypeError):
        raise _invalid_link()

    now = time.time()
    if now - authenticated_at > RECOVERY_MAX_AGE_SECONDS:
        raise _invalid_link()

    admin = get_supabase_admin()
    password_changed = False
    try:
        with _reset_lock(user_id) as conn:
            if conn is not None:
                session = conn.execute(
                    """
                    SELECT created_at, not_after
                    FROM auth.sessions
                    WHERE id = %s AND user_id = %s
                    """,
                    (session_id, user_id),
                ).fetchone()
                if not session:
                    raise _invalid_link()
                created_at = _timestamp(session[0])
                if now - created_at > RECOVERY_MAX_AGE_SECONDS:
                    raise _invalid_link()
                if session[1] is not None and _timestamp(session[1]) <= now:
                    raise _invalid_link()
                db_methods = {
                    row[0]
                    for row in conn.execute(
                        "SELECT authentication_method FROM auth.mfa_amr_claims WHERE session_id = %s",
                        (session_id,),
                    ).fetchall()
                }
                if not db_methods or not db_methods.issubset(RECOVERY_METHODS):
                    raise _invalid_link()

            try:
                verified = get_supabase_anon().auth.get_user(token)
            except AuthError:
                raise _invalid_link()
            user = getattr(verified, "user", None)
            if not user or str(user.id) != user_id:
                raise _invalid_link()

            provider = _extract_user_provider(user)
            if provider != "email":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"This account uses '{provider}' login. Please sign in with {provider}.",
                )

            banned_until = getattr(user, "banned_until", None)
            if banned_until and _timestamp(banned_until) > now:
                raise _invalid_link()

            factors = getattr(user, "factors", None) or []
            if claims.get("aal") != "aal2" and any(
                getattr(factor, "status", None) == "verified" for factor in factors
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This account requires multi-factor authentication. Contact support to reset the password.",
                )

            metadata = getattr(user, "app_metadata", None) or {}
            if metadata.get("password_reset_session_id") == session_id:
                raise _invalid_link()
            previous_reset = metadata.get("password_reset_at")
            if previous_reset is not None and authenticated_at < float(previous_reset):
                raise _invalid_link()

            profile_res = (
                admin.table("profiles")
                .select("active_session_id")
                .eq("id", user_id)
                .limit(1)
                .execute()
            )
            profile = (profile_res.data or [{}])[0]
            if str(profile.get("active_session_id") or "") == session_id:
                raise _invalid_link()

            try:
                admin.auth.admin.update_user_by_id(
                    user_id,
                    {
                        "password": body.new_password,
                        "app_metadata": {
                            "password_reset_session_id": session_id,
                            "password_reset_at": int(time.time()),
                        },
                    },
                )
            except AuthError as exc:
                code = getattr(exc, "status", None)
                if code and 400 <= int(code) < 500:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=str(exc),
                    )
                raise
            password_changed = True

            # A non-null value that matches no session rejects all old access tokens.
            # The next successful login replaces it with the new session.
            invalidated = str(uuid4())
            if conn is not None:
                conn.execute("DELETE FROM auth.refresh_tokens WHERE user_id = %s", (user_id,))
                conn.execute("DELETE FROM auth.sessions WHERE user_id = %s", (user_id,))
                conn.execute(
                    "UPDATE public.profiles SET active_session_id = %s WHERE id = %s",
                    (invalidated, user_id),
                )
            else:
                admin.table("profiles").update({"active_session_id": invalidated}).eq(
                    "id", user_id
                ).execute()
                admin.auth.admin.sign_out(token, "global")
    except HTTPException:
        raise
    except Exception:
        logger.exception("Password reset failed")
        if password_changed:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Your password was changed, but signing out existing sessions failed. Try logging in with your new password.",
            )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to reset the password right now. Please try again.",
        )

    return MessageResponse(message="Password reset successfully. Log in with your new password.")
