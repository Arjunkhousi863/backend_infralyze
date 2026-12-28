from typing import Optional

from fastapi import APIRouter, Depends, Query, Request

from app.core.security import CurrentUser, get_current_user
from app.schemas.auth import (
    AuthTokenResponse,
    EmailLoginRequest,
    EmailRegisterRequest,
    ForgotPasswordRequest,
    GoogleCallbackRequest,
    GoogleIdTokenLoginRequest,
    GoogleOAuthUrlResponse,
    LoginHistoryResponse,
    MessageResponse,
    PhoneOtpSendRequest,
    PhoneOtpVerifyRequest,
    RefreshTokenRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.services.account_delete_service import AccountDeleteService
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


# ---------- 1. Email + Password ----------

@router.post("/register/email", response_model=AuthTokenResponse)
def register_email(body: EmailRegisterRequest, request: Request):
    """Register a new user with Email & Password (creates auth.users + public.profiles via trigger)."""
    return AuthService.register_email(body, user_agent=request.headers.get("user-agent"))


@router.post("/login/email", response_model=AuthTokenResponse)
def login_email(body: EmailLoginRequest, request: Request):
    """Login with Email & Password (works with all existing Supabase users) and logs login_events."""
    return AuthService.login_email(body, user_agent=request.headers.get("user-agent"))


@router.post("/password/forgot", response_model=MessageResponse)
def forgot_password(body: ForgotPasswordRequest):
    """Send a Supabase password reset email."""
    return AuthService.forgot_password(body)


@router.post("/password/reset", response_model=MessageResponse)
def reset_password(body: ResetPasswordRequest):
    """Set a new password using the recovery token from the emailed reset link."""
    return AuthService.reset_password(body)


# ---------- 2. Google OAuth ----------

@router.get("/google/url", response_model=GoogleOAuthUrlResponse)
def get_google_oauth_url(
    redirect_to: Optional[str] = Query(default=None, description="Frontend callback URL"),
):
    """Get the Google OAuth sign-in URL to redirect the user's browser to."""
    return AuthService.get_google_oauth_url(redirect_to=redirect_to)


@router.post("/google/callback", response_model=AuthTokenResponse)
def google_callback(body: GoogleCallbackRequest, request: Request):
    """Complete Google login (PKCE code exchange or Supabase access_token) and record login_events."""
    return AuthService.complete_google_callback(body, user_agent=request.headers.get("user-agent"))


@router.post("/google/id-token", response_model=AuthTokenResponse)
def google_id_token_login(body: GoogleIdTokenLoginRequest, request: Request):
    """Sign in with a Google ID token (mobile apps / Google One Tap)."""
    return AuthService.login_google_id_token(body, user_agent=request.headers.get("user-agent"))


# ---------- 3. Phone OTP (Meta WhatsApp Cloud API) ----------

@router.post("/phone/send-otp", response_model=MessageResponse)
def send_phone_otp(body: PhoneOtpSendRequest):
    """Send a WhatsApp OTP via Supabase Auth + Send SMS Hook (mode='register' or 'login')."""
    return AuthService.send_phone_otp(body)


@router.post("/phone/verify-otp", response_model=AuthTokenResponse)
def verify_phone_otp(body: PhoneOtpVerifyRequest, request: Request):
    """Verify the WhatsApp OTP and return a Supabase session + user profile + last_login."""
    return AuthService.verify_phone_otp(body, user_agent=request.headers.get("user-agent"))


@router.post("/hooks/send-sms", include_in_schema=True)
async def supabase_send_sms_hook(request: Request):
    """
    Webhook called ONLY by Supabase Auth (Send SMS Hook).
    Verifies Standard Webhooks signature and sends the OTP via Meta WhatsApp Cloud API.
    """
    raw_body = await request.body()
    return await AuthService.handle_supabase_send_sms_hook(
        raw_body=raw_body,
        headers=dict(request.headers),
    )


# ---------- 4. Session, Profile & Last Login ----------

@router.post("/refresh", response_model=AuthTokenResponse)
def refresh_token(body: RefreshTokenRequest):
    """Refresh an expired Supabase access token."""
    return AuthService.refresh_session(body)


@router.post("/logout", response_model=MessageResponse)
def logout(user: CurrentUser = Depends(get_current_user)):
    """Sign out the current user session."""
    return AuthService.logout(user.id, user.access_token)


@router.get("/me", response_model=UserProfileResponse)
def get_me(user: CurrentUser = Depends(get_current_user)):
    """Return the logged-in user's profile, login_method, and last_login data."""
    return AuthService.get_me(user.id)


@router.patch("/me", response_model=UserProfileResponse)
def update_me(body: UpdateProfileRequest, user: CurrentUser = Depends(get_current_user)):
    """Update the logged-in user's profile (first_name, last_name, mobile, avatar_path)."""
    return AuthService.update_me(user.id, user.access_token, body)


@router.get("/me/login-history", response_model=LoginHistoryResponse)
def get_login_history(
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
):
    """Return last_sign_in_at and recent login_events for the logged-in user."""
    return AuthService.get_login_history(user.id, limit=limit)


@router.delete("/me", response_model=MessageResponse)
def delete_me(user: CurrentUser = Depends(get_current_user)):
    """
    Delete the logged-in user's account.
    Admin accounts cannot be deleted.
    Important content is reassigned to an admin. Payment records are kept.
    """
    return AccountDeleteService.delete_own_account(user.id, user.role)
