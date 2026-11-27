import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from starlette.datastructures import Headers
from fastapi import UploadFile

from app.database import Base
from app.main import upload_proof
from app.models import Job, User


class ProofUploadTests(unittest.TestCase):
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

    def test_saving_proof_persists_details_and_marks_job_applied(self):
        image = UploadFile(
            file=io.BytesIO(b"fake png data"),
            filename="snip.png",
            headers=Headers({"content-type": "image/png"}),
        )
        with tempfile.TemporaryDirectory() as upload_dir:
            with patch("app.main.UPLOAD_DIR", Path(upload_dir)):
                result = upload_proof(
                    self.job.id,
                    image,
                    "990448",
                    "Application submitted",
                    self.bidder,
                    self.db,
                )

        self.db.refresh(self.job)
        self.assertEqual(self.job.status, "applied")
        self.assertEqual(self.job.proof_state, "pending")
        self.assertEqual(self.job.proof_resume_document_id, "990448")
        self.assertEqual(self.job.proof_notes, "Application submitted")
        self.assertEqual(result["proof"]["resumeDocumentId"], "990448")
        self.assertEqual(result["proof"]["notes"], "Application submitted")


if __name__ == "__main__":
    unittest.main()
