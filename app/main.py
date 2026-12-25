from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse

from app.api.v1.router import api_router
from app.core.config import get_settings

settings = get_settings()
STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_tags=[
        {
            "name": "Public (App)",
            "description": "No login required. Prefer `/api/v1/public/*` for Android/iOS/web app integration.",
        },
        {
            "name": "User (App)",
            "description": "Requires Bearer token. Prefer `/api/v1/user/*` for logged-in app features.",
        },
        {"name": "Health", "description": "Service health check."},
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Auth-Error"],
)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok", "app": settings.APP_NAME, "env": settings.APP_ENV}


@app.get("/checkout", include_in_schema=False)
def checkout_page():
    return FileResponse(STATIC_DIR / "checkout.html")


@app.get("/admin/billing", include_in_schema=False)
def admin_billing_page():
    return FileResponse(STATIC_DIR / "admin-billing.html")


app.include_router(api_router, prefix="/api/v1")
