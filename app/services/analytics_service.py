from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.analytics import (
    ContentAnalyticsResponse,
    ContentTotals,
    DashboardContentBreakdown,
    DashboardResponse,
    DashboardUsersBreakdown,
    NamedCount,
    PageActivityResponse,
    PageViewCreateRequest,
    PageViewResponse,
    PathViews,
    RecentPageViewItem,
    RecentSignInItem,
    UserActivityResponse,
    UserViews,
)


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _blank(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _display_name(profile: Dict[str, Any]) -> Optional[str]:
    parts = [
        str(profile.get("first_name") or "").strip(),
        str(profile.get("last_name") or "").strip(),
    ]
    full = " ".join(p for p in parts if p)
    return full or _blank(profile.get("email"))


def _method_label(method: Optional[str]) -> str:
    raw = (method or "password").strip().lower()
    mapping = {
        "password": "Password",
        "google": "Google",
        "phone_otp": "Phone",
        "phone": "Phone",
    }
    return mapping.get(raw, raw.replace("_", " ").title() or "Password")


def _device_from_ua(user_agent: Optional[str]) -> Optional[str]:
    if not user_agent:
        return None
    ua = user_agent.lower()

    browser = "Browser"
    if "edg/" in ua or "edge/" in ua:
        browser = "Edge"
    elif "chrome/" in ua and "chromium" not in ua:
        browser = "Chrome"
    elif "firefox/" in ua:
        browser = "Firefox"
    elif "safari/" in ua and "chrome/" not in ua:
        browser = "Safari"
    elif "opera" in ua or "opr/" in ua:
        browser = "Opera"

    os_name = "Unknown"
    if "windows" in ua:
        os_name = "Windows"
    elif "android" in ua:
        os_name = "Android"
    elif "iphone" in ua or "ipad" in ua or "ios" in ua:
        os_name = "iOS"
    elif "mac os" in ua or "macintosh" in ua:
        os_name = "macOS"
    elif "linux" in ua:
        os_name = "Linux"

    return f"{browser} on {os_name}"


def _since_days(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def _count_table(table: str) -> int:
    admin = get_supabase_admin()
    try:
        res = admin.table(table).select("id", count="exact").limit(1).execute()
    except Exception:
        return 0
    return int(res.count or 0)


def _count_since(table: str, since: datetime) -> int:
    admin = get_supabase_admin()
    try:
        res = (
            admin.table(table)
            .select("id", count="exact")
            .gte("created_at", since.isoformat())
            .limit(1)
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return int(res.count or 0)


def _profiles_by_ids(user_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    if not user_ids:
        return {}
    admin = get_supabase_admin()
    unique = list(dict.fromkeys(user_ids))
    out: Dict[str, Dict[str, Any]] = {}
    # PostgREST .in_ has URL length limits; chunk.
    chunk_size = 100
    for i in range(0, len(unique), chunk_size):
        chunk = unique[i : i + chunk_size]
        try:
            rows = (
                admin.table("profiles")
                .select("id, first_name, last_name, email, role")
                .in_("id", chunk)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        for row in rows:
            out[str(row["id"])] = row
    return out


def _named_counts_from_values(
    values: List[Optional[str]],
    catalog: Optional[List[str]] = None,
) -> List[NamedCount]:
    counter: Counter[str] = Counter()
    for value in values:
        name = _blank(value) or "Unknown"
        counter[name] += 1
    if catalog:
        for name in catalog:
            counter.setdefault(name, 0)
    items = [NamedCount(name=name, count=count) for name, count in counter.items()]
    items.sort(key=lambda item: (-item.count, item.name.lower()))
    return items


def _ref_names(table: str) -> List[str]:
    admin = get_supabase_admin()
    try:
        rows = (
            admin.table(table)
            .select("name")
            .order("sort_order", desc=False)
            .order("name", desc=False)
            .execute()
            .data
            or []
        )
    except Exception:
        return []
    return [str(row["name"]) for row in rows if row.get("name")]


class AnalyticsService:
    @staticmethod
    def track_page_view(user_id: str, body: PageViewCreateRequest) -> PageViewResponse:
        admin = get_supabase_admin()
        payload = {"user_id": user_id, "path": body.path}
        try:
            res = admin.table("page_views").insert(payload).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Page view was not saved.",
            )
        row = res.data[0]
        return PageViewResponse(
            id=int(row["id"]),
            user_id=str(row["user_id"]),
            path=row["path"],
            created_at=_parse_dt(row["created_at"]),
        )

    @staticmethod
    def dashboard() -> DashboardResponse:
        admin = get_supabase_admin()
        since_7d = _since_days(7)

        try:
            profiles = (
                admin.table("profiles").select("id, role").execute().data or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        role_counts = Counter(str(p.get("role") or "consumer") for p in profiles)
        users = DashboardUsersBreakdown(
            total=len(profiles),
            admin=role_counts.get("admin", 0),
            maintainer=role_counts.get("maintainer", 0),
            consumer=role_counts.get("consumer", 0),
            viewer=role_counts.get("viewer", 0),
        )

        content = DashboardContentBreakdown(
            circulars=_count_table("circulars"),
            codes=_count_table("codes"),
            tests=_count_table("tests"),
            labs=_count_table("labs"),
            chapters=_count_table("chapters"),
            chapter_items=_count_table("chapter_items"),
            project_categories=_count_table("project_categories"),
            acceptance_criteria=_count_table("acceptance_criteria"),
            important_links=_count_table("important_links"),
            quiz_questions=_count_table("quiz_questions"),
            tool_listings=_count_table("tool_listings"),
        )

        sign_ins_7d = _count_since("login_events", since_7d)
        page_views_7d = _count_since("page_views", since_7d)

        try:
            active_res = (
                admin.table("login_events")
                .select("user_id")
                .gte("created_at", since_7d.isoformat())
                .execute()
            )
            active_users_7d = len(
                {str(row["user_id"]) for row in (active_res.data or []) if row.get("user_id")}
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        try:
            pending_res = (
                admin.table("change_requests")
                .select("id", count="exact")
                .eq("status", "pending")
                .limit(1)
                .execute()
            )
            pending = int(pending_res.count or 0)
        except Exception:
            pending = 0

        return DashboardResponse(
            users=users,
            content=content,
            sign_ins_7d=sign_ins_7d,
            active_users_7d=active_users_7d,
            page_views_7d=page_views_7d,
            pending_change_requests=pending,
        )

    @staticmethod
    def content_analytics() -> ContentAnalyticsResponse:
        admin = get_supabase_admin()

        try:
            circulars = admin.table("circulars").select("category, issued_by").execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        try:
            codes = admin.table("codes").select("category, issued_by").execute().data or []
        except Exception:
            codes = []
        try:
            tests = admin.table("tests").select("test_type, test_material").execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        material_values: List[Optional[str]] = []
        for row in tests:
            mats = row.get("test_material") or []
            if isinstance(mats, list):
                material_values.extend(mats)
            elif mats:
                material_values.append(str(mats))

        return ContentAnalyticsResponse(
            totals=ContentTotals(
                circulars=len(circulars),
                codes=len(codes),
                tests=len(tests),
            ),
            circulars_by_category=_named_counts_from_values(
                [r.get("category") for r in circulars],
                catalog=_ref_names("circular_categories"),
            ),
            circulars_by_issuer=_named_counts_from_values(
                [r.get("issued_by") for r in circulars],
                catalog=_ref_names("circular_issuers"),
            ),
            codes_by_category=_named_counts_from_values(
                [r.get("category") for r in codes],
                catalog=_ref_names("code_categories"),
            ),
            codes_by_issuer=_named_counts_from_values(
                [r.get("issued_by") for r in codes],
                catalog=_ref_names("code_issuers"),
            ),
            tests_by_type=_named_counts_from_values(
                [r.get("test_type") for r in tests],
                catalog=_ref_names("test_types"),
            ),
            tests_by_material=_named_counts_from_values(
                material_values,
                catalog=_ref_names("test_materials") + _ref_names("construction_operations"),
            ),
        )

    @staticmethod
    def user_activity(
        recent_limit: int = 50,
        days: int = 7,
    ) -> UserActivityResponse:
        admin = get_supabase_admin()
        since = _since_days(days)

        try:
            profiles = admin.table("profiles").select("id, role").execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        total_users = len(profiles)
        admins = sum(1 for p in profiles if p.get("role") == "admin")
        sign_ins = _count_since("login_events", since)

        try:
            recent_rows = (
                admin.table("login_events")
                .select("*")
                .order("created_at", desc=True)
                .limit(recent_limit)
                .execute()
                .data
                or []
            )
            active_rows = (
                admin.table("login_events")
                .select("user_id")
                .gte("created_at", since.isoformat())
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        active_users = len({str(r["user_id"]) for r in active_rows if r.get("user_id")})
        profile_map = _profiles_by_ids([str(r["user_id"]) for r in recent_rows if r.get("user_id")])

        recent_sign_ins: List[RecentSignInItem] = []
        for row in recent_rows:
            uid = str(row["user_id"])
            profile = profile_map.get(uid, {})
            ua = _blank(row.get("user_agent"))
            recent_sign_ins.append(
                RecentSignInItem(
                    id=int(row["id"]),
                    user_id=uid,
                    name=_display_name(profile),
                    email=_blank(profile.get("email")),
                    signed_in_at=_parse_dt(row["created_at"]),
                    method=_method_label(row.get("method")),
                    device=_device_from_ua(ua),
                    user_agent=ua,
                )
            )

        return UserActivityResponse(
            total_users=total_users,
            admins=admins,
            sign_ins_7d=sign_ins,
            active_users_7d=active_users,
            recent_sign_ins=recent_sign_ins,
        )

    @staticmethod
    def page_activity(
        top_limit: int = 15,
        recent_limit: int = 50,
        pages_days: int = 30,
        views_days: int = 7,
    ) -> PageActivityResponse:
        admin = get_supabase_admin()
        since_views = _since_days(views_days)
        since_pages = _since_days(pages_days)

        page_views_7d = _count_since("page_views", since_views)

        try:
            top_pages_res = admin.rpc(
                "top_pages",
                {"p_since": since_pages.isoformat(), "p_limit": top_limit},
            ).execute()
            top_viewers_res = admin.rpc(
                "top_page_viewers",
                {"p_since": since_pages.isoformat(), "p_limit": top_limit},
            ).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        most_visited = [
            PathViews(
                path=str(row.get("path") or ""),
                views=int(row.get("views") or 0),
                users=int(row.get("users") or 0),
            )
            for row in (top_pages_res.data or [])
        ]

        viewer_rows = top_viewers_res.data or []
        profile_map = _profiles_by_ids(
            [str(row["user_id"]) for row in viewer_rows if row.get("user_id")]
        )
        most_active = []
        for row in viewer_rows:
            uid = str(row["user_id"])
            profile = profile_map.get(uid, {})
            most_active.append(
                UserViews(
                    user_id=uid,
                    name=_display_name(profile),
                    email=_blank(profile.get("email")),
                    views=int(row.get("views") or 0),
                )
            )

        try:
            recent_rows = (
                admin.table("page_views")
                .select("*")
                .order("created_at", desc=True)
                .limit(recent_limit)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        recent_profiles = _profiles_by_ids(
            [str(r["user_id"]) for r in recent_rows if r.get("user_id")]
        )
        recent_page_views = []
        for row in recent_rows:
            uid = str(row["user_id"])
            profile = recent_profiles.get(uid, {})
            recent_page_views.append(
                RecentPageViewItem(
                    id=int(row["id"]),
                    user_id=uid,
                    name=_display_name(profile),
                    email=_blank(profile.get("email")),
                    path=row["path"],
                    visited_at=_parse_dt(row["created_at"]),
                )
            )

        return PageActivityResponse(
            page_views_7d=page_views_7d,
            most_visited_pages=most_visited,
            most_active_users=most_active,
            recent_page_views=recent_page_views,
        )

    @staticmethod
    def recent_page_views(limit: int = 50, offset: int = 0) -> List[RecentPageViewItem]:
        admin = get_supabase_admin()
        try:
            rows = (
                admin.table("page_views")
                .select("*")
                .order("created_at", desc=True)
                .range(offset, offset + limit - 1)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        profiles = _profiles_by_ids([str(r["user_id"]) for r in rows if r.get("user_id")])
        items: List[RecentPageViewItem] = []
        for row in rows:
            uid = str(row["user_id"])
            profile = profiles.get(uid, {})
            items.append(
                RecentPageViewItem(
                    id=int(row["id"]),
                    user_id=uid,
                    name=_display_name(profile),
                    email=_blank(profile.get("email")),
                    path=row["path"],
                    visited_at=_parse_dt(row["created_at"]),
                )
            )
        return items

    @staticmethod
    def recent_sign_ins(limit: int = 50, offset: int = 0) -> List[RecentSignInItem]:
        admin = get_supabase_admin()
        try:
            rows = (
                admin.table("login_events")
                .select("*")
                .order("created_at", desc=True)
                .range(offset, offset + limit - 1)
                .execute()
                .data
                or []
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        profiles = _profiles_by_ids([str(r["user_id"]) for r in rows if r.get("user_id")])
        items: List[RecentSignInItem] = []
        for row in rows:
            uid = str(row["user_id"])
            profile = profiles.get(uid, {})
            ua = _blank(row.get("user_agent"))
            items.append(
                RecentSignInItem(
                    id=int(row["id"]),
                    user_id=uid,
                    name=_display_name(profile),
                    email=_blank(profile.get("email")),
                    signed_in_at=_parse_dt(row["created_at"]),
                    method=_method_label(row.get("method")),
                    device=_device_from_ua(ua),
                    user_agent=ua,
                )
            )
        return items

    @staticmethod
    def top_pages(days: int = 30, limit: int = 15) -> List[PathViews]:
        admin = get_supabase_admin()
        since = _since_days(days)
        try:
            res = admin.rpc(
                "top_pages",
                {"p_since": since.isoformat(), "p_limit": limit},
            ).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        return [
            PathViews(
                path=str(row.get("path") or ""),
                views=int(row.get("views") or 0),
                users=int(row.get("users") or 0),
            )
            for row in (res.data or [])
        ]

    @staticmethod
    def top_users(days: int = 30, limit: int = 15) -> List[UserViews]:
        admin = get_supabase_admin()
        since = _since_days(days)
        try:
            res = admin.rpc(
                "top_page_viewers",
                {"p_since": since.isoformat(), "p_limit": limit},
            ).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        rows = res.data or []
        profiles = _profiles_by_ids([str(r["user_id"]) for r in rows if r.get("user_id")])
        items: List[UserViews] = []
        for row in rows:
            uid = str(row["user_id"])
            profile = profiles.get(uid, {})
            items.append(
                UserViews(
                    user_id=uid,
                    name=_display_name(profile),
                    email=_blank(profile.get("email")),
                    views=int(row.get("views") or 0),
                )
            )
        return items
