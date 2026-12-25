import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings
from app.core.supabase import get_supabase_admin
from app.schemas.circulars import (
    CircularCreateRequest,
    CircularDeleteResponse,
    CircularResponse,
    CircularUpdateRequest,
)

CIRCULARS_BUCKET = "circulars"
MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB
SIGNED_URL_TTL_SECONDS = 3600
# Must stay well below SIGNED_URL_TTL_SECONDS so cached URLs remain valid after being served.
SIGNED_URL_CACHE_SECONDS = 50 * 60
SIGNED_URL_CACHE_MAX = 5000

_signed_url_cache: Dict[Tuple[str, bool], Tuple[str, float]] = {}
_signed_url_cache_lock = threading.Lock()
_signing_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="circular-sign")


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _parse_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _parse_json(value: Any) -> Optional[Any]:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value))
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def _file_name(file_path: Optional[str]) -> Optional[str]:
    if not file_path:
        return None
    name = file_path.replace("\\", "/").rstrip("/").split("/")[-1]
    return name or None


def _normalize_signed_url(signed: Optional[str]) -> Optional[str]:
    if not signed:
        return None
    signed = str(signed)
    if signed.startswith("http://") or signed.startswith("https://"):
        return signed
    base = get_settings().SUPABASE_URL.rstrip("/")
    if signed.startswith("/"):
        return f"{base}/storage/v1{signed}" if not signed.startswith("/storage/") else f"{base}{signed}"
    return f"{base}/storage/v1/{signed.lstrip('/')}"


def _cached_url(file_path: str, download: bool) -> Optional[str]:
    entry = _signed_url_cache.get((file_path, download))
    if entry is None or entry[1] <= time.monotonic():
        return None
    return entry[0]


def _cache_url(file_path: str, download: bool, url: Optional[str]) -> None:
    if not url:
        return
    with _signed_url_cache_lock:
        if len(_signed_url_cache) >= SIGNED_URL_CACHE_MAX:
            now = time.monotonic()
            for key in [k for k, (_, exp) in _signed_url_cache.items() if exp <= now]:
                _signed_url_cache.pop(key, None)
            if len(_signed_url_cache) >= SIGNED_URL_CACHE_MAX:
                _signed_url_cache.clear()
        _signed_url_cache[(file_path, download)] = (
            url,
            time.monotonic() + SIGNED_URL_CACHE_SECONDS,
        )


def _signed_url(file_path: Optional[str], *, download: bool = False) -> Optional[str]:
    if not file_path:
        return None
    cached = _cached_url(file_path, download)
    if cached:
        return cached
    url = _create_signed_url(file_path, download=download)
    _cache_url(file_path, download, url)
    return url


def _create_signed_url(file_path: str, *, download: bool = False) -> Optional[str]:
    admin = get_supabase_admin()
    options = {"download": True} if download else None
    try:
        result = admin.storage.from_(CIRCULARS_BUCKET).create_signed_url(
            file_path,
            SIGNED_URL_TTL_SECONDS,
            options,
        )
    except Exception:
        return None
    if not isinstance(result, dict):
        return None
    signed = result.get("signedURL") or result.get("signedUrl") or result.get("signed_url")
    return _normalize_signed_url(signed)


def _signed_url_map(paths: List[str], *, download: bool = False) -> Dict[str, Optional[str]]:
    unique = [path for path in dict.fromkeys(paths) if path]
    if not unique:
        return {}

    mapping: Dict[str, Optional[str]] = {}
    missing: List[str] = []
    for path in unique:
        cached = _cached_url(path, download)
        if cached:
            mapping[path] = cached
        else:
            missing.append(path)
    if not missing:
        return mapping
    if len(missing) == 1:
        mapping[missing[0]] = _signed_url(missing[0], download=download)
        return mapping

    admin = get_supabase_admin()
    options = {"download": True} if download else None
    try:
        rows = admin.storage.from_(CIRCULARS_BUCKET).create_signed_urls(
            missing,
            SIGNED_URL_TTL_SECONDS,
            options,
        )
    except Exception:
        for path in missing:
            mapping[path] = _signed_url(path, download=download)
        return mapping

    for index, item in enumerate(rows or []):
        if not isinstance(item, dict):
            continue
        path = item.get("path") or (missing[index] if index < len(missing) else None)
        if not path:
            continue
        signed = item.get("signedURL") or item.get("signedUrl") or item.get("signed_url")
        url = _normalize_signed_url(signed)
        mapping[str(path)] = url
        _cache_url(str(path), download, url)
    for path in missing:
        if path not in mapping:
            mapping[path] = _signed_url(path, download=download)
    return mapping


