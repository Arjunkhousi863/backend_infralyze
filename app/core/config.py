from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    APP_NAME: str = "Infralyze API"
    APP_ENV: str = "development"
    FRONTEND_URL: str = "http://localhost:3000"
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    # Supabase
    SUPABASE_URL: str
    SUPABASE_ANON_KEY: str
    SUPABASE_SERVICE_ROLE_KEY: str
    SUPABASE_JWT_SECRET: str = ""
    DATABASE_URL: str = ""

    # Supabase Auth Hook (Send SMS Hook)
    # Format from Supabase Dashboard -> Authentication -> Hooks: "v1,whsec_..."
    SUPABASE_SMS_HOOK_SECRET: str = ""

    # Meta WhatsApp Cloud API (for Phone OTP)
    META_WHATSAPP_PHONE_NUMBER_ID: str = ""
    META_WHATSAPP_WABA_ID: str = ""
    META_WHATSAPP_ACCESS_TOKEN: str = ""
    META_WHATSAPP_OTP_TEMPLATE_NAME: str = ""
    META_WHATSAPP_OTP_TEMPLATE_LANG: str = "en_US"
    META_WHATSAPP_API_VERSION: str = "v21.0"

    # Razorpay Payment Gateway
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        for origin in (
            "https://web-infralyze.onrender.com",
            "https://www.infralyze.in",
            "https://infralyze.in",
        ):
            if origin not in origins:
                origins.append(origin)
        return origins


@lru_cache
def get_settings() -> Settings:
    return Settings()
