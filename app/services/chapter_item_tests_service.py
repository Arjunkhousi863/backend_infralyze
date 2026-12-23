from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.security import CurrentUser
from app.core.supabase import get_supabase_admin, get_supabase_user_client
from app.schemas.chapter_item_tests import (
    ChapterItemMaterialTestsResponse,
    ChapterItemTestCreateRequest,
    ChapterItemTestDeleteResponse,
    ChapterItemTestGroup,
    ChapterItemTestReplaceRequest,
    ChapterItemTestsGroupedResponse,
    ChapterItemTestUpdateRequest,
)
from app.schemas.chapter_items import ChapterItemTestResponse
from app.schemas.test_refs import TestMaterialResponse
from app.services.test_refs_service import (
    construction_operations_service,
    test_materials_service,
)

_TEST_LINK_SELECT = "*, tests(test_name, test_type, test_method, test_on, test_material)"


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _blank_to_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _as_list(value: Any) -> List[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def _test_fields(row: Dict[str, Any]) -> Dict[str, Any]:
    test = row.get("tests") or {}
    if isinstance(test, list):
        test = test[0] if test else {}
    if not isinstance(test, dict):
        test = {}
    return {
        "test_name": _blank_to_none(test.get("test_name")),
        "test_type": _blank_to_none(test.get("test_type")),
        "test_method": _blank_to_none(test.get("test_method")),
        "test_on": _blank_to_none(test.get("test_on")),
        "test_material": _as_list(test.get("test_material")),
    }


def to_test_response(row: Dict[str, Any]) -> ChapterItemTestResponse:
    test = _test_fields(row)
    return ChapterItemTestResponse(
        id=str(row["id"]),
        chapter_item_id=str(row["chapter_item_id"]),
        test_id=str(row["test_id"]),
        test_name=test["test_name"],
        test_type=test["test_type"],
        test_method=test["test_method"],
        test_on=test["test_on"],
        test_material=test["test_material"],
        frequency=_blank_to_none(row.get("frequency")),
        acceptance_criteria=_blank_to_none(row.get("acceptance_criteria")),
        reference=_blank_to_none(row.get("reference")),
        remark=_blank_to_none(row.get("remark")),
        group_value=_blank_to_none(row.get("group_value")),
        sort_order=int(row.get("sort_order") or 0),
        data_version=int(row.get("data_version") or 1),
        created_at=_parse_dt(row["created_at"]),
    )


def load_tests_for_items(
    item_ids: List[str],
    data_version: Optional[int] = None,
) -> Dict[str, List[ChapterItemTestResponse]]:
    if not item_ids:
        return {}
    admin = get_supabase_admin()
    grouped: Dict[str, List[ChapterItemTestResponse]] = {
        item_id: [] for item_id in item_ids
    }
    unique_ids = list(dict.fromkeys(item_ids))
    chunk_size = 100
    try:
        for i in range(0, len(unique_ids), chunk_size):
            chunk = unique_ids[i : i + chunk_size]
            query = (
                admin.table("chapter_item_tests")
                .select(_TEST_LINK_SELECT)
                .in_("chapter_item_id", chunk)
                .order("sort_order", desc=False)
                .order("created_at", desc=False)
            )
            if data_version is not None:
                query = query.eq("data_version", data_version)
            rows = query.execute().data or []
            for row in rows:
                item_id = str(row["chapter_item_id"])
                if item_id not in grouped:
                    grouped[item_id] = []
                grouped[item_id].append(to_test_response(row))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return grouped


def _require_chapter_item(item_id: str) -> Dict[str, Any]:
    admin = get_supabase_admin()
    try:
        res = (
            admin.table("chapter_items")
            .select("id, title, data_version")
            .eq("id", item_id)
            .maybe_single()
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if res is None or not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chapter item not found.",
        )
    return res.data


def _require_test(test_id: str) -> None:
    admin = get_supabase_admin()
    try:
        res = (
            admin.table("tests")
            .select("id")
            .eq("id", test_id)
            .maybe_single()
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if res is None or not res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test not found.",
        )


def _raise_write_error(exc: Exception) -> None:
    detail = str(exc)
    lowered = detail.lower()
    if "chapter_item_tests_chapter_item_id_test_id_group_value_key" in lowered or (
        "duplicate" in lowered and "group_value" in lowered
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This test is already linked to the item for that group.",
        )
    if "chapter_item_tests_test_id_fkey" in lowered:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Test not found.",
        )
    if "chapter_item_tests_chapter_item_id_fkey" in lowered:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chapter item not found.",
        )
    if "permission denied" in lowered or "42501" in lowered:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def standard_material_lookup() -> Dict[str, Any]:
    standard_rows = test_materials_service.list_all(is_standard=True)
    non_standard_names = set(test_materials_service.list_names(is_standard=False))
    operation_names = set(construction_operations_service.list_names())
    standard_by_name = {row.name: row for row in standard_rows}
    return {
        "standard_by_name": standard_by_name,
        "standard_names": set(standard_by_name),
        "non_standard_names": non_standard_names,
        "operation_names": operation_names,
    }


