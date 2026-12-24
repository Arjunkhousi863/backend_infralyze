from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.permissions import require_permission
from app.core.security import CurrentUser
from app.schemas.circular_refs import (
    CircularRefCreateRequest,
    CircularRefDeleteResponse,
    CircularRefResponse,
    CircularRefUpdateRequest,
)
from app.services.circular_refs_service import (
    circular_categories_service,
    circular_issuers_service,
)

categories_router = APIRouter(prefix="/circular-categories", tags=["Circular Categories"])
issuers_router = APIRouter(prefix="/circular-issuers", tags=["Circular Issuers"])


# ---------- Circular Categories (admin) ----------

@categories_router.get("/admin", response_model=List[CircularRefResponse])
def admin_list_circular_categories(
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: list circular categories ordered by sort_order."""
    return circular_categories_service.list_all()


@categories_router.get("/admin/{category_id}", response_model=CircularRefResponse)
def admin_get_circular_category(
    category_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: get one circular category."""
    return circular_categories_service.get_by_id(str(category_id))


@categories_router.post("/admin", response_model=CircularRefResponse)
def admin_create_circular_category(
    body: CircularRefCreateRequest,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: create a circular category. Name must be unique."""
    return circular_categories_service.create(body)


@categories_router.patch("/admin/{category_id}", response_model=CircularRefResponse)
def admin_update_circular_category(
    category_id: UUID,
    body: CircularRefUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: update category name and/or sort_order. Name updates cascade to circulars."""
    return circular_categories_service.update(str(category_id), body)


@categories_router.delete("/admin/{category_id}", response_model=CircularRefDeleteResponse)
def admin_delete_circular_category(
    category_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: delete a circular category. Fails if circulars still reference it."""
    return circular_categories_service.delete(str(category_id))


# ---------- Circular Issuers (admin) ----------

@issuers_router.get("/admin", response_model=List[CircularRefResponse])
def admin_list_circular_issuers(
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: list circular issuers ordered by sort_order."""
    return circular_issuers_service.list_all()


@issuers_router.get("/admin/{issuer_id}", response_model=CircularRefResponse)
def admin_get_circular_issuer(
    issuer_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: get one circular issuer."""
    return circular_issuers_service.get_by_id(str(issuer_id))


@issuers_router.post("/admin", response_model=CircularRefResponse)
def admin_create_circular_issuer(
    body: CircularRefCreateRequest,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: create a circular issuer. Name must be unique."""
    return circular_issuers_service.create(body)


@issuers_router.patch("/admin/{issuer_id}", response_model=CircularRefResponse)
def admin_update_circular_issuer(
    issuer_id: UUID,
    body: CircularRefUpdateRequest,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: update issuer name and/or sort_order. Name updates cascade to circulars."""
    return circular_issuers_service.update(str(issuer_id), body)


@issuers_router.delete("/admin/{issuer_id}", response_model=CircularRefDeleteResponse)
def admin_delete_circular_issuer(
    issuer_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("circular_refs.manage")),
):
    """Admin-only: delete a circular issuer. Fails if circulars still reference it."""
    return circular_issuers_service.delete(str(issuer_id))
