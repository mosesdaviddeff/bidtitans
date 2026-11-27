import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.main import record_resume_download
from app.models import Job, User


class ResumeDownloadTests(unittest.TestCase):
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
        self.job = Job(
            title="Software Engineer",
            company="Example",
            source="Example",
            url="https://example.com/jobs/1",
            assigned_to=self.bidder.id,
        )
        self.db.add_all([self.bidder, self.job])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_assigned_bidder_download_records_timestamp_without_changing_status(self):
        result = record_resume_download(self.job.id, self.bidder, self.db)

        self.db.refresh(self.job)
        self.assertIsNotNone(self.job.resume_downloaded_at)
        self.assertEqual(self.job.status, "not_applied")
        self.assertEqual(result["resumeDownloadedAt"], self.job.resume_downloaded_at.isoformat())

    def test_cannot_record_download_for_another_bidders_job(self):
        other_bidder = User(
            id="bidder-2",
            name="Other Bidder",
            email="other@example.com",
            password_hash="unused",
            role="bidder",
        )
        self.db.add(other_bidder)
        self.db.commit()

        with self.assertRaises(HTTPException) as raised:
            record_resume_download(self.job.id, other_bidder, self.db)

        self.assertEqual(raised.exception.status_code, 403)
        self.db.refresh(self.job)
        self.assertIsNone(self.job.resume_downloaded_at)


if __name__ == "__main__":
    unittest.main()
