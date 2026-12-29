from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

PlanAccessSection = Literal[
    "sors",
    "chapters",
    "chapter_items",
    "circulars",
    "tests",
    "labs",
    "acceptance_criteria",
]
PlanAccessScope = Literal["section", "partial"]
PlanAccessResourceType = Literal[
    "project_category",
    "chapter",
    "chapter_item",
    "circular",
    "test",
    "lab",
    "acceptance_criteria",
]

PLAN_ACCESS_SECTIONS: tuple[str, ...] = (
    "sors",
    "chapters",
    "chapter_items",
    "circulars",
    "tests",
    "labs",
    "acceptance_criteria",
)


class PlanAccessRuleInput(BaseModel):
    section: PlanAccessSection
    scope: PlanAccessScope
    resource_ids: List[str] = Field(default_factory=list)

    @field_validator("resource_ids")
    @classmethod
    def unique_ids(cls, value: List[str]) -> List[str]:
        cleaned: List[str] = []
        seen = set()
        for item in value:
            resource_id = str(item).strip()
            if not resource_id or resource_id in seen:
                continue
            seen.add(resource_id)
            cleaned.append(resource_id)
        return cleaned

    @model_validator(mode="after")
    def check_scope_ids(self) -> "PlanAccessRuleInput":
        if self.scope == "section" and self.resource_ids:
            raise ValueError("Whole-section rules must not include resource_ids")
        if self.scope == "partial" and not self.resource_ids:
            raise ValueError("Partial rules need at least one resource_id")
        return self


class PlanAccessUpdateRequest(BaseModel):
    rules: List[PlanAccessRuleInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_sections(self) -> "PlanAccessUpdateRequest":
        sections = [rule.section for rule in self.rules]
        if len(sections) != len(set(sections)):
            raise ValueError("Each section can appear only once per plan")
        return self


class UnlockPlanResponse(BaseModel):
    id: str
    code: Optional[str] = None
    name: Optional[str] = None
    price_paise: int = 0
    price_inr: float = 0


class PlanAccessItemResponse(BaseModel):
    resource_id: str
    resource_type: PlanAccessResourceType
    label: Optional[str] = None


class PlanAccessRuleResponse(BaseModel):
    id: str
    plan_id: str
    section: PlanAccessSection
    scope: PlanAccessScope
    items: List[PlanAccessItemResponse] = Field(default_factory=list)


class PlanAccessResponse(BaseModel):
    plan_id: str
    plan_code: Optional[str] = None
    plan_name: Optional[str] = None
    unlocks_versions: List[int] = Field(default_factory=list)
    rules: List[PlanAccessRuleResponse] = Field(default_factory=list)


class PlanAccessCatalogResponse(BaseModel):
    sections: List[str] = Field(default_factory=lambda: list(PLAN_ACCESS_SECTIONS))
    plans: List[PlanAccessResponse] = Field(default_factory=list)


class PlanAccessOption(BaseModel):
    id: str
    label: str
    resource_type: PlanAccessResourceType
    parent_id: Optional[str] = None
    parent_label: Optional[str] = None


class PlanAccessOptionsResponse(BaseModel):
    sections: List[str] = Field(default_factory=lambda: list(PLAN_ACCESS_SECTIONS))
    options: Dict[str, List[PlanAccessOption]] = Field(default_factory=dict)
