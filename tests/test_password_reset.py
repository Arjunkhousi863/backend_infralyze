import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "test-anon")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "test-service")

from fastapi import HTTPException
from pydantic import ValidationError
from supabase_auth.errors import AuthWeakPasswordError

from app.core.config import Settings
from app.schemas.auth import ForgotPasswordRequest, ResetPasswordRequest
from app.services import auth_service, password_reset_service as service


class PasswordResetTests(unittest.TestCase):
    def setUp(self):
        self.user_id = str(uuid4())
        self.session_id = str(uuid4())
        self.settings = Settings(
            _env_file=None,
            SUPABASE_URL="https://example.supabase.co",
            SUPABASE_ANON_KEY="anon",
            SUPABASE_SERVICE_ROLE_KEY="service",
            FRONTEND_URL="https://infralyze.in",
            DATABASE_URL="postgresql://test",
        )
        self.claims = {
            "sub": self.user_id,
            "session_id": self.session_id,
            "amr": [{"method": "otp", "timestamp": int(time.time())}],
        }
        self.user = SimpleNamespace(
            id=self.user_id,
            identities=[SimpleNamespace(provider="email")],
            app_metadata={},
            banned_until=None,
            factors=[],
        )
        self.admin = MagicMock()
        self.admin.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
            {"active_session_id": str(uuid4())}
        ]
        self.anon = MagicMock()
        self.anon.auth.get_user.return_value = SimpleNamespace(user=self.user)
        self.conn = MagicMock()
        self.session = (datetime.now(timezone.utc), None)
        self.db_methods = [("otp",)]
        self.conn.execute.side_effect = self.execute
        self.connect = MagicMock()
        self.connect.return_value.__enter__.return_value = self.conn
        self.verify = MagicMock(side_effect=lambda token: self.claims)

        for target, value in [
            ("get_settings", lambda: self.settings),
            ("get_supabase_admin", lambda: self.admin),
            ("get_supabase_anon", lambda: self.anon),
            ("verify_supabase_jwt", self.verify),
        ]:
            p = patch.object(service, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(service.psycopg, "connect", self.connect)
        p.start()
        self.addCleanup(p.stop)

    def execute(self, sql, params=None):
        result = MagicMock()
        if "SELECT created_at" in sql:
            result.fetchone.return_value = self.session
        elif "SELECT authentication_method" in sql:
            result.fetchall.return_value = self.db_methods
        return result

    def reset(self):
        return service.reset_password(
            ResetPasswordRequest(access_token="recovery-token", new_password="new-password")
        )

    def sql(self):
        return [call.args[0] for call in self.conn.execute.call_args_list]

    def assert_rejected(self, code=400):
        with self.assertRaises(HTTPException) as ctx:
            self.reset()
        self.assertEqual(ctx.exception.status_code, code)
        self.admin.auth.admin.update_user_by_id.assert_not_called()

    def test_forgot_uses_implicit_flow_and_reset_page(self):
        implicit = MagicMock()
        with patch.object(auth_service, "get_supabase_anon_implicit", return_value=implicit), patch.object(
            auth_service, "get_supabase_anon"
        ) as pkce:
            for old in (None, "https://infralyze.in/login", "https://infralyze.in/auth/callback", "https://evil.example/x"):
                auth_service.AuthService.forgot_password(
                    ForgotPasswordRequest(email="user@example.com", redirect_to=old)
                )
                implicit.auth.reset_password_email.assert_called_with(
                    "user@example.com",
                    options={"redirect_to": "https://infralyze.in/reset-password"},
                )
            pkce.assert_not_called()
        self.assertEqual(
            service.password_reset_redirect("http://localhost:5173/login"),
            "http://localhost:5173/reset-password",
        )

    def test_success_changes_password_and_revokes_sessions(self):
        result = self.reset()
        self.assertIn("successfully", result.message)
        args = self.admin.auth.admin.update_user_by_id.call_args.args
        self.assertEqual(args[0], self.user_id)
        self.assertEqual(args[1]["password"], "new-password")
        self.assertTrue(any("DELETE FROM auth.sessions" in sql for sql in self.sql()))
        self.assertTrue(any("DELETE FROM auth.refresh_tokens" in sql for sql in self.sql()))
        self.assertTrue(any("UPDATE public.profiles" in sql for sql in self.sql()))

    def test_expired_token(self):
        self.verify.side_effect = HTTPException(status_code=401, detail="expired")
        self.assert_rejected()

    def test_normal_login_tokens(self):
        for method in ("password", "oauth"):
            self.claims["amr"] = [{"method": method, "timestamp": int(time.time())}]
            self.assert_rejected()

    def test_used_or_missing_session(self):
        self.session = None
        self.assert_rejected()

    def test_consumed_token(self):
        self.user.app_metadata = {"password_reset_session_id": self.session_id}
        self.assert_rejected()

    def test_old_session(self):
        self.session = (datetime.now(timezone.utc) - timedelta(hours=2), None)
        self.assert_rejected()

    def test_phone_account(self):
        self.user.identities = [SimpleNamespace(provider="phone")]
        self.assert_rejected(403)

    def test_weak_password_keeps_session(self):
        self.admin.auth.admin.update_user_by_id.side_effect = AuthWeakPasswordError(
            "Weak password", 422, ["length"]
        )
        with self.assertRaises(HTTPException) as ctx:
            self.reset()
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertFalse(any("DELETE FROM" in sql for sql in self.sql()))

    def test_without_database_url(self):
        self.settings.DATABASE_URL = ""
        self.reset()
        self.connect.assert_not_called()
        self.admin.auth.admin.sign_out.assert_called_once_with("recovery-token", "global")
        updated = self.admin.table.return_value.update.call_args.args[0]
        self.assertTrue(updated["active_session_id"])

    def test_short_password(self):
        with self.assertRaises(ValidationError):
            ResetPasswordRequest(access_token="token", new_password="123")


if __name__ == "__main__":
    unittest.main()
