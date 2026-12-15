from fastapi import APIRouter

from app.api.v1.endpoints.acceptance_criteria import router as acceptance_criteria_router
from app.api.v1.endpoints.analytics import router as analytics_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.billing import router as billing_router
from app.api.v1.endpoints.change_requests import router as change_requests_router
from app.api.v1.endpoints.chapter_item_tests import router as chapter_item_tests_router
from app.api.v1.endpoints.chapter_items import router as chapter_items_router
from app.api.v1.endpoints.chapters import router as chapters_router
from app.api.v1.endpoints.circular_refs import categories_router, issuers_router
from app.api.v1.endpoints.circulars import router as circulars_router
from app.api.v1.endpoints.contact_messages import router as contact_messages_router
from app.api.v1.endpoints.feedback import router as feedback_router
from app.api.v1.endpoints.important_links import router as important_links_router
from app.api.v1.endpoints.labs import router as labs_router
from app.api.v1.endpoints.project_categories import router as project_categories_router
from app.api.v1.endpoints.public_app import router as public_app_router
from app.api.v1.endpoints.quiz import router as quiz_router
from app.api.v1.endpoints.role_permissions import router as role_permissions_router
from app.api.v1.endpoints.test_refs import (
    construction_operations_router,
    test_materials_router,
    test_on_router,
    test_types_router,
)
from app.api.v1.endpoints.tests import router as tests_router
from app.api.v1.endpoints.user_app import router as user_app_router
from app.api.v1.endpoints.users import router as users_router

api_router = APIRouter()

# ---------- App-facing namespaces (Android / iOS / web client) ----------
# Prefer these for new app integration. Existing resource routes below stay for
# the admin panel and backward compatibility.
api_router.include_router(public_app_router, prefix="/public")
api_router.include_router(user_app_router, prefix="/user")

# ---------- Existing resource routers (admin + legacy paths) ----------
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(role_permissions_router)
api_router.include_router(change_requests_router)
api_router.include_router(analytics_router)
api_router.include_router(billing_router)
api_router.include_router(feedback_router)
api_router.include_router(important_links_router)
api_router.include_router(contact_messages_router)
api_router.include_router(quiz_router)
api_router.include_router(categories_router)
api_router.include_router(issuers_router)
api_router.include_router(circulars_router)
api_router.include_router(project_categories_router)
api_router.include_router(chapters_router)
# Register tests routes before chapter_items so /{item_id}/tests wins cleanly.
api_router.include_router(chapter_item_tests_router)
api_router.include_router(chapter_items_router)
api_router.include_router(labs_router)
api_router.include_router(test_types_router)
api_router.include_router(test_materials_router)
api_router.include_router(construction_operations_router)
api_router.include_router(test_on_router)
api_router.include_router(tests_router)
api_router.include_router(acceptance_criteria_router)
