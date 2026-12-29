import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service")

from fastapi import HTTPException

from app.schemas.chapter_items import ChapterItemResponse
from app.schemas.circulars import CircularResponse
from app.services.plan_access_service import (
    AccessContext,
    _Rule,
    filter_accessible,
    filter_chapter_items,
    require_accessible,
)


NOW = datetime.now(timezone.utc)
PLAN = {
    "id": "plan-1",
    "code": "roads_circulars",
    "name": "Roads Circulars",
    "price_paise": 49900,
    "unlocks_versions": [1],
    "is_default": False,
}


def circular() -> CircularResponse:
    return CircularResponse(
        id="circ-1",
        title="Road safety",
        circular_date=NOW.date(),
        category="Roads",
        issued_by="MPPWD",
        description="Secret body",
        description_json={"type": "doc"},
        notify_push=False,
        file_path="user/file.pdf",
        file_name="file.pdf",
        file_url="https://example.com/view",
        download_url="https://example.com/download",
        uploaded_by="user-1",
        created_at=NOW,
        data_version=1,
    )


def chapter_item() -> ChapterItemResponse:
    return ChapterItemResponse(
        id="item-1",
        chapter_id="chapter-1",
        item_number="1.1",
        title="Earthwork",
        description="Full description",
        rate=125.5,
        sort_order=1,
        data_version=1,
        created_at=NOW,
        tests=[],
    )


def context(*, owned: bool = False, bypass: bool = False) -> AccessContext:
    return AccessContext(
        user_id="user-1",
        role="admin" if bypass else "consumer",
        bypass=bypass,
        owned_plan_ids={"plan-1"} if owned else set(),
        versions_by_cat={"global": {1}},
        rules=[
            _Rule(
                plan_id="plan-1",
                section="circulars",
                scope="partial",
                resource_ids={"circ-1"},
            ),
            _Rule(
                plan_id="plan-1",
                section="sors",
                scope="partial",
                resource_ids={"item-1"},
            ),
        ],
        plans_by_id={"plan-1": PLAN},
        chapter_category={"chapter-1": "cat-1"},
    )


class LockedListRowsTests(unittest.TestCase):
    def test_locked_circular_stays_in_list_without_file_urls(self):
        rows = filter_accessible(context(), "circulars", [circular()])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertTrue(row.locked)
        self.assertEqual(row.title, "Road safety")
        self.assertIsNone(row.description)
        self.assertIsNone(row.file_url)
        self.assertIsNone(row.download_url)
        self.assertEqual(row.file_path, "")
        self.assertEqual(row.plans[0].code, "roads_circulars")
        self.assertEqual(row.plans[0].price_inr, 499.0)

    def test_owned_circular_keeps_file_urls(self):
        row = filter_accessible(context(owned=True), "circulars", [circular()])[0]
        self.assertFalse(row.locked)
        self.assertEqual(row.plans, [])
        self.assertEqual(row.download_url, "https://example.com/download")
        self.assertEqual(row.description, "Secret body")

    def test_admin_sees_unlocked_rows(self):
        row = filter_accessible(context(bypass=True), "circulars", [circular()])[0]
        self.assertFalse(row.locked)
        self.assertEqual(row.file_url, "https://example.com/view")

    def test_locked_chapter_item_strips_rate_and_tests(self):
        row = filter_chapter_items(context(), [chapter_item()])[0]
        self.assertTrue(row.locked)
        self.assertEqual(row.item_number, "1.1")
        self.assertIsNone(row.rate)
        self.assertIsNone(row.description)
        self.assertEqual(row.tests, [])
        self.assertEqual(row.plans[0].id, "plan-1")

    def test_detail_still_requires_plan(self):
        with self.assertRaises(HTTPException) as ctx:
            require_accessible(context(), "circulars", circular())
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.detail["code"], "PLAN_REQUIRED")
        self.assertEqual(ctx.exception.detail["plans"][0]["id"], "plan-1")

    def test_open_row_is_not_locked(self):
        open_row = circular().model_copy(update={"id": "circ-open"})
        row = filter_accessible(context(), "circulars", [open_row])[0]
        self.assertFalse(row.locked)
        self.assertEqual(row.file_url, "https://example.com/view")


if __name__ == "__main__":
    unittest.main()