def _is_hidden_non_standard_material(
    group_value: Optional[str],
    lookup: Dict[str, Any],
) -> bool:
    if not group_value:
        return False
    if group_value in lookup["standard_names"]:
        return False
    if group_value in lookup["operation_names"]:
        return False
    return group_value in lookup["non_standard_names"]


def filter_standard_material_tests(
    tests: List[ChapterItemTestResponse],
    lookup: Optional[Dict[str, Any]] = None,
) -> List[ChapterItemTestResponse]:
    resolved = lookup or standard_material_lookup()
    return [
        test
        for test in tests
        if not _is_hidden_non_standard_material(test.group_value, resolved)
    ]


def _group_tests(tests: List[ChapterItemTestResponse]) -> List[ChapterItemTestGroup]:
    buckets: "OrderedDict[Optional[str], List[ChapterItemTestResponse]]" = OrderedDict()
    for test in tests:
        key = test.group_value
        if key not in buckets:
            buckets[key] = []
        buckets[key].append(test)
    return [
        ChapterItemTestGroup(group_value=group_value, tests=rows)
        for group_value, rows in buckets.items()
    ]


class ChapterItemTestsService:
    @staticmethod
    def list_for_item(
        item_id: str,
        data_version: Optional[int] = None,
        group_value: Optional[str] = None,
        standard_only: bool = False,
    ) -> List[ChapterItemTestResponse]:
        _require_chapter_item(item_id)
        admin = get_supabase_admin()
        query = (
            admin.table("chapter_item_tests")
            .select(_TEST_LINK_SELECT)
            .eq("chapter_item_id", item_id)
            .order("sort_order", desc=False)
            .order("created_at", desc=False)
        )
        if data_version is not None:
            query = query.eq("data_version", data_version)
        if group_value is not None:
            query = query.eq("group_value", group_value)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        tests = [to_test_response(row) for row in rows]
        if standard_only:
            return filter_standard_material_tests(tests)
        return tests

    @staticmethod
    def list_grouped(
        item_id: str,
        data_version: Optional[int] = None,
        standard_only: bool = False,
    ) -> ChapterItemTestsGroupedResponse:
        tests = ChapterItemTestsService.list_for_item(
            item_id,
            data_version=data_version,
            standard_only=standard_only,
        )
        return ChapterItemTestsGroupedResponse(
            chapter_item_id=item_id,
            groups=_group_tests(tests),
        )

    @staticmethod
    def list_standard_materials_for_item(item_id: str) -> List[TestMaterialResponse]:
        item = _require_chapter_item(item_id)
        lookup = standard_material_lookup()
        standard_by_name: Dict[str, TestMaterialResponse] = lookup["standard_by_name"]

        admin = get_supabase_admin()
        try:
            item_row = (
                admin.table("chapter_items")
                .select("material")
                .eq("id", item_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        item_materials = []
        if item_row is not None and item_row.data:
            item_materials = _as_list(item_row.data.get("material"))

        tests = ChapterItemTestsService.list_for_item(
            item_id,
            data_version=int(item.get("data_version") or 1),
            standard_only=True,
        )
        names: List[str] = []
        seen = set()
        for name in item_materials + [
            test.group_value for test in tests if test.group_value
        ]:
            if name in seen or name not in standard_by_name:
                continue
            seen.add(name)
            names.append(name)
        return [standard_by_name[name] for name in names]

    @staticmethod
    def list_tests_for_material(
        item_id: str,
        material: str,
        data_version: Optional[int] = None,
    ) -> ChapterItemMaterialTestsResponse:
        selected = (material or "").strip()
        if not selected:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide a material name.",
            )
        lookup = standard_material_lookup()
        is_standard = selected in lookup["standard_names"]
        if _is_hidden_non_standard_material(selected, lookup):
            _require_chapter_item(item_id)
            return ChapterItemMaterialTestsResponse(
                chapter_item_id=item_id,
                material=selected,
                is_standard=False,
                tests=[],
            )
        tests = ChapterItemTestsService.list_for_item(
            item_id,
            data_version=data_version,
            group_value=selected,
            standard_only=True,
        )
        return ChapterItemMaterialTestsResponse(
            chapter_item_id=item_id,
            material=selected,
            is_standard=is_standard,
            tests=tests,
        )

    @staticmethod
    def get_by_id(link_id: str) -> ChapterItemTestResponse:
        admin = get_supabase_admin()
        try:
            res = (
                admin.table("chapter_item_tests")
                .select(_TEST_LINK_SELECT)
                .eq("id", link_id)
                .maybe_single()
                .execute()
            )
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if res is None or not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter item test not found.",
            )
        return to_test_response(res.data)

    @staticmethod
    def create(
        item_id: str,
        body: ChapterItemTestCreateRequest,
        user: CurrentUser,
    ):
        item = _require_chapter_item(item_id)
        test_id = str(body.test_id)
        _require_test(test_id)
        payload = {
            "chapter_item_id": item_id,
            "test_id": test_id,
            "group_value": body.group_value,
            "frequency": body.frequency,
            "acceptance_criteria": body.acceptance_criteria,
            "reference": body.reference,
            "remark": body.remark,
            "sort_order": body.sort_order,
            "data_version": body.data_version or int(item.get("data_version") or 1),
        }

        if user.role == "maintainer":
            from app.core.change_review import queue_if_maintainer

            queued = queue_if_maintainer(
                user,
                table_name="chapter_item_tests",
                action="insert",
                new_data=payload,
                summary=body.group_value or str(item.get("title") or ""),
            )
            if queued:
                return queued

        admin = get_supabase_admin()
        try:
            res = admin.table("chapter_item_tests").insert(payload).execute()
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Chapter item test was not saved.",
            )
        return ChapterItemTestsService.get_by_id(str(res.data[0]["id"]))

    @staticmethod
    def update(
        link_id: str,
        body: ChapterItemTestUpdateRequest,
        user: CurrentUser,
    ):
        current = ChapterItemTestsService.get_by_id(link_id)
        updates = body.model_dump(exclude_unset=True, mode="json")
        if "test_id" in updates and updates["test_id"] is not None:
            updates["test_id"] = str(updates["test_id"])
            _require_test(updates["test_id"])
        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field to update.",
            )

        if user.role == "maintainer":
            from app.core.change_review import queue_if_maintainer

            queued = queue_if_maintainer(
                user,
                table_name="chapter_item_tests",
                action="update",
                record_id=link_id,
                new_data=updates,
                summary=current.test_name or current.group_value,
            )
            if queued:
                return queued

        admin = get_supabase_admin()
        try:
            res = (
                admin.table("chapter_item_tests")
                .update(updates)
                .eq("id", link_id)
                .execute()
            )
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter item test not found.",
            )
        return ChapterItemTestsService.get_by_id(link_id)

    @staticmethod
    def delete(link_id: str, user: CurrentUser):
        current = ChapterItemTestsService.get_by_id(link_id)
        if user.role == "maintainer":
            from app.core.change_review import queue_if_maintainer

            queued = queue_if_maintainer(
                user,
                table_name="chapter_item_tests",
                action="delete",
                record_id=link_id,
                summary=current.test_name or current.group_value,
            )
            if queued:
                return queued

        admin = get_supabase_admin()
        try:
            res = (
                admin.table("chapter_item_tests").delete().eq("id", link_id).execute()
            )
        except Exception as exc:
            _raise_write_error(exc)
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chapter item test not found.",
            )
        return ChapterItemTestDeleteResponse(
            message="Chapter item test deleted.",
            id=link_id,
        )

    @staticmethod
    def replace_all(
        item_id: str,
        body: ChapterItemTestReplaceRequest,
        user: CurrentUser,
    ):
        """
        Replace every linked test for an item.
        Uses replace_chapter_item_tests RPC so admins apply immediately and
        maintainers file a pending 'replace' change request.
        """
        item = _require_chapter_item(item_id)
        rows_payload = []
        for index, row in enumerate(body.rows):
            test_id = str(row.test_id)
            _require_test(test_id)
            rows_payload.append(
                {
                    "test_id": test_id,
                    "group_value": row.group_value,
                    "sort_order": row.sort_order if row.sort_order is not None else index,
                    "frequency": row.frequency,
                    "acceptance_criteria": row.acceptance_criteria,
                    "reference": row.reference,
                    "remark": row.remark,
                }
            )

        client = get_supabase_user_client(user.access_token)
        try:
            client.rpc(
                "replace_chapter_item_tests",
                {"p_item": item_id, "p_rows": rows_payload},
            ).execute()
        except Exception as exc:
            _raise_write_error(exc)

        if user.role == "maintainer":
            # Divert path files a pending replace request; return that row.
            admin = get_supabase_admin()
            try:
                pending = (
                    admin.table("change_requests")
                    .select("*")
                    .eq("table_name", "chapter_item_tests")
                    .eq("action", "replace")
                    .eq("record_id", item_id)
                    .eq("requested_by", user.id)
                    .eq("status", "pending")
                    .order("created_at", desc=True)
                    .limit(1)
                    .execute()
                    .data
                    or []
                )
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                )
            if pending:
                from app.services.change_requests_service import ChangeRequestsService

                return ChangeRequestsService.get_by_id(str(pending[0]["id"]), user)

        return ChapterItemTestsService.list_grouped(
            item_id,
            data_version=int(item.get("data_version") or 1),
        )
