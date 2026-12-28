"""
Public (no login) APIs for Android / iOS / web app integration.

Base path: /api/v1/public/...
Existing resource routes are unchanged; these are the clean app-facing aliases.
"""

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, Form, Query, Request, Response, UploadFile

from app.core.security import CurrentUser, get_optional_current_user
from app.schemas.auth import (
    AuthTokenResponse,
    EmailLoginRequest,
    EmailRegisterRequest,
    ForgotPasswordRequest,
    GoogleCallbackRequest,
    GoogleIdTokenLoginRequest,
    GoogleOAuthUrlResponse,
    MessageResponse,
    PhoneOtpSendRequest,
    PhoneOtpVerifyRequest,
    RefreshTokenRequest,
    ResetPasswordRequest,
)
from app.schemas.contact_messages import ContactMessageCreateRequest, ContactMessageResponse
from app.schemas.feedback import FeedbackCreateRequest, FeedbackResponse
from app.schemas.important_links import ImportantLinkResponse
from app.schemas.labs import LabResponse, LabType
from app.schemas.project_categories import ProjectCategoryResponse
from app.schemas.quiz import (
    QuizResultResponse,
    QuizScoreResponse,
    QuizSettingsResponse,
    QuizStartRequest,
    QuizStartResponse,
    QuizSubmitRequest,
)
from app.schemas.role_permissions import RolePermissionMatrixResponse
from app.schemas.test_refs import TestMaterialResponse
from app.services.auth_service import AuthService
from app.services.contact_messages_service import ContactMessagesService
from app.services.feedback_service import FeedbackService
from app.services.important_links_service import ImportantLinksService
from app.services.labs_service import LabsService
from app.services.plan_access_service import (
    build_access_context,
    filter_accessible,
    paginate,
    require_accessible,
)
from app.services.project_categories_service import ProjectCategoriesService
from app.services.quiz_service import QuizService
from app.services.role_permissions_service import RolePermissionsService
from app.services.test_refs_service import test_materials_service

router = APIRouter(tags=["Public (App)"])


# ---------- Auth (login / register — no token required) ----------

@router.post("/auth/register/email", response_model=AuthTokenResponse)
def public_register_email(body: EmailRegisterRequest, request: Request):
    """Register with email & password."""
    return AuthService.register_email(body, user_agent=request.headers.get("user-agent"))


@router.post("/auth/login/email", response_model=AuthTokenResponse)
def public_login_email(body: EmailLoginRequest, request: Request):
    """Login with email & password."""
    return AuthService.login_email(body, user_agent=request.headers.get("user-agent"))


@router.post("/auth/password/forgot", response_model=MessageResponse)
def public_forgot_password(body: ForgotPasswordRequest):
    """Send password-reset email."""
    return AuthService.forgot_password(body)


@router.post("/auth/password/reset", response_model=MessageResponse)
def public_reset_password(body: ResetPasswordRequest):
    """Set a new password using the recovery token from the emailed reset link."""
    return AuthService.reset_password(body)


@router.get("/auth/google/url", response_model=GoogleOAuthUrlResponse)
def public_google_oauth_url(
    redirect_to: Optional[str] = Query(default=None),
):
    """Get Google OAuth redirect URL."""
    return AuthService.get_google_oauth_url(redirect_to=redirect_to)


@router.post("/auth/google/callback", response_model=AuthTokenResponse)
def public_google_callback(body: GoogleCallbackRequest, request: Request):
    """Complete Google OAuth (code or access_token)."""
    return AuthService.complete_google_callback(
        body, user_agent=request.headers.get("user-agent")
    )


@router.post("/auth/google/id-token", response_model=AuthTokenResponse)
def public_google_id_token(body: GoogleIdTokenLoginRequest, request: Request):
    """Google ID token login (mobile / One Tap)."""
    return AuthService.login_google_id_token(
        body, user_agent=request.headers.get("user-agent")
    )


@router.post("/auth/phone/send-otp", response_model=MessageResponse)
def public_send_phone_otp(body: PhoneOtpSendRequest):
    """Send WhatsApp OTP (mode=login|register)."""
    return AuthService.send_phone_otp(body)


@router.post("/auth/phone/verify-otp", response_model=AuthTokenResponse)
def public_verify_phone_otp(body: PhoneOtpVerifyRequest, request: Request):
    """Verify WhatsApp OTP and return session."""
    return AuthService.verify_phone_otp(body, user_agent=request.headers.get("user-agent"))


@router.post("/auth/refresh", response_model=AuthTokenResponse)
def public_refresh_token(body: RefreshTokenRequest):
    """Refresh access token."""
    return AuthService.refresh_session(body)