def _to_response(
    row: Dict[str, Any],
    file_url: Optional[str] = None,
    download_url: Optional[str] = None,
    sign_urls: bool = True,
) -> CircularResponse:
    file_path = row.get("file_path") or ""
    description = row.get("description")
    if sign_urls:
        if file_url is None:
            file_url = _signed_url(file_path)
        if download_url is None:
            download_url = _signed_url(file_path, download=True)
    return CircularResponse(
        id=str(row["id"]),
        title=row["title"],
        circular_date=_parse_date(row["circular_date"]),
        category=row["category"],
        issued_by=row["issued_by"],
        description=description,
        description_json=_parse_json(description),
        notify_push=bool(row.get("notify_push", False)),
        file_path=file_path,
        file_name=_file_name(file_path),
        file_url=file_url,
        download_url=download_url,
        uploaded_by=str(row["uploaded_by"]),
        uploader_name=row.get("uploader_name"),
        created_at=_parse_dt(row["created_at"]),
        data_version=int(row.get("data_version") or 1),
    )


def _uploader_name(user_id: str) -> Optional[str]:
    admin = get_supabase_admin()
    res = (
        admin.table("profiles")
        .select("first_name, last_name, email")
        .eq("id", user_id)
        .maybe_single()
        .execute()
    )
    profile = (res.data if res is not None else None) or {}
    parts = [
        str(profile.get("first_name") or "").strip(),
        str(profile.get("last_name") or "").strip(),
    ]
    full_name = " ".join(part for part in parts if part)
    if full_name:
        return full_name
    email = str(profile.get("email") or "").strip()
    return email or None


def _name_exists(table: str, name: str) -> bool:
    admin = get_supabase_admin()
    rows = admin.table(table).select("id").eq("name", name).limit(1).execute().data or []
    return bool(rows)


def _validate_refs(category: Optional[str] = None, issued_by: Optional[str] = None) -> None:
    try:
        if category is not None and not _name_exists("circular_categories", category):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown circular category: {category}",
            )
        if issued_by is not None and not _name_exists("circular_issuers", issued_by):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown circular issuer: {issued_by}",
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _raise_write_error(exc: Exception) -> None:
    detail = str(exc)
    lowered = detail.lower()
    if "circulars_category_fkey" in lowered:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown circular category.",
        )
    if "circulars_issued_by_fkey" in lowered:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unknown circular issuer.",
        )
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _safe_pdf_name(filename: Optional[str]) -> str:
    raw = (filename or "circular.pdf").replace("\\", "/").split("/")[-1].strip()
    if not raw.lower().endswith(".pdf"):
        raw = f"{raw}.pdf" if raw else "circular.pdf"
    cleaned = re.sub(r"[^\w.\- ()]+", "-", raw, flags=re.UNICODE).strip(" .-")
    return cleaned or "circular.pdf"


async def _read_pdf(file: UploadFile) -> Tuple[bytes, str]:
    filename = file.filename or "circular.pdf"
    content_type = (file.content_type or "").lower().strip()
    if content_type and content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Circular file must be a PDF.",
        )
    if not filename.lower().endswith(".pdf") and content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Circular file must be a PDF.",
        )
    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PDF file is empty.",
        )
    if len(data) > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="PDF must be 20 MB or smaller.",
        )
    if not data.startswith(b"%PDF"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Circular file must be a valid PDF.",
        )
    return data, filename


