import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.main import CannotApplyRequest, mark_jobs_cannot_apply
from app.models import Job, User


class CannotApplyTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.bidder = User(
            id="bidder-1",
            name="Bidder",
            email="bidder@example.com",
            password_hash="unused",
            role="bidder",
        )
        self.db.add(self.bidder)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def add_job(self, job_id, assigned_to):
        job = Job(
            id=job_id,
            title=f"Engineer {job_id}",
            company="Example",
            source="Example",
            url=f"https://example.com/jobs/{job_id}",
            assigned_to=assigned_to,
        )
        self.db.add(job)
        self.db.commit()
        return job

    def test_selected_jobs_get_status_and_shared_reason(self):
        jobs = [self.add_job(job_id, self.bidder.id) for job_id in (1, 2)]

        updated = mark_jobs_cannot_apply(
            CannotApplyRequest(ids=[job.id for job in jobs], reason="Requires unavailable authorization"),
            self.bidder,
            self.db,
        )

        self.assertEqual(len(updated), 2)
        for job in jobs:
            self.db.refresh(job)
            self.assertEqual(job.status, "cannot_apply")
            self.assertEqual(job.cannot_apply_reason, "Requires unavailable authorization")

    def test_rejects_mixed_ownership_without_updating_any_jobs(self):
        own_job = self.add_job(1, self.bidder.id)
        other_job = self.add_job(2, "another-bidder")

        with self.assertRaises(HTTPException) as raised:
            mark_jobs_cannot_apply(
                CannotApplyRequest(ids=[own_job.id, other_job.id], reason="Not eligible"),
                self.bidder,
                self.db,
            )

        self.assertEqual(raised.exception.status_code, 403)
        self.db.refresh(own_job)
        self.assertEqual(own_job.status, "not_applied")
        self.assertIsNone(own_job.cannot_apply_reason)


if __name__ == "__main__":
    unittest.main()
