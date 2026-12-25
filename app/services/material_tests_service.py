from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status

from app.core.supabase import get_supabase_admin
from app.schemas.material_tests import MaterialTestItem, MaterialTestsResponse
from app.schemas.test_refs import TestMaterialResponse
from app.services.test_refs_service import test_materials_service

_LINK_SELECT = (
    "chapter_item_id, test_id, group_value, frequency, acceptance_criteria, "
    "reference, remark, sort_order, data_version, created_at, "
    "tests(test_name, test_type, test_method, test_on, test_material, data_version)"
)
_PAGE_SIZE = 1000


def _normalize(value: Optional[str]) -> str:
    return " ".join((value or "").split()).lower()


def _blank_to_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def _joined_test(row: Dict[str, Any]) -> Dict[str, Any]:
    test = row.get("tests") or {}
    if isinstance(test, list):
        test = test[0] if test else {}
    return test if isinstance(test, dict) else {}


def _fetch_all(query_factory) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    offset = 0
    try:
        while True:
            page = (
                query_factory().range(offset, offset + _PAGE_SIZE - 1).execute().data or []
            )
            rows.extend(page)
            if len(page) < _PAGE_SIZE:
                return rows
            offset += _PAGE_SIZE
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _resolve_material(
    material: Optional[str],
    material_id: Optional[str],
) -> Optional[TestMaterialResponse]:
    rows: List[TestMaterialResponse] = test_materials_service.list_all()
    if material_id:
        return next((row for row in rows if row.id == material_id), None)
    needle = _normalize(material)
    return next((row for row in rows if _normalize(row.name) == needle), None)


class MaterialTestsService:
    @staticmethod
    def list_for_material(
        material: Optional[str] = None,
        material_id: Optional[str] = None,
        data_version: Optional[int] = None,
    ) -> MaterialTestsResponse:
        if not (material or "").strip() and not material_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide material or material_id.",
            )

        resolved = _resolve_material(material, material_id)
        if resolved is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Material not found.",
            )
        if not resolved.is_standard:
            return MaterialTestsResponse(
                material_id=resolved.id,
                material=resolved.name,
                is_standard=False,
                tests=[],
            )

        name = resolved.name
        admin = get_supabase_admin()

        def links_query():
            query = (
                admin.table("chapter_item_tests")
                .select(_LINK_SELECT)
                .eq("group_value", name)
                .order("sort_order", desc=False)
                .order("created_at", desc=False)
            )
            if data_version is not None:
                query = query.eq("data_version", data_version)
            return query

        def catalog_query():
            query = (
                admin.table("tests")
                .select("id, test_name, test_type, test_method, test_on, test_material, data_version")
                .contains("test_material", [name])
                .order("test_name", desc=False)
            )
            if data_version is not None:
                query = query.eq("data_version", data_version)
            return query

        merged: Dict[str, MaterialTestItem] = {}
        items_per_test: Dict[str, set] = {}

        for row in _fetch_all(links_query):
            test_id = str(row["test_id"])
            test = _joined_test(row)
            items_per_test.setdefault(test_id, set()).add(str(row["chapter_item_id"]))
            current = merged.get(test_id)
            if current is None:
                merged[test_id] = MaterialTestItem(
                    test_id=test_id,
                    test_name=_blank_to_none(test.get("test_name")) or "",
                    test_type=_blank_to_none(test.get("test_type")),
                    test_method=_blank_to_none(test.get("test_method")),
                    test_on=_blank_to_none(test.get("test_on")),
                    test_material=_as_list(test.get("test_material")),
                    frequency=_blank_to_none(row.get("frequency")),
                    acceptance_criteria=_blank_to_none(row.get("acceptance_criteria")),
                    reference=_blank_to_none(row.get("reference")),
                    remark=_blank_to_none(row.get("remark")),
                    group_value=name,
                    sort_order=int(row.get("sort_order") or 0),
                    data_version=int(row.get("data_version") or 1),
                )
                continue
            for field in ("frequency", "acceptance_criteria", "reference", "remark"):
                if not getattr(current, field):
                    setattr(current, field, _blank_to_none(row.get(field)))
            current.sort_order = min(current.sort_order, int(row.get("sort_order") or 0))

        linked = sorted(
            (item for item in merged.values() if item.test_name),
            key=lambda item: (item.sort_order, item.test_name.lower()),
        )
        for item in linked:
            item.linked_item_count = len(items_per_test.get(item.test_id, ()))

        catalog_only: List[MaterialTestItem] = []
        for row in _fetch_all(catalog_query):
            test_id = str(row["id"])
            if test_id in merged:
                continue
            catalog_only.append(
                MaterialTestItem(
                    test_id=test_id,
                    test_name=_blank_to_none(row.get("test_name")) or "",
                    test_type=_blank_to_none(row.get("test_type")),
                    test_method=_blank_to_none(row.get("test_method")),
                    test_on=_blank_to_none(row.get("test_on")),
                    test_material=_as_list(row.get("test_material")),
                    group_value=name,
                    data_version=int(row.get("data_version") or 1),
                )
            )

        tests = linked + [item for item in catalog_only if item.test_name]
        for index, item in enumerate(tests):
            item.sort_order = index

        return MaterialTestsResponse(
            material_id=resolved.id,
            material=name,
            is_standard=True,
            tests=tests,
        )
