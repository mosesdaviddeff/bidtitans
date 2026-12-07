import json
import os
import socket
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.main import ManualJobLinksRequest, import_manual_job_links
from app.models import User
from app.scraper import _scrape_manual_job_links, _validate_manual_job_url


class ManualJobLinkScraperTests(unittest.TestCase):
    def setUp(self):
        self.public_dns = patch(
            "app.scraper.socket.getaddrinfo",
            return_value=[(
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("93.184.216.34", 443),
            )],
        )
        self.public_dns.start()
        self.addCleanup(self.public_dns.stop)

    def test_imports_allowed_jobposting_jsonld(self):
        posting = {
            "@type": ["Thing", "JobPosting"],
            "title": "Data Engineer",
            "hiringOrganization": {"name": "Acme"},
            "jobLocationType": "TELECOMMUTE",
            "datePosted": "2026-12-01T10:00:00Z",
            "baseSalary": {
                "currency": "GBP",
                "value": {"minValue": 60000, "maxValue": 80000},
            },
            "description": "Build data pipelines",
        }

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=f'<script type="application/ld+json">{json.dumps(posting)}</script>',
            )

        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            with patch("app.scraper.time.sleep"):
                jobs, failures, stopped = _scrape_manual_job_links(
                    client,
                    ["https://careers.example.com/jobs/data-engineer"],
                )

        self.assertEqual(failures, [])
        self.assertIsNone(stopped)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Engineer")
        self.assertEqual(jobs[0]["company"], "Acme")
        self.assertEqual(jobs[0]["location"], "Remote")
        self.assertEqual(jobs[0]["salary"], "GBP 60000 to 80000")
        self.assertEqual(jobs[0]["source"], "Manual")
        self.assertNotIn("apply_url", jobs[0])

    def test_imports_smartrecruiters_page_metadata_without_jobposting_jsonld(self):
        page = """
        <html><head>
          <meta property="og:title" content="Global Health &amp; Safety Manager">
          <meta property="og:site_name" content="BEUMER Group">
          <meta property="og:description" content="Lead global safety standards.">
          <meta name="sr:job-ad-id" content="bc3f06e0-ecf5-4f58-ad0c-5277bba3d2cc">
          <meta name="twitter:label1" value="Location">
          <meta name="twitter:data1" value="West Drayton, United Kingdom">
          <meta name="twitter:label2" value="Posted">
          <meta name="twitter:data2" value="2 Dec 2026">
        </head></html>
        """

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=page,
            )

        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            jobs, failures, stopped = _scrape_manual_job_links(
                client,
                ["https://jobs.smartrecruiters.com/BEUMERGroup1/744000164792390-global-health-safety-manager"],
            )

        self.assertEqual(failures, [])
        self.assertIsNone(stopped)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Global Health & Safety Manager")
        self.assertEqual(jobs[0]["company"], "BEUMER Group")
        self.assertEqual(jobs[0]["location"], "West Drayton, United Kingdom")
        self.assertEqual(jobs[0]["description"], "Lead global safety standards.")
        self.assertEqual(jobs[0]["external_id"], "Manual:bc3f06e0-ecf5-4f58-ad0c-5277bba3d2cc")
        self.assertEqual(jobs[0]["posted_at"], datetime(2026, 12, 2, tzinfo=timezone.utc))

    def test_imports_greenhouse_search_links_through_public_board_api(self):
        requests = []
        posting = {
            "id": 5049689101,
            "title": "Lead Software Engineer (Active SC)",
            "company_name": "Aker Systems",
            "location": {"name": "Remote/Home Based, UK"},
            "content": "&lt;p&gt;Build reliable backend services.&lt;/p&gt;",
            "absolute_url": "https://job-boards.eu.greenhouse.io/akersystems/jobs/5049689101",
            "first_published": "2026-11-30T02:53:50-05:00",
            "pay_input_ranges": [],
        }

        def handler(request):
            requests.append((request.url.host, request.url.path))
            if request.url.host == "my.greenhouse.io" and request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            if request.url.host == "boards-api.greenhouse.io" and request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /embed/\n")
            if request.url.host == "boards-api.greenhouse.io":
                self.assertEqual(request.url.params.get("content"), "true")
                return httpx.Response(200, json=posting)
            self.fail(f"Unexpected Greenhouse request: {request.url}")

        link = (
            "https://my.greenhouse.io/jobs/akersystems/5049689101"
            "?country_short_name=GB&query=Software+engineer"
        )
        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            jobs, failures, stopped = _scrape_manual_job_links(client, [link])

        self.assertEqual(failures, [])
        self.assertIsNone(stopped)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Lead Software Engineer (Active SC)")
        self.assertEqual(jobs[0]["company"], "Aker Systems")
        self.assertEqual(jobs[0]["location"], "Remote/Home Based, UK")
        self.assertEqual(jobs[0]["description"], "Build reliable backend services.")
        self.assertEqual(jobs[0]["url"], posting["absolute_url"])
        self.assertEqual(jobs[0]["source"], "Manual")
        self.assertNotIn(("my.greenhouse.io", "/jobs/akersystems/5049689101"), requests)

    def test_imports_greenhouse_embed_job_app_link_through_public_board_api(self):
        requests = []
        posting = {
            "id": 5040334101,
            "title": "Salesforce Developer",
            "company_name": "Reachdesk",
            "location": {"name": "London"},
            "content": "<p>Build Salesforce solutions.</p>",
            "absolute_url": "https://job-boards.greenhouse.io/reachdesk/jobs/5040334101",
        }

        def handler(request):
            requests.append((request.url.host, request.url.path))
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            if request.url.host == "boards-api.greenhouse.io":
                self.assertEqual(
                    request.url.path,
                    "/v1/boards/reachdesk/jobs/5040334101",
                )
                return httpx.Response(200, json=posting)
            self.fail(f"Unexpected Greenhouse request: {request.url}")

        link = (
            "https://job-boards.greenhouse.io/embed/job_app"
            "?for=reachdesk&token=5040334101&jr_id=tracking"
        )
        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            jobs, failures, stopped = _scrape_manual_job_links(client, [link])

        self.assertEqual(failures, [])
        self.assertIsNone(stopped)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Salesforce Developer")
        self.assertEqual(jobs[0]["company"], "Reachdesk")
        self.assertEqual(
            jobs[0]["url"],
            "https://job-boards.greenhouse.io/reachdesk/jobs/5040334101",
        )
        self.assertNotIn(("job-boards.greenhouse.io", "/embed/job_app"), requests)

    def test_does_not_fetch_a_page_disallowed_by_robots(self):
        requested = []

        def handler(request):
            requested.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /jobs/private\n")
            self.fail(f"Disallowed job page was requested: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            jobs, failures, stopped = _scrape_manual_job_links(
                client,
                ["https://careers.example.com/jobs/private/123"],
            )

        self.assertEqual(jobs, [])
        self.assertIn("robots.txt disallows", failures[0]["reason"])
        self.assertIsNone(stopped)
        self.assertEqual(requested, ["/robots.txt"])

    def test_rejects_non_https_and_private_job_urls(self):
        public_hosts = {}
        for url in (
            "http://careers.example.com/jobs/123",
            "https://127.0.0.1/jobs/123",
            "https://[::1]/jobs/123",
            "https://careers.example.com:8443/jobs/123",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    _validate_manual_job_url(url, public_hosts)

    def test_rejects_redirects_to_non_https_urls(self):
        requested = []

        def handler(request):
            requested.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})

        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            jobs, failures, stopped = _scrape_manual_job_links(
                client,
                ["https://careers.example.com/jobs/redirect"],
            )

        self.assertEqual(jobs, [])
        self.assertIn("public HTTPS", failures[0]["reason"])
        self.assertIsNone(stopped)
        self.assertEqual(requested, ["/robots.txt", "/jobs/redirect"])

    def test_robots_429_skips_only_that_host_and_continues_batch(self):
        requested = []
        posting = {
            "@type": "JobPosting",
            "title": "Data Engineer",
            "hiringOrganization": {"name": "Acme"},
            "description": "Build data pipelines",
        }

        def handler(request):
            requested.append((request.url.host, request.url.path))
            if request.url.path == "/robots.txt":
                if request.url.host == "careers.example.com":
                    return httpx.Response(429)
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=f'<script type="application/ld+json">{json.dumps(posting)}</script>',
            )

        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            with patch.dict(os.environ, {
                "JOB_SCRAPE_MAX_RETRIES": "0",
                "JOB_SCRAPE_RETRY_DELAY_SECONDS": "0",
            }):
                with patch("app.scraper.time.sleep"):
                    jobs, failures, stopped = _scrape_manual_job_links(client, [
                        "https://careers.example.com/jobs/one",
                        "https://careers.example.com/jobs/two",
                        "https://other.example.com/jobs/three",
                    ])

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["title"], "Data Engineer")
        self.assertIsNone(stopped)
        self.assertEqual(len(failures), 2)
        self.assertIn("HTTP 429", failures[0]["reason"])
        self.assertIn("Not requested", failures[1]["reason"])
        self.assertEqual(requested, [
            ("careers.example.com", "/robots.txt"),
            ("other.example.com", "/robots.txt"),
            ("other.example.com", "/jobs/three"),
        ])

    def test_retries_transient_robots_429_before_fetching_job_page(self):
        requests = []

        def handler(request):
            requests.append(request.url.path)
            if request.url.path == "/robots.txt" and requests.count("/robots.txt") == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text=(
                    '<script type="application/ld+json">'
                    '{"@type":"JobPosting","title":"Data Engineer",'
                    '"hiringOrganization":{"name":"Acme"}}'
                    "</script>"
                ),
            )

        with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            with patch.dict(os.environ, {
                "JOB_SCRAPE_MAX_RETRIES": "1",
                "JOB_SCRAPE_RETRY_DELAY_SECONDS": "0",
            }):
                with patch("app.scraper.time.sleep"):
                    jobs, failures, stopped = _scrape_manual_job_links(
                        client,
                        ["https://careers.example.com/jobs/one"],
                    )

        self.assertEqual(failures, [])
        self.assertIsNone(stopped)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(requests, ["/robots.txt", "/robots.txt", "/jobs/one"])


