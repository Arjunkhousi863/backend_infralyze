"""
User APIs for Android / iOS / web app integration.

Base path: /api/v1/user/...
Profile, payments, quiz history and analytics require Authorization: Bearer <access_token>.
SORs, circulars and payment plan reads work with or without a token.
Existing resource routes are unchanged; these are the clean app-facing aliases.
"""

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.security import CurrentUser, get_current_user, get_optional_current_user
from app.schemas.acceptance_criteria import AcceptanceCriteriaResponse
from app.schemas.analytics import PageViewCreateRequest, PageViewResponse
from app.schemas.auth import (
    LoginHistoryResponse,
    MessageResponse,
    UpdateProfileRequest,
    UserProfileResponse,
)
from app.schemas.billing import (
    CheckoutConfigResponse,
    ConfirmPaymentRequest,
    CreateOrderRequest,
    CreateOrderResponse,
    PaymentFailedRequest,
    PaymentFailedResponse,
    PaymentResponse,
    PlanResponse,
    UserAccessSummaryResponse,
    VerifyPaymentRequest,
    VerifyPaymentResponse,
)
from app.schemas.plan_access import PlanAccessCatalogResponse, PlanAccessResponse
from app.schemas.chapter_item_tests import (
    ChapterItemMaterialTestsResponse,
    ChapterItemTestsGroupedResponse,
)
from app.schemas.chapter_items import ChapterItemResponse, ChapterItemTestResponse
from app.schemas.chapters import ChapterResponse
from app.schemas.circular_refs import CircularRefResponse
from app.schemas.circulars import CircularResponse
from app.schemas.material_tests import MaterialTestsResponse
from app.schemas.project_categories import ProjectCategoryResponse
from app.schemas.quiz import QuizAttemptSummary, QuizResultResponse
from app.schemas.role_permissions import MyPermissionsResponse
from app.schemas.test_refs import TestMaterialResponse, TestRefResponse
from app.schemas.tests import TestResponse
from app.services.acceptance_criteria_service import AcceptanceCriteriaService
from app.services.account_delete_service import AccountDeleteService
from app.services.analytics_service import AnalyticsService
from app.services.auth_service import AuthService
from app.services.billing_service import BillingService
from app.services.chapter_item_tests_service import ChapterItemTestsService
from app.services.chapter_items_service import ChapterItemsService
from app.services.chapters_service import ChaptersService
from app.services.circular_refs_service import (
    circular_categories_service,
    circular_issuers_service,
)
from app.services.circulars_service import CircularsService
from app.services.material_tests_service import MaterialTestsService
from app.services.project_categories_service import ProjectCategoriesService
from app.services.quiz_service import QuizService
from app.services.role_permissions_service import RolePermissionsService
from app.services.test_refs_service import (
    construction_operations_service,
    test_materials_service,
    test_on_options_service,
    test_types_service,
)
from app.services.plan_access_service import (
    PlanAccessService,
    build_access_context,
    filter_accessible,
    filter_chapter_items,
    filter_nested_tests,
    paginate,
    require_accessible,
)
from app.services.tests_service import TestsService

router = APIRouter(tags=["User (App)"])


# ---------- Profile / session ----------

@router.get("/me", response_model=UserProfileResponse)
def user_get_me(user: CurrentUser = Depends(get_current_user)):
    """Current user profile."""
    return AuthService.get_me(user.id)


