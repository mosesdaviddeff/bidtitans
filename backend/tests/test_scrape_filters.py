import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.main import ScrapeRequest, scrape
from app.models import User


class ScrapeFilterRequestTests(unittest.TestCase):
    def setUp(self):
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

    def test_api_passes_location_country_workplace_and_date_filters_to_scraper(self):
        body = ScrapeRequest(
            keywords="full stack",
            location=" Toronto, Canada ",
            countryCode="CA",
            workplaceType="hybrid",
            postedWithinDays=7,
        )
        request = SimpleNamespace(
            client=SimpleNamespace(host="127.0.0.1"),
            headers={
                "user-agent": "Test Browser",
                "referer": "https://app.example/admin",
            },
        )
        results = [{
            "external_id": "Adzuna:1",
            "title": "Full Stack Engineer",
            "company": "Acme",
            "location": "Toronto, Canada",
            "remote": False,
            "description": "Hybrid role building React applications and Node APIs.",
            "salary": "Not listed",
            "skills": [],
            "source": "Adzuna",
            "url": "https://jobs.example.com/full-stack-engineer",
            "posted_at": datetime.now(timezone.utc),
        }]

        with patch("app.main.scrape_public_jobs", return_value=results) as scrape_jobs:
            scraped = scrape(body, request, self.admin, self.db)

        scrape_jobs.assert_called_once_with(
            "full stack",
            [],
            location="Toronto, Canada",
            country_code="CA",
            workplace_type="hybrid",
            posted_within_days=7,
            user_ip="127.0.0.1",
            user_agent="Test Browser",
            referer="https://app.example/admin",
        )
        self.assertEqual(len(scraped), 1)
        self.assertEqual(scraped[0]["location"], "Toronto, Canada")

    def test_api_filter_defaults_preserve_existing_search_behavior(self):
        body = ScrapeRequest(keywords="full stack")

        self.assertEqual(body.location, "")
        self.assertIsNone(body.countryCode)
        self.assertEqual(body.workplaceType, "any")
        self.assertEqual(body.postedWithinDays, 1)

    def test_api_validates_country_code_workplace_and_date_window(self):
        for filters in (
            {"countryCode": "USA"},
            {"workplaceType": "remote-ish"},
            {"postedWithinDays": 31},
        ):
            with self.subTest(filters=filters):
                with self.assertRaises(ValidationError):
                    ScrapeRequest(keywords="full stack", **filters)


if __name__ == "__main__":
    unittest.main()
