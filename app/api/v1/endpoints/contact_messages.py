from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.core.permissions import require_permission, require_write_permission
from app.core.security import CurrentUser, get_optional_current_user
from app.schemas.contact_messages import (
    ContactMessageCreateRequest,
    ContactMessageDeleteResponse,
    ContactMessageResponse,
    ContactMessageStatus,
    ContactMessageUpdateRequest,
)
from app.services.contact_messages_service import ContactMessagesService

router = APIRouter(prefix="/contact-messages", tags=["Contact Messages"])


@router.post("", response_model=ContactMessageResponse)
async def submit_contact_message(
    name: str = Form(..., min_length=1, max_length=200),
    email: str = Form(...),
    subject: str = Form(..., min_length=1, max_length=300),
    message: str = Form(..., min_length=1, max_length=10000),
    screenshot: Optional[UploadFile] = File(default=None),
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Public: submit a contact message.
    Send as multipart/form-data. Optional screenshot uploads to contact-attachments.
    Bearer token is optional; when present, submitted_by is stored.
    """
    body = ContactMessageCreateRequest(
        name=name,
        email=email,
        subject=subject,
        message=message,
    )
    return await ContactMessagesService.create(
        body,
        submitted_by=user.id if user else None,
        screenshot=screenshot,
    )


@router.post("/json", response_model=ContactMessageResponse)
async def submit_contact_message_json(
    body: ContactMessageCreateRequest,
    user: Optional[CurrentUser] = Depends(get_optional_current_user),
):
    """
    Public JSON alternative: submit without a file upload.
    Pass screenshot_path only if the file was already uploaded to contact-attachments.
    """
    return await ContactMessagesService.create(
        body,
        submitted_by=user.id if user else None,
        screenshot=None,
    )


@router.get("/admin", response_model=List[ContactMessageResponse])
def admin_list_contact_messages(
    status: Optional[ContactMessageStatus] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    admin_user: CurrentUser = Depends(require_permission("messages.view", "messages.manage")),
):
    """Admin-only: list contact messages newest first. Includes signed screenshot URLs."""
    return ContactMessagesService.list_all(
        status_filter=status,
        limit=limit,
        offset=offset,
        include_signed_urls=True,
    )


@router.get("/admin/{message_id}", response_model=ContactMessageResponse)
def admin_get_contact_message(
    message_id: UUID,
    admin_user: CurrentUser = Depends(require_permission("messages.view", "messages.manage")),
):
    """Admin-only: get one contact message with a signed screenshot URL when present."""
    return ContactMessagesService.get_by_id(str(message_id))


@router.patch("/admin/{message_id}", response_model=ContactMessageResponse)
def admin_update_contact_message(
    message_id: UUID,
    body: ContactMessageUpdateRequest,
    admin_user: CurrentUser = Depends(require_write_permission("messages.manage")),
):
    """Admin-only: set status to new, read, or resolved."""
    return ContactMessagesService.update_status(str(message_id), body)


@router.delete("/admin/{message_id}", response_model=ContactMessageDeleteResponse)
def admin_delete_contact_message(
    message_id: UUID,
    admin_user: CurrentUser = Depends(require_write_permission("messages.manage")),
):
    """Admin-only: delete a contact message and its screenshot from storage if present."""
    return ContactMessagesService.delete(str(message_id))
