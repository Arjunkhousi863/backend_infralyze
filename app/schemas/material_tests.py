from typing import List, Optional

from pydantic import BaseModel, Field


class MaterialTestItem(BaseModel):
    test_id: str
    test_name: str
    test_type: Optional[str] = None
    test_method: Optional[str] = None
    test_on: Optional[str] = None
    test_material: List[str] = Field(default_factory=list)
    frequency: Optional[str] = None
    acceptance_criteria: Optional[str] = None
    reference: Optional[str] = None
    remark: Optional[str] = None
    group_value: str
    sort_order: int = 0
    data_version: int = 1
    linked_item_count: int = 0


class MaterialTestsResponse(BaseModel):
    """All tests for one standard material, merged across SOR chapter items."""

    material_id: Optional[str] = None
    material: str
    is_standard: bool
    tests: List[MaterialTestItem] = Field(default_factory=list)