@router.patch("/me", response_model=UserProfileResponse)
def user_update_me(
    body: UpdateProfileRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Update current user profile."""
    return AuthService.update_me(user.id, user.access_token, body)


@router.delete("/me", response_model=MessageResponse)
def user_delete_me(user: CurrentUser = Depends(get_current_user)):
    """
    Delete the logged-in user's account.
    Admin accounts cannot be deleted.
    Important content is reassigned to an admin. Payment records are kept.
    """
    return AccountDeleteService.delete_own_account(user.id, user.role)


@router.post("/logout", response_model=MessageResponse)
def user_logout(user: CurrentUser = Depends(get_current_user)):
    """Sign out current session."""
    return AuthService.logout(user.id, user.access_token)


@router.get("/me/login-history", response_model=LoginHistoryResponse)
def user_login_history(
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
):
    """Recent login events for the current user."""
    return AuthService.get_login_history(user.id, limit=limit)


@router.get("/me/permissions", response_model=MyPermissionsResponse)
def user_my_permissions(user: CurrentUser = Depends(get_current_user)):
    """Permissions for the current user's role."""
    return RolePermissionsService.for_profile_role(user.role)


# ---------- Circulars (login optional) ----------

@router.get("/circulars", response_model=List[CircularResponse])
def user_list_circulars(
    category: Optional[str] = Query(default=None, min_length=1, max_length=200),
    issued_by: Optional[str] = Query(default=None, min_length=1, max_length=200),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """List circulars. Bearer token optional."""
    rows = CircularsService.list_all(
        category=category,
        issued_by=issued_by,
        search=search,
        data_version=data_version,
    )
    rows = filter_accessible(build_access_context(user), "circulars", rows)
    return paginate(rows, limit, offset)


@router.get("/circulars/{circular_id}", response_model=CircularResponse)
def user_get_circular(
    circular_id: UUID,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Get one circular. Bearer token optional."""
    circular = CircularsService.get_by_id(str(circular_id))
    return require_accessible(build_access_context(user), "circulars", circular)


@router.get("/circular-categories", response_model=List[CircularRefResponse])
def user_list_circular_categories(
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Circular categories for filters. Bearer token optional."""
    return circular_categories_service.list_all()


@router.get("/circular-issuers", response_model=List[CircularRefResponse])
def user_list_circular_issuers(
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Circular issuers for filters. Bearer token optional."""
    return circular_issuers_service.list_all()


# ---------- SORs: project categories, chapters, items (login optional) ----------

@router.get("/project-categories", response_model=List[ProjectCategoryResponse])
def user_list_project_categories(
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """List SOR project categories. Bearer token optional."""
    rows = ProjectCategoriesService.list_all()
    return filter_accessible(build_access_context(user), "sors", rows)


@router.get("/project-categories/{category_id}", response_model=ProjectCategoryResponse)
def user_get_project_category(
    category_id: UUID,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Get one SOR project category. Bearer token optional."""
    category = ProjectCategoriesService.get_by_id(str(category_id))
    return require_accessible(build_access_context(user), "sors", category)


@router.get("/chapters", response_model=List[ChapterResponse])
def user_list_chapters(
    project_category_id: Optional[UUID] = Query(default=None),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """List SOR chapters. Bearer token optional."""
    rows = ChaptersService.list_all(
        project_category_id=str(project_category_id) if project_category_id else None,
        data_version=data_version,
        search=search,
    )
    rows = filter_accessible(build_access_context(user), "chapters", rows)
    return paginate(rows, limit, offset)


@router.get("/chapters/{chapter_id}", response_model=ChapterResponse)
def user_get_chapter(
    chapter_id: UUID,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Get one SOR chapter. Bearer token optional."""
    chapter = ChaptersService.get_by_id(str(chapter_id))
    return require_accessible(build_access_context(user), "chapters", chapter)


@router.get("/chapter-items", response_model=List[ChapterItemResponse])
def user_list_chapter_items(
    chapter_id: Optional[UUID] = Query(default=None),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """List SOR chapter items (with nested tests). Bearer token optional."""
    rows = ChapterItemsService.list_all(
        chapter_id=str(chapter_id) if chapter_id else None,
        data_version=data_version,
        search=search,
    )
    rows = filter_chapter_items(build_access_context(user), rows)
    return paginate(rows, limit, offset)


@router.get("/chapter-items/{item_id}", response_model=ChapterItemResponse)
def user_get_chapter_item(
    item_id: UUID,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Get one SOR chapter item (includes nested tests). Bearer token optional."""
    item = ChapterItemsService.get_by_id(str(item_id))
    ctx = build_access_context(user)
    require_accessible(ctx, "chapter_items", item)
    return filter_chapter_items(ctx, [item])[0]


@router.get(
    "/chapter-items/{item_id}/standard-materials",
    response_model=List[TestMaterialResponse],
)
def user_list_chapter_item_standard_materials(
    item_id: UUID,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Standard materials for the SOR item dropdown.
    Only materials with is_standard=true. Bearer token optional.
    """
    item = ChapterItemsService.get_by_id(str(item_id))
    require_accessible(build_access_context(user), "chapter_items", item)
    return ChapterItemTestsService.list_standard_materials_for_item(str(item_id))


@router.get(
    "/chapter-items/{item_id}/material-tests",
    response_model=ChapterItemMaterialTestsResponse,
)
def user_list_chapter_item_material_tests(
    item_id: UUID,
    material: str = Query(..., min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Tests for the selected material on a SOR item.
    Non-standard materials return an empty tests list.
    Bearer token optional.
    """
    ctx = build_access_context(user)
    item = ChapterItemsService.get_by_id(str(item_id))
    require_accessible(ctx, "chapter_items", item)
    result = ChapterItemTestsService.list_tests_for_material(
        str(item_id),
        material=material,
        data_version=data_version,
    )
    result.tests = filter_nested_tests(ctx, result.tests)
    return result


@router.get(
    "/chapter-items/{item_id}/tests",
    response_model=List[ChapterItemTestResponse],
)
def user_list_chapter_item_tests(
    item_id: UUID,
    data_version: Optional[int] = Query(default=None, ge=1),
    group_value: Optional[str] = Query(default=None, min_length=1, max_length=200),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """List quality-control tests for a chapter item. Bearer token optional."""
    ctx = build_access_context(user)
    item = ChapterItemsService.get_by_id(str(item_id))
    require_accessible(ctx, "chapter_items", item)
    tests = ChapterItemTestsService.list_for_item(
        str(item_id),
        data_version=data_version,
        group_value=group_value,
    )
    return filter_nested_tests(ctx, tests)


@router.get(
    "/chapter-items/{item_id}/tests/grouped",
    response_model=ChapterItemTestsGroupedResponse,
)
def user_list_chapter_item_tests_grouped(
    item_id: UUID,
    data_version: Optional[int] = Query(default=None, ge=1),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """Tests grouped by material / construction-operation. Bearer token optional."""
    ctx = build_access_context(user)
    item = ChapterItemsService.get_by_id(str(item_id))
    require_accessible(ctx, "chapter_items", item)
    grouped = ChapterItemTestsService.list_grouped(
        str(item_id),
        data_version=data_version,
    )
    grouped.groups = [
        group.model_copy(update={"tests": filter_nested_tests(ctx, group.tests)})
        for group in grouped.groups
    ]
    grouped.groups = [group for group in grouped.groups if group.tests]
    return grouped


# ---------- Tests catalog (requires login) ----------

@router.get("/tests", response_model=List[TestResponse])
def user_list_tests(
    test_type: Optional[str] = Query(default=None, min_length=1, max_length=200),
    test_on: Optional[str] = Query(default=None, min_length=1, max_length=200),
    test_material: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    """List tests."""
    rows = TestsService.list_all(
        test_type=test_type,
        test_on=test_on,
        test_material=test_material,
        data_version=data_version,
        search=search,
    )
    rows = filter_accessible(build_access_context(user), "tests", rows)
    return paginate(rows, limit, offset)


@router.get("/tests/{test_id}", response_model=TestResponse)
def user_get_test(
    test_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    """Get one test."""
    test = TestsService.get_by_id(str(test_id))
    return require_accessible(build_access_context(user), "tests", test)


@router.get("/test-types", response_model=List[TestRefResponse])
def user_list_test_types(user: CurrentUser = Depends(get_current_user)):
    """Test types for filters."""
    return test_types_service.list_all()


@router.get("/test-materials/standard", response_model=List[TestMaterialResponse])
def user_list_standard_test_materials():
    """Public: standard test materials only (is_standard=true). No login required."""
    return test_materials_service.list_all(is_standard=True)


@router.get("/material-tests", response_model=MaterialTestsResponse)
def user_list_material_tests(
    material: Optional[str] = Query(default=None, min_length=1, max_length=200),
    material_id: Optional[UUID] = Query(default=None),
    data_version: Optional[int] = Query(default=None, ge=1),
    user: CurrentUser = Depends(get_current_user),
):
    """
    All tests for one standard material in a single call, for the
    construction-materials screen. Pass material (name) or material_id.
    Frequency / acceptance criteria / reference are merged across every SOR
    chapter item linked to the material; catalog tests with no SOR link are
    appended with those fields empty. Non-standard materials return no tests.
    """
    result = MaterialTestsService.list_for_material(
        material=material,
        material_id=str(material_id) if material_id else None,
        data_version=data_version,
    )
    ctx = build_access_context(user)
    result.tests = [
        test
        for test in result.tests
        if ctx.can_access("tests", test.test_id, data_version=test.data_version)
    ]
    return result


@router.get("/test-materials", response_model=List[TestMaterialResponse])
def user_list_test_materials(user: CurrentUser = Depends(get_current_user)):
    """Test materials for filters (includes non-standard)."""
    return test_materials_service.list_all()


@router.get("/construction-operations", response_model=List[TestRefResponse])
def user_list_construction_operations(user: CurrentUser = Depends(get_current_user)):
    """Construction operations for filters."""
    return construction_operations_service.list_all()


@router.get("/test-on", response_model=List[TestRefResponse])
def user_list_test_on(user: CurrentUser = Depends(get_current_user)):
    """Test-on options for filters."""
    return test_on_options_service.list_all()


@router.get("/acceptance-criteria", response_model=List[AcceptanceCriteriaResponse])
def user_list_acceptance_criteria(
    search: Optional[str] = Query(default=None, min_length=1, max_length=200),
    data_version: Optional[int] = Query(default=None, ge=1),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    """List acceptance criteria."""
    rows = AcceptanceCriteriaService.list_all(
        search=search,
        data_version=data_version,
    )
    rows = filter_accessible(build_access_context(user), "acceptance_criteria", rows)
    return paginate(rows, limit, offset)


@router.get("/acceptance-criteria/{criteria_id}", response_model=AcceptanceCriteriaResponse)
def user_get_acceptance_criteria(
    criteria_id: UUID,
    user: CurrentUser = Depends(get_current_user),
):
    """Get one acceptance criteria record."""
    criteria = AcceptanceCriteriaService.get_by_id(str(criteria_id))
    return require_accessible(build_access_context(user), "acceptance_criteria", criteria)


# ---------- Billing ----------

@router.get("/billing/access", response_model=PlanAccessCatalogResponse)
def user_plan_access_catalog():
    """Which active plans unlock which sections or selected rows."""
    return PlanAccessService.list_catalog(active_only=True)


@router.get("/billing/plans/{plan_id}/access", response_model=PlanAccessResponse)
def user_plan_access(plan_id: str):
    """Sections and selected rows unlocked by one plan."""
    return PlanAccessService.get_plan_access(plan_id)


@router.get("/billing/plans", response_model=List[PlanResponse])
def user_list_plans(
    project_category_id: Optional[str] = Query(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Active global payment plans, including access_rules. Bearer token optional.
    With a token, user_eligible and already_owned are filled for that user.
    Without a token, user_eligible is null and already_owned is false.
    """
    return BillingService.list_plans(
        user_id=user.id if user else None,
        project_category_id=project_category_id,
        include_inactive=False,
    )


@router.get("/billing/checkout-config", response_model=CheckoutConfigResponse)
def user_checkout_config():
    """Public Razorpay key id for Standard Checkout. Never returns the key secret."""
    return BillingService.checkout_config()


@router.post("/billing/payments/create-order", response_model=CreateOrderResponse)
def user_create_order(
    body: CreateOrderRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Create Razorpay order."""
    return BillingService.create_order(body, user_id=user.id)


@router.post("/billing/payments/verify", response_model=VerifyPaymentResponse)
def user_verify_payment(
    body: VerifyPaymentRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Verify Razorpay payment and grant entitlement."""
    return BillingService.verify_payment(body, user_id=user.id)


@router.post("/billing/payments/confirm", response_model=VerifyPaymentResponse)
def user_confirm_payment(
    body: ConfirmPaymentRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Confirm a captured Razorpay payment and grant entitlement."""
    return BillingService.confirm_payment(body, user_id=user.id)


@router.post("/billing/payments/failed", response_model=PaymentFailedResponse)
def user_mark_payment_failed(
    body: PaymentFailedRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Record a cancelled or failed checkout."""
    return BillingService.mark_payment_failed(body, user_id=user.id)


@router.get("/billing/me/entitlements", response_model=UserAccessSummaryResponse)
def user_entitlements(user: CurrentUser = Depends(get_current_user)):
    """Active entitlements / unlocked versions for the current user."""
    return BillingService.get_user_access_summary(user_id=user.id, role=user.role)


@router.get("/billing/me/access", response_model=UserAccessSummaryResponse)
def user_plan_access_summary(user: CurrentUser = Depends(get_current_user)):
    """Owned plans, unlocked versions, and locked sections for the current user."""
    return BillingService.get_user_access_summary(user_id=user.id, role=user.role)


@router.get("/billing/guest/access", response_model=UserAccessSummaryResponse)
def user_guest_plan_access(user: Optional[CurrentUser] = Depends(get_optional_current_user)):
    """Guest or logged-in access snapshot."""
    if user:
        return BillingService.get_user_access_summary(user_id=user.id, role=user.role)
    ctx = build_access_context(None)
    return UserAccessSummaryResponse(
        user_id="",
        role="guest",
        has_full_admin_access=False,
        active_versions_by_category={"global": [1]},
        entitlements=[],
        owned_plan_ids=[],
        unlocked_sections=ctx.unlocked_section_names(),
        locked_sections=ctx.locked_section_names(),
    )


@router.get("/billing/me/payments", response_model=List[PaymentResponse])
def user_payments(user: CurrentUser = Depends(get_current_user)):
    """Payment history and whether each purchased plan is currently active."""
    return BillingService.list_user_payments(user_id=user.id)


# ---------- Quiz (logged-in extras) ----------

@router.get("/quiz/attempts/{attempt_id}/answer-key", response_model=QuizResultResponse)
def user_quiz_answer_key(
    attempt_id: UUID,
    guest_token: Optional[str] = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
):
    """Score + full answer key."""
    return QuizService.get_result(
        attempt_id=str(attempt_id),
        user_id=user.id,
        guest_token=guest_token,
        include_answer_key=True,
    )


@router.get("/quiz/me/attempts", response_model=List[QuizAttemptSummary])
def user_quiz_attempts(
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
):
    """Previous quiz attempts for the current user."""
    return QuizService.list_my_attempts(user_id=user.id, limit=limit)


# ---------- Analytics tracking ----------

@router.post("/analytics/page-views", response_model=PageViewResponse, status_code=201)
def user_track_page_view(
    body: PageViewCreateRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """
    Record a screen/page visit from the app.
    Use path values like /home, /circulars, /labs, /tests/{id}.
    """
    return AnalyticsService.track_page_view(user.id, body)
