from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from app.core.config import get_settings
from app.core.security import session_replaced_exception, verify_supabase_jwt
from app.core.supabase import (
    get_supabase_admin,
    get_supabase_anon,
    get_supabase_anon_implicit,
    get_supabase_user_client,
)
from app.schemas.auth import (
    AuthTokenResponse,
    EmailLoginRequest,
    EmailRegisterRequest,
    ForgotPasswordRequest,
    GoogleCallbackRequest,
    GoogleIdTokenLoginRequest,
    GoogleOAuthUrlResponse,
    LastLoginInfo,
    LoginEventItem,
    LoginHistoryResponse,
    MessageResponse,
    PhoneOtpSendRequest,
    PhoneOtpVerifyRequest,
    RefreshTokenRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.services.billing_service import ensure_default_plan_entitlement
from app.services.whatsapp_service import WhatsAppService


def _normalize_provider(raw: Optional[str]) -> str:
    if not raw:
        return "email"
    p = raw.lower()
    if p in ("email", "password"):
        return "email"
    if p == "google":
        return "google"
    if p in ("phone", "phone_otp", "sms", "whatsapp"):
        return "phone"
    return p


def _login_event_method(provider: str) -> str:
    """Maps auth provider to public.login_events.method values (default in DB is 'password')."""
    if provider == "email":
        return "password"
    if provider == "google":
        return "google"
    if provider == "phone":
        return "phone_otp"
    return provider


def _extract_user_provider(auth_user: Any) -> str:
    """Determines the registered login method for an auth.users record."""
    identities = getattr(auth_user, "identities", None) or []
    if identities:
        first_id = identities[0]
        prov = getattr(first_id, "provider", None) or (
            first_id.get("provider") if isinstance(first_id, dict) else None
        )
        if prov:
            return _normalize_provider(prov)
    app_meta = getattr(auth_user, "app_metadata", None) or {}
    if isinstance(app_meta, dict) and app_meta.get("provider"):
        return _normalize_provider(app_meta["provider"])
    if getattr(auth_user, "phone", None) and not getattr(auth_user, "email", None):
        return "phone"
    return "email"


def _list_all_auth_users() -> List[Any]:
    admin = get_supabase_admin()
    users: List[Any] = []
    page = 1
    per_page = 200
    while True:
        batch = admin.auth.admin.list_users(page=page, per_page=per_page)
        if not batch:
            break
        users.extend(batch)
        if len(batch) < per_page:
            break
        page += 1
    return users


def _find_auth_user_by_email(email: str) -> Optional[Any]:
    target = email.strip().lower()
    for u in _list_all_auth_users():
        if (getattr(u, "email", None) or "").strip().lower() == target:
            return u
    return None


def _find_auth_user_by_phone(phone_e164: str) -> Optional[Any]:
    target_digits = phone_e164.lstrip("+").strip()
    for u in _list_all_auth_users():
        u_phone = (getattr(u, "phone", None) or "").lstrip("+").strip()
        if u_phone and u_phone == target_digits:
            return u
    return None


def _sync_profile_from_auth_user(auth_user: Any) -> Dict[str, Any]:
    """
    Ensures public.profiles has the user row (normally created by on_auth_user_created trigger
    handle_new_user()) and backfills Google/Phone metadata if fields are still NULL.
    Never modifies role or existing non-null profile fields.
    """
    admin = get_supabase_admin()
    user_id = str(auth_user.id)
    res = admin.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    profile = res.data

    meta = getattr(auth_user, "user_metadata", None) or {}
    first_name = meta.get("first_name") or meta.get("given_name")
    last_name = meta.get("last_name") or meta.get("family_name")
    if not first_name and (meta.get("full_name") or meta.get("name")):
        parts = str(meta.get("full_name") or meta.get("name")).strip().split(" ", 1)
        first_name = parts[0]
        if len(parts) > 1 and not last_name:
            last_name = parts[1]

    phone_val = meta.get("mobile") or getattr(auth_user, "phone", None)
    if phone_val and not str(phone_val).startswith("+"):
        phone_val = f"+{phone_val}"

    email_val = getattr(auth_user, "email", None)
    avatar_val = meta.get("avatar_url") or meta.get("picture")

    if not profile:
        # Fallback only if trigger didn't run; uses exact same auth.users.id UUID
        insert_data = {
            "id": user_id,
            "first_name": first_name,
            "last_name": last_name,
            "email": email_val,
            "mobile": phone_val,
            "avatar_path": avatar_val,
        }
        ins = admin.table("profiles").insert(insert_data).execute()
        profile = ins.data[0] if ins.data else insert_data
        ensure_default_plan_entitlement(user_id)
        return profile

    updates: Dict[str, Any] = {}
    if not profile.get("first_name") and first_name:
        updates["first_name"] = first_name
    if not profile.get("last_name") and last_name:
        updates["last_name"] = last_name
    if not profile.get("email") and email_val:
        updates["email"] = email_val
    if not profile.get("mobile") and phone_val:
        updates["mobile"] = phone_val
    if not profile.get("avatar_path") and avatar_val:
        updates["avatar_path"] = avatar_val

    if updates:
        upd = admin.table("profiles").update(updates).eq("id", user_id).execute()
        if upd.data:
            profile = upd.data[0]

    ensure_default_plan_entitlement(user_id)
    return profile


def _record_login_event(user_id: str, method: str, user_agent: Optional[str]) -> Optional[Dict[str, Any]]:
    admin = get_supabase_admin()
    payload = {
        "user_id": user_id,
        "method": method,
        "user_agent": (user_agent or "")[:500] or None,
    }
    res = admin.table("login_events").insert(payload).execute()
    return res.data[0] if res.data else None


def _get_last_login_info(user_id: str, auth_user: Optional[Any] = None) -> LastLoginInfo:
    admin = get_supabase_admin()
    if auth_user is None:
        try:
            auth_resp = admin.auth.admin.get_user_by_id(user_id)
            auth_user = getattr(auth_resp, "user", None)
        except Exception:
            auth_user = None

    last_sign_in_at = getattr(auth_user, "last_sign_in_at", None) if auth_user else None

    ev_res = (
        admin.table("login_events")
        .select("*")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    latest_event = ev_res.data[0] if ev_res.data else None

    return LastLoginInfo(
        last_sign_in_at=last_sign_in_at,
        last_event_at=latest_event.get("created_at") if latest_event else None,
        method=latest_event.get("method") if latest_event else None,
        user_agent=latest_event.get("user_agent") if latest_event else None,
    )


def _build_user_profile_response(auth_user: Any, profile: Dict[str, Any]) -> UserProfileResponse:
    user_id = str(auth_user.id)
    login_method = _extract_user_provider(auth_user)
    last_login = _get_last_login_info(user_id, auth_user=auth_user)
    return UserProfileResponse(
        id=user_id,
        first_name=profile.get("first_name"),
        last_name=profile.get("last_name"),
        email=profile.get("email") or getattr(auth_user, "email", None),
        mobile=profile.get("mobile") or getattr(auth_user, "phone", None),
        role=profile.get("role", "consumer"),
        avatar_path=profile.get("avatar_path"),
        created_at=profile.get("created_at"),
        login_method=login_method,
        last_login=last_login,
    )


def _session_id_from_access_token(access_token: Optional[str]) -> Optional[str]:
    if not access_token:
        return None
    try:
        claims = verify_supabase_jwt(access_token)
    except HTTPException:
        return None
    session_id = claims.get("session_id")
    return str(session_id) if session_id else None


def _set_active_session(user_id: str, session_id: Optional[str]) -> None:
    admin = get_supabase_admin()
    admin.table("profiles").update({"active_session_id": session_id}).eq("id", user_id).execute()


def _revoke_other_sessions(access_token: str) -> None:
    """Invalidate refresh tokens for every session except the current one."""
    admin = get_supabase_admin()
    try:
        admin.auth.admin.sign_out(access_token, "others")
    except Exception:
        # Request-time session_id checks still kick the previous device.
        pass


def _activate_new_device_session(user_id: str, access_token: Optional[str]) -> None:
    session_id = _session_id_from_access_token(access_token)
    if session_id:
        _set_active_session(user_id, session_id)
    if access_token:
        _revoke_other_sessions(access_token)


def _assert_refresh_keeps_active_session(user_id: str, access_token: Optional[str]) -> None:
    session_id = _session_id_from_access_token(access_token)
    admin = get_supabase_admin()
    res = (
        admin.table("profiles")
        .select("active_session_id")
        .eq("id", user_id)
        .maybe_single()
        .execute()
    )
    active_session_id = (res.data or {}).get("active_session_id")
    if active_session_id and (not session_id or str(active_session_id) != str(session_id)):
        raise session_replaced_exception()
    if not active_session_id and session_id:
        _set_active_session(user_id, session_id)


def _build_auth_token_response(
    auth_user: Any,
    session: Any,
    method: str,
    user_agent: Optional[str],
    record_event: bool = True,
    new_login: bool = True,
) -> AuthTokenResponse:
    profile = _sync_profile_from_auth_user(auth_user)
    access_token = getattr(session, "access_token", None) if session else None
    if session is not None:
        if new_login:
            _activate_new_device_session(str(auth_user.id), access_token)
        else:
            _assert_refresh_keeps_active_session(str(auth_user.id), access_token)
    if record_event and session is not None:
        _record_login_event(str(auth_user.id), method=method, user_agent=user_agent)

    user_resp = _build_user_profile_response(auth_user, profile)
    return AuthTokenResponse(
        access_token=getattr(session, "access_token", None) if session else None,
        refresh_token=getattr(session, "refresh_token", None) if session else None,
        token_type="bearer",
        expires_in=getattr(session, "expires_in", None) if session else None,
        expires_at=getattr(session, "expires_at", None) if session else None,
        user=user_resp,
        email_confirmation_required=(session is None),
    )


class AuthService:
    # ---------- 1. Email + Password ----------

    @staticmethod
    def register_email(body: EmailRegisterRequest, user_agent: Optional[str]) -> AuthTokenResponse:
        existing = _find_auth_user_by_email(body.email)
        if existing:
            method = _extract_user_provider(existing)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"An account with this email already exists using '{method}' login.",
            )

        if body.mobile:
            existing_phone = _find_auth_user_by_phone(body.mobile)
            if existing_phone:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An account with this phone number already exists.",
                )

        anon = get_supabase_anon()
        metadata = {
            k: v
            for k, v in {
                "first_name": body.first_name,
                "last_name": body.last_name,
                "mobile": body.mobile,
            }.items()
            if v is not None
        }
        try:
            res = anon.auth.sign_up(
                {
                    "email": body.email,
                    "password": body.password,
                    "options": {"data": metadata},
                }
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        if not res.user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Registration failed. Please check your email and password.",
            )

        return _build_auth_token_response(
            auth_user=res.user,
            session=res.session,
            method="password",
            user_agent=user_agent,
            record_event=(res.session is not None),
        )

    @staticmethod
    def login_email(body: EmailLoginRequest, user_agent: Optional[str]) -> AuthTokenResponse:
        existing = _find_auth_user_by_email(body.email)
        if existing:
            method = _extract_user_provider(existing)
            if method != "email":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"This account uses '{method}' login. Please sign in with {method}.",
                )

        anon = get_supabase_anon()
        try:
            res = anon.auth.sign_in_with_password(
                {"email": body.email, "password": body.password}
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid email or password: {exc}",
            )

        if not res.user or not res.session:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        return _build_auth_token_response(
            auth_user=res.user,
            session=res.session,
            method="password",
            user_agent=user_agent,
            record_event=True,
        )

    @staticmethod
    def forgot_password(body: ForgotPasswordRequest) -> MessageResponse:
        from app.services.password_reset_service import password_reset_redirect

        redirect_to = password_reset_redirect(body.redirect_to)
        # The backend cannot retain a PKCE verifier between requests.
        anon = get_supabase_anon_implicit()
        try:
            anon.auth.reset_password_email(body.email, options={"redirect_to": redirect_to})
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return MessageResponse(message="If an email/password account exists, a reset link has been sent.")

    @staticmethod
    def reset_password(body: ResetPasswordRequest) -> MessageResponse:
        from app.services.password_reset_service import reset_password

        return reset_password(body)

    # ---------- 2. Google OAuth ----------

    @staticmethod
    def get_google_oauth_url(redirect_to: Optional[str] = None) -> GoogleOAuthUrlResponse:
        settings = get_settings()
        target_redirect = redirect_to or f"{settings.FRONTEND_URL.rstrip('/')}/auth/google/callback"
        anon = get_supabase_anon_implicit()
        try:
            res = anon.auth.sign_in_with_oauth(
                {
                    "provider": "google",
                    "options": {
                        "redirect_to": target_redirect,
                        "query_params": {"access_type": "offline", "prompt": "consent"},
                    },
                }
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        return GoogleOAuthUrlResponse(url=res.url)

    @staticmethod
    def complete_google_callback(
        body: GoogleCallbackRequest, user_agent: Optional[str]
    ) -> AuthTokenResponse:
        anon = get_supabase_anon()
        admin = get_supabase_admin()

        if body.code:
            try:
                res = anon.auth.exchange_code_for_session({"auth_code": body.code})
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Failed to exchange Google OAuth code: {exc}. "
                        "Send access_token/refresh_token from the redirect URL hash instead."
                    ),
                )
            auth_user = res.user
            session = res.session
        elif body.access_token:
            claims = verify_supabase_jwt(body.access_token)
            user_id = claims.get("sub")
            user_resp = admin.auth.admin.get_user_by_id(user_id)
            auth_user = getattr(user_resp, "user", None)
            if not auth_user:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")

            class _SimpleSession:
                def __init__(self, access_token: str, refresh_token: Optional[str], exp: Optional[int]):
                    self.access_token = access_token
                    self.refresh_token = refresh_token
                    self.expires_in = None
                    self.expires_at = exp

            session = _SimpleSession(body.access_token, body.refresh_token, claims.get("exp"))
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide either 'code' or 'access_token'.",
            )

        # Enforce one login method per account
        identities = getattr(auth_user, "identities", None) or []
        providers = {
            _normalize_provider(
                getattr(i, "provider", None) or (i.get("provider") if isinstance(i, dict) else None)
            )
            for i in identities
        }
        if len(providers) > 1 or (providers and "google" not in providers):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "This email is already registered with another login method. "
                    "Please sign in using your original method."
                ),
            )

        return _build_auth_token_response(
            auth_user=auth_user,
            session=session,
            method="google",
            user_agent=user_agent,
            record_event=True,
        )

    @staticmethod
    def login_google_id_token(
        body: GoogleIdTokenLoginRequest, user_agent: Optional[str]
    ) -> AuthTokenResponse:
        anon = get_supabase_anon()
        payload: Dict[str, Any] = {"provider": "google", "token": body.id_token}
        if body.nonce:
            payload["nonce"] = body.nonce
        try:
            res = anon.auth.sign_in_with_id_token(payload)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Google ID token sign-in failed: {exc}",
            )

        if not res.user or not res.session:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google sign-in failed.")

        identities = getattr(res.user, "identities", None) or []
        providers = {
            _normalize_provider(
                getattr(i, "provider", None) or (i.get("provider") if isinstance(i, dict) else None)
            )
            for i in identities
        }
        if len(providers) > 1 or (providers and "google" not in providers):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This email is already registered with another login method.",
            )

        return _build_auth_token_response(
            auth_user=res.user,
            session=res.session,
            method="google",
            user_agent=user_agent,
            record_event=True,
        )

    # ---------- 3. Phone OTP (Meta WhatsApp Cloud API via Supabase Send SMS Hook) ----------

    @staticmethod
    def send_phone_otp(body: PhoneOtpSendRequest) -> MessageResponse:
        existing = _find_auth_user_by_phone(body.phone)
        if body.mode == "register" and existing:
            method = _extract_user_provider(existing)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This phone number is already registered using '{method}' login.",
            )
        if body.mode == "login":
            if not existing:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No account found for this phone number. Please register first.",
                )
            method = _extract_user_provider(existing)
            if method != "phone":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"This account uses '{method}' login. Please sign in with {method}.",
                )

        anon = get_supabase_anon()
        options: Dict[str, Any] = {
            "should_create_user": (body.mode == "register"),
        }
        if body.mode == "register":
            options["data"] = {
                k: v
                for k, v in {
                    "first_name": body.first_name,
                    "last_name": body.last_name,
                    "mobile": body.phone,
                }.items()
                if v is not None
            }

        try:
            anon.auth.sign_in_with_otp({"phone": body.phone, "options": options})
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        return MessageResponse(
            message="OTP sent to your WhatsApp number.",
            detail={"phone": body.phone, "mode": body.mode},
        )

    @staticmethod
    def verify_phone_otp(
        body: PhoneOtpVerifyRequest, user_agent: Optional[str]
    ) -> AuthTokenResponse:
        anon = get_supabase_anon()
        try:
            res = anon.auth.verify_otp(
                {"phone": body.phone, "token": body.token, "type": "sms"}
            )
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid or expired OTP: {exc}",
            )

        if not res.user or not res.session:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="OTP verification failed.",
            )

        return _build_auth_token_response(
            auth_user=res.user,
            session=res.session,
            method="phone_otp",
            user_agent=user_agent,
            record_event=True,
        )

    @staticmethod
    async def handle_supabase_send_sms_hook(
        raw_body: bytes, headers: Dict[str, str]
    ) -> Dict[str, Any]:
        """
        Supabase Send SMS Auth Hook endpoint.
        Supabase generates the OTP, signs the webhook with Standard Webhooks, and POSTs here.
        We verify the signature and deliver the OTP via Meta WhatsApp Cloud API.
        """
        settings = get_settings()
        if not settings.SUPABASE_SMS_HOOK_SECRET:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="SUPABASE_SMS_HOOK_SECRET is not configured in .env.",
            )

        # Supabase formats hook secrets as "v1,whsec_<base64>"
        secret = settings.SUPABASE_SMS_HOOK_SECRET.replace("v1,whsec_", "")
        wh = Webhook(secret)
        try:
            payload = wh.verify(raw_body.decode("utf-8"), headers)
        except WebhookVerificationError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid webhook signature: {exc}",
            )

        user_obj = payload.get("user") or {}
        sms_obj = payload.get("sms") or {}
        phone = user_obj.get("phone")
        otp = sms_obj.get("otp")

        if not phone or not otp:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Webhook payload missing user.phone or sms.otp.",
            )

        await WhatsAppService.send_otp(phone_e164=phone, otp_code=str(otp))
        return {}

    # ---------- 4. Session, Profile & Last Login ----------

    @staticmethod
    def refresh_session(body: RefreshTokenRequest) -> AuthTokenResponse:
        anon = get_supabase_anon()
        try:
            res = anon.auth.refresh_session(body.refresh_token)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Failed to refresh session: {exc}",
            )
        if not res.user or not res.session:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

        return _build_auth_token_response(
            auth_user=res.user,
            session=res.session,
            method=_login_event_method(_extract_user_provider(res.user)),
            user_agent=None,
            record_event=False,
            new_login=False,
        )

    @staticmethod
    def logout(user_id: str, access_token: str) -> MessageResponse:
        session_id = _session_id_from_access_token(access_token)
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("profiles")
                .select("active_session_id")
                .eq("id", user_id)
                .maybe_single()
                .execute()
            )
            active_session_id = (res.data or {}).get("active_session_id")
            if active_session_id is None or (
                session_id and str(active_session_id) == str(session_id)
            ):
                _set_active_session(user_id, None)
        except Exception:
            pass
        try:
            admin.auth.admin.sign_out(access_token, "local")
        except Exception:
            pass
        return MessageResponse(message="Logged out successfully.")

    @staticmethod
    def get_me(user_id: str) -> UserProfileResponse:
        admin = get_supabase_admin()
        user_resp = admin.auth.admin.get_user_by_id(user_id)
        auth_user = getattr(user_resp, "user", None)
        if not auth_user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        profile = _sync_profile_from_auth_user(auth_user)
        return _build_user_profile_response(auth_user, profile)

    @staticmethod
    def update_me(user_id: str, access_token: str, body: UpdateProfileRequest) -> UserProfileResponse:
        updates = body.model_dump(exclude_none=True)
        if updates:
            # Uses user-scoped client so RLS & prevent_role_self_escalation trigger apply
            user_client = get_supabase_user_client(access_token)
            user_client.table("profiles").update(updates).eq("id", user_id).execute()
        return AuthService.get_me(user_id)

    @staticmethod
    def get_login_history(user_id: str, limit: int = 20) -> LoginHistoryResponse:
        admin = get_supabase_admin()
        user_resp = admin.auth.admin.get_user_by_id(user_id)
        auth_user = getattr(user_resp, "user", None)
        last_sign_in_at = getattr(auth_user, "last_sign_in_at", None) if auth_user else None

        ev_res = (
            admin.table("login_events")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .limit(min(max(limit, 1), 100))
            .execute()
        )
        events = [LoginEventItem(**row) for row in (ev_res.data or [])]
        return LoginHistoryResponse(
            user_id=user_id,
            last_sign_in_at=last_sign_in_at,
            events=events,
        )
