from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class PageViewCreateRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=500)

    @field_validator("path")
    @classmethod
    def normalize_path(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("path must not be blank")
        if not cleaned.startswith("/"):
            cleaned = "/" + cleaned
        return cleaned[:500]


class PageViewResponse(BaseModel):
    id: int
    user_id: str
    path: str
    created_at: datetime


class NamedCount(BaseModel):
    name: str
    count: int


class PathViews(BaseModel):
    path: str
    views: int
    users: int = 0


class UserViews(BaseModel):
    user_id: str
    name: Optional[str] = None
    email: Optional[str] = None
    views: int


class RecentPageViewItem(BaseModel):
    id: int
    user_id: str
    name: Optional[str] = None
    email: Optional[str] = None
    path: str
    visited_at: datetime


class RecentSignInItem(BaseModel):
    id: int
    user_id: str
    name: Optional[str] = None
    email: Optional[str] = None
    signed_in_at: datetime
    method: str
    device: Optional[str] = None
    user_agent: Optional[str] = None


class ContentTotals(BaseModel):
    circulars: int
    codes: int
    tests: int


class ContentAnalyticsResponse(BaseModel):
    totals: ContentTotals
    circulars_by_category: List[NamedCount]
    circulars_by_issuer: List[NamedCount]
    codes_by_category: List[NamedCount]
    codes_by_issuer: List[NamedCount]
    tests_by_type: List[NamedCount]
    tests_by_material: List[NamedCount]


class UserActivityResponse(BaseModel):
    total_users: int
    admins: int
    sign_ins_7d: int
    active_users_7d: int
    recent_sign_ins: List[RecentSignInItem]


class PageActivityResponse(BaseModel):
    page_views_7d: int
    most_visited_pages: List[PathViews]
    most_active_users: List[UserViews]
    recent_page_views: List[RecentPageViewItem]


class DashboardUsersBreakdown(BaseModel):
    total: int
    admin: int
    maintainer: int
    consumer: int
    viewer: int


class DashboardContentBreakdown(BaseModel):
    circulars: int
    codes: int
    tests: int
    labs: int
    chapters: int
    chapter_items: int
    project_categories: int
    acceptance_criteria: int
    important_links: int
    quiz_questions: int
    tool_listings: int


class DashboardResponse(BaseModel):
    users: DashboardUsersBreakdown
    content: DashboardContentBreakdown
    sign_ins_7d: int
    active_users_7d: int
    page_views_7d: int
    pending_change_requests: int
