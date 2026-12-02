import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.main import (
    AdminAccessRequestCreate,
    AdminInvitationAccept,
    AdminInvitationCreate,
    GoogleLogin,
    accept_admin_invitation,
    admin_invitation_details,
    approve_admin_access_request,
    create_admin_invitation,
    forgot_password,
    google_login,
    list_admin_access_requests,
    list_admin_invitations,
    request_admin_access,
    reject_admin_access_request,
)
from app.models import AdminAccessRequest, AdminInvitation, User
from app.security import verify_password


class AdminAuthTests(unittest.TestCase):
    def setUp(self):
        self.secret_patch = patch.dict(
            os.environ,
            {"JWT_SECRET": "test-secret-for-admin-auth-tests-32"},
            clear=False,
        )
        self.secret_patch.start()
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.admin = User(
            id="admin-1",
            name="Administrator",
            email="admin@example.com",
            password_hash="unused",
            role="admin",
        )
        self.db.add(self.admin)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self.secret_patch.stop()

    def test_request_requires_admin_approval_then_single_use_invite(self):
        response = request_admin_access(
            AdminAccessRequestCreate(name="New Admin", email="new@example.com"),
            self.db,
        )
        request = self.db.scalar(select(AdminAccessRequest))
        self.assertIn("pending", response["message"])
        self.assertEqual(len(list_admin_access_requests(self.admin, self.db)), 1)

        with patch("app.main.send_admin_invitation_email", return_value=True) as send_email:
            invitation = approve_admin_access_request(request.id, self.admin, self.db)

        self.assertTrue(invitation["emailSent"])
        send_email.assert_called_once()
        self.assertEqual(self.db.get(AdminAccessRequest, request.id).status, "approved")
        self.assertEqual(
            admin_invitation_details(invitation["token"], self.db)["email"],
            "new@example.com",
        )
        result = accept_admin_invitation(
            AdminInvitationAccept(token=invitation["token"], password="new-admin-password"),
            self.db,
        )
        user = self.db.get(User, result["user"]["id"])
        self.assertEqual(user.role, "admin")
        self.assertTrue(verify_password("new-admin-password", user.password_hash))
        with self.assertRaises(HTTPException) as raised:
            admin_invitation_details(invitation["token"], self.db)
        self.assertEqual(raised.exception.status_code, 400)

    def test_direct_admin_invitation_is_listed_until_used(self):
        with patch("app.main.send_admin_invitation_email", return_value=False):
            invitation = create_admin_invitation(
                AdminInvitationCreate(name="Invited Admin", email="invite@example.com"),
                self.admin,
                self.db,
            )

        self.assertFalse(invitation["emailSent"])
        listed = list_admin_invitations(self.admin, self.db)
        self.assertEqual(listed[0]["token"], invitation["token"])
        self.assertEqual(
            admin_invitation_details(invitation["token"], self.db)["name"],
            "Invited Admin",
        )

    def test_rejecting_request_closes_it(self):
        request_admin_access(
            AdminAccessRequestCreate(name="New Admin", email="new@example.com"),
            self.db,
        )
        request = self.db.scalar(select(AdminAccessRequest))

        reject_admin_access_request(request.id, self.admin, self.db)

        self.assertEqual(self.db.get(AdminAccessRequest, request.id).status, "rejected")
        self.assertEqual(list_admin_access_requests(self.admin, self.db), [])

    def test_google_sign_in_links_only_a_verified_existing_admin(self):
        user = User(
            id="google-admin",
            name="Google Admin",
            email="google@example.com",
            password_hash="unused",
            role="admin",
        )
        self.db.add(user)
        self.db.commit()
        claims = {
            "aud": "client-id",
            "iss": "https://accounts.google.com",
            "email_verified": "true",
            "exp": str(int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())),
            "email": user.email,
            "sub": "google-subject",
        }
        response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: claims)

        with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "client-id"}):
            with patch("app.main.httpx.get", return_value=response):
                result = google_login(GoogleLogin(credential="valid-google-id-token"), self.db)

        self.assertEqual(result["user"]["id"], user.id)
        self.assertEqual(self.db.get(User, user.id).google_sub, "google-subject")

    def test_google_sign_in_rejects_wrong_audience(self):
        claims = {
            "aud": "another-client",
            "iss": "https://accounts.google.com",
            "email_verified": "true",
            "exp": str(int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())),
            "email": "admin@example.com",
            "sub": "google-subject",
        }
        response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: claims)

        with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "client-id"}):
            with patch("app.main.httpx.get", return_value=response):
                with self.assertRaises(HTTPException) as raised:
                    google_login(GoogleLogin(credential="valid-google-id-token"), self.db)

        self.assertEqual(raised.exception.status_code, 401)

    def test_google_sign_in_does_not_create_new_admins(self):
        claims = {
            "aud": "client-id",
            "iss": "accounts.google.com",
            "email_verified": True,
            "exp": str(int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())),
            "email": "unknown@example.com",
            "sub": "google-subject",
        }
        response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: claims)

        with patch.dict(os.environ, {"GOOGLE_CLIENT_ID": "client-id"}):
            with patch("app.main.httpx.get", return_value=response):
                with self.assertRaises(HTTPException) as raised:
                    google_login(GoogleLogin(credential="valid-google-id-token"), self.db)

        self.assertEqual(raised.exception.status_code, 403)
        self.assertEqual(self.db.scalar(select(AdminInvitation)), None)

    def test_password_recovery_requires_email_configuration_in_production(self):
        with patch.dict(
            os.environ,
            {"SMTP_HOST": "", "ALLOW_DEV_RESET_LINK": "false"},
        ):
            with self.assertRaises(HTTPException) as raised:
                forgot_password(
                    type("ForgotPasswordBody", (), {"email": "admin@example.com"})(),
                    self.db,
                )

        self.assertEqual(raised.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
