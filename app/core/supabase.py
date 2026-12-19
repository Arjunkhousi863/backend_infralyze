from functools import lru_cache

from supabase import Client, ClientOptions, create_client

from app.core.config import get_settings


@lru_cache
def get_supabase_admin() -> Client:
    """Service-role Supabase client. Backend-only; bypasses RLS."""
    settings = get_settings()
    return create_client(
        settings.SUPABASE_URL,
        settings.SUPABASE_SERVICE_ROLE_KEY,
        options=ClientOptions(auto_refresh_token=False, persist_session=False),
    )


def get_supabase_anon() -> Client:
    """Fresh anon-key Supabase client for auth operations (no shared session state)."""
    settings = get_settings()
    return create_client(
        settings.SUPABASE_URL,
        settings.SUPABASE_ANON_KEY,
        options=ClientOptions(auto_refresh_token=False, persist_session=False),
    )


def get_supabase_anon_implicit() -> Client:
    """Anon-key client using the implicit OAuth flow.

    The backend is stateless across requests, so PKCE's code_verifier cannot survive
    between building the OAuth URL and the callback. With the implicit flow Supabase
    returns access_token/refresh_token in the redirect URL hash instead of a code.
    """
    settings = get_settings()
    return create_client(
        settings.SUPABASE_URL,
        settings.SUPABASE_ANON_KEY,
        options=ClientOptions(auto_refresh_token=False, persist_session=False, flow_type="implicit"),
    )


def get_supabase_user_client(access_token: str) -> Client:
    """User-scoped Supabase client carrying the user's JWT so RLS policies apply."""
    settings = get_settings()
    client = create_client(
        settings.SUPABASE_URL,
        settings.SUPABASE_ANON_KEY,
        options=ClientOptions(
            auto_refresh_token=False,
            persist_session=False,
            headers={"Authorization": f"Bearer {access_token}"},
        ),
    )
    return client
