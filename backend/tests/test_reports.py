import os
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base
import app.main as main_app
from app.main import (
    _insert_scraped_jobs,
    _refresh_scraped_jobs,
    _update_jaabz_application_urls,
    jobs_per_day,
)
from app.models import Job


class ReportsTests(unittest.TestCase):
    def test_existing_sqlite_jobs_table_gets_new_source_columns(self):
        engine = create_engine("sqlite:///:memory:")
        with engine.begin() as connection:
            connection.exec_driver_sql("""
                CREATE TABLE jobs (
                    id INTEGER PRIMARY KEY,
                    title VARCHAR(300) NOT NULL,
                    company VARCHAR(300) NOT NULL,
                    salary VARCHAR(200) NOT NULL DEFAULT 'Not listed',
                    skills JSON NOT NULL DEFAULT '[]',
                    source VARCHAR(100) NOT NULL,
                    url TEXT NOT NULL,
                    assigned_to VARCHAR(36),
                    status VARCHAR(30) NOT NULL DEFAULT 'not_applied',
                    proof_name VARCHAR(255),
                    proof_path TEXT,
                    proof_state VARCHAR(20),
                    proof_resume_document_id VARCHAR(120),
                    proof_notes TEXT,
                    resume_downloaded_at DATETIME,
                    cannot_apply_reason TEXT,
                    posted_at DATETIME,
                    created_at DATETIME NOT NULL
                )
            """)
            connection.exec_driver_sql("""
                INSERT INTO jobs (id, title, company, source, url, created_at)
                VALUES (1, 'Existing Job', 'Acme', 'Greenhouse', 'https://example.com/job', '2026-01-01')
            """)
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        with patch.object(main_app, "engine", engine), patch.object(main_app, "SessionLocal", factory):
            with patch.dict(os.environ, {
                "JWT_SECRET": "x" * 32,
                "JOB_REFRESH_INTERVAL_MINUTES": "0",
            }):
                main_app.initialize_database()
            with factory() as db:
                job = db.get(Job, 1)
                self.assertEqual(job.title, "Existing Job")
                self.assertEqual(job.external_id, "")
                self.assertEqual(job.location, "")
                self.assertFalse(job.remote)
                self.assertEqual(job.listing_status, "active")
        engine.dispose()

    def test_refresh_updates_matching_jobs_and_expires_missing_listings(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        old_seen = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with Session(engine) as db:
            current = Job(
                title="Full Stack Engineer",
                company="Acme",
                source="Adzuna",
                url="https://jobs.example.com/old-link",
                assigned_to="bidder-1",
                status="applied",
                last_seen_at=old_seen,
            )
            missing = Job(
                title="Full Stack Developer",
                company="Other Co",
                source="Adzuna",
                url="https://jobs.example.com/missing",
                last_seen_at=old_seen,
            )
            db.add_all([current, missing])
            db.commit()

            _refresh_scraped_jobs(db, [], set())
            db.refresh(missing)
            self.assertEqual(missing.listing_status, "active")

            changed = _refresh_scraped_jobs(db, [{
                "external_id": "Remotive:123",
                "title": "Full Stack Engineer",
                "company": "Acme",
                "location": "Remote",
                "remote": True,
                "description": "React and Node APIs.",
                "salary": "Not listed",
                "skills": [],
                "source": "Remotive",
                "url": "https://jobs.example.com/new-link",
                "posted_at": datetime(2026, 11, 26, tzinfo=timezone.utc),
            }], {"Adzuna", "Remotive"})

            self.assertEqual(len(changed), 1)
            self.assertEqual(db.query(Job).count(), 2)
            db.refresh(current)
            db.refresh(missing)
            self.assertEqual(current.url, "https://jobs.example.com/new-link")
            self.assertEqual(current.source, "Remotive")
            self.assertEqual(current.status, "applied")
            self.assertEqual(current.assigned_to, "bidder-1")
            self.assertTrue(current.remote)
            self.assertEqual(current.listing_status, "active")
            self.assertEqual(missing.listing_status, "expired")
        engine.dispose()

    def test_upsert_deduplicates_by_apply_url_even_if_company_title_change(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            original = Job(
                title="Software Engineer",
                company="Acme",
                source="Adzuna",
                url="https://jobs.example.com/apply?utm_source=old",
            )
            db.add(original)
            db.commit()

            changed = _refresh_scraped_jobs(db, [{
                "external_id": "RemoteOK:456",
                "title": "Full Stack Engineer",
                "company": "Acme, Inc.",
                "location": "Remote",
                "remote": True,
                "description": "React and Node APIs.",
                "salary": "Not listed",
                "skills": [],
                "source": "RemoteOK",
                "url": "https://jobs.example.com/apply?utm_source=new",
                "posted_at": datetime(2026, 11, 26, tzinfo=timezone.utc),
            }], {"RemoteOK"})

            self.assertEqual(len(changed), 1)
            self.assertEqual(db.query(Job).count(), 1)
            db.refresh(original)
            self.assertEqual(original.title, "Full Stack Engineer")
            self.assertEqual(original.external_id, "RemoteOK:456")
        engine.dispose()

    def test_scrape_inserts_new_results_and_skips_existing_pairs(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        existing_url = "https://jobs.example.com/existing"
        with Session(engine) as db:
            db.add(Job(
                title="Existing Engineer",
                company="Acme",
                source="Jaabz",
                url=existing_url,
            ))
            db.commit()

            inserted = _insert_scraped_jobs(db, [
                {
                    "title": "Existing Engineer",
                    "company": "Acme",
                    "salary": "Not listed",
                    "skills": [],
                    "source": "Jaabz",
                    "url": existing_url,
                },
                {
                    "title": "New Engineer",
                    "company": "Acme",
                    "salary": "Not listed",
                    "skills": [],
                    "source": "Jaabz",
                    "url": "https://jobs.example.com/new",
                },
            ])

            self.assertEqual(len(inserted), 1)
            self.assertEqual(inserted[0].url, "https://jobs.example.com/new")
            self.assertEqual(db.query(Job).count(), 2)

            self.assertEqual(_insert_scraped_jobs(db, [
                {
                    "title": "New Engineer",
                    "company": "Acme",
                    "salary": "Not listed",
                    "skills": [],
                    "source": "Jaabz",
                    "url": "https://jobs.example.com/new",
                },
            ]), [])
            self.assertEqual(db.query(Job).count(), 2)
        engine.dispose()

    def test_existing_jaabz_job_is_updated_to_original_application_url(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        listing_url = "https://jaabz.com/jobs/123-react-engineer"
        application_url = "https://jobs.example.com/react-engineer"
        with Session(engine) as db:
            job = Job(
                title="React Engineer",
                company="Acme",
                source="Jaabz",
                url=listing_url,
                assigned_to="bidder-1",
            )
            db.add(job)
            db.commit()

            results = [{
                "title": "React Engineer",
                "company": "Acme",
                "salary": "Not listed",
                "skills": [],
                "source": "Jaabz",
                "url": application_url,
                "_jaabz_listing_url": listing_url,
            }]
            self.assertTrue(_update_jaabz_application_urls(db, results))
            db.commit()

            self.assertEqual(db.get(Job, job.id).url, application_url)
            self.assertEqual(db.get(Job, job.id).assigned_to, "bidder-1")
            self.assertNotIn("_jaabz_listing_url", results[0])
        engine.dispose()

    def test_jaabz_url_rewrite_ignores_a_concurrent_unique_conflict(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        listing_url = "https://jaabz.com/jobs/123-react-engineer"
        application_url = "https://jobs.example.com/react-engineer"
        with Session(engine) as db:
            listing = Job(
                title="React Engineer",
                company="Acme",
                source="Jaabz",
                url=listing_url,
            )
            application = Job(
                title="React Engineer",
                company="Acme",
                source="Jaabz",
                url=application_url,
            )
            db.add_all([listing, application])
            db.commit()

            results = [{
                "title": "React Engineer",
                "company": "Acme",
                "salary": "Not listed",
                "skills": [],
                "source": "Jaabz",
                "url": application_url,
                "_jaabz_listing_url": listing_url,
            }]
            with patch.object(db, "scalar", return_value=None):
                self.assertFalse(_update_jaabz_application_urls(db, results))

            self.assertEqual(db.get(Job, listing.id).url, listing_url)
            self.assertEqual(db.query(Job).count(), 2)
        engine.dispose()

    def test_jobs_per_day_excludes_seed_demo_jobs(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add_all([
                Job(
                    title="React Engineer",
                    company="Acme",
                    source="Greenhouse",
                    url="https://boards.greenhouse.io/acme/jobs/1",
                    created_at=datetime(2026, 11, 23, 12, tzinfo=timezone.utc),
                ),
                Job(
                    title="Demo Engineer",
                    company="Example",
                    source="LinkedIn",
                    url="https://www.linkedin.com/jobs/view/demo",
                    created_at=datetime(2026, 11, 23, 13, tzinfo=timezone.utc),
                ),
            ])
            db.commit()

            self.assertEqual(
                jobs_per_day(db=db),
                [{"day": "2026-11-23", "count": 1}],
            )
        engine.dispose()


if __name__ == "__main__":
    unittest.main()
