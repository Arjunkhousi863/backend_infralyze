from typing import List

from fastapi import APIRouter, Depends, Query

from app.core.permissions import require_permission
from app.core.security import CurrentUser, get_current_user
from app.schemas.analytics import (
    ContentAnalyticsResponse,
    DashboardResponse,
    PageActivityResponse,
    PageViewCreateRequest,
    PageViewResponse,
    PathViews,
    RecentPageViewItem,
    RecentSignInItem,
    UserActivityResponse,
    UserViews,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


# ---------- Track (any authenticated user) ----------

@router.post("/page-views", response_model=PageViewResponse, status_code=201)
def track_page_view(
    body: PageViewCreateRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """
    Record a page visit for the logged-in user.
    Call this from the frontend on each route change so Page activity charts stay current.
    """
    return AnalyticsService.track_page_view(user.id, body)


# ---------- Admin dashboard panels ----------

@router.get("/admin/dashboard", response_model=DashboardResponse)
def admin_dashboard(
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """
    High-level dashboard numbers for charts:
    users by role, content totals, 7-day sign-ins / active users / page views,
    and pending change requests.
    """
    return AnalyticsService.dashboard()


@router.get("/admin/content", response_model=ContentAnalyticsResponse)
def admin_content_analytics(
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """
    Content tab: totals plus breakdowns for circulars, codes, and tests
    (category / issuer / type / material) ready for bar charts.
    """
    return AnalyticsService.content_analytics()


@router.get("/admin/user-activity", response_model=UserActivityResponse)
def admin_user_activity(
    days: int = Query(default=7, ge=1, le=365),
    recent_limit: int = Query(default=50, ge=1, le=200),
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """
    User activity tab: total users, admins, sign-ins and active users in the
    selected window, plus recent sign-ins (method + device).
    """
    return AnalyticsService.user_activity(recent_limit=recent_limit, days=days)


@router.get("/admin/page-activity", response_model=PageActivityResponse)
def admin_page_activity(
    pages_days: int = Query(default=30, ge=1, le=365),
    views_days: int = Query(default=7, ge=1, le=365),
    top_limit: int = Query(default=15, ge=1, le=100),
    recent_limit: int = Query(default=50, ge=1, le=200),
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """
    Page activity tab: page views summary, most visited pages, most active users,
    and recent page views.
    """
    return AnalyticsService.page_activity(
        top_limit=top_limit,
        recent_limit=recent_limit,
        pages_days=pages_days,
        views_days=views_days,
    )


@router.get("/admin/page-views/top", response_model=List[PathViews])
def admin_top_pages(
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=15, ge=1, le=100),
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """Most visited pages in the selected window (path, views, unique users)."""
    return AnalyticsService.top_pages(days=days, limit=limit)


@router.get("/admin/users/top", response_model=List[UserViews])
def admin_top_users(
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=15, ge=1, le=100),
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """Most active users by page views in the selected window."""
    return AnalyticsService.top_users(days=days, limit=limit)


@router.get("/admin/page-views/recent", response_model=List[RecentPageViewItem])
def admin_recent_page_views(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """Recent page views table (user, page, visited_at)."""
    return AnalyticsService.recent_page_views(limit=limit, offset=offset)


@router.get("/admin/sign-ins/recent", response_model=List[RecentSignInItem])
def admin_recent_sign_ins(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("analytics.view")),
):
    """Recent sign-ins table (user, method, device, signed_in_at)."""
    return AnalyticsService.recent_sign_ins(limit=limit, offset=offset)
