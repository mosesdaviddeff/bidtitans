import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.main import (
    BidderInvitationAccept,
    BidderInvitationCreate,
    BidderInvitationReissue,
    _new_user,
    accept_bidder_invitation,
    admin_setup_status,
    bidder_invitation_details,
    create_bidder_invitation,
    delete_bidder,
    list_bidder_invitations,
    reissue_bidder_invitation,
)
from app.models import BidderInvitation, Job, User
from app.security import verify_password


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.secret_patch = patch.dict("os.environ", {"JWT_SECRET": "test-secret-for-onboarding-tests-32"})
        self.secret_patch.start()
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        self.secret_patch.stop()

    def create_admin(self):
        admin = User(
            id="admin-1",
            name="Administrator",
            email="admin@example.com",
            password_hash="unused",
            role="admin",
        )
        self.db.add(admin)
        self.db.commit()
        return admin

    def invitation_body(self, email="bidder@example.com"):
        return BidderInvitationCreate(
            name="Jordan Bidder",
            email=email,
            titles="Product Designer",
            minSalary=80000,
            location="Remote",
            skills="Figma, Research",
            password="Admin-chosen-password",
            profileData={
                "firstName": "Jordan",
                "lastName": "Bidder",
                "resumeHeadline": "Product Designer",
                "summary": "Product designer focused on accessible workflows.",
                "skills": ["Figma", "Research"],
            },
        )

    def test_only_first_account_can_be_created_as_admin(self):
        self.assertEqual(admin_setup_status(self.db), {"available": True})

        admin = _new_user(self.db, "Administrator", "admin@example.com", "first-password")

        self.assertEqual(admin.role, "admin")
        self.assertEqual(admin_setup_status(self.db), {"available": False})
        with self.assertRaises(HTTPException) as raised:
            _new_user(self.db, "Another Admin", "another@example.com", "another-password")
        self.assertEqual(raised.exception.status_code, 403)

    def test_invitation_creates_bidder_and_can_only_be_used_once(self):
        admin = self.create_admin()
        invitation = create_bidder_invitation(self.invitation_body(), admin, self.db)

        stored = self.db.scalar(select(BidderInvitation))
        self.assertNotEqual(stored.token_hash, invitation["token"])
        details = bidder_invitation_details(invitation["token"], self.db)
        self.assertEqual(details["email"], "bidder@example.com")
        self.assertTrue(details["expiresAt"].endswith("+00:00"))
        self.assertTrue(details["passwordProvided"])
        listed = list_bidder_invitations(admin, self.db)
        self.assertEqual(listed[0]["token"], invitation["token"])

        result = accept_bidder_invitation(
            BidderInvitationAccept(token=invitation["token"]),
            self.db,
        )

        bidder = self.db.get(User, result["user"]["id"])
        self.assertEqual(bidder.role, "bidder")
        self.assertEqual(bidder.profile_data["resumeHeadline"], "Product Designer")
        self.assertTrue(verify_password("Admin-chosen-password", bidder.password_hash))
        self.assertEqual(result["user"]["ownerEmail"], "admin@example.com")
        with self.assertRaises(HTTPException) as raised:
            accept_bidder_invitation(
                BidderInvitationAccept(token=invitation["token"], password="another-password"),
                self.db,
            )
        self.assertEqual(raised.exception.status_code, 400)

    def test_reissuing_invitation_revokes_the_previous_link(self):
        admin = self.create_admin()
        first = create_bidder_invitation(self.invitation_body(), admin, self.db)
        second = create_bidder_invitation(self.invitation_body(), admin, self.db)

        with self.assertRaises(HTTPException) as raised:
            bidder_invitation_details(first["token"], self.db)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(bidder_invitation_details(second["token"], self.db)["email"], "bidder@example.com")

    def test_reissuing_invitation_replaces_link_and_admin_password(self):
        admin = self.create_admin()
        first = create_bidder_invitation(self.invitation_body(), admin, self.db)
        previous = self.db.scalar(select(BidderInvitation))

        replacement = reissue_bidder_invitation(
            previous.id,
            BidderInvitationReissue(password="Replacement-password"),
            admin,
            self.db,
        )

        with self.assertRaises(HTTPException):
            bidder_invitation_details(first["token"], self.db)
        self.assertEqual(
            list_bidder_invitations(admin, self.db)[0]["token"],
            replacement["token"],
        )
        accept_bidder_invitation(
            BidderInvitationAccept(token=replacement["token"]),
            self.db,
        )
        bidder = self.db.scalar(select(User).where(User.email == "bidder@example.com"))
        self.assertTrue(verify_password("Replacement-password", bidder.password_hash))

    def test_legacy_invitation_can_still_use_bidder_created_password(self):
        admin = self.create_admin()
        invitation = create_bidder_invitation(self.invitation_body(), admin, self.db)
        stored = self.db.scalar(select(BidderInvitation))
        stored.password_hash = None
        self.db.commit()

        self.assertFalse(bidder_invitation_details(invitation["token"], self.db)["passwordProvided"])
        result = accept_bidder_invitation(
            BidderInvitationAccept(token=invitation["token"], password="Legacy-password"),
            self.db,
        )
        bidder = self.db.get(User, result["user"]["id"])
        self.assertTrue(verify_password("Legacy-password", bidder.password_hash))

    def test_expired_invitation_is_rejected(self):
        admin = self.create_admin()
        invitation = create_bidder_invitation(self.invitation_body(), admin, self.db)
        stored = self.db.scalar(select(BidderInvitation))
        stored.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.db.commit()

        with self.assertRaises(HTTPException) as raised:
            bidder_invitation_details(invitation["token"], self.db)
        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("expired", raised.exception.detail)

    def test_invitation_requires_a_complete_bidder_profile(self):
        admin = self.create_admin()
        body = self.invitation_body()
        body.profileData = {"resumeHeadline": "Designer", "summary": "A summary", "skills": []}

        with self.assertRaises(HTTPException) as raised:
            create_bidder_invitation(body, admin, self.db)

        self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(self.db.scalar(select(BidderInvitation)), None)

    def test_deleting_bidder_unassigns_jobs_and_revokes_pending_invitations(self):
        admin = self.create_admin()
        bidder = User(
            id="bidder-1",
            name="Jordan Bidder",
            email="bidder@example.com",
            password_hash="unused",
            role="bidder",
        )
        invitation = BidderInvitation(
            id="invitation-1",
            token_hash="a" * 64,
            created_by=admin.id,
            name=bidder.name,
            email=bidder.email,
            created_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        job = Job(
            title="Full Stack Engineer",
            company="Example Co",
            source="Test",
            url="https://example.com/jobs/1",
            assigned_to=bidder.id,
        )
        self.db.add_all([bidder, invitation, job])
        self.db.commit()

        result = delete_bidder(bidder.id, admin, self.db)

        self.assertEqual(result, {"deleted": True})
        self.assertIsNone(self.db.get(User, bidder.id))
        self.assertIsNone(self.db.get(Job, job.id).assigned_to)
        self.assertIsNotNone(self.db.get(BidderInvitation, invitation.id).revoked_at)

    def test_admin_account_cannot_be_deleted_as_a_bidder(self):
        admin = self.create_admin()

        with self.assertRaises(HTTPException) as raised:
            delete_bidder(admin.id, admin, self.db)

        self.assertEqual(raised.exception.status_code, 404)
        self.assertIsNotNone(self.db.get(User, admin.id))


if __name__ == "__main__":
    unittest.main()
