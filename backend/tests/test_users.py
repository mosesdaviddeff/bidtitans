import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.main import authenticated_user
from app.models import User


class AuthenticatedUserTests(unittest.TestCase):
    def test_bidder_session_includes_admin_email_as_owner(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            admin = User(
                id="admin-1",
                name="Administrator",
                email="admin@example.com",
                password_hash="unused",
                role="admin",
            )
            bidder = User(
                id="bidder-1",
                name="Jared Benedict",
                email="jared@example.com",
                password_hash="unused",
                role="bidder",
            )
            db.add_all([admin, bidder])
            db.commit()

            result = authenticated_user(bidder, db)

            self.assertEqual(result["name"], "Jared Benedict")
            self.assertEqual(result["email"], "jared@example.com")
            self.assertEqual(result["ownerEmail"], "admin@example.com")
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