class ManualJobLinkApiTests(unittest.TestCase):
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

    def test_request_limits_batch_size(self):
        with self.assertRaises(ValidationError):
            ManualJobLinksRequest(urls=[])
        with self.assertRaises(ValidationError):
            ManualJobLinksRequest(urls=["https://jobs.example.com/1"] * 51)

    def test_added_links_are_normal_jobs_and_duplicates_are_reported(self):
        link = "https://careers.example.com/jobs/123"
        result = {
            "external_id": "Manual:123",
            "title": "Data Engineer",
            "company": "Acme",
            "location": "London",
            "remote": False,
            "description": "Build data pipelines",
            "salary": "GBP 60000 to 80000",
            "skills": [],
            "source": "Manual",
            "url": link,
            "posted_at": None,
        }
        body = ManualJobLinksRequest(urls=[link])

        with patch("app.main.scrape_manual_job_links", return_value=([result], [], None)):
            first = import_manual_job_links(body, self.admin, self.db)
            second = import_manual_job_links(body, self.admin, self.db)

        self.assertEqual(len(first["added"]), 1)
        self.assertEqual(first["added"][0]["source"], "Manual")
        self.assertEqual(len(second["added"]), 0)
        self.assertEqual(len(second["duplicates"]), 1)


if __name__ == "__main__":
    unittest.main()
