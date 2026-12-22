from typing import Any, Callable, Dict, Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.core.config import get_settings
from app.core.supabase import get_supabase_admin

bearer_scheme = HTTPBearer(auto_error=False)

SESSION_REPLACED_CODE = "SESSION_REPLACED"
SESSION_REPLACED_MESSAGE = (
    "You were logged out because this account was signed in on another device."
)

_jwks_client: Optional[PyJWKClient] = None


def _get_jwks_client() -> PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        settings = get_settings()
        jwks_url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
        _jwks_client = PyJWKClient(jwks_url)
    return _jwks_client


def verify_supabase_jwt(token: str) -> Dict[str, Any]:
    """Verify a Supabase access token (supports both legacy HS256 secret and asymmetric JWKS)."""
    settings = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg", "HS256")
        if alg.startswith("HS") and settings.SUPABASE_JWT_SECRET:
            payload = jwt.decode(
                token,
                settings.SUPABASE_JWT_SECRET,
                algorithms=[alg],
                audience="authenticated",
            )
        else:
            signing_key = _get_jwks_client().get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                audience="authenticated",
            )
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired. Please refresh your session.",
        )
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid authentication token: {exc}",
        )


def session_replaced_exception() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={
            "code": SESSION_REPLACED_CODE,
            "message": SESSION_REPLACED_MESSAGE,
        },
        headers={"X-Auth-Error": SESSION_REPLACED_CODE},
    )


def enforce_active_session(claims: Dict[str, Any], profile: Dict[str, Any]) -> None:
    """Reject tokens that are not the user's current single-device session.

    If active_session_id is still NULL (user has not logged in since this
    feature was deployed), existing tokens continue to work until the next
    login or refresh binds a session.
    """
    active_session_id = profile.get("active_session_id")
    if not active_session_id:
        return
    token_session_id = claims.get("session_id")
    if not token_session_id or str(token_session_id) != str(active_session_id):
        raise session_replaced_exception()


class CurrentUser:
    def __init__(
        self,
        user_id: str,
        access_token: str,
        claims: Dict[str, Any],
        profile: Dict[str, Any],
    ) -> None:
        self.id = user_id
        self.access_token = access_token
        self.claims = claims
        self.profile = profile
        self.role: str = profile.get("role", "consumer")
        self.email: Optional[str] = profile.get("email") or claims.get("email")
        self.phone: Optional[str] = claims.get("phone") or profile.get("mobile")
        self.provider: str = (claims.get("app_metadata") or {}).get("provider", "email")


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> CurrentUser:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer token.",
        )

    token = credentials.credentials
    claims = verify_supabase_jwt(token)
    user_id = claims.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject (user id).",
        )

    admin = get_supabase_admin()
    res = admin.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    profile = res.data or {"id": user_id, "role": "consumer"}
    enforce_active_session(claims, profile)
    return CurrentUser(user_id=user_id, access_token=token, claims=claims, profile=profile)


def get_optional_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> Optional[CurrentUser]:
    """Attach the caller when a Bearer token is sent; allow anonymous access when it is not."""
    if not credentials or not credentials.credentials:
        return None
    return get_current_user(credentials)


def require_role(*allowed_roles: str) -> Callable[[CurrentUser], CurrentUser]:
    """Dependency factory to restrict an endpoint to specific profile roles."""

    def _checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient role. Required one of: {', '.join(allowed_roles)}",
            )
        return user

    return _checker