# ---------- Catalog (browse without login) ----------

@router.get("/important-links", response_model=List[ImportantLinkResponse])
def public_list_important_links():
    """List important links."""
    return ImportantLinksService.list_all()


@router.get("/project-categories", response_model=List[ProjectCategoryResponse])
def public_list_project_categories(
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """List project categories (SORs)."""
    rows = ProjectCategoriesService.list_all()
    return filter_accessible(build_access_context(user), "sors", rows)


@router.get("/test-materials/standard", response_model=List[TestMaterialResponse])
def public_list_standard_test_materials():
    """List standard test materials (is_standard=true). No login required."""
    return test_materials_service.list_all(is_standard=True)


@router.get("/labs", response_model=List[LabResponse])
def public_list_labs(
    lab_type: Optional[LabType] = Query(default=None),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """List labs by admin sort_order."""
    rows = LabsService.list_all(
        lab_type=lab_type,
        search=search,
    )
    rows = filter_accessible(build_access_context(user), "labs", rows)
    return paginate(rows, limit, offset)


@router.get("/labs/{lab_id}", response_model=LabResponse)
def public_get_lab(
    lab_id: UUID,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Get one lab."""
    lab = LabsService.get_by_id(str(lab_id))
    return require_accessible(build_access_context(user), "labs", lab)


@router.get("/role-permissions", response_model=RolePermissionMatrixResponse)
def public_role_permissions():
    """Permission matrix for guest / maintainer / consumer / viewer."""
    return RolePermissionsService.matrix()


# ---------- Quiz (guest allowed) ----------

@router.get("/quiz/settings", response_model=QuizSettingsResponse)
def public_quiz_settings():
    """Quiz settings and question count."""
    return QuizService.get_settings(include_available_count=True)


@router.post("/quiz/start", response_model=QuizStartResponse)
def public_quiz_start(
    response: Response,
    body: Optional[QuizStartRequest] = Body(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Start a quiz attempt with a new random question set (login optional)."""
    response.headers["Cache-Control"] = "no-store"
    return QuizService.start_test(
        user_id=user.id if user else None,
        previous_attempt_id=body.previous_attempt_id if body else None,
        guest_token=body.guest_token if body else None,
    )


@router.post("/quiz/retake", response_model=QuizStartResponse)
def public_quiz_retake(
    response: Response,
    body: Optional[QuizStartRequest] = Body(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Start a fresh quiz attempt with different random questions."""
    response.headers["Cache-Control"] = "no-store"
    return QuizService.retake_test(
        user_id=user.id if user else None,
        previous_attempt_id=body.previous_attempt_id if body else None,
        guest_token=body.guest_token if body else None,
    )


@router.post("/quiz/submit", response_model=QuizScoreResponse)
def public_quiz_submit(
    body: QuizSubmitRequest,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Submit quiz answers and get score."""
    return QuizService.submit_test(body, user_id=user.id if user else None)


@router.get("/quiz/attempts/{attempt_id}", response_model=QuizResultResponse)
def public_quiz_result(
    attempt_id: UUID,
    guest_token: Optional[str] = Query(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Get quiz result. Answer key only when logged in."""
    return QuizService.get_result(
        attempt_id=str(attempt_id),
        user_id=user.id if user else None,
        guest_token=guest_token,
        include_answer_key=bool(user),
    )


# ---------- Feedback / contact (login optional) ----------

@router.post("/feedback", response_model=FeedbackResponse)
def public_submit_feedback(
    body: FeedbackCreateRequest,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Submit feedback / bug / feature request."""
    return FeedbackService.create(body, submitted_by=user.id if user else None)


@router.post("/contact-messages", response_model=ContactMessageResponse)
async def public_submit_contact(
    name: str = Form(..., min_length=1, max_length=200),
    email: str = Form(...),
    subject: str = Form(..., min_length=1, max_length=300),
    message: str = Form(..., min_length=1, max_length=10000),
    screenshot: Optional[UploadFile] = File(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Submit a contact message (multipart)."""
    body = ContactMessageCreateRequest(
        name=name,
        email=email,
        subject=subject,
        message=message,
    )
    return await ContactMessagesService.create(
        body,
        submitted_by=user.id if user else None,
        screenshot=screenshot,
    )


@router.post("/contact-messages/json", response_model=ContactMessageResponse)
async def public_submit_contact_json(
    body: ContactMessageCreateRequest,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Submit a contact message (JSON, no screenshot)."""
    return await ContactMessagesService.create(
        body,
        submitted_by=user.id if user else None,
        screenshot=None,
    )