async def _upload_pdf(file: UploadFile, uploader_id: str) -> str:
    data, filename = await _read_pdf(file)
    path = f"{uploader_id}/{int(time.time() * 1000)}-{_safe_pdf_name(filename)}"
    admin = get_supabase_admin()
    try:
        admin.storage.from_(CIRCULARS_BUCKET).upload(
            path,
            data,
            file_options={"content-type": "application/pdf", "upsert": "false"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to upload PDF: {exc}",
        )
    return path


def _delete_pdf(file_path: Optional[str]) -> None:
    if not file_path:
        return
    admin = get_supabase_admin()
    try:
        admin.storage.from_(CIRCULARS_BUCKET).remove([file_path])
    except Exception:
        pass


def _get_row(circular_id: str) -> Dict[str, Any]:
    admin = get_supabase_admin()
    try:
        res = (
            admin.table("circulars")
            .select("*")
            .eq("id", circular_id)
            .maybe_single()
            .execute()
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if res is None or not res.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Circular not found.")
    return res.data


class CircularsService:
    @staticmethod
    def list_all(
        category: Optional[str] = None,
        issued_by: Optional[str] = None,
        search: Optional[str] = None,
        data_version: Optional[int] = None,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[CircularResponse]:
        admin = get_supabase_admin()
        query = (
            admin.table("circulars")
            .select("*")
            .order("circular_date", desc=True)
            .order("created_at", desc=True)
        )
        if category:
            query = query.eq("category", category)
        if issued_by:
            query = query.eq("issued_by", issued_by)
        if search:
            query = query.ilike("title", f"%{search}%")
        if data_version is not None:
            query = query.eq("data_version", data_version)
        if limit is not None:
            query = query.range(offset, offset + limit - 1)
        elif offset:
            query = query.range(offset, offset + 999)
        try:
            rows = query.execute().data or []
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        paths = [row.get("file_path") or "" for row in rows]
        download_future = _signing_pool.submit(_signed_url_map, paths, download=True)
        view_urls = _signed_url_map(paths)
        download_urls = download_future.result()
        return [
            _to_response(
                row,
                file_url=view_urls.get(row.get("file_path") or ""),
                download_url=download_urls.get(row.get("file_path") or ""),
                sign_urls=False,
            )
            for row in rows
        ]

    @staticmethod
    def get_by_id(circular_id: str) -> CircularResponse:
        return _to_response(_get_row(circular_id))

    @staticmethod
    async def create(
        body: CircularCreateRequest,
        uploaded_by: str,
        file: UploadFile,
    ) -> CircularResponse:
        if file is None or not file.filename:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="PDF file is required.",
            )
        _validate_refs(category=body.category, issued_by=body.issued_by)
        file_path = await _upload_pdf(file, uploader_id=uploaded_by)
        payload = {
            "title": body.title,
            "circular_date": (body.circular_date or date.today()).isoformat(),
            "category": body.category,
            "issued_by": body.issued_by,
            "description": body.description,
            "notify_push": body.notify_push,
            "file_path": file_path,
            "uploaded_by": uploaded_by,
            "uploader_name": _uploader_name(uploaded_by),
            "data_version": body.data_version,
        }
        admin = get_supabase_admin()
        try:
            res = admin.table("circulars").insert(payload).execute()
        except Exception as exc:
            _delete_pdf(file_path)
            _raise_write_error(exc)
        if not res.data:
            _delete_pdf(file_path)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Circular was not saved.",
            )
        return _to_response(res.data[0])

    @staticmethod
    async def update(
        circular_id: str,
        body: CircularUpdateRequest,
        file: Optional[UploadFile] = None,
        uploader_id: Optional[str] = None,
    ) -> CircularResponse:
        existing = _get_row(circular_id)
        updates = body.model_dump(exclude_none=True)
        if not body.has_field_updates() and not (file is not None and file.filename):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field to update, or upload a replacement PDF.",
            )
        if "circular_date" in updates and updates["circular_date"] is not None:
            updates["circular_date"] = updates["circular_date"].isoformat()
        if "category" in updates or "issued_by" in updates:
            _validate_refs(
                category=updates.get("category"),
                issued_by=updates.get("issued_by"),
            )

        uploaded_path: Optional[str] = None
        if file is not None and file.filename:
            owner = uploader_id or str(existing["uploaded_by"])
            uploaded_path = await _upload_pdf(file, uploader_id=owner)
            updates["file_path"] = uploaded_path

        if not updates:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provide at least one field to update, or upload a replacement PDF.",
            )

        admin = get_supabase_admin()
        try:
            res = admin.table("circulars").update(updates).eq("id", circular_id).execute()
        except Exception as exc:
            if uploaded_path:
                _delete_pdf(uploaded_path)
            _raise_write_error(exc)
        if not res.data:
            if uploaded_path:
                _delete_pdf(uploaded_path)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Circular not found.",
            )

        old_path = existing.get("file_path")
        if uploaded_path and old_path and old_path != uploaded_path:
            _delete_pdf(old_path)
        return _to_response(res.data[0])

    @staticmethod
    def delete(circular_id: str) -> CircularDeleteResponse:
        existing = _get_row(circular_id)
        admin = get_supabase_admin()
        try:
            res = admin.table("circulars").delete().eq("id", circular_id).execute()
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        if not res.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Circular not found.",
            )
        _delete_pdf(existing.get("file_path"))
        return CircularDeleteResponse(message="Circular deleted.", id=circular_id)
