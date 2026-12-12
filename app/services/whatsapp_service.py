import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings


class WhatsAppService:
    """Sends OTP authentication messages via the Meta WhatsApp Cloud API."""

    @staticmethod
    async def send_otp(phone_e164: str, otp_code: str) -> dict:
        settings = get_settings()
        if not (
            settings.META_WHATSAPP_PHONE_NUMBER_ID
            and settings.META_WHATSAPP_ACCESS_TOKEN
            and settings.META_WHATSAPP_OTP_TEMPLATE_NAME
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Meta WhatsApp Cloud API is not configured yet. "
                    "Set META_WHATSAPP_PHONE_NUMBER_ID, META_WHATSAPP_ACCESS_TOKEN, "
                    "and META_WHATSAPP_OTP_TEMPLATE_NAME in .env."
                ),
            )

        # Meta expects digits without the leading '+'
        recipient = phone_e164.lstrip("+").strip()
        url = (
            f"https://graph.facebook.com/{settings.META_WHATSAPP_API_VERSION}/"
            f"{settings.META_WHATSAPP_PHONE_NUMBER_ID}/messages"
        )
        headers = {
            "Authorization": f"Bearer {settings.META_WHATSAPP_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        }
        # Standard Meta Authentication template payload (body parameter + copy-code URL button)
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "template",
            "template": {
                "name": settings.META_WHATSAPP_OTP_TEMPLATE_NAME,
                "language": {"code": settings.META_WHATSAPP_OTP_TEMPLATE_LANG},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": otp_code}],
                    },
                    {
                        "type": "button",
                        "sub_type": "url",
                        "index": "0",
                        "parameters": [{"type": "text", "text": otp_code}],
                    },
                ],
            },
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=payload)

        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Meta WhatsApp API error ({resp.status_code}): {resp.text}",
            )

        return resp.json()
