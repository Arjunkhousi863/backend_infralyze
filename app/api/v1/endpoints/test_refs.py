from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.permissions import require_permission
from app.core.security import CurrentUser
from app.schemas.test_refs import (
    TestMaterialCreateRequest,
    TestMaterialResponse,
    TestMaterialUpdateRequest,
    TestRefCreateRequest,
    TestRefDeleteResponse,
    TestRefResponse,
    TestRefUpdateRequest,
)
from app.services.test_refs_service import (
    construction_operations_service,
    test_materials_service,
    test_on_options_service,
    test_types_service,
)

test_types_router = APIRouter(prefix="/test-types", tags=["Test Types"])
test_materials_router = APIRouter(prefix="/test-materials", tags=["Test Materials"])
construction_operations_router = APIRouter(
    prefix="/construction-operations",
    tags=["Construction Operations"],
)
test_on_router = APIRouter(prefix="/test-on", tags=["Test On"])


# ---------- Test Types (admin) ----------

@test_types_router.get("/admin", response_model=List[TestRefResponse])
def admin_list_test_types(
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: list test types ordered by sort_order."""
    return test_types_service.list_all()


@test_types_router.get("/admin/{type_id}", response_model=TestRefResponse)
def admin_get_test_type(
    type_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: get one test type."""
    return test_types_service.get_by_id(str(type_id))


@test_types_router.post("/admin", response_model=TestRefResponse)
def admin_create_test_type(
    body: TestRefCreateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: create a test type. Name must be unique."""
    return test_types_service.create(body)


@test_types_router.patch("/admin/{type_id}", response_model=TestRefResponse)
def admin_update_test_type(
    type_id: UUID,
    body: TestRefUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: update test type name and/or sort_order. Name updates cascade to tests."""
    return test_types_service.update(str(type_id), body)


@test_types_router.delete("/admin/{type_id}", response_model=TestRefDeleteResponse)
def admin_delete_test_type(
    type_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: delete a test type. Fails if tests still reference it."""
    return test_types_service.delete(str(type_id))


# ---------- Test Materials (admin) ----------

@test_materials_router.get("/admin", response_model=List[TestMaterialResponse])
def admin_list_test_materials(
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: list test materials ordered by sort_order."""
    return test_materials_service.list_all()


@test_materials_router.get("/admin/{material_id}", response_model=TestMaterialResponse)
def admin_get_test_material(
    material_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: get one test material."""
    return test_materials_service.get_by_id(str(material_id))


@test_materials_router.post("/admin", response_model=TestMaterialResponse)
def admin_create_test_material(
    body: TestMaterialCreateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: create a test material. Name must be unique. is_standard defaults to true."""
    return test_materials_service.create(body)


@test_materials_router.patch("/admin/{material_id}", response_model=TestMaterialResponse)
def admin_update_test_material(
    material_id: UUID,
    body: TestMaterialUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: update material name, sort_order, and/or is_standard. Name updates cascade."""
    return test_materials_service.update(str(material_id), body)


@test_materials_router.delete("/admin/{material_id}", response_model=TestRefDeleteResponse)
def admin_delete_test_material(
    material_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: delete a test material. Fails if tests or chapter items still reference it."""
    return test_materials_service.delete(str(material_id))


# ---------- Construction Operations (admin) ----------

@construction_operations_router.get("/admin", response_model=List[TestRefResponse])
def admin_list_construction_operations(
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: list construction operations ordered by sort_order."""
    return construction_operations_service.list_all()


@construction_operations_router.get("/admin/{operation_id}", response_model=TestRefResponse)
def admin_get_construction_operation(
    operation_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: get one construction operation."""
    return construction_operations_service.get_by_id(str(operation_id))


@construction_operations_router.post("/admin", response_model=TestRefResponse)
def admin_create_construction_operation(
    body: TestRefCreateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: create a construction operation. Name must be unique."""
    return construction_operations_service.create(body)


@construction_operations_router.patch("/admin/{operation_id}", response_model=TestRefResponse)
def admin_update_construction_operation(
    operation_id: UUID,
    body: TestRefUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: update operation name and/or sort_order. Name updates cascade."""
    return construction_operations_service.update(str(operation_id), body)


@construction_operations_router.delete(
    "/admin/{operation_id}",
    response_model=TestRefDeleteResponse,
)
def admin_delete_construction_operation(
    operation_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: delete a construction operation. Fails if still referenced."""
    return construction_operations_service.delete(str(operation_id))


# ---------- Test On (admin) ----------

@test_on_router.get("/admin", response_model=List[TestRefResponse])
def admin_list_test_on_options(
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: list test-on options ordered by sort_order."""
    return test_on_options_service.list_all()


@test_on_router.get("/admin/{option_id}", response_model=TestRefResponse)
def admin_get_test_on_option(
    option_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: get one test-on option."""
    return test_on_options_service.get_by_id(str(option_id))


@test_on_router.post("/admin", response_model=TestRefResponse)
def admin_create_test_on_option(
    body: TestRefCreateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: create a test-on option. Name must be unique."""
    return test_on_options_service.create(body)


@test_on_router.patch("/admin/{option_id}", response_model=TestRefResponse)
def admin_update_test_on_option(
    option_id: UUID,
    body: TestRefUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: update test-on name and/or sort_order. Name updates cascade to tests."""
    return test_on_options_service.update(str(option_id), body)


@test_on_router.delete("/admin/{option_id}", response_model=TestRefDeleteResponse)
def admin_delete_test_on_option(
    option_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("test_refs.manage")),
):
    """Admin-only: delete a test-on option. Fails if tests still reference it."""
    return test_on_options_service.delete(str(option_id))
