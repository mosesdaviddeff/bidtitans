import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from io import StringIO
from unittest.mock import patch

import httpx

from app.scraper import (
    _board_details,
    _configured_board_urls,
    _ashby_jobs,
    _adzuna_jobs,
    _careerjet_jobs,
    _greenhouse_jobs,
    _icims_jobs,
    _jooble_jobs,
    _jaabz_jobs,
    _is_posted_within_last_24_hours,
    _is_posted_within_days,
    _is_full_stack_role,
    _matches_job_location,
    _matches_location,
    _matches_workplace_type,
    _lever_jobs,
    _parse_posted_at,
    _recruitee_jobs,
    _remotive_jobs,
    _remoteok_jobs,
    _arbeitnow_jobs,
    _weworkremotely_jobs,
    _request_with_retry,
    _smartrecruiters_jobs,
    _workable_jobs,
    _workday_jobs,
    _structured_board_jobs,
)


class ScraperTests(unittest.TestCase):
    def test_full_stack_role_filter_excludes_unrelated_roles(self):
        self.assertTrue(_is_full_stack_role("Full Stack Engineer"))
        self.assertTrue(_is_full_stack_role(
            "Software Engineer",
            "Build React interfaces and Node APIs backed by PostgreSQL.",
        ))
        self.assertTrue(_is_full_stack_role(
            "Web Developer",
            "TypeScript frontend and database-backed APIs.",
        ))
        self.assertFalse(_is_full_stack_role("Frontend Engineer", "Build React interfaces."))
        self.assertFalse(_is_full_stack_role("Backend Engineer", "Build Node APIs."))
        self.assertFalse(_is_full_stack_role("Data Engineer", "React and Node platform."))
        self.assertFalse(_is_full_stack_role("Full Stack Engineering Manager"))
        self.assertFalse(_is_full_stack_role("Software Engineer", "Build React interfaces."))

    def test_rate_limited_request_retries_using_environment_settings(self):
        requests = []

        def handler(request):
            requests.append(request)
            if len(requests) == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            return httpx.Response(200, json={"ok": True})

        with patch.dict(os.environ, {
            "JOB_SCRAPE_MAX_RETRIES": "1",
            "JOB_SCRAPE_RETRY_DELAY_SECONDS": "0",
        }):
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                response = _request_with_retry(client, "GET", "https://example.com/jobs")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(requests), 2)

    def test_posting_dates_are_filtered_by_a_rolling_24_hour_window(self):
        now = datetime(2026, 11, 24, 20, tzinfo=timezone.utc)
        self.assertTrue(_is_posted_within_last_24_hours(now - timedelta(hours=23), now))
        self.assertFalse(_is_posted_within_last_24_hours(now - timedelta(hours=25), now))
        self.assertFalse(_is_posted_within_last_24_hours(None, now))
        self.assertFalse(_is_posted_within_last_24_hours(now + timedelta(minutes=1), now))

    def test_posting_date_filter_supports_multiple_windows_without_unknown_dates(self):
        now = datetime(2026, 11, 24, 20, tzinfo=timezone.utc)
        self.assertTrue(_is_posted_within_days(now - timedelta(days=7), 7, now))
        self.assertFalse(_is_posted_within_days(now - timedelta(days=7, seconds=1), 7, now))
        self.assertTrue(_is_posted_within_days(now - timedelta(days=29), 30, now))
        self.assertFalse(_is_posted_within_days(None, 30, now))

    def test_location_filter_matches_all_words_in_returned_job_location(self):
        self.assertTrue(_matches_location("Toronto, Canada", "Toronto, Canada"))
        self.assertTrue(_matches_location("Toronto", "Toronto, Ontario"))
        self.assertFalse(_matches_location("Toronto", "Montreal, Canada"))
        self.assertFalse(_matches_location("Canada", "Toronto, Ontario"))
        self.assertTrue(_matches_location("", "Anywhere"))
        self.assertTrue(_matches_job_location(
            "Canada",
            {"source": "Adzuna", "location": "Toronto, Ontario"},
            "ca",
        ))
        self.assertFalse(_matches_job_location(
            "Canada",
            {"source": "Jooble", "location": "Toronto, Ontario"},
            "ca",
        ))

    def test_workplace_filter_uses_explicit_remote_hybrid_and_onsite_labels(self):
        self.assertTrue(_matches_workplace_type({"remote": True}, "remote"))
        self.assertTrue(_matches_workplace_type({"description": "Hybrid work available"}, "hybrid"))
        self.assertTrue(_matches_workplace_type({"location": "On-site in Toronto"}, "onsite"))
        self.assertFalse(_matches_workplace_type({"location": "Toronto"}, "onsite"))
        self.assertTrue(_matches_workplace_type({}, "any"))

    def test_posting_date_parser_handles_iso_and_epoch_timestamps(self):
        expected = datetime(2026, 11, 24, 16, 20, 40, tzinfo=timezone.utc)
        self.assertEqual(_parse_posted_at("2026-11-24T16:20:40Z"), expected)
        self.assertEqual(_parse_posted_at(1795537240), datetime.fromtimestamp(1795537240, timezone.utc))

    def test_jaabz_jobs_use_external_apply_link(self):
        posting_url = "https://jaabz.com/jobs/123-react-engineer"
        apply_url = "https://jobs.example.com/react-engineer"
        sitemap = (
            "<urlset><url>"
            f"<loc>{posting_url}</loc><lastmod>2026-11-23</lastmod>"
            "</url></urlset>"
        )
        job_page = (
            '<script type="application/ld+json">'
            + json.dumps({
                "@type": "JobPosting",
                "title": "React Engineer",
                "hiringOrganization": {"name": "Acme"},
                "description": "Build React applications",
                "url": posting_url,
            })
            + "</script>"
            + f'<a href="{apply_url}">Apply Now</a>'
        )

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            if request.url.path == "/sitemap.xml":
                return httpx.Response(
                    200,
                    text="<sitemapindex><sitemap>"
                    "<loc>https://jaabz.com/sitemap/jobs/1.xml</loc>"
                    "</sitemap></sitemapindex>",
                )
            if request.url.path == "/sitemap/jobs/1.xml":
                return httpx.Response(200, text=sitemap)
            if request.url.path == "/jobs/123-react-engineer":
                return httpx.Response(200, text=job_page)
            self.fail(f"Unexpected Jaabz request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _jaabz_jobs(client, ["react"], [])

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["url"], apply_url)
        self.assertEqual(jobs[0]["source"], "Jaabz")

    def test_adzuna_jobs_use_configured_credentials_and_filter_results(self):
        response_jobs = [
            {
                "title": "React Engineer",
                "company": {"display_name": "Acme"},
                "location": {"display_name": "Remote"},
                "description": "Build React applications",
                "salary_min": 85000,
                "salary_max": 100000,
                "redirect_url": "http://adzuna.com/jobs/react-engineer",
            },
            {
                "title": "Finance Manager",
                "company": {"display_name": "Acme"},
                "description": "Manage budgets",
                "redirect_url": "https://adzuna.com/jobs/finance-manager",
            },
        ]

        def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "api.adzuna.com")
            self.assertEqual(request.url.path, "/v1/api/jobs/us/search/1")
            self.assertEqual(request.url.params.get("app_id"), "test-app-id")
            self.assertEqual(request.url.params.get("app_key"), "test-app-key")
            self.assertEqual(request.url.params.get("what"), "react")
            self.assertEqual(request.url.params.get("results_per_page"), "20")
            self.assertEqual(request.url.params.get("content-type"), "application/json")
            return httpx.Response(200, json={"results": response_jobs})

        with patch.dict(os.environ, {
            "ADZUNA_APP_ID": "test-app-id",
            "ADZUNA_APP_KEY": "test-app-key",
            "ADZUNA_COUNTRY": "us",
        }):
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                errors = []
                jobs = _adzuna_jobs(client, ["react"], errors)

        self.assertEqual(errors, [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Adzuna")
        self.assertEqual(jobs[0]["company"], "Acme")
        self.assertEqual(jobs[0]["salary"], "85,000 to 100,000 (local currency)")
        self.assertEqual(jobs[0]["url"], "https://adzuna.com/jobs/react-engineer")

    def test_adzuna_is_skipped_when_credentials_are_not_configured(self):
        with patch.dict(os.environ, {}, clear=True):
            with httpx.Client(transport=httpx.MockTransport(
                lambda request: self.fail("Adzuna should not be called without credentials")
            )) as client:
                self.assertEqual(_adzuna_jobs(client, ["react"], []), [])

    def test_adzuna_location_and_country_filters_are_sent_to_the_provider(self):
        def handler(request):
            self.assertEqual(request.url.path, "/v1/api/jobs/ca/search/1")
            self.assertEqual(request.url.params.get("where"), "Toronto")
            return httpx.Response(200, json={"results": []})

        with patch.dict(os.environ, {
            "ADZUNA_APP_ID": "test-app-id",
            "ADZUNA_APP_KEY": "test-app-key",
        }):
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                self.assertEqual(_adzuna_jobs(client, ["react"], [], "Toronto", "ca"), [])

    def test_careerjet_jobs_use_required_user_context_and_filter_results(self):
        response_jobs = [
            {
                "title": "React Engineer",
                "company": "Acme",
                "locations": "Remote",
                "description": "Build React applications",
                "salary": "$100,000",
                "url": "https://jobviewtrack.com/jobs/react-engineer",
            },
            {
                "title": "Finance Manager",
                "company": "Acme",
                "description": "Manage budgets",
                "url": "https://jobviewtrack.com/jobs/finance-manager",
            },
            {
                "title": "React Engineer",
                "company": "Acme",
                "url": "http://jobviewtrack.com/jobs/insecure",
            },
        ]

        def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "search.api.careerjet.net")
            self.assertEqual(request.url.path, "/v4/query")
            self.assertEqual(request.url.params.get("locale_code"), "en_US")
            self.assertEqual(request.url.params.get("keywords"), "react")
            self.assertEqual(request.url.params.get("user_ip"), "8.8.8.8")
            self.assertEqual(request.url.params.get("user_agent"), "Test Browser")
            self.assertTrue(request.headers.get("authorization", "").startswith("Basic "))
            self.assertEqual(request.headers.get("referer"), "https://app.example/admin")
            return httpx.Response(200, json={"type": "JOBS", "jobs": response_jobs})

        with patch.dict(os.environ, {
            "CAREERJET_API_KEY": "test-key",
            "CAREERJET_LOCALE_CODE": "en_US",
            "FRONTEND_URL": "https://app.example",
        }):
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                errors = []
                jobs = _careerjet_jobs(
                    client,
                    ["react"],
                    errors,
                    "8.8.8.8",
                    "Test Browser",
                    "https://app.example/admin",
                )

        self.assertEqual(errors, [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Careerjet")
        self.assertEqual(jobs[0]["company"], "Acme")
        self.assertEqual(jobs[0]["salary"], "$100,000")

    def test_careerjet_requires_public_ip_and_expected_referer(self):
        with patch.dict(os.environ, {
            "CAREERJET_API_KEY": "test-key",
            "FRONTEND_URL": "https://app.example",
        }):
            with httpx.Client(transport=httpx.MockTransport(
                lambda request: self.fail("Careerjet should not be called")
            )) as client:
                errors = []
                self.assertEqual(
                    _careerjet_jobs(
                        client, ["react"], errors, "127.0.0.1", "Test Browser",
                        "https://app.example/admin",
                    ),
                    [],
                )
                self.assertTrue(any("public IP" in error for error in errors))

    def test_jooble_jobs_use_server_key_and_filter_results(self):
        response_jobs = [
            {
                "title": "React Engineer",
                "company": "Acme",
                "location": "Remote",
                "snippet": "Build React applications",
                "salary": "$100,000",
                "link": "https://jobs.example.com/react-engineer",
            },
            {
                "title": "Finance Manager",
                "company": "Acme",
                "snippet": "Manage budgets",
                "link": "https://jobs.example.com/finance-manager",
            },
            {
                "title": "React Engineer",
                "company": "Acme",
                "link": "http://jobs.example.com/insecure",
            },
        ]

        def handler(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.host, "jooble.org")
            self.assertEqual(request.url.path, "/api/test-key")
            self.assertEqual(json.loads(request.content), {
                "keywords": "react",
                "page": "1",
            })
            return httpx.Response(200, json={"jobs": response_jobs})

        with patch.dict(os.environ, {"JOOBLE_API_KEY": "test-key"}):
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                errors = []
                jobs = _jooble_jobs(client, ["react"], errors)

        self.assertEqual(errors, [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Jooble")
        self.assertEqual(jobs[0]["company"], "Acme")
        self.assertEqual(jobs[0]["salary"], "$100,000")

    def test_jooble_is_skipped_when_api_key_is_not_configured(self):
        with patch.dict(os.environ, {}, clear=True):
            with httpx.Client(transport=httpx.MockTransport(
                lambda request: self.fail("Jooble should not be called without a key")
            )) as client:
                self.assertEqual(_jooble_jobs(client, ["react"], []), [])

    def test_jooble_location_is_sent_to_the_provider(self):
        def handler(request):
            self.assertEqual(json.loads(request.content), {
                "keywords": "developer",
                "page": "1",
                "location": "Toronto",
            })
            return httpx.Response(200, json={"jobs": []})

        with patch.dict(os.environ, {"JOOBLE_API_KEY": "test-key"}):
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                self.assertEqual(_jooble_jobs(client, ["developer"], [], "Toronto"), [])

    def test_board_url_maps_to_supported_public_board(self):
        self.assertEqual(
            _board_details("https://boards.greenhouse.io/acme/jobs/123"),
            ("Greenhouse", "acme", "boards.greenhouse.io"),
        )
        self.assertEqual(
            _board_details("https://jobs.lever.co/acme"),
            ("Lever", "acme", "jobs.lever.co"),
        )
        self.assertEqual(
            _board_details("https://apply.workable.com/acme/j/123"),
            ("Workable", "acme", "apply.workable.com"),
        )
        self.assertEqual(
            _board_details("https://acme.wd5.myworkdayjobs.com/en-US/Careers"),
            ("Workday", "acme|en-US|Careers", "acme.wd5.myworkdayjobs.com"),
        )
        self.assertEqual(
            _board_details("https://jobs.ashbyhq.com/acme"),
            ("Ashby", "acme", "jobs.ashbyhq.com"),
        )
        self.assertEqual(
            _board_details("https://jobs.smartrecruiters.com/acme"),
            ("SmartRecruiters", "acme", "jobs.smartrecruiters.com"),
        )
        self.assertEqual(
            _board_details("https://acme.recruitee.com"),
            ("Recruitee", "acme", "acme.recruitee.com"),
        )
        self.assertEqual(
            _board_details("https://jobs.jobvite.com/acme"),
            ("Jobvite", "acme", "jobs.jobvite.com"),
        )
        self.assertEqual(
            _board_details("https://careers-acme.icims.com/jobs/search"),
            ("iCIMS", "careers-acme.icims.com", "careers-acme.icims.com"),
        )

    def test_rejects_non_ats_urls(self):
        with self.assertRaises(ValueError):
            _board_details("https://example.com/jobs")
        with self.assertRaises(ValueError):
            _board_details("http://jobs.lever.co/acme")

    def test_company_board_config_is_read_as_source_slugs(self):
        config = {
            "greenhouse": ["acme"],
            "lever": ["acme"],
            "ashby": ["acme"],
            "workable": ["acme"],
            "smartrecruiters": ["acme"],
            "recruitee": ["acme"],
        }
        with patch("pathlib.Path.open", return_value=StringIO(json.dumps(config))):
            board_urls = _configured_board_urls()
        self.assertEqual(len(board_urls), 6)
        self.assertEqual({_board_details(url)[0] for url in board_urls}, {
            "Greenhouse", "Lever", "Ashby", "Workable", "SmartRecruiters", "Recruitee",
        })

    def test_greenhouse_public_jobs_are_keyword_filtered(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            self.assertEqual(request.url.params.get("pay_transparency"), "true")
            return httpx.Response(200, json={"jobs": [
                {
                    "id": 123,
                    "title": "React Engineer",
                    "company_name": "Acme",
                    "location": {"name": "Remote"},
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
                    "content": "<p>Build React apps</p>",
                    "pay_input_ranges": [{
                        "min_cents": 8500000,
                        "max_cents": 10000000,
                        "currency_type": "USD",
                    }],
                },
                {
                    "id": 124,
                    "title": "Finance Manager",
                    "company_name": "Acme",
                    "location": {"name": "Remote"},
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/124",
                    "content": "<p>Manage budgets</p>",
                },
            ]})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _greenhouse_jobs(client, "acme", "boards.greenhouse.io", ["react"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Greenhouse")
        self.assertEqual(jobs[0]["title"], "React Engineer")
        self.assertEqual(jobs[0]["salary"], "USD 85,000 to 100,000")

    def test_lever_public_jobs_include_hosted_url(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(200, json=[{
                "id": "posting-1",
                "text": "Python Engineer",
                "hostedUrl": "https://jobs.lever.co/acme/posting-1",
                "descriptionPlain": "Build Python services",
                "categories": {"location": "Remote"},
            }])

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _lever_jobs(client, "acme", "jobs.lever.co", ["python"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Lever")
        self.assertEqual(jobs[0]["url"], "https://jobs.lever.co/acme/posting-1")

    def test_workable_public_jobs_are_read_from_jobposting_jsonld(self):
        payload = {
            "@type": "JobPosting",
            "title": "Product Designer",
            "hiringOrganization": {"name": "Acme"},
            "description": "Design product experiences",
            "url": "https://apply.workable.com/acme/j/123",
        }

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(
                200,
                text=f'<script type="application/ld+json">{json.dumps(payload)}</script>',
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _workable_jobs(client, "acme", ["designer"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Workable")
        self.assertEqual(jobs[0]["url"], payload["url"])

    def test_recruitee_public_api_normalizes_jobs(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(200, json={"offers": [{
                "id": 123,
                "title": "Full Stack Engineer",
                "company_name": "Acme",
                "location": {"city": "Remote"},
                "description": "<p>Build React and Node.js services.</p>",
                "careers_url": "https://acme.recruitee.com/o/full-stack-engineer",
                "created_at": "2026-11-26T12:00:00Z",
                "remote": True,
            }]})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _recruitee_jobs(client, "acme", ["full stack"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["external_id"], "Recruitee:123")
        self.assertEqual(jobs[0]["location"], "Remote")
        self.assertTrue(jobs[0]["remote"])
        self.assertEqual(jobs[0]["description"], "Build React and Node.js services.")

    def test_remotive_api_normalizes_remote_jobs(self):
        def handler(request):
            self.assertEqual(request.url.host, "remotive.com")
            self.assertEqual(request.url.params.get("search"), "full stack")
            return httpx.Response(200, json={"jobs": [{
                "id": 456,
                "title": "Full Stack Developer",
                "company_name": "Acme",
                "candidate_required_location": "Worldwide",
                "description": "<p>Build React and Node.js APIs.</p>",
                "url": "https://remotive.com/remote-jobs/software-dev/full-stack-456",
                "publication_date": "2026-11-26T12:00:00Z",
                "tags": ["React", "Node.js"],
            }]})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _remotive_jobs(client, ["full stack"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["external_id"], "Remotive:456")
        self.assertEqual(jobs[0]["location"], "Worldwide")
        self.assertTrue(jobs[0]["remote"])
        self.assertEqual(jobs[0]["source"], "Remotive")

    def test_remoteok_api_normalizes_postings_and_skips_metadata(self):
        def handler(request):
            self.assertEqual(request.url.params.get("tag"), "full-stack")
            return httpx.Response(200, json=[
                {"legal": "RemoteOK API Terms"},
                {
                    "id": 789,
                    "position": "Full Stack Engineer",
                    "company": "Acme",
                    "location": "Worldwide",
                    "description": "<p>React frontend and Node APIs.</p>",
                    "apply_url": "https://jobs.example.com/apply/789",
                    "date": "2026-11-26T12:00:00Z",
                    "tags": ["full-stack", "react"],
                },
            ])

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _remoteok_jobs(client, ["full stack"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["external_id"], "RemoteOK:789")
        self.assertEqual(jobs[0]["url"], "https://jobs.example.com/apply/789")
        self.assertTrue(jobs[0]["remote"])
        self.assertEqual(jobs[0]["location"], "Worldwide")

    def test_arbeitnow_api_normalizes_jobs_and_stops_on_empty_page(self):
        def handler(request):
            page = request.url.params.get("page")
            if page == "1":
                return httpx.Response(200, json={"data": [{
                    "slug": "full-stack-engineer-acme",
                    "title": "Full Stack Engineer",
                    "company_name": "Acme",
                    "location": "Berlin",
                    "remote": True,
                    "description": "<p>React and PostgreSQL services.</p>",
                    "url": "https://www.arbeitnow.com/job/full-stack-engineer-acme",
                    "created_at": "2026-11-26T12:00:00Z",
                    "tags": ["React", "PostgreSQL"],
                }]})
            return httpx.Response(200, json={"data": []})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _arbeitnow_jobs(client, ["full stack"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["external_id"], "Arbeitnow:full-stack-engineer-acme")
        self.assertEqual(jobs[0]["location"], "Berlin")
        self.assertTrue(jobs[0]["remote"])
        self.assertEqual(jobs[0]["source"], "Arbeitnow")

    def test_we_work_remotely_rss_normalizes_job_posting(self):
        feed = """<?xml version="1.0"?>
        <rss><channel><item>
          <title>Acme: Full Stack Developer</title>
          <link>https://weworkremotely.com/remote-jobs/acme-full-stack</link>
          <guid>wwr-123</guid>
          <pubDate>Thu, 26 Nov 2026 12:00:00 GMT</pubDate>
          <description><![CDATA[Build React interfaces and Node APIs.]]></description>
        </item></channel></rss>"""

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(200, text=feed)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _weworkremotely_jobs(client, ["full stack"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["external_id"], "We Work Remotely:wwr-123")
        self.assertEqual(jobs[0]["title"], "Full Stack Developer")
        self.assertEqual(jobs[0]["company"], "Acme")
        self.assertEqual(jobs[0]["source"], "We Work Remotely")
        self.assertEqual(jobs[0]["posted_at"], datetime(2026, 11, 26, 12, tzinfo=timezone.utc))

    def test_ashby_public_postings_are_keyword_filtered(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(200, json={"jobs": [{
                "title": "React Engineer",
                "location": "Remote",
                "descriptionPlain": "Build React applications",
                "jobUrl": "https://jobs.ashbyhq.com/acme/job-1",
                "compensation": {"scrapeableCompensationSalarySummary": "USD 100k"},
            }]})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _ashby_jobs(client, "acme", ["react"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Ashby")
        self.assertEqual(jobs[0]["salary"], "USD 100k")

    def test_smartrecruiters_public_postings_are_keyword_filtered(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(200, json={"content": [{
                "id": "123",
                "name": "Python Engineer",
                "location": {"city": "Remote"},
                "jobAdUrl": "https://jobs.smartrecruiters.com/acme/123",
                "company": {"name": "Acme"},
            }]})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _smartrecruiters_jobs(client, "acme", ["python"], [])
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "SmartRecruiters")

    def test_workday_public_job_feed_is_keyword_filtered(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(200, json={"jobPostings": [{
                "title": "React Engineer",
                "externalPath": "job/123",
                "locationsText": "Remote",
            }]})

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _workday_jobs(
                client,
                "acme.wd5.myworkdayjobs.com",
                "acme",
                "en-US",
                "Careers",
                ["react"],
                [],
            )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Workday")
        self.assertEqual(
            jobs[0]["url"],
            "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/123",
        )

    def test_jobvite_public_job_page_jsonld_is_read(self):
        payload = {
            "@type": "JobPosting",
            "title": "Product Designer",
            "hiringOrganization": {"name": "Acme"},
            "description": "Design product experiences",
            "url": "https://jobs.jobvite.com/acme/job/123",
        }

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            if request.url.path == "/acme":
                return httpx.Response(200, text='<a href="/acme/job/123">Product Designer</a>')
            return httpx.Response(
                200,
                text=f'<script type="application/ld+json">{json.dumps(payload)}</script>',
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _structured_board_jobs(
                client, "Jobvite", "acme", "https://jobs.jobvite.com/acme", ["designer"], []
            )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Jobvite")

    def test_icims_public_job_page_jsonld_is_read(self):
        payload = {
            "@type": "JobPosting",
            "title": "Python Engineer",
            "hiringOrganization": {"name": "Acme"},
            "description": "Build Python services",
            "url": "https://careers-acme.icims.com/jobs/123/python-engineer",
        }

        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /")
            return httpx.Response(
                200,
                text=f'<script type="application/ld+json">{json.dumps(payload)}</script>',
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            jobs = _icims_jobs(
                client,
                "careers-acme.icims.com",
                "https://careers-acme.icims.com/jobs/search",
                ["python"],
                [],
            )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "iCIMS")


if __name__ == "__main__":
    unittest.main()
